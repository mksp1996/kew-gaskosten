"""Pure tariff and accounting functions; no Home Assistant dependencies."""
from calendar import monthrange
from datetime import datetime, time, timedelta, timezone
from html.parser import HTMLParser
import math
import re

class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.hidden += 1
        if tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "section", "td"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.hidden = max(0, self.hidden - 1)
        if tag in ("p", "div", "li", "tr", "h1", "h2", "h3", "h4", "section", "td"):
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)

def parse_rates(html):
    parser = VisibleText()
    parser.feed(html)
    text = " ".join("".join(parser.parts).split())
    # Match each tier only within its own section of the published table.
    headers = list(re.finditer(r"\bStufe\s*([1-5])\b", text, re.I))
    found = {}
    for i, header in enumerate(headers):
        n = int(header.group(1))
        stop = headers[i+1].start() if i + 1 < len(headers) else len(text)
        block = text[header.end():min(stop, header.end()+400)]
        work = re.search(r"(\d+(?:[,.]\d+)?)\s*ct\s*/\s*kWh", block, re.I)
        base = re.search(r"(\d+(?:[,.]\d+)?)\s*(?:Euro|€)\s*/\s*Monat", block, re.I)
        if work and base:
            rate = float(work[1].replace(",", "."))/100
            fixed = float(base[1].replace(",", "."))
            if not (0 < rate < 2 and 0 <= fixed < 1000):
                raise ValueError("Unplausible KEW prices")
            if n in found and found[n] != [rate, fixed]:
                raise ValueError("Conflicting KEW price tables")
            found[n] = [rate, fixed]
    if set(found) != {1, 2, 3, 4, 5}:
        raise ValueError("All five KEW tariff tiers could not be read")
    return [found[n] for n in range(1, 6)]

def tariff_tier(annual_kwh):
    if not 0 <= annual_kwh <= 100000:
        raise ValueError("Expected annual consumption must be 0–100000 kWh")
    return next(i for i, end in enumerate((2000, 10000, 25000, 50000, 100000)) if annual_kwh <= end)

def canonical_unit(unit):
    unit = str(unit or "").strip().lower().replace("³", "3").replace("^", "").replace(" ", "")
    return {"m3": "m³", "kwh": "kWh", "wh": "Wh", "mwh": "MWh"}.get(unit)

def multiplier(unit, factor):
    return {"m³": factor, "kWh": 1, "Wh": 0.001, "MWh": 1000}[unit]

def valid_reading(value):
    try:
        value = float(value)
        return value if math.isfinite(value) and value >= 0 else None
    except (ValueError, TypeError):
        return None

def initial_ledger():
    return {"raw": None, "unit": None, "source": None, "last": None,
            "energy": 0.0, "variable": 0.0, "fixed": 0.0, "periods": {}}

def add_period(ledger, instant, variable, fixed):
    for kind, key in (("day", instant.date().isoformat()),
                      ("month", instant.strftime("%Y-%m")),
                      ("year", instant.strftime("%Y"))):
        item = ledger["periods"].get(kind)
        if not item or item["key"] != key:
            item = ledger["periods"][kind] = {"key": key, "variable": 0.0, "fixed": 0.0}
        item["variable"] += variable
        item["fixed"] += fixed
    ledger["variable"] += variable
    ledger["fixed"] += fixed

def accrue_fixed(ledger, now, zone, monthly_fee):
    """Prorate calendar-month fee using actual duration of each local day."""
    last = ledger.get("last")
    start = datetime.fromtimestamp(last, timezone.utc) if last is not None else now
    if start > now:
        return
    while start < now:
        local = start.astimezone(zone)
        midnight = datetime.combine(local.date(), time.min, tzinfo=zone).astimezone(timezone.utc)
        next_midnight = datetime.combine(local.date()+timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc)
        end = min(now, next_midnight)
        cost = monthly_fee / monthrange(local.year, local.month)[1] * (end-start).total_seconds()/(next_midnight-midnight).total_seconds()
        add_period(ledger, local, 0, cost)
        start = end
    ledger["last"] = now.timestamp()
    add_period(ledger, now.astimezone(zone), 0, 0)

def accrue_reading(ledger, now, zone, source, unit, value, factor, price):
    """Only charge new positive meter increments, never the initial reading."""
    if value is None or unit is None:
        return
    previous = ledger["raw"]
    if ledger["source"] == source and ledger["unit"] == unit and previous is not None and value >= previous:
        delta = (value-previous)*multiplier(unit, factor)
        if math.isfinite(delta):
            ledger["energy"] += delta
            add_period(ledger, now.astimezone(zone), delta*price, 0)
    ledger.update(raw=value, source=source, unit=unit)

def period_cost(ledger, kind):
    item = ledger["periods"].get(kind, {})
    return item.get("variable", 0) + item.get("fixed", 0)
