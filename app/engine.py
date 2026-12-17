"""Transparent winter hazard scoring and simulated risk-aware A* routing."""
import math, heapq
from dataclasses import dataclass

@dataclass(frozen=True)
class Weather:
    temperature: float
    visibility: float
    precipitation: float
    snowfall: float
    wind: float
    observed_at: str = ""


def hazard(w: Weather):
    factors = {
        'Low visibility': min(1, max(0, (2500-w.visibility)/2500))*45,
        'Freezing temperature': min(1, max(0, (3-w.temperature)/8))*20,
        'Rain': min(1, max(0,w.precipitation)/5)*12,
        'Snowfall': min(1,max(0,w.snowfall)/2)*15,
        'Strong wind': min(1,max(0,w.wind-25)/45)*8,
    }
    return round(sum(factors.values()),1), {k:round(v,1) for k,v in factors.items() if v>=1}


def km(a,b):
    lat1,lon1,lat2,lon2=map(math.radians,(*a,*b))
    d=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6371*2*math.asin(min(1,math.sqrt(d)))


def samples(points, count=9):
    """Equidistant route samples, including endpoints, by arc length."""
    cumulative=[0.0]
    for a,b in zip(points,points[1:]): cumulative.append(cumulative[-1]+km(a,b))
    total=cumulative[-1]
    if total==0: return [points[0]]
    result=[]; j=0
    for i in range(count):
        t=total*i/(count-1)
        while j<len(points)-2 and cumulative[j+1]<t: j+=1
        span=cumulative[j+1]-cumulative[j]
        f=(t-cumulative[j])/span if span else 0
        result.append(tuple(round(points[j][k]+f*(points[j+1][k]-points[j][k]),5) for k in (0,1)))
    return result


def summarize(points, weather, distance, minutes, weight, label):
    values=[]; markers=[]; totals={}
    for p,w in zip(samples(points,len(weather)),weather):
        value,factors=hazard(w); values.append(value)
        for k,v in factors.items(): totals[k]=totals.get(k,0)+v
        markers.append({'lat':p[0],'lon':p[1],'risk':value,'visibility_m':round(w.visibility),'temperature_c':round(w.temperature,1),'observed_at':w.observed_at,'factors':factors})
    risk=round(.7*sum(values)/len(values)+.3*max(values),1)
    return {'label':label,'geometry':points,'distance_km':round(distance,2),'duration_min':round(minutes,1),'risk':risk,'peak_risk':max(values),'score':round(minutes*(1+weight*risk/100),2),'hazards':sorted(totals,key=totals.get,reverse=True)[:3],'markers':markers}


def demo_weather(p, origin, dest, severity):
    # Artificial fog and freezing zone centered on the direct path.
    center=((origin[0]+dest[0])/2,(origin[1]+dest[1])/2)
    scale=max(km(origin,dest)*.16,.05)
    intensity=math.exp(-.5*(km(p,center)/scale)**2)*severity
    return Weather(12-16*intensity, max(80,9000*(1-intensity)**4),4*intensity,1.5*intensity,12+35*intensity,'simulated')


def demo_routes(origin,dest,weight,severity):
    # Local synthetic lattice, not a public-road graph. A* edge cost is
    # distance * (1 + weight * hazard); straight-line distance is admissible.
    n=25; a=(2,12); b=(22,12)
    dy=dest[0]-origin[0]; dx=dest[1]-origin[1]
    cos=max(.15, math.cos(math.radians((origin[0]+dest[0])/2)))
    def coord(v):
        u=(v[0]-2)/20; t=(v[1]-12)/20
        return (origin[0]+u*dy-t*dx*cos, origin[1]+u*dx+t*dy/cos)
    def astar(w):
        queue=[(km(origin,dest),0,a)]; best={a:0}; prev={}; expanded=0
        while queue:
            _,cost,v=heapq.heappop(queue)
            if cost>best[v]+1e-9: continue
            expanded+=1
            if v==b:
                path=[v]
                while v in prev: v=prev[v]; path.append(v)
                return [coord(p) for p in path[::-1]],expanded
            for i,j in [(1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)]:
                q=(v[0]+i,v[1]+j)
                if not (0<=q[0]<n and 0<=q[1]<n): continue
                p1,p2=coord(v),coord(q); mid=tuple((x+y)/2 for x,y in zip(p1,p2))
                value=hazard(demo_weather(mid,origin,dest,severity))[0]
                new=cost+km(p1,p2)*(1+w*value/100)
                if new+1e-9<best.get(q,float('inf')):
                    best[q]=new;prev[q]=v;heapq.heappush(queue,(new+km(p2,dest),new,q))
        raise RuntimeError('No synthetic route')
    routes=[]
    for w,label in [(0,'Shortest simulation'),(weight,'Risk-aware A* simulation')]:
        points,expanded=astar(w); dist=sum(km(a,b) for a,b in zip(points,points[1:]))
        route=summarize(points,[demo_weather(p,origin,dest,severity) for p in samples(points,13)],dist,dist/45*60,weight,label)
        route['expanded_nodes']=expanded; routes.append(route)
    return routes
