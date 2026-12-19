"""Forecast selection and stability policy; hourly model data, not sensor readings."""
from datetime import datetime, timezone, timedelta
from .engine import Weather, km
FIELDS='temperature_2m,visibility,precipitation,snowfall,wind_speed_10m'

def at_time(hourly, eta):
    target=eta.astimezone(timezone.utc).replace(minute=0,second=0,microsecond=0).strftime('%Y-%m-%dT%H:00')
    idx=hourly['time'].index(target)
    vals=[hourly[k][idx] for k in FIELDS.split(',')]
    if any(v is None for v in vals): raise ValueError('Missing forecast field')
    return Weather(*map(float,vals),observed_at=target+'Z')


async def forecast(client,points,etas):
    params={'latitude':','.join(str(p[0]) for p in points),'longitude':','.join(str(p[1]) for p in points),'hourly':FIELDS,'forecast_days':3,'timezone':'GMT','wind_speed_unit':'kmh'}
    r=await client.get('https://api.open-meteo.com/v1/forecast',params=params);r.raise_for_status()
    data=r.json();data=data if isinstance(data,list) else [data]
    if len(data)!=len(points) or len(points)!=len(etas): raise ValueError('Forecast count mismatch')
    return [at_time(obj['hourly'],eta) for obj,eta in zip(data,etas)]

def arrival_times(departure,minutes,count=9):
    return [departure+timedelta(minutes=minutes*i/(count-1)) for i in range(count)]

def remaining_route(geometry,origin):
    """Trim previous route at nearest projected segment, with 500 m off-route limit."""
    import math
    scale=max(.01,math.cos(math.radians(origin[0])))
    best=None
    for i,(a,b) in enumerate(zip(geometry,geometry[1:])):
        x=(b[1]-a[1])*scale;y=b[0]-a[0];den=x*x+y*y
        t=max(0,min(1,((origin[1]-a[1])*scale*x+(origin[0]-a[0])*y)/den)) if den else 0
        p=(a[0]+t*y,a[1]+t*(b[1]-a[1]));d=km(origin,p)
        if best is None or d<best[0]:best=(d,i,p)
    if best is None or best[0]>.5:return None
    return [origin,best[2],*geometry[best[1]+1:]]

def choose(routes, incumbent=None):
    best=min(range(len(routes)),key=lambda i:routes[i]['score'])
    if incumbent is None:return best,'Initial best candidate or previous route unavailable'
    current=routes[incumbent];candidate=routes[best]
    if best==incumbent:return incumbent,'Current route remains preferred'
    gain=current['score']-candidate['score']
    if gain>=max(2,.08*current['score']) or current['peak_risk']-candidate['peak_risk']>=15:
        return best,'Meaningful forecast improvement; route updated'
    return incumbent,'Small improvement; retained route to prevent oscillation'
