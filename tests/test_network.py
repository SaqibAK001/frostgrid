import unittest,time,os
from unittest.mock import patch, AsyncMock
from fastapi.testclient import TestClient
from app.main import app,limit,report_limit,read_limit
from app.network import LOCAL, make_report,store,read_cells,cells_near,showcase,fuse,projection
from app.engine import summarize,Weather,km

class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{'HAZARD_TABLE':''});self.env.start();self.addCleanup(self.env.stop);LOCAL.clear();limit.clear();report_limit.clear();read_limit.clear();self.c=TestClient(app)
    def route(self):
        g=[(28.6,77.1),(28.6,77.2)];return summarize(g,[Weather(12,10000,0,0,10)]*9,km(*g),14,4,'test')
    def test_feedback_loop(self):
        self.assertEqual([s['selected'] for s in showcase()['stages']],[0,1,0])
    def test_expired(self):
        t=int(time.time());r=make_report(28.6,77.15,'fog',1,'manual',t-1801);store(r);self.assertFalse(read_cells(cells_near(28.6,77.15),t))
    def test_eta_expiry(self):
        t=int(time.time());r=make_report(28.6,77.15,'fog',1,'manual',t-1790);self.assertEqual(fuse([self.route()],[r],4,t)[0]['community_uplift'],0)
    def test_off_route(self):
        r=make_report(28.62,77.15,'fog',1,'manual');self.assertEqual(fuse([self.route()],[r],4)[0]['community_uplift'],0)
    def test_duplicate_bounded(self):
        r=make_report(28.6,77.15,'fog',1,'manual');a=fuse([self.route()],[r],4)[0]['community_uplift'];b=fuse([self.route()],[r]*100,4)[0]['community_uplift'];self.assertGreater(a,0);self.assertEqual(a,b)
    def test_multi_client_live_influence(self):
        p={'position':{'lat':28.6,'lon':77.15},'kind':'fog','severity':1};self.assertEqual(self.c.post('/api/hazards',json=p).status_code,201)
        other=TestClient(app);self.assertEqual(len(other.get('/api/hazards?lat=28.6&lon=77.15').json()['reports']),1)
        with patch('app.main.live_routes',new=AsyncMock(return_value=[self.route()])):
            data=other.post('/api/plan',json={'origin':{'lat':28.6,'lon':77.1},'destination':{'lat':28.6,'lon':77.2},'mode':'live'}).json()
        self.assertGreater(data['routes'][0]['community_uplift'],0)
    def test_bad_report(self):
        self.assertEqual(self.c.post('/api/hazards',json={'position':{'lat':28,'lon':77},'kind':'unknown','severity':2}).status_code,422)
    def test_showcase_isolated(self):
        self.assertEqual(self.c.get('/api/showcase').status_code,200);self.assertEqual(len(LOCAL),0)
