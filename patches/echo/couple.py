import wave, math, struct, subprocess, sys, time, os
# Measure acoustic coupling earpiece -> mic: play tones, record mic, Goertzel per freq.
SR=48000
freqs=[300,1000,2000]
def gen(path):
    w=wave.open(path,'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
    fr=[]
    fr+= [0]*SR  # 1s silence
    for f in freqs:
        for i in range(SR*1): fr.append(int(0.25*32767*math.sin(2*math.pi*f*i/SR)))  # -12 dBFS
        fr+=[0]*(SR//4)
    w.writeframes(struct.pack('<%dh'%len(fr),*fr)); w.close()
def goertzel(x,f):
    k=2*math.cos(2*math.pi*f/SR); s1=s2=0.0
    for v in x: s0=v+k*s1-s2; s2=s1; s1=s0
    p=s1*s1+s2*s2-k*s1*s2
    return math.sqrt(max(p,0))*2/len(x)
def dbfs(a): return 20*math.log10(max(a,1e-9)/32767)
gen('/tmp/tone.wav')
rec=subprocess.Popen(['pw-record','--target',sys.argv[1],'--rate','48000','--channels','1','--format','s16','/tmp/mic.wav'])
time.sleep(0.7)
subprocess.run(['pw-play','--target',sys.argv[2],'/tmp/tone.wav'])
time.sleep(0.5); rec.terminate(); rec.wait()
w=wave.open('/tmp/mic.wav'); n=w.getnframes(); d=struct.unpack('<%dh'%n,w.readframes(n))
# find tones by scanning windows: report max goertzel per freq over sliding 0.2 s windows
win=SR//5
for f in freqs:
    best=max(goertzel(d[i:i+win],f) for i in range(0,len(d)-win,win//2))
    noise=min(goertzel(d[i:i+win],f) for i in range(0,len(d)-win,win//2))
    print(f"{f} Hz: tone in mic {dbfs(best):6.1f} dBFS (noise floor {dbfs(noise):6.1f}); played -12 dBFS -> coupling {dbfs(best)+12:6.1f} dB")
