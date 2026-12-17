import unittest
from unittest.mock import patch, AsyncMock
from fastapi.testclient import TestClient
from app.main import app, limit
from app.engine import Weather, hazard, demo_routes, km, samples

PAYLOAD={'origin':{'lat':28.6139,'lon':77.209},'destination':{'lat':28.4595,'lon':77.0266},'mode':'demo','risk_weight':3,'severity':.95}

class EngineTests(unittest.TestCase):
    def test_clear_and_severe(self):
        self.assertEqual(hazard(Weather(15,10000,0,0,10))[0],0)
        self.assertGreater(hazard(Weather(-8,50,5,2,70))[0],90)
    def test_risk_aware(self):
        r=demo_routes((28.6139,77.209),(28.4595,77.0266),3,.95)
        self.assertLess(r[1]['risk'],r[0]['risk'])
        self.assertGreaterEqual(r[1]['distance_km'],r[0]['distance_km'])
        self.assertLess(r[1]['score'],r[0]['score'])
        self.assertAlmostEqual(km(r[1]['geometry'][0],(28.6139,77.209)),0)
    def test_samples(self):
        a=(28.6,77.2); b=(28.7,77.4)
        s=samples([a,b],9); self.assertEqual(len(s),9);self.assertEqual(s[0],a);self.assertEqual(s[-1],b)

class ApiTests(unittest.TestCase):
    def setUp(self): limit.clear();self.client=TestClient(app)
    def test_home(self):
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(self.client.get('/health').json(),{'status':'ok'})
        self.assertEqual(self.client.get('/static/app.js').status_code,200)
    def test_demo(self):
        res=self.client.post('/api/plan',json=PAYLOAD);self.assertEqual(res.status_code,200)
        data=res.json();self.assertEqual(data['mode'],'demo');self.assertEqual(len(data['routes']),2);self.assertEqual(data['recommended_index'],1)
        self.assertEqual(data['explanation_source'],'Deterministic summary')
    def test_invalid(self):
        res=self.client.post('/api/plan',json={**PAYLOAD,'risk_weight':20});self.assertEqual(res.status_code,422)
        res=self.client.post('/api/plan',json={**PAYLOAD,'destination':PAYLOAD['origin']});self.assertEqual(res.status_code,422)
    def test_live_provider_failure(self):
        with patch('app.main.live_routes',new=AsyncMock(side_effect=ValueError('test failure'))):
            res=self.client.post('/api/plan',json={**PAYLOAD,'mode':'live'});self.assertEqual(res.status_code,502)
            self.assertIn('explicitly',res.json()['detail'])
    def test_live_mock_success(self):
        routes=demo_routes((28.6139,77.209),(28.4595,77.0266),3,.95)
        with patch('app.main.live_routes',new=AsyncMock(return_value=routes)):
            res=self.client.post('/api/plan',json={**PAYLOAD,'mode':'live'});self.assertEqual(res.status_code,200);self.assertEqual(res.json()['mode'],'live')

if __name__=='__main__': unittest.main()
