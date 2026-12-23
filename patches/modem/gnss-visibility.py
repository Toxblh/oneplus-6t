import sys,re,math,collections
from datetime import datetime,timedelta,timezone as Z
MU=398600.4418;R=6378.137;J2=1.08262668e-3
L=[l.rstrip() for l in open(sys.argv[1]) if l.strip()]; sat={}
for n,a,b in zip(L[::3],L[1::3],L[2::3]):
    m=re.search(r'PRN (\d+)',n)
    if m: sat[int(m[1])]=(a,b)
def pos(a,b,t):
    y=int(a[18:20]);ep=datetime(2000+y,1,1,tzinfo=Z.utc)+timedelta(days=float(a[20:32])-1)
    dt=(t-ep).total_seconds(); r=math.radians
    i,O,e,w,M=r(float(b[8:16])),r(float(b[17:25])),float('.'+b[26:33].strip()),r(float(b[34:42])),r(float(b[43:51]))
    n=float(b[52:63])*2*math.pi/86400;A=(MU/n**2)**(1/3);p=A*(1-e*e);k=1.5*J2*(R/p)**2*n
    O-=k*math.cos(i)*dt;w+=k*(2-2.5*math.sin(i)**2)*dt;M+=n*dt;E=M
    for _ in range(9):E=M+e*math.sin(E)
    u=math.atan2(math.sqrt(1-e*e)*math.sin(E),math.cos(E)-e)+w;q=A*(1-e*math.cos(E))
    x=q*(math.cos(O)*math.cos(u)-math.sin(O)*math.sin(u)*math.cos(i));y=q*(math.sin(O)*math.cos(u)+math.cos(O)*math.sin(u)*math.cos(i));z=q*math.sin(u)*math.sin(i)
    jd=(t-datetime(2000,1,1,12,tzinfo=Z.utc)).total_seconds()/86400;g=r((280.46061837+360.98564736629*jd)%360)
    return x*math.cos(g)+y*math.sin(g),-x*math.sin(g)+y*math.cos(g),z,(t-ep).days
def elev(p,la=55.75,lo=37.6):
    la,lo=math.radians(la),math.radians(lo);up=(math.cos(la)*math.cos(lo),math.cos(la)*math.sin(lo),math.sin(la))
    d=[p[k]-R*up[k] for k in range(3)];return math.degrees(math.asin(sum(d[k]*up[k] for k in range(3))/math.hypot(*d)))
seen=collections.defaultdict(list);t=None;tot=[0,0]
for l in open(sys.argv[2]):
    l=l.strip()
    if re.match(r'20\d\d-',l):t=datetime.fromisoformat(l.replace('Z','+00:00'))
    m=re.match(r'\$GPGSV,(.*?)\*',l)
    if m:
        a=m[1].split(',')[3:]
        for i in range(0,len(a)-3,4):
            if a[i] and a[i+3]: seen[int(a[i])].append((t,int(a[i+3])))
t0=min(x[0][0] for x in seen.values());el={p:elev(pos(*v,t0)) for p,v in sat.items()}
print('tle',len(sat),'age days',max(pos(*v,t0)[3] for v in sat.values()),'at',t0)
up=[p for p in el if el[p]>5];dn=[p for p in el if el[p]<-5]
print('really above 5deg:',sorted(up,key=lambda p:-el[p]))
for n,s in(('ABOVE',up),('BELOW horizon',dn)):
    r=[p for p in s if p in seen];v=[c for p in r for _,c in seen[p]]
    print(n,'reported',len(r),'of',len(s),'mean C/N0',round(sum(v)/max(1,len(v)),1),'max',max(v,default=0),'reports/sat',round(sum(len(seen[p]) for p in r)/max(1,len(s)),1))
print('reported & not in TLE',[p for p in seen if p not in el]);print('below:',[(p,round(el[p]),max(c for _,c in seen[p])) for p in sorted(dn) if p in seen])
print('above:',[(p,round(el[p]),max([c for _,c in seen.get(p,[(0,0)])])) for p in sorted(up)])
