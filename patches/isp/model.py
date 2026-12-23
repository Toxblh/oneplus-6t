import numpy as np,re,math
T=[float(x.strip().rstrip('f')) for x in re.search(r"CAL_TONE\[\d*\]\s*=\s*\{([^}]*)\}",open("../../camera-ppp/src/calib.h").read())[1].split(',') if x.strip()]
def shown(l):
    L=math.log2(l+1e-4); p=min(max((L+12)*10,0),159.99); n=int(p); p-=n; x=2**(T[n]+p*(T[n+1]-T[n])+.3*(L+1)); x=x if x<.8 else .8+.2*(1-math.exp((.8-x)*5)); return min(x,1)**(1/2.2)
wb=[1.855,1,1.933]; M=np.array("1.5580 -0.5025 -0.0556 -0.2024 1.3411 -0.1388 0.0094 -0.5747 1.5653".split(),float).reshape(3,3)
lut=[(i/64)**(1/1.8) for i in range(65)]
def g(x): x=min(max(x,0),1)*64; i=min(int(x),63); return lut[i]+(x-i)*(lut[i+1]-lut[i])
def inv(d):
    j=0
    while j<63 and lut[j+1]<d: j+=1
    return (j+min(max((d-lut[j])/(lut[j+1]-lut[j]),0),1))/64
def yuv(c): r,gg,b=c; y=.2126*r+.7152*gg+.0722*b; return 16+219*y,128+224*(b-y)/1.8556,128+224*(r-y)/1.5748
def run(x,cc,tone,Y=None):
    c=np.array([min(max((v-64)/959,0)*w,1) for v,w in zip((x[0],x[1],x[2]),wb)]); 
    if cc: c=np.clip(M@c,0,1)
    if tone:
        l=float(np.dot(Y,c)); c=np.clip(c*(inv(shown(l))/max(l,1e-6)),0,1); c=np.array([g(v) for v in c])
    return yuv(c)
S=["128 128 128 128","256 256 256 256","400 400 400 400","300 150 100 150","100 300 100 300","100 150 300 150","80 80 80 80","68 68 68 68"]
got={"cc":"32.00 138.00 138.00;66.00 159.00 159.00;105.00 183.00 183.00;50.00 116.00 199.00;64.00 101.00 97.00;34.00 201.00 120.00;20.00 130.00 130.00;17.00 128.00 128.00","tone":"57.00 134.00 135.00;116.00 143.00 144.00;151.00 149.00 150.00;84.00 115.00 168.00;93.00 110.00 106.00;73.00 170.00 120.00;27.00 131.00 131.00;20.00 129.00 129.00","cc+tone":"55.00 140.00 141.00;109.00 158.00 159.00;140.00 168.00 169.00;69.00 122.00 199.00;88.00 88.00 81.00;59.00 197.00 120.00;26.00 134.00 134.00;20.00 130.00 130.00"}
for m in got:
    G=np.array([[float(v) for v in q.split()] for q in got[m].split(";")])
    for n,Y in (("709",[.2126,.7152,.0722]),("601",[.299,.587,.114]),("g/2 r/4 b/4",[.25,.5,.25]),("max",None)) if "tone" in m else (("-",None),):
        if m!="cc" and Y is None:
            continue
        E=np.array([run([int(v) for v in s.split()],"cc" in m,"tone" in m,Y) for s in S]); print(m,n,"ошибка макс %.1f сред %.2f"%(abs(E-G).max(),abs(E-G).mean()),(E-G).round(1)[:6].tolist())
