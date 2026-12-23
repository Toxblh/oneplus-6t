"""Read the PDC config selection of each subscription (QMI PDC 0x22), raw over QRTR."""
import socket,struct,sys,time
def lookup(svc):
    q=socket.socket(42,socket.SOCK_DGRAM); q.settimeout(2)
    q.sendto(struct.pack("<5I",10,svc,0,0,0),(q.getsockname()[0],0xfffffffe))
    while True:
        cmd,sv,inst,n,p=struct.unpack("<5I",q.recv(64)[:20])
        if sv==svc: print("service",sv,"instance",hex(inst),"at",n,p); return n,p
        if cmd==4 and not sv: raise SystemExit("no such service")
node,port=lookup(0x24)
s=socket.socket(42,socket.SOCK_DGRAM); s.settimeout(3)
def tlvs(b):
    o=0
    while o+3<=len(b):
        t,n=struct.unpack_from("<BH",b,o); yield t,b[o+3:o+3+n]; o+=3+n
def tlv(t,v): return struct.pack("<BH",t,len(v))+v
tx=0
def req(msg,body):
    global tx; tx+=1
    s.sendto(struct.pack("<BHHH",0,tx,msg,len(body))+body,(node,port)); out=[]
    try:
        while True:
            d=s.recv(8192); fl,_,m,_=struct.unpack_from("<BHHH",d)
            out.append(("resp" if fl==2 else "ind",hex(m),{hex(t):v.hex(":") for t,v in tlvs(d[7:])}))
            if fl==4: break
            if fl==2 and struct.unpack_from("<HH",dict(tlvs(d[7:]))[2])[0]: break
    except TimeoutError: pass
    return out
u=lambda v: struct.pack("<I",v)
def show():
    for sub in (0,1):
        for r in req(0x22,tlv(1,u(1))+tlv(0x10,u(1))+tlv(0x11,u(sub))):
            if r[0]=="ind": print("sub",sub,"active",r[2].get("0x11","-")[3:20],"pending",r[2].get("0x12","-")[3:20])
if __name__=="__main__":
    show()
    if len(sys.argv)>1:
        i=bytes.fromhex(sys.argv[1].replace(":","")); assert len(i)==20
        for sub in (0,1):
            print("set",sub,req(0x23,tlv(1,u(1)+bytes([len(i)])+i)+tlv(0x10,u(2))+tlv(0x11,u(sub))))
        show()
        for sub in (0,1):
            print("activate",sub,req(0x27,tlv(1,u(1))+tlv(0x10,u(3))+tlv(0x11,u(0))+tlv(0x12,u(sub)))); time.sleep(4)
        show()
