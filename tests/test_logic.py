import importlib.util
from pathlib import Path
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
spec = importlib.util.spec_from_file_location("logic", Path(__file__).parents[1]/"custom_components/kew_gaskosten/logic.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class LogicTests(unittest.TestCase):
    def setUp(self):
        self.zone = ZoneInfo("Europe/Berlin")
        self.now = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)

    def test_parser(self):
        html = "<h2>Grundversorgungstarif</h2>" + "".join(
            f"<div>Stufe {i+1} ({i*2000}–{(i+1)*2000} kWh)<p>{p} ct/kWh (Arbeitspreis brutto)</p><p>{b} Euro/Monat (Grundpreis brutto)</p></div>"
            for i,(p,b) in enumerate(zip(["14,939","14,463","14,189","14,046","13,915"],["5,95","7,93","10,41","13,49","19,04"])))
        result = m.parse_rates(html)
        self.assertAlmostEqual(result[2][0], .14189)
        self.assertEqual(result[2][1], 10.41)
        self.assertEqual(len(result), 5)
        with self.assertRaises(ValueError): m.parse_rates("<h2>Stufe 1</h2>")

    def test_tiers(self):
        self.assertEqual([m.tariff_tier(x) for x in [0,2000,2001,10000,10001,25000,25001,50000,50001,100000]], [0,0,1,1,2,2,3,3,4,4])
        with self.assertRaises(ValueError): m.tariff_tier(100001)

    def test_units(self):
        self.assertEqual(m.canonical_unit("m³"), "m³")
        self.assertEqual(m.canonical_unit("m^3"), "m³")
        self.assertEqual(m.canonical_unit("kWh"), "kWh")
        self.assertEqual(m.multiplier("m³",10.5), 10.5)
        self.assertEqual(m.multiplier("Wh",10.5), .001)
        self.assertIsNone(m.canonical_unit("W"))
        self.assertIsNone(m.valid_reading("unknown"))
        self.assertIsNone(m.valid_reading("nan"))

    def test_readings_and_price_change(self):
        data = m.initial_ledger()
        for value, price in [(100,.1),(102,.1),(103,.2),(0,.2),(1,.2)]:
            m.accrue_reading(data,self.now,self.zone,"sensor.gas","m³",value,10,price)
        self.assertAlmostEqual(data["energy"],40)
        self.assertAlmostEqual(data["variable"],6)
        m.accrue_reading(data,self.now,self.zone,"sensor.new","kWh",500,1,.2)
        self.assertAlmostEqual(data["variable"],6)

    def test_fixed_calendar_month_dst(self):
        data = m.initial_ledger()
        start = datetime(2026,3,1,tzinfo=self.zone).astimezone(timezone.utc)
        end = datetime(2026,4,1,tzinfo=self.zone).astimezone(timezone.utc)
        m.accrue_fixed(data,start,self.zone,10.41)
        m.accrue_fixed(data,end,self.zone,10.41)
        self.assertAlmostEqual(data["fixed"],10.41)
        self.assertEqual(m.period_cost(data,"month"),0)

    def test_partial_day_and_rollover(self):
        data = m.initial_ledger()
        start = datetime(2026,12,31,12,tzinfo=self.zone).astimezone(timezone.utc)
        end = datetime(2027,1,1,12,tzinfo=self.zone).astimezone(timezone.utc)
        m.accrue_fixed(data,start,self.zone,31)
        m.accrue_fixed(data,end,self.zone,31)
        self.assertAlmostEqual(data["fixed"],1)
        self.assertAlmostEqual(m.period_cost(data,"day"),.5)
        self.assertAlmostEqual(m.period_cost(data,"year"),.5)

if __name__ == "__main__": unittest.main()
