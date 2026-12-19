"""Expiring, anonymous, unverified community observations; bounded influence on route ranking."""
import os, time, math, uuid, threading
from datetime import datetime, timezone
from collections import defaultdict
from .engine import km

TTL=1800
TYPES={'fog':45,'ice':40,'snow':30,'flooding':35,'obstruction':45}
LOCK=threading.RLock()
LOCAL={}


def cell(lat,lon): return f'{math.floor(lat*10)}:{math.floor(lon*10)}'
def cells_near(lat,lon):
    a,b=math.floor(lat*10),math.floor(lon*10)
    return {f'{a+i}:{b+j}' for i in (-1,0,1) for j in (-1,0,1)}
def db():
    import boto3
    from botocore.config import Config
    return boto3.client('dynamodb',config=Config(connect_timeout=2,read_timeout=3,retries={'max_attempts':0}))
def make_report(lat,lon,kind,severity,source,now=None):
    now=int(time.time() if now is None else now)
    return {'id':f'{now:012d}-'+uuid.uuid4().hex,'lat':round(lat,4),'lon':round(lon,4),'kind':kind,'severity':severity,'source':source,'created_at':now,'expires_at':now+TTL,'cell':cell(round(lat,4),round(lon,4))}
def store(report):
    table=os.getenv('HAZARD_TABLE')
    if table:
        from boto3.dynamodb.types import TypeSerializer
        from decimal import Decimal
        serializer=TypeSerializer()
        db().put_item(TableName=table,Item={k:serializer.serialize(Decimal(str(v)) if isinstance(v,float) else v) for k,v in report.items()})
    else:
        with LOCK:
            now=time.time()
            for k in list(LOCAL):
                if LOCAL[k]['expires_at']<=now: del LOCAL[k]
            if len(LOCAL)>=1000: LOCAL.pop(min(LOCAL,key=lambda k:LOCAL[k]['created_at']))
            LOCAL[report['id']]=report
    return report

def read_cells(cells,now=None):
    now=int(time.time() if now is None else now); table=os.getenv('HAZARD_TABLE')
    if not table:
        with LOCK: return [r.copy() for r in LOCAL.values() if r['cell'] in cells and r['expires_at']>now]
    from boto3.dynamodb.types import TypeDeserializer
    from concurrent.futures import ThreadPoolExecutor
    des=TypeDeserializer(); client=db()
    def fetch(c):
        response=client.query(TableName=table,KeyConditionExpression='#c = :c AND #i > :since',ExpressionAttributeNames={'#c':'cell','#i':'id'},ExpressionAttributeValues={':c':{'S':c},':since':{'S':f'{now-TTL+1:012d}'}},Limit=100,ScanIndexForward=False)
        out=[]
        for raw in response.get('Items',[]):
            row={k:des.deserialize(v) for k,v in raw.items()}
            if int(row['expires_at'])>now:
                for k in ('lat','lon','severity'): row[k]=float(row[k])
                for k in ('created_at','expires_at'): row[k]=int(row[k])
                out.append(row)
        return out
    with ThreadPoolExecutor(max_workers=8) as pool: return [r for rows in pool.map(fetch,sorted(cells)) for r in rows]

def route_cells(routes):
    # Query cells along entire route, not just weather samples. Cap to bound costs.
    from .engine import samples
    out=set()
    for r in routes:
        count=max(2,min(450,math.ceil(r['distance_km']/3)+1))
        for p in samples(r['geometry'],count): out.update(cells_near(*p))
    if len(out)>180: raise ValueError('Community lookup exceeds route coverage budget')
    return out

def projection(geometry,p):
    scale=max(.01,math.cos(math.radians(p[0]))); best=(float('inf'),0); traveled=0
    for a,b in zip(geometry,geometry[1:]):
        x=(b[1]-a[1])*scale;y=b[0]-a[0];den=x*x+y*y
        t=max(0,min(1,((p[1]-a[1])*scale*x+(p[0]-a[0])*y)/den)) if den else 0
        q=(a[0]+t*y,a[1]+t*(b[1]-a[1])); length=km(a,b); d=km(p,q)
        if d<best[0]: best=(d,traveled+t*length)
        traveled+=length
    return best[0],best[1]/max(traveled,1e-9)

def fuse(routes,reports,weight,now=None):
    now=time.time() if now is None else now
    for r in routes:
        geometry=r['geometry']; minlat=min(p[0] for p in geometry)-.008; maxlat=max(p[0] for p in geometry)+.008
        lonpad=.008/max(.1,math.cos(math.radians(max(abs(minlat),abs(maxlat)))))
        minlon=min(p[1] for p in geometry)-lonpad; maxlon=max(p[1] for p in geometry)+lonpad
        candidates=sorted((o for o in reports if minlat<=o['lat']<=maxlat and minlon<=o['lon']<=maxlon and o['expires_at']>now),key=lambda o:o['created_at'],reverse=True)[:120]
        r['weather_risk']=r['risk'];r['community_uplift']=0;r['community_evidence']=[]
        # Collapse nearby duplicates; no assumption that distinct submissions are independent.
        buckets={}
        for obs in candidates:
            d,f=projection(r['geometry'],(obs['lat'],obs['lon']))
            eta=now+f*r['duration_min']*60
            if d>0.65 or obs['expires_at']<=eta or obs['created_at']>now: continue
            freshness=max(0,(obs['expires_at']-eta)/TTL)
            impact=TYPES[obs['kind']]*obs['severity']*freshness*(1-d/.65)*.55
            key=(obs['kind'],round(f*20))
            item={**obs,'distance_to_route_km':round(d,3),'arrival_at':datetime.fromtimestamp(eta,timezone.utc).isoformat(),'impact':round(impact,2)}
            if key not in buckets or impact>buckets[key]['impact']: buckets[key]=item
        evidence=sorted(buckets.values(),key=lambda x:x['impact'],reverse=True)[:8]
        uplift=min(24,sum(e['impact'] for e in evidence)*.7)
        r['community_evidence']=evidence;r['community_uplift']=round(uplift,1)
        r['risk']=round(min(100,r['risk']+uplift),1)
        r['peak_risk']=round(min(100,r['peak_risk']+max((e['impact'] for e in evidence),default=0)),1)
        r['score']=round(r['duration_min']*(1+weight*r['risk']/100),2)
        if evidence: r['hazards']=list(dict.fromkeys(r['hazards']+['Unverified community observations']))
    return routes

def showcase(weight=4):
    # Controlled test: two synthetic alternatives and an observation injected after initial selection.
    from copy import deepcopy
    from .predictive import choose
    from .engine import summarize, Weather, samples
    a=(28.60,77.10); b=(28.60,77.20)
    geometries=[[a,b],[a,(28.62,77.12),(28.62,77.18),b]]
    base=[summarize(g,[Weather(12,10000,0,0,10,'simulated')]*9,sum(km(x,y) for x,y in zip(g,g[1:])),t,weight,label) for g,t,label in zip(geometries,[14,16],['Direct synthetic road','Synthetic bypass'])]
    now=int(time.time()); report=make_report(28.60,77.15,'fog',1,'synthetic',now)
    stages=[]; incumbent=None
    for title,obs,clock in [('Clear roads',[],now),('Community fog report arrives',[report],now),('Report expires / no fresh evidence',[report],now+TTL+1)]:
        routes=fuse(deepcopy(base),obs,weight,clock)
        chosen,reason=choose(routes,incumbent);incumbent=chosen
        stages.append({'title':title,'routes':routes,'selected':chosen,'decision':reason,'reports':[r for r in obs if r['expires_at']>clock]})
    return {'mode':'synthetic','stages':stages,'note':'Controlled demonstration, not real roads or reports.'}
