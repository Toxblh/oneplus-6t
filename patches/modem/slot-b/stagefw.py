"""Build the full droid-juicer firmware set of one slot into a new directory. Partitions are only read.
Usage (root, in a private mount namespace): stagefw.py a|b outdir. Slot a must match the installed files."""
import hashlib,struct,subprocess,sys,tempfile
from pathlib import Path
slot,out=sys.argv[1],Path(sys.argv[2]); assert slot in "ab"
inst=Path("/usr/lib/firmware/droid-juicer"); D="qcom/sdm845/OnePlus/enchilada/"
SETS=[("vendor","ext4","firmware",D,["a630_zap.mdt","ipa_fws.mdt"]),
 ("modem","vfat","image",D,["adsp.mdt","adspr.jsn","adspua.jsn","cdsp.mdt","cdspr.jsn","mba.mbn","modem.mdt","modemr.jsn","modemuw.jsn","slpi.mdt","slpir.jsn","slpius.jsn","venus.mdt","wlanmdsp.mbn"]),
 ("bluetooth","vfat","image","qca/OnePlus/enchilada/",["crnv21.bin"]),("bluetooth","vfat","image","qca/",["crbtfw21.tlv"])]
def pil(d,stem):
    m=(d/(stem+".mdt")).read_bytes(); assert m[:4]==b"\x7fELF"
    if m[4]==1: o,=struct.unpack_from("<I",m,28); sz,n=struct.unpack_from("<HH",m,42); g=lambda p:(struct.unpack_from("<I",m,p+4)[0],struct.unpack_from("<I",m,p+16)[0])
    else: o,=struct.unpack_from("<Q",m,32); sz,n=struct.unpack_from("<HH",m,54); g=lambda p:(struct.unpack_from("<Q",m,p+8)[0],struct.unpack_from("<Q",m,p+32)[0])
    b=bytearray()
    for off,ln,i in sorted((*g(o+i*sz),i) for i in range(n)):
        if not ln: continue
        s=(d/f"{stem}.b{i:02d}").read_bytes(); assert len(s)==ln and off>=len(b),(stem,i)
        b+=bytes(off-len(b))+s
    return bytes(b)
bad=0
for part,fs,sub,dst,names in SETS:
    with tempfile.TemporaryDirectory(dir="/run") as t:
        subprocess.run(["mount","-t",fs,"-o","ro,nodev,nosuid,noexec"+(",noload" if fs=="ext4" else ""),f"/dev/disk/by-partlabel/{part}_{slot}",t],check=True)
        try:
            for n in names:
                p=Path(t)/sub; data=pil(p,n[:-4]) if n.endswith(".mdt") else (p/n).read_bytes(); n=n.replace(".mdt",".mbn")
                f=out/dst/n; f.parent.mkdir(parents=True,exist_ok=True); f.write_bytes(data)
                cur=(inst/dst/n).read_bytes(); same=cur==data; bad+=not same
                print(slot,n,len(data),"same" if same else "differs from installed (%d)"%len(cur))
        finally: subprocess.run(["umount",t],check=True)
print("differs:",bad)
