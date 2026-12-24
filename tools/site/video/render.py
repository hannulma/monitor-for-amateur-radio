import json,sys,re,subprocess,cv2,numpy as np
from script import intro,guide
n=sys.argv[1];S={"intro":intro,"guide":guide}[n];J=json.load(open(f"tts/{n}.json"));FPS=30
test=[float(x) for x in sys.argv[2:]]
M={}
for f in("m0","m2","m3"):M.update(json.load(open(f"cap/{f}.json")))
C={}
def img(k):
    if k not in C:
        if len(C)>40:C.pop(next(iter(C)))
        C[k]=cv2.imread(f"cap/{k}.jpg")
    return C[k]
BG={}
def bg(k):
    if k not in BG:BG[k]=cv2.imread(f"bg/{k}.png")
    return BG[k]
W,H,X,Y=1680,840,120,112
mask=np.zeros((H,W),np.uint8);cv2.rectangle(mask,(18,0),(W-19,H),255,-1);cv2.rectangle(mask,(0,18),(W,H-19),255,-1)
for a in((18,18),(W-19,18),(18,H-19),(W-19,H-19)):cv2.circle(mask,a,18,255,-1,cv2.LINE_AA)
corner=(mask<255);A=(mask/255.)[...,None]
def ease(x):x=min(1,max(0,x));return x*x*(3-2*x)
# aikajana: luvut -> tapahtumat
ch=[]
cu=J["cues"]
for si,(t,L) in enumerate(S):
    c=[x for x in cu if x[0]==si];s=0 if si==0 else c[0][2]-.55;e=J["T"] if si==len(S)-1 else [x for x in cu if x[0]==si+1][0][2]-.55
    ev=[];card=[]
    for x in c:
        v=L[x[1]][4];d=x[3]-x[2]
        if isinstance(v,str):card.append((x[2]-.3 if x[1] else s,v));ev.append((x[2]-.3 if x[1] else s,None,None,None));continue
        for i,(f,k,r,p) in enumerate(v):
            t0=s if (x[1]==0 and i==0) else x[2]+f*d-(.25 if i==0 else 0)
            if isinstance(p,str):b=M[k][p] if p in M.get(k,{}) else M[k][p];p=[b[0]+min(b[2]/2,60),b[1]+b[3]/2]
            nx=v[i+1][0] if i+1<len(v) else 1
            ev.append((t0,k,r,p and (p,x[2]+(f+(nx-f)*.62)*d)))
    ch.append((s,e,t,ev))
def cam(ev,i,t):
    r=np.array(ev[i][2],float)
    if i and ev[i-1][2]:return np.array(cam(ev,i-1,ev[i][0]))*(1-ease((t-ev[i][0])/1.1))+r*ease((t-ev[i][0])/1.1)
    return r
def view(k,r,t):
    if k=="BM":k=f"bm{int(t*2)%24:02d}"
    im=img(k);z=W/(r[2]*2.4)
    x=min(max(r[0],0),1400-r[2]);y=min(max(r[1],0),700-r[2]/2)
    return cv2.warpAffine(im,np.array([[z,0,-x*2.4*z],[0,z,-y*2.4*z]]),(W,H),flags=cv2.INTER_AREA if z<.51 else cv2.INTER_LINEAR,borderValue=(25,20,15)),(x,y,W/r[2])
CUR=np.array([[0,0],[0,27],[6.5,21],[11,31],[15.5,29],[11,19.5],[19.5,19.5]])*1.35
def rings(f,t):
    o=f.copy()
    for q in range(3):
        u=((t/3.6+q/3)%1);a=min(1,u*5)*(1-u)
        o2=f.copy();cv2.circle(o2,(int(1417.5*8),int(244*8)),int((60+230*u)*8),(255,255,255),4,cv2.LINE_AA,3);f=cv2.addWeighted(o2,a*.9,f,1-a*.9,0)
    return f
def frame(t):
    c=[x for x in ch if x[0]<=t][-1];s,e,title,ev=c;i=max(j for j,x in enumerate(ev) if x[0]<=t or j==0)
    k=ev[i][1]
    if k is None:
        v=S[ch.index(c)][1][0 if len(ev)==1 else i][4] if title=="" else "HT"
        key={"TITLE":f"title_{n}","END":f"end_{n}","HT":f"ht_{n}"}[v];f=bg(key)
        return rings(f,t) if key[:2]!="ht" else f.copy()
    f=bg("h_"+re.sub(r"\W","",title)).copy();r=cam(ev,i,t);w,(x,y,z)=view(k,r,t)
    dt=t-ev[i][0]
    if i and ev[i-1][1] and ev[i-1][1]!=k and dt<.35:w=cv2.addWeighted(w,dt/.35,view(ev[i-1][1],r,t)[0],1-dt/.35,0)
    pts=[(j,q[3]) for j,q in enumerate(ev) if q[3]]
    act=[q for q in pts if q[0]<=i]
    if act and t<act[-1][1][1]+1.6:
        j,(p,tc)=act[-1];prev=pts[pts.index(act[-1])-1][1][0] if pts.index(act[-1]) else [p[0]+230,p[1]+190]
        u=ease((t-max(ev[j][0],tc-1.3))/min(1.0,max(.3,tc-ev[j][0]-.1)));q=np.array(prev)*(1-u)+np.array(p)*u;P=(q-[x,y])*z
        op=min(1,(act[-1][1][1]+1.6-t)/.3)
        ov=w.copy();g=t-tc
        if 0<=g<.6:cv2.circle(ov,tuple(int(a*8) for a in P),int((14+70*g/.6)*8),(255,179,79),5,cv2.LINE_AA,3)
        w2=cv2.addWeighted(ov,1-max(0,g)/.6,w,max(0,g)/.6,0) if 0<=g<.6 else w.copy()
        sh=1-.15*(1 if 0<=g<.15 else 0);poly=((CUR*sh+P)*8).astype(np.int32)
        cv2.fillPoly(w2,[poly+16],(20,10,5),cv2.LINE_AA,3);cv2.fillPoly(w2,[poly],(255,255,255),cv2.LINE_AA,3);cv2.polylines(w2,[poly],True,(60,20,5),2,cv2.LINE_AA,3)
        w=cv2.addWeighted(w2,op,w,1-op,0)
    reg=f[Y:Y+H,X:X+W];bgc=reg[corner];wc=w[corner];a=A[corner];out=w;out[corner]=(wc*a+bgc*(1-a)).astype(np.uint8);f[Y:Y+H,X:X+W]=out
    return f
def full(t):
    f=frame(t);c=[x for x in ch if x[0]<=t][-1];d=t-c[0]
    if c is not ch[0] and d<.4:f=cv2.addWeighted(f,ease(d/.4),frame(c[0]-1e-3),1-ease(d/.4),0)
    if c[2] and any(x[1] is None for x in c[3]):
        j=[x[0] for x in c[3] if x[1] is None][0]
        if 0<=t-j<.4:f=cv2.addWeighted(f,ease((t-j)/.4),frame(j-1e-3),1-ease((t-j)/.4),0)
    if t<.5:f=cv2.convertScaleAbs(f,alpha=ease(t/.5))
    if t>J["T"]-.7:f=cv2.convertScaleAbs(f,alpha=ease((J["T"]-t)/.7))
    return f
if __name__=="__main__":
    if test:
        for i,t in enumerate(test):cv2.imwrite(f"out/t{i}.jpg",full(t))
    else:
        p=subprocess.Popen(f"ffmpeg -v error -y -f rawvideo -pix_fmt bgr24 -s 1920x1080 -r {FPS} -i - -c:v libx264 -crf 21 -preset medium -tune animation -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 -vf scale=out_color_matrix=bt709 -g 90 out/{n}_v.tmp.mp4".split(),stdin=subprocess.PIPE)
        for i in range(int(J["T"]*FPS)):p.stdin.write(full(i/FPS).tobytes())
        p.stdin.close();assert p.wait()==0;import os;os.replace(f"out/{n}_v.tmp.mp4",f"out/{n}_v.mp4")
