# hold gpio 122 (aux enable, low) and 123 (aux select) and make DP ask the monitor again
import fcntl,struct,os,glob,time,subprocess,sys
def chip():
    for p in sorted(glob.glob("/dev/gpiochip*")):
        fd=os.open(p,os.O_RDWR); b=bytearray(68); fcntl.ioctl(fd,0x8044B401,b); n=struct.unpack("<I",b[64:])[0]; print(p,b[:32].split(b"\0")[0],b[32:64].split(b"\0")[0],n)
        if n>=150: return fd
fd=chip()
def hold(vals):  # GPIO_V2_GET_LINE_IOCTL, output
    bits=vals[0]|vals[1]<<1; r=bytearray(struct.pack("<64I",*([122,123]+[0]*62))+b"dp-aux".ljust(32,b"\0")+struct.pack("<QI5I",8,1,0,0,0,0,0)+struct.pack("<IIQQ",2,0,bits,3)+bytes(24*9)+struct.pack("<II5Ii",2,0,0,0,0,0,0,0))
    assert len(r)==592; fcntl.ioctl(fd,0xC250B407,r); return struct.unpack("<i",r[-4:])[0]
A="/sys/class/typec/port0-partner/port0-partner.1/active"
def w(p,v): open(p,"w").write(v)
w("/sys/module/drm/parameters/debug","0x106")
for vals in ((0,0),(0,1),(1,0)):
    h=hold(vals); t=float(open("/proc/uptime").read().split()[0]); print("== en=%d sel=%d"%vals); w(A,"0"); time.sleep(.7); w(A,"1"); time.sleep(4.5)
    print("DP-1:",open("/sys/class/drm/card0-DP-1/status").read().strip())
    for l in subprocess.run(["dmesg"],capture_output=True,text=True).stdout.splitlines():
        try: s=float(l[1:].split("]")[0])
        except ValueError: continue
        if s>=t and any(k in l for k in ("dpcd","AUX","edid","EDID","link_train","link train","lane","phy init","sink")): print(l[:170])
    os.close(h)
w("/sys/module/drm/parameters/debug","0")
