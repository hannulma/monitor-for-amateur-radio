import json,re,numpy as np,soundfile as sf
from kokoro_onnx import Kokoro
from script import intro,guide
k=Kokoro("tts/k.onnx","tts/v.bin");V="af_heart"
for n,S in(("intro",intro),("guide",guide)):
    t=1.0;out=[];cues=[]
    A=[]
    for si,(title,L) in enumerate(S):
        for li,l in enumerate(L):
            a,sr=k.create(l[1] or l[0],voice=V,speed=1.0 if n=="intro" else .97,lang="en-us")
            i=np.where(abs(a)>.01)[0];a=a[max(0,i[0]-600):i[-1]+2400]
            cues.append([si,li,round(t,3),round(t+len(a)/sr,3)]);A.append((t,a));t+=len(a)/sr+(.38 if li<len(L)-1 else .95)
    T=t+1.6;w=np.zeros(int(T*sr),np.float32)
    for s,a in A:w[int(s*sr):int(s*sr)+len(a)]+=a
    sf.write(f"tts/{n}.wav",w,sr);json.dump({"T":T,"cues":cues},open(f"tts/{n}.json","w"));print(n,round(T,1),"s peak",abs(w).max())
