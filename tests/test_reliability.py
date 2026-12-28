import datetime as dt
import unittest
from collector import choose_snapshot
from price_history import summarize, jalali_day

class ReliabilityTests(unittest.TestCase):
    def test_preserve_last_good(self):
        old = {'status':'ok','updated_at':'old','items':[{'id':1}]}
        result = choose_snapshot(old, [], 0, 0, ['API failed'], [], 'new')
        self.assertEqual(result['status'], 'stale')
        self.assertEqual(result['updated_at'], 'old')
        self.assertEqual(result['items'], old['items'])

    def test_optional_failure_updates(self):
        result = choose_snapshot({}, [{'id':2}], 2, 1, [], ['category failed'], 'new')
        self.assertTrue(result['complete_main'])
        self.assertEqual(result['updated_at'], 'new')
        self.assertEqual(result['status'], 'partial')

    def test_jalali_conversion(self):
        self.assertEqual(jalali_day(dt.date(2024,3,20)), '1403/01/01')

    def test_history(self):
        now = dt.datetime(2026,12,28,tzinfo=dt.timezone.utc)
        rows = [
            {'day':jalali_day(now.date()-dt.timedelta(days=i)),
             'selling_price':1000000,'is_marketable':True}
            for i in range(1,16)
        ]
        rows += [
            {'day':'2000/01/01','selling_price':1,'is_marketable':True},
            {'day':jalali_day(now.date()),'selling_price':1,'is_marketable':True}
        ]
        data = {'today':'2026-12-28','price_chart':[{'history':rows}]}
        result = summarize(data,now)
        self.assertEqual(result['status'],'ok')
        self.assertEqual(result['median'],100000)
        self.assertEqual(result['days'],15)

    def test_insufficient_history(self):
        now = dt.datetime(2026,12,28,tzinfo=dt.timezone.utc)
        data = {'today':'2026-12-28','price_chart':[{'history':[]}]}
        self.assertEqual(summarize(data,now)['status'],'insufficient')

if __name__ == '__main__':
    unittest.main()
