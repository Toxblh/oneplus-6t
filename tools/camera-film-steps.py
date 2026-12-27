# Шаги яркости соседних кадров ролика; рядом нужен след PPP_TRACE: camera-film-steps.py ИМЯ (ИМЯ.mp4, ИМЯ.jsonl)
import sys,json,subprocess,numpy as np
for n in sys.argv[1:]:
    p=subprocess.run(['ffmpeg','-v','error','-i',n+'.mp4','-vf','scale=96:54:flags=area,format=gray','-fps_mode','passthrough','-f','rawvideo','-'],capture_output=True).stdout
    a=np.frombuffer(p,'u1').reshape(-1,54,96).astype('f4'); Y=(np.clip(a-0,1,255)/255)**2.2
    r=[]
    for i in range(1,len(a)):
        m=(a[i]>20)&(a[i]<225)&(a[i-1]>20)&(a[i-1]<225); r.append(np.median(np.log2(Y[i][m]/Y[i-1][m])) if m.sum()>200 else 0)
    r=np.array(r); e=np.array([np.log2(j['us']*j['gain']) for j in map(json.loads,open(n+'.jsonl'))]); j=[json.loads(l) for l in open(n+'.jsonl')]
    print(n,len(a),'ср.яркость %.0f'%a.mean(),'усиление',set(round(x['gain'],1) for x in j[60:]),'шаг СКО %.4f макс %.3f'%(r[30:].std(),abs(r[30:]).max())); print(' '.join('%+.2f'%x for x in r[60:110]))
