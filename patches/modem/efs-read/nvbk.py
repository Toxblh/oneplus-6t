"""Compare OnePlus static NV backup (OEMNVBK) with the EFS index. Read only; prints ids, never values. Root, on the phone.
Record: u32 size, u8 type (1 id, 2 path), u8, u8 RF version (0xff any), u8, then u16 id / u16 1, u16 len, path."""
import struct,json,collections
d=json.load(open("/home/toxblh/efs-read/dump/index.json"))
rf={int(r[0].rsplit("/",1)[1]):r[3] for r in d["rows"] if r[0].startswith("/nv/item_files/rfnv/") and r[0].rsplit("/",1)[1].isdigit()}
new={i for i,t in rf.items() if t>1.79e9}; files={r[0] for r in d["rows"]}
b=open("/var/lib/rmtfs-volte/oem_stanvbk","rb").read()
var=collections.defaultdict(set);paths=[];o=72
while o<450000:
    n,t,_,v,_=struct.unpack_from("<IBBBB",b,o)
    if 10<=n<=9000 and t in (1,2) and b[o+5]<64:
        if t==1: var[v].add(struct.unpack_from("<H",b,o+8)[0])
        else: paths.append((v,b[o+12:b.find(b"\0",o+12)].decode("ascii","replace")))
        o+=n
    else: o+=1
for v,s in sorted(var.items()):
    r={i for i in s if 20000<=i<=30000}; print("rf version",hex(v),"ids",len(s),"rf ids",len(r),"in EFS",len(r&set(rf)),"recreated",len(r&new),"missing",sorted(r-set(rf))[:20])
want={i for v in (0x0d,0xff) for i in var[v] if 20000<=i<=30000}; allv={i for s in var.values() for i in s}
print("for version 13 + common:",len(want),"present",len(want&set(rf)))
print("EFS rfnv not in the backup at all:",len(set(rf)-allv),"of them recreated",len(new-allv),sorted(set(rf)-allv)[:12])
print("paths by version",collections.Counter(v for v,_ in paths)); print("rf/gps paths",[(hex(v),p,("/"+p.lstrip("/")) in files) for v,p in paths if "rfnv" in p or "gps" in p])
