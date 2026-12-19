import asyncio, json, logging, os, time, uuid
from collections import deque
from pathlib import Path
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator
from .engine import Weather, km, samples, summarize, demo_routes
from .predictive import forecast, arrival_times, remaining_route, choose
from datetime import datetime, timezone
from . import network


log=logging.getLogger('frostgrid')
app=FastAPI(title='FrostGrid AI',version='4.0.0',description='Experimental winter route-risk planning. Not a safety guarantee.')
STATIC=Path(__file__).parent/'static'
app.mount('/static',StaticFiles(directory=STATIC),name='static')
limit=deque()

class Point(BaseModel):
    lat: float=Field(ge=-75,le=75)
    lon: float=Field(ge=-180,le=180)
    def pair(self): return (self.lat,self.lon)

class Plan(BaseModel):
    origin: Point
    destination: Point
    mode: str=Field(default='demo',pattern='^(demo|live)$')
    risk_weight: float=Field(default=3,ge=0,le=8)
    severity: float=Field(default=.95,ge=0,le=1)
    explain: bool=False
    previous_geometry: list[tuple[float,float]] | None=Field(default=None,max_length=15000)
    previous_duration: float | None=Field(default=None,gt=0,le=1440)
    @model_validator(mode='after')
    def validate_distance(self):
        if self.previous_geometry and any(not (-75<=p[0]<=75 and -180<=p[1]<=180) for p in self.previous_geometry): raise ValueError("Invalid previous geometry")
        d=km(self.origin.pair(),self.destination.pair())
        if not .2<=d<=600 or abs(self.origin.lon-self.destination.lon)>180: raise ValueError('Choose endpoints 0.2–600 km apart, not crossing the antimeridian.')
        return self

@app.get('/',include_in_schema=False)
def home(): return FileResponse(STATIC/'index.html')

@app.get('/health')
def health(): return {'status':'ok'}

def llm_provider():
    if os.getenv('GROQ_API_KEY','').strip():
        return 'Groq · GPT-OSS 20B'
    if os.getenv('BEDROCK_MODEL_ID'):
        return 'Amazon Bedrock'
    return None

@app.get('/api/config')
def config():
    provider = llm_provider()
    return {'storage_enabled':bool(os.getenv('DYNAMODB_TABLE')),
            'bedrock_enabled':bool(os.getenv('BEDROCK_MODEL_ID')),
            'llm_enabled':bool(provider), 'llm_provider':provider,
            'live_enabled':os.getenv('ENABLE_LIVE','true').lower()=='true'}

async def live_routes(origin,dest,weight,previous_geometry=None,previous_duration=None):
    coords=f'{origin[1]},{origin[0]};{dest[1]},{dest[0]}'
    url=os.getenv('OSRM_URL','https://router.project-osrm.org').rstrip('/')
    async with httpx.AsyncClient(timeout=httpx.Timeout(12,connect=5),headers={'User-Agent':'FrostGridPrototype/1.0'}) as client:
        r=await client.get(f'{url}/route/v1/driving/{coords}',params={'alternatives':'true','overview':'full','geometries':'geojson','steps':'false'});r.raise_for_status()
        payload=r.json()
        if payload.get('code')!='Ok' or not payload.get('routes'): raise ValueError('No road route returned')
        routes=payload['routes'][:3]; geometries=[[(y,x) for x,y in row['geometry']['coordinates']] for row in routes]
        if previous_geometry and previous_duration and len(previous_geometry)>1 and km(previous_geometry[-1],dest)<.2:
            remaining=remaining_route(previous_geometry,origin)
            if remaining and len(remaining)>1:
                distance=sum(km(a,b) for a,b in zip(remaining,remaining[1:]))
                old_distance=sum(km(a,b) for a,b in zip(previous_geometry,previous_geometry[1:]))
                if distance>.01 and old_distance>.01:
                    routes.append({'distance':distance*1000,'duration':previous_duration*60*distance/old_distance,'incumbent':True})
                    geometries.append(remaining)
        departure=datetime.now(timezone.utc)
        points=[p for g in geometries for p in samples(g,9)]
        etas=[eta for row in routes for eta in arrival_times(departure,row['duration']/60)]
        ws=await forecast(client,points,etas)
        result=[]
        for i,(g,row) in enumerate(zip(geometries,routes)):
            item=summarize(g,ws[i*9:(i+1)*9],row['distance']/1000,row['duration']/60,weight,'Current remaining route' if row.get('incumbent') else f'Road alternative {i+1}')
            item['incumbent']=bool(row.get('incumbent'))
            for marker,eta in zip(item['markers'],etas[i*9:(i+1)*9]):marker['arrival_at']=eta.isoformat()
            result.append(item)
        return result


def persist(summary):
    if not os.getenv('DYNAMODB_TABLE'): return 'disabled'
    try:
        import boto3
        from botocore.config import Config
        client=boto3.client('dynamodb',config=Config(connect_timeout=2,read_timeout=3,retries={'max_attempts':0}))
        client.put_item(TableName=os.environ['DYNAMODB_TABLE'],Item={'id':{'S':str(uuid.uuid4())},'created_at':{'N':str(int(time.time()))},'expires_at':{'N':str(int(time.time())+7*86400)},'summary':{'S':json.dumps(summary)}})
        return 'stored'
    except Exception:
        log.warning('DynamoDB write failed',exc_info=True);return 'unavailable'


# Global (per running process) conservative inference limits.
# Restarting a task resets these counters; the provider's own limits still apply.
ai_minute = deque()
ai_day = deque()

def allow_ai():
    now = time.monotonic()
    for bucket, window in ((ai_minute, 60), (ai_day, 86400)):
        while bucket and bucket[0] <= now - window:
            bucket.popleft()
    if len(ai_minute) >= 5 or len(ai_day) >= 75:
        log.warning('AI demo quota reached; using deterministic summary')
        return False
    ai_minute.append(now)
    ai_day.append(now)
    return True

def explain_groq(summary):
    # Numerical route facts are rendered by deterministic code. The LLM
    # interprets aggregate hazard categories only, not route ranking or times.
    metrics = {
        'mode':summary.get('mode'),
        'hazard_indicators':summary.get('hazards',[]),
        'community_status':summary.get('community_status')
    }
    prompt = (
        "Write two short complete sentences interpreting the listed experimental "
        "hazard indicators. Use only the supplied categories, not numerical "
        "scores, accident probabilities, route comparisons, or travel times. "
        "If no indicators are listed, say the configured model did not flag "
        "hazards in the supplied samples, not that the route is safe. "
        "For demo mode, explicitly say the weather is simulated; otherwise say "
        "these are forecast samples. Do not invent real road conditions. "
        "Follow official weather alerts and navigation advice. "
        + json.dumps(metrics)
    )
    try:
        response = httpx.post(
            'https://api.groq.com/openai/v1/chat/completions',
            headers={'Authorization':'Bearer '+os.environ['GROQ_API_KEY'].strip(),
                     'Content-Type':'application/json'},
            json={'model':'openai/gpt-oss-20b',
                  'messages':[{'role':'user','content':prompt}],
                  'reasoning_effort':'low',
                  'max_completion_tokens':1024, 'temperature':0.1},
            timeout=httpx.Timeout(20, connect=4)
        )
        response.raise_for_status()
        payload = response.json()
        choice = payload['choices'][0]
        content = choice['message'].get('content')
        # Never present a cut-off or empty answer as a complete briefing.
        if (choice.get('finish_reason') != 'stop'
                or not isinstance(content,str)
                or not content.strip()
                or len(content.strip()) > 1500):
            log.warning('Groq returned incomplete explanation; deterministic fallback')
            return None
        return content.strip()
    except httpx.HTTPStatusError as exc:
        log.warning('Groq unavailable: HTTP %s', exc.response.status_code)
        return None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        log.warning('Groq unavailable: %s', type(exc).__name__)
        return None

def explain(summary):
    if os.getenv('GROQ_API_KEY','').strip():
        return explain_groq(summary)
    if not os.getenv('BEDROCK_MODEL_ID'): return None
    try:
        import boto3
        from botocore.config import Config
        client=boto3.client('bedrock-runtime',region_name=os.getenv('BEDROCK_REGION') or os.getenv('AWS_REGION'),config=Config(connect_timeout=3,read_timeout=15,retries={'max_attempts':0}))
        response=client.converse(modelId=os.environ['BEDROCK_MODEL_ID'],messages=[{'role':'user','content':[{'text':'Explain these experimental winter route comparison metrics in 3 short sentences. Do not invent road conditions, predict accidents, or guarantee safety. Clearly distinguish simulation from forecast. '+json.dumps(summary)}]}],inferenceConfig={'maxTokens':180,'temperature':0.1})
        return ' '.join(b['text'] for b in response['output']['message']['content'] if 'text' in b)
    except Exception:
        log.warning('Bedrock unavailable',exc_info=True);return None

@app.post('/api/plan')
async def plan(body:Plan,request:Request):
    # Per-process global quota bounds expensive outbound calls. Use WAF/auth for public production.
    now=time.monotonic()
    while limit and limit[0]<now-60: limit.popleft()
    if len(limit)>=int(os.getenv('REQUESTS_PER_MINUTE','30')): raise HTTPException(429,'Too many analyses. Try again in a minute.')
    limit.append(now)
    origin,dest=body.origin.pair(),body.destination.pair()
    if body.mode=='live':
        if os.getenv('ENABLE_LIVE','true').lower()!='true': raise HTTPException(403,'Live mode is disabled.')
        try: routes=await live_routes(origin,dest,body.risk_weight,body.previous_geometry,body.previous_duration)
        except (httpx.HTTPError,ValueError,KeyError,TypeError,IndexError) as e:
            log.warning('Live provider failed: %s',type(e).__name__)
            raise HTTPException(502,'Live routing or weather provider unavailable. Choose simulation mode explicitly to continue.')
        source='OSRM road alternatives + Open-Meteo hourly forecast at estimated arrival times'
    else:
        routes=await asyncio.to_thread(demo_routes,origin,dest,body.risk_weight,body.severity)
        source='Synthetic grid and artificial weather; not real road directions'
    community_status='not used in simulation'
    if body.mode=='live':
        try:
            cells=await asyncio.to_thread(network.route_cells,routes)
            observations=await asyncio.to_thread(network.read_cells,cells)
            routes=await asyncio.to_thread(network.fuse,routes,observations,body.risk_weight)
            community_status='available · unverified reports'
        except Exception:
            log.warning('Community data unavailable',exc_info=True); community_status='unavailable · forecast only'
    quickest=min(range(len(routes)),key=lambda i:routes[i]['duration_min']); selected,decision=choose(routes,next((i for i,r in enumerate(routes) if r.get('incumbent')),None))
    r=routes[selected]; q=routes[quickest]
    summary={'mode':body.mode,'recommended_risk':r['risk'],'fastest_risk':q['risk'],'time_delta_min':round(r['duration_min']-q['duration_min'],1),'hazards':r['hazards'],'candidate_count':len(routes),'community_status':community_status,'weather_risk':r.get('weather_risk',r['risk']),'community_uplift':r.get('community_uplift',0)}
    delta=summary['time_delta_min']
    time_fact=(f"The selected route takes an estimated {delta:.1f} minutes longer than the fastest candidate." if delta>0 else
               f"The selected route takes an estimated {-delta:.1f} minutes less than the fastest candidate." if delta<0 else
               "The selected route has the same estimated travel time as the fastest candidate.")
    message=(f"Compared {len(routes)} candidate(s). Selected hazard index: {r['risk']}/100; fastest candidate: {q['risk']}/100. {time_fact} "
             + ('This is an artificial scenario.' if body.mode=='demo' else 'Forecast samples and unverified community observations cannot establish actual road safety.'))
    stored=await asyncio.to_thread(persist,summary)
    ai=await asyncio.to_thread(explain,summary) if body.explain and llm_provider() and allow_ai() else None
    return {'mode':body.mode,'source':source,'community_status':community_status,'decision':decision,'checked_at':datetime.now(timezone.utc).isoformat(),'routes':routes,'recommended_index':selected,'fastest_index':quickest,'summary':summary,'explanation':(message+' '+ai) if ai and llm_provider()=='Groq · GPT-OSS 20B' else (ai or message),'explanation_source':llm_provider() if ai else 'Deterministic summary','storage':stored,'disclaimer':'Experimental hazard index, not accident probability or official navigation advice.'}

class CrisisPlan(BaseModel):
    severity: float=Field(default=.95,ge=0,le=1)
    risk_weight: float=Field(default=4,ge=0,le=8)
    closure: bool=True

@app.post('/api/crisis')
async def crisis(body:CrisisPlan):
    from .crisis import scenario
    now=time.monotonic()
    while limit and limit[0]<now-60: limit.popleft()
    if len(limit)>=int(os.getenv('REQUESTS_PER_MINUTE','30')): raise HTTPException(429,'Too many analyses.')
    limit.append(now)
    return await asyncio.to_thread(scenario,body.severity,body.risk_weight,body.closure)


class HazardReport(BaseModel):
    position: Point
    kind: str=Field(pattern='^(fog|ice|snow|flooding|obstruction)$')
    severity: float=Field(ge=.1,le=1)
    source: str=Field(default='manual',pattern='^(manual|camera-assisted)$')

report_limit=deque()
read_limit=deque()

def quota(bucket,maximum):
    now=time.monotonic()
    while bucket and bucket[0]<now-60: bucket.popleft()
    if len(bucket)>=maximum: raise HTTPException(429,'Community request limit reached; retry in a minute.')
    bucket.append(now)

@app.post('/api/hazards',status_code=201)
async def publish_hazard(body:HazardReport):
    quota(report_limit,12)
    try: return await asyncio.to_thread(network.store,network.make_report(*body.position.pair(),body.kind,body.severity,body.source))
    except Exception: raise HTTPException(503,'Community storage unavailable.')

@app.get('/api/hazards')
async def nearby_hazards(lat:float,lon:float):
    quota(read_limit,60)
    if not (-75<=lat<=75 and -180<=lon<=180): raise HTTPException(422,'Invalid coordinates')
    try:
        rows=await asyncio.to_thread(network.read_cells,network.cells_near(lat,lon))
        return {'reports':sorted((r for r in rows if km((lat,lon),(r['lat'],r['lon']))<=10),key=lambda r:r['created_at'],reverse=True)[:100],'storage':'DynamoDB' if os.getenv('HAZARD_TABLE') else 'temporary local memory','note':'Unverified, expires after 30 minutes.'}
    except Exception: raise HTTPException(503,'Community storage unavailable.')

@app.get('/api/showcase')
async def showcase(): return await asyncio.to_thread(network.showcase)
