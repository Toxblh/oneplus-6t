"""Walk the modem EFS (read only): dates of everything, copies of the GNSS files. Never prints contents."""
import os,sys,time,json
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from efsro import q,struct
def lsd(p):
    r=q(11,p.encode()+b"\0")
    if r is None: return None
    d,e=struct.unpack_from("<Ii",r)
    if e: return e
    out=[];n=1
    while n<3000:
        r=q(12,struct.pack("<Ii",d,n))
        if r is None: break
        _,sq,e,t,mode,size,at,mt,ct=struct.unpack_from("<Iiiiiiiii",r); name=r[36:].split(b"\0")[0].decode(errors="replace")
        if e or not name: break
        if name not in (".",".."): out.append((name,t,size,mt,ct))
        n+=1
    q(13,struct.pack("<I",d)); return out
def read(p,size):
    r=q(2,struct.pack("<ii",0,0)+p.encode()+b"\0")
    if r is None: return None
    f,e=struct.unpack_from("<ii",r)
    if f<0: return None
    b=b""
    while len(b)<size:
        r=q(4,struct.pack("<iII",f,min(512,size-len(b)),len(b))); c=struct.unpack_from("<iIii",r)[2]
        if c<=0: break
        b+=r[16:16+c]
    q(3,struct.pack("<i",f)); return b
if __name__=="__main__":
    out=os.path.expanduser(sys.argv[1]); os.makedirs(out,mode=0o700,exist_ok=True)
    for _ in range(40):
        if isinstance(lsd("/"),list): break
        time.sleep(1)
    else: sys.exit("modem did not register its file commands")
    todo=["/GNSS","/gnss","/nv/item_files/gps","/"];seen=set();rows=[];bad=[]
    end=time.monotonic()+600
    while todo and time.monotonic()<end:
        p=todo.pop(0)
        if p in seen: continue
        seen.add(p); l=lsd(p)
        if not isinstance(l,list): bad.append((p,l)); continue
        for name,t,size,mt,ct in l:
            f=p.rstrip("/")+"/"+name; rows.append((f,t,size,mt,ct))
            if t==1: todo.append(f)
            elif f.lower().startswith(("/gnss","/nv/item_files/gps")) and size<200000:
                b=read(f,size)
                if b is not None: open(out+"/"+f.strip("/").replace("/","__"),"wb").write(b)
        json.dump({"rows":rows,"bad":bad,"left":len(todo)},open(out+"/index.json","w"))
    print("entries",len(rows),"dirs",len(seen),"unreadable",len(bad),"left",len(todo))
