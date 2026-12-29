"""Sensors and persistent accounting for the KEW gas tariff."""
import asyncio
from datetime import datetime, timedelta, timezone
import logging
from zoneinfo import ZoneInfo
import aiohttp

from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.core import callback

from .const import DOMAIN, URL, CONF_METER, CONF_ANNUAL, CONF_FACTOR, CONF_UNIT, INITIAL_RATES, INITIAL_DATE
from .logic import parse_rates, tariff_tier, canonical_unit, multiplier, valid_reading, initial_ledger, accrue_fixed, accrue_reading, period_cost

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, entry, async_add_entities):
    manager = KewManager(hass, entry)
    await manager.start()
    entry.async_on_unload(manager.stop)
    async_add_entities([KewSensor(manager, *spec) for spec in SPECS])

class KewManager:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.config = {**entry.data, **entry.options}
        self.meter = self.config[CONF_METER]
        self.zone = ZoneInfo(hass.config.time_zone)
        self.tier = tariff_tier(self.config[CONF_ANNUAL])
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.ledger = initial_ledger()
        self.rates = INITIAL_RATES
        self.last_success = None
        self.status = "Referenzpreise"
        self.last_attempt = None
        self.meter_status = "Warte auf Zähler"
        self.listeners = set()
        self.lock = asyncio.Lock()
        self.closed = False
        self.unsubs = []

    @property
    def rate(self):
        return self.rates[self.tier][0]

    @property
    def fixed(self):
        return self.rates[self.tier][1]

    async def start(self):
        saved = await self.store.async_load()
        if saved:
            self.ledger = saved.get("ledger", self.ledger)
            self.rates = saved.get("rates", self.rates)
            self.last_success = saved.get("last_success")
        # On restart, account for elapsed time and meter increments at the last
        # known price, then fetch the current price for future increments.
        async with self.lock:
            self.account()
            await self.save()
        await self.refresh()
        self.unsubs = [
            async_track_state_change_event(self.hass, [self.meter], self.meter_changed),
            async_track_time_interval(self.hass, self.tick, timedelta(minutes=1)),
        ]

    @callback
    def stop(self):
        self.closed = True
        for unsub in self.unsubs:
            unsub()
        self.unsubs.clear()
        self.listeners.clear()

    def account(self):
        now = datetime.now(timezone.utc)
        accrue_fixed(self.ledger, now, self.zone, self.fixed)
        state = self.hass.states.get(self.meter)
        unit = canonical_unit(state.attributes.get("unit_of_measurement")) if state else None
        value = valid_reading(state.state) if state else None
        if unit is None or value is None:
            self.meter_status = "Zähler nicht verfügbar"
            return
        if unit != self.config[CONF_UNIT]:
            self.meter_status = f"Einheit geändert: {unit}; Integration neu konfigurieren"
            return
        self.meter_status = "OK"
        if self.ledger["source"] == self.meter and self.ledger["unit"] == unit and self.ledger["raw"] is not None and value < self.ledger["raw"]:
            self.meter_status = "Zählerreset: neuer Basiswert"
        accrue_reading(self.ledger, now, self.zone, self.meter, unit, value, self.config[CONF_FACTOR], self.rate)

    async def save(self):
        await self.store.async_save({"ledger": self.ledger, "rates": self.rates, "last_success": self.last_success})

    @callback
    def notify(self):
        for listener in list(self.listeners):
            listener()

    async def meter_changed(self, event):
        if self.closed:
            return
        async with self.lock:
            if self.closed:
                return
            self.account()
            await self.save()
            self.notify()

    async def tick(self, now):
        if self.closed:
            return
        async with self.lock:
            if self.closed:
                return
            self.account()
            await self.save()
            self.notify()
        if self.last_attempt is None or datetime.now(timezone.utc)-self.last_attempt >= timedelta(hours=6):
            await self.refresh()

    async def refresh(self):
        self.last_attempt = datetime.now(timezone.utc)
        try:
            session = async_get_clientsession(self.hass)
            async with asyncio.timeout(12):
                async with session.get(URL, headers={"Accept": "text/html", "User-Agent": "HomeAssistant-KEW-Gaskosten/0.1"}) as response:
                    response.raise_for_status()
                    html = await response.text()
            rates = parse_rates(html)
        except (aiohttp.ClientError, TimeoutError, ValueError, UnicodeError) as err:
            self.status = "Letzter Abruf fehlgeschlagen – Cache" if self.last_success else "Letzter Abruf fehlgeschlagen – Referenzpreise"
            _LOGGER.warning("KEW Preisabruf fehlgeschlagen: %s", err)
            self.notify()
            return
        async with self.lock:
            if self.closed:
                return
            self.account()
            self.rates = rates
            self.last_success = datetime.now(timezone.utc).isoformat()
            self.status = "Aktuell"
            await self.save()
            self.notify()

    def value(self, key):
        if key == "price": return self.rate
        if key == "source_price": return self.rate * multiplier(self.config[CONF_UNIT], self.config[CONF_FACTOR])
        if key == "base": return self.fixed
        if key == "tier": return self.tier + 1
        if key == "status": return self.status
        if key == "meter_status": return self.meter_status
        if key == "unit": return self.config[CONF_UNIT]
        if key == "factor": return multiplier(self.config[CONF_UNIT], self.config[CONF_FACTOR])
        if key == "energy": return self.ledger["energy"]
        if key == "variable": return self.ledger["variable"]
        if key == "fixed": return self.ledger["fixed"]
        if key == "total": return self.ledger["variable"] + self.ledger["fixed"]
        if key in ("day", "month", "year"): return period_cost(self.ledger, key)
        return None

MONEY = SensorDeviceClass.MONETARY
ENERGY = SensorDeviceClass.ENERGY
INCREASING = SensorStateClass.TOTAL_INCREASING
TOTAL = SensorStateClass.TOTAL
SPECS = [
    ("price", "Arbeitspreis", "EUR/kWh", None, None, "mdi:tag", 5),
    ("source_price", "Preis je Zählereinheit", None, None, None, "mdi:tag-outline", 6),
    ("base", "Grundpreis pro Monat", "€/Monat", None, None, "mdi:calendar-month", 2),
    ("tier", "Tarifstufe", None, None, None, "mdi:format-list-numbered", 0),
    ("status", "Preisstatus", None, None, None, "mdi:cloud-sync", None),
    ("meter_status", "Zählerstatus", None, None, None, "mdi:meter-gas", None),
    ("unit", "Zählereinheit", None, None, None, "mdi:ruler", None),
    ("factor", "Umrechnungsfaktor", None, None, None, "mdi:calculator", 5),
    ("energy", "Gasverbrauch seit Einrichtung", "kWh", ENERGY, INCREASING, "mdi:fire", 3),
    ("variable", "Verbrauchskosten gesamt", "EUR", MONEY, TOTAL, "mdi:cash", 2),
    ("fixed", "Grundkosten gesamt", "EUR", MONEY, TOTAL, "mdi:cash-clock", 2),
    ("total", "Gaskosten gesamt", "EUR", MONEY, TOTAL, "mdi:cash-multiple", 2),
    ("day", "Gaskosten heute", "EUR", MONEY, None, "mdi:calendar-today", 2),
    ("month", "Gaskosten Monat", "EUR", MONEY, None, "mdi:calendar-month", 2),
    ("year", "Gaskosten Jahr", "EUR", MONEY, None, "mdi:calendar", 2),
]

class KewSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager, key, name, unit, device_class, state_class, icon, precision):
        self.manager = manager
        self.key = key
        self._attr_unique_id = f"{manager.entry.entry_id}_{key}"
        self._attr_name = name
        self._attr_native_unit_of_measurement = f"EUR/{manager.config[CONF_UNIT]}" if key == "source_price" else unit
        self._attr_device_class = device_class
        self._attr_state_class = state_class
        self._attr_icon = icon
        self._attr_suggested_display_precision = precision
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, manager.entry.entry_id)}, name="KEW Gaskosten", manufacturer="KEW (inoffizielle Integration)", model="Grundversorgung", configuration_url=URL)

    @property
    def native_value(self):
        return self.manager.value(self.key)

    @property
    def extra_state_attributes(self):
        if self.key == "status":
            return {"letzter_erfolgreicher_abruf": self.manager.last_success, "referenzpreis_stand": INITIAL_DATE, "quelle": URL}
        if self.key == "tier":
            return {"jahresverbrauch_kwh": self.manager.config[CONF_ANNUAL]}
        if self.key == "meter_status":
            return {"gaszaehler": self.manager.meter}
        return None

    async def async_added_to_hass(self):
        self.manager.listeners.add(self.async_write_ha_state)
        self.async_on_remove(lambda: self.manager.listeners.discard(self.async_write_ha_state))
