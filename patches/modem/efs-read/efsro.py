"""Read-only EFS access through diag-router's abstract unix socket. No write commands on purpose."""
import socket,struct,sys
s=socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET);s.settimeout(4)
s.connect(b"\0diag".ljust(108,b"\0"))
def q(cmd,body):
    h=struct.pack("<BBH",75,19,cmd); s.send(h+body)
    while True:
        r=s.recv(8192)
        if r[:4]==h: return r[4:]
        if r[0] in (0x13,0x14,0x15): return None
def ls(p):
    r=q(11,p.encode()+b"\0")
    if r is None: return "bad command"
    d,e=struct.unpack_from("<Ii",r)
    if e: return "errno %d"%e
    out=[];n=1
    while n<400:
        r=q(12,struct.pack("<Ii",d,n)); 
        if r is None: break
        _,sq,e,t,mode,size=struct.unpack_from("<Iiiiii",r); name=r[36:].split(b"\0")[0].decode(errors="replace")
        if e or not name: break
        out.append((name,"d" if t==1 else "f",size));n+=1
    q(13,struct.pack("<I",d)); return out
def cat(p,n=64):
    r=q(2,struct.pack("<ii",0,0)+p.encode()+b"\0")
    if r is None: return "bad command"
    f,e=struct.unpack_from("<ii",r)
    if f<0: return "errno %d"%e
    r=q(4,struct.pack("<iII",f,n,0)); q(3,struct.pack("<i",f))
    _,_,c,e=struct.unpack_from("<iIii",r); return r[16:16+max(c,0)].hex(" ")
if __name__=="__main__":
    for p in ("/nv/item_files/gps","/nv/item_files/gps/cgps","/nv/item_files/gps/cgps/me","/GNSS/ME","/nv/item_files/rfnv"):
        l=ls(p); print(p, len(l) if isinstance(l,list) and "rfnv" in p else l)
    for n in ("external_lna_state","apq_pga_cal","peak_antenna_gain","dynamic_pga_config","pga_backoff_config","config","clock_source","nv_access_control"):
        print("me/gnss_"+n,"=",cat("/nv/item_files/gps/cgps/me/gnss_"+n))
    print("RF card NV 28967 =",cat("/nv/item_files/rfnv/00028967"))
