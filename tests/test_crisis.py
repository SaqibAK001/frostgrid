import unittest
from app.crisis import scenario,coordinate,UNITS,INCIDENTS
from app.main import app,limit
from fastapi.testclient import TestClient
class CrisisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.data=scenario(.95,4,True)
    def test_frames(self): self.assertEqual([f['minute'] for f in self.data['frames']],[0,10,20,30,40,50])
    def test_assignments(self):
        for f in self.data['frames']:
            for mode in ['baseline','optimized']:
                r=f[mode]['routes'];self.assertEqual(len({x['unit'] for x in r}),3);self.assertEqual(len({x['incident'] for x in r}),3)
                for x in r: self.assertFalse(set(map(tuple,x['geometry']))&set(map(tuple,f['closures'])))
    def test_closure(self): self.assertFalse(self.data['frames'][1]['closures']);self.assertTrue(self.data['frames'][2]['closures'])
    def test_clear(self):
        for f in scenario(0,4,False)['frames']: self.assertEqual(f['optimized']['mean_risk'],0)
    def test_endpoint(self):
        limit.clear();c=TestClient(app);self.assertEqual(c.post('/api/crisis',json={'severity':2}).status_code,422);self.assertEqual(c.post('/api/crisis',json={}).status_code,200)
