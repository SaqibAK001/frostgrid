"""Deterministic synthetic city digital twin; no real dispatch instructions."""
import math, heapq, itertools
from .engine import km
N=21
CENTER=(28.61,77.21)
UNITS=[('Medic 01',(2,3)),('Rescue 02',(18,3)),('Relief 03',(3,17))]
INCIDENTS=[('Clinic access',(17,17),3),('Shelter supplies',(5,12),2),('Stranded travellers',(15,8),3)]

def coordinate(p): return (CENTER[0]+(p[0]-10)*.006,CENTER[1]+(p[1]-10)*.006)
def risk(p,t,severity):
    a=math.exp(-((p[0]- (7+t*.9))**2+(p[1]-10)**2)/25)
    b=math.exp(-((p[0]-15)**2+(p[1]-(14-t*.5))**2)/14)
    return round(min(100,100*severity*(.83*a+.65*b)),1)


def route(start,end,t,severity,weight,closed):
    q=[(0,0,start)]; best={start:0}; prev={}; expanded=0
    while q:
        _,cost,p=heapq.heappop(q)
        if cost>best[p]+1e-9: continue
        expanded+=1
        if p==end:
            path=[p]
            while p in prev: p=prev[p];path.append(p)
            path.reverse(); values=[risk(x,t,severity) for x in path]; distance=sum(km(coordinate(a),coordinate(b)) for a,b in zip(path,path[1:]))
            return {'geometry':[coordinate(x) for x in path],'distance_km':round(distance,2),'minutes':round(distance/35*60,1),'risk':round(sum(values)/len(values),1),'peak':max(values),'expanded':expanded,'cost':round(cost,3)}
        for di,dj in [(1,0),(-1,0),(0,1),(0,-1)]:
            v=(p[0]+di,p[1]+dj)
            if not(0<=v[0]<N and 0<=v[1]<N) or v in closed: continue
            edge=km(coordinate(p),coordinate(v)); new=cost+edge*(1+weight*(risk(p,t,severity)+risk(v,t,severity))/200)
            if new+1e-9<best.get(v,float('inf')):
                best[v]=new;prev[v]=p;heapq.heappush(q,(new+km(coordinate(v),coordinate(end)),new,v))
    raise ValueError('No path in scenario')

def snapshot(t,severity,weight,closure):
    closed={(10,j) for j in range(7,15)} if closure and t>=2 else set()
    pairs={(i,j):route(u[1],v[1],t,severity,weight,closed) for i,u in enumerate(UNITS) for j,v in enumerate(INCIDENTS)}
    baseline={(i,j):route(u[1],v[1],t,severity,0,closed) for i,u in enumerate(UNITS) for j,v in enumerate(INCIDENTS)}
    def assignment(matrix):
        perm=min(itertools.permutations(range(3)),key=lambda p:sum(matrix[i,j]['cost']*INCIDENTS[j][2] for i,j in enumerate(p)))
        rows=[dict(matrix[i,j],unit=UNITS[i][0],incident=INCIDENTS[j][0],priority=INCIDENTS[j][2]) for i,j in enumerate(perm)]
        return {'routes':rows,'mean_risk':round(sum(r['risk'] for r in rows)/3,1),'total_minutes':round(sum(r['minutes'] for r in rows),1),'priority_weighted_cost':round(sum(r['cost']*r['priority'] for r in rows),2)}
    return {'step':t,'minute':t*10,'optimized':assignment(pairs),'baseline':assignment(baseline),'hazards':[{'lat':coordinate((i,j))[0],'lon':coordinate((i,j))[1],'risk':risk((i,j),t,severity)} for i in range(0,N,2) for j in range(0,N,2)],'closures':[coordinate(p) for p in sorted(closed)],'units':[{'name':n,'position':coordinate(p)} for n,p in UNITS],'incidents':[{'name':n,'position':coordinate(p),'priority':priority} for n,p,priority in INCIDENTS]}

def scenario(severity,weight,closure):
    return {'mode':'synthetic digital twin','parameters':{'severity':severity,'risk_weight':weight,'closure':closure},'frames':[snapshot(t,severity,weight,closure) for t in range(6)],'frontier':[{'weight':w,'mean_risk':f['optimized']['mean_risk'],'total_minutes':f['optimized']['total_minutes']} for w in (0,1,2,4,8) for f in [snapshot(2,severity,w,closure)]],'disclaimer':'Synthetic independent planning snapshots; vehicles are not tracked or dispatched. No real road or emergency guidance.'}
