"""IMS registration as the modem reports it (QMI IMSA 0x21), after binding to a subscription."""
# usage: qmi-imsa.py; needs qmi-pdc.py beside it. 0x12 in reg: 2 = registered; 0x11 in services: 2 = voice over LTE
import os,sys; sys.argv=sys.argv[:1]
src=open(os.path.join(os.path.dirname(os.path.realpath(__file__)),"qmi-pdc.py")).read().split("node,port=lookup(0x24)")
exec(src[0]); node,port=lookup(0x21)
exec(src[1].split("u=lambda")[0]); s.settimeout(1)
def c(m,b=b""):
    r=[x for x in req(m,b) if x[0]=="resp"]; return r[0][2] if r else None
for sub in (None,0,1):
    if sub is not None: print("bind",sub,c(0x33,tlv(0x10,struct.pack("<I",sub))))
    r=c(0x20); v=c(0x21)
    print("sub",sub,"reg",r and {k:(bytes.fromhex(x.replace(":","")) if len(x)>40 else x) for k,x in r.items()},"services",v)
