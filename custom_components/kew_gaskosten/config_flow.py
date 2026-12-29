"""UI config flow."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector
from .const import DOMAIN, CONF_METER, CONF_ANNUAL, CONF_FACTOR, CONF_UNIT
from .logic import canonical_unit

def meter_form(defaults):
    return vol.Schema({
        vol.Required(CONF_METER, **({"default": defaults[CONF_METER]} if CONF_METER in defaults else {})):
            selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
        vol.Required(CONF_ANNUAL, default=defaults.get(CONF_ANNUAL, 18000)):
            selector.NumberSelector(selector.NumberSelectorConfig(min=0, max=100000, step=1, unit_of_measurement="kWh", mode=selector.NumberSelectorMode.BOX)),
    })

def check_meter(hass, entity):
    state = hass.states.get(entity)
    if state is None:
        return None
    if state.attributes.get("state_class") == "measurement":
        return None
    return canonical_unit(state.attributes.get("unit_of_measurement"))

def factor_form(default):
    return vol.Schema({vol.Required(CONF_FACTOR, default=default):
        selector.NumberSelector(selector.NumberSelectorConfig(min=0.1, max=100, step=0.00001, unit_of_measurement="kWh/m³", mode=selector.NumberSelectorMode.BOX))})

class KewFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            unit = check_meter(self.hass, user_input[CONF_METER])
            if not unit:
                errors[CONF_METER] = "invalid_meter"
            else:
                self._data = {**user_input, CONF_UNIT: unit}
                if unit == "m³":
                    return await self.async_step_factor()
                self._data[CONF_FACTOR] = 1.0
                return await self._finish()
        return self.async_show_form(step_id="user", data_schema=meter_form(user_input or {}), errors=errors)

    async def async_step_factor(self, user_input=None):
        if user_input is not None:
            self._data.update(user_input)
            return await self._finish()
        return self.async_show_form(step_id="factor", data_schema=factor_form(10.5))

    async def _finish(self):
        await self.async_set_unique_id(self._data[CONF_METER])
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="KEW Gaskosten", data=self._data)

    @staticmethod
    def async_get_options_flow(config_entry):
        return KewOptionsFlow()

class KewOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        defaults = {**self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            unit = check_meter(self.hass, user_input[CONF_METER])
            if not unit:
                errors[CONF_METER] = "invalid_meter"
            else:
                self._data = {**user_input, CONF_UNIT: unit}
                if unit == "m³":
                    return await self.async_step_factor()
                self._data[CONF_FACTOR] = 1.0
                return self.async_create_entry(title="", data=self._data)
        return self.async_show_form(step_id="init", data_schema=meter_form(user_input or defaults), errors=errors)

    async def async_step_factor(self, user_input=None):
        if user_input is not None:
            self._data.update(user_input)
            return self.async_create_entry(title="", data=self._data)
        defaults = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(step_id="factor", data_schema=factor_form(defaults.get(CONF_FACTOR, 10.5) if defaults.get(CONF_UNIT)=="m³" else 10.5))
