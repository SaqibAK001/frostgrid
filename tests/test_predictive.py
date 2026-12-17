import unittest
from datetime import datetime, timezone
from app.predictive import at_time, arrival_times, choose, remaining_route, FIELDS
class PredictiveTests(unittest.TestCase):
    def test_hour_crossing(self):
        t=datetime(2026,12,16,23,50,tzinfo=timezone.utc)
        etas=arrival_times(t,40,3)
        h={'time':['2026-12-16T23:00','2026-12-17T00:00']}
        for k in FIELDS.split(','):h[k]=[1,2]
        self.assertEqual(at_time(h,etas[0]).temperature,1)
        self.assertEqual(at_time(h,etas[1]).temperature,2)
    def test_stability(self):
        self.assertEqual(choose([{'score':99,'peak_risk':20},{'score':100,'peak_risk':20}],1)[0],1)
    def test_switch(self):
        self.assertEqual(choose([{'score':80,'peak_risk':20},{'score':100,'peak_risk':30}],1)[0],0)
    def test_peak(self):
        self.assertEqual(choose([{'score':99,'peak_risk':10},{'score':100,'peak_risk':30}],1)[0],0)
    def test_trim(self):
        self.assertIsNotNone(remaining_route([(28,77),(28,77.1),(28,77.2)],(28,77.05)))
        self.assertIsNone(remaining_route([(28,77),(28,77.1)],(29,77)))
