import json,subprocess,numpy as np,soundfile as sf
from script import intro,guide
O="/tmp/v/final/";import os;os.makedirs(O,exist_ok=True)
ts=lambda t:f"{int(t//3600):02d}:{int(t//60%60):02d}:{t%60:06.3f}"
for n,S in(("intro",intro),("guide",guide)):
    J=json.load(open(f"tts/{n}.json"));a,sr=sf.read(f"tts/{n}.wav");N=len(a);t=np.arange(N)/sr
    pad=np.zeros(N)
    ch=[[110,164.8,220,277.2],[92.5,138.6,220,277.2],[73.4,146.8,220,293.7],[82.4,164.8,207.7,246.9]];d=6.0
    for i in range(int(J["T"]/d)+1):
        e=np.clip(np.minimum((t-i*d+1)/2,((i+1)*d+1-t)/2),0,1);e=e*e*(3-2*e)
        if e.max()>0:
            for q,f in enumerate(ch[i%4]):pad+=e*np.sin(2*np.pi*f*t+q)*(1+.3*np.sin(2*np.pi*.13*t+q))/(1+q*.6)
    pad*=.010*np.clip(np.minimum(t/2,(J["T"]-t)/2.5),0,1)*(1 if n=="intro" else .55)
    sf.write(f"tts/{n}_mix.wav",a+pad,sr)
    subprocess.run(f"ffmpeg -v error -y -i out/{n}_v.mp4 -i tts/{n}_mix.wav -map 0:v -map 1:a -c:v copy -af loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000 -c:a aac -b:a 128k -ac 2 -movflags +faststart {O}{n}.mp4".split(),check=True)
    for li,l in((0,"en"),(2,"fi"),(3,"sv")):
        c=J["cues"];v="WEBVTT\n\n"
        for i,x in enumerate(c):
            e=min(x[3]+.5,(c[i+1][2]-.05) if i+1<len(c) else x[3]+1)
            v+=f"{ts(x[2]-.05)} --> {ts(e)}\n{S[x[0]][1][x[1]][li]}\n\n"
        open(f"{O}{n}.{l}.vtt","w",encoding="utf-8").write(v)
