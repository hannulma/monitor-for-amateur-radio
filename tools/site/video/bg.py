import re,html
from script import intro,guide
from playwright.sync_api import sync_playwright
src=open("/home/claude/bmmonitor/site/index.html",encoding="utf-8").read()
scene=re.search(r'<svg class="scene".*?</svg>',src,re.S)[0]; mast=re.sub(r'<circle class="wave".*?/>','',re.search(r'<svg class="mast".*?</svg>',src,re.S)[0])
logo=re.search(r'<svg width="34".*?</svg>',src,re.S)[0].replace('width="34" height="34"','width="52" height="52"')
css=re.search(r'\.ht\{.*?\.pad\{[^\n]*',src,re.S)[0]
base='''<base href="file:///home/claude/bmmonitor/site/"><style>@font-face{font-family:D;src:url(fonts/red-hat-display-latin-wght-normal.woff2);font-weight:300 900}@font-face{font-family:"Red Hat Text";src:url(fonts/red-hat-text-latin-wght-normal.woff2);font-weight:300 700}
*{box-sizing:border-box;margin:0}body{width:1920px;height:1080px;overflow:hidden;color:#fff;font-family:D;position:relative;--red:#ff5148}
.sky{background:linear-gradient(#0a45bd,#1767e6 45%,#5ba8ff 68%,#a9d4ff 80%)}.app{background:linear-gradient(160deg,#083da8,#1767e6)}
.scene{position:absolute;inset:auto 0 0 0;width:100%;height:440px}.mast{position:absolute;right:190px;top:60px;height:1000px;overflow:visible}
h1{font-weight:850;font-size:124px;line-height:1.02;letter-spacing:-.02em}.t{position:absolute;left:140px;top:170px;width:1050px}.t p{font:600 44px/1.35 "Red Hat Text";margin-top:34px}
.head{position:absolute;left:120px;right:120px;top:0;height:112px;display:flex;align-items:center;justify-content:space-between;font-weight:800;font-size:46px}.head span{display:flex;align-items:center;gap:14px;font-size:28px}
.win{position:absolute;left:120px;top:112px;width:1680px;height:840px;border-radius:18px;background:#0f1419;box-shadow:0 30px 70px #02103588,0 0 0 1px #ffffff30}'''+css+'''.ht{position:absolute;left:715px;top:150px;margin:0;zoom:1.7}.ht .lcd p{font-size:16px}</style>'''
P={}
for n,S in(("intro",intro),("guide",guide)):
    for t,_ in S:
        if t:P["h_"+re.sub(r"\W","",t)]=f'<body class="app">{base}<div class="head"><div>{html.escape(t)}</div><span>{logo}Monitor for Amateur Radio</span></div><div class="win"></div>'
card=lambda a,b:f'<body class="sky">{base}{scene}{mast}<div class="t"><h1>{a}</h1><p>{b}</p></div>'
P["title_intro"]=card("Monitor for Amateur Radio","BrandMeister, APRS, logbook, propagation, satellites")
P["title_guide"]=card("Getting started","Monitor for Amateur Radio")
url="hannulma.github.io/<br>monitor-for-amateur-radio"
P["end_intro"]=card("Free and open source",f"Windows, macOS, Linux<br><b>{url}</b>");P["end_guide"]=card("73!",f"<b>{url}</b>")
keys="".join(f"<i>{c}</i>" for c in "123456789*0#")
for hk,hn in(("intro","Alerts"),("guide","Turn on alerts")):P["ht_"+hk]=f'<body class="app">{base}<div class="head"><div>{hn}</div><span>{logo}Monitor for Amateur Radio</span></div><div class="t" style="top:330px;width:900px"><h1 style="font-size:84px">On the screen of your radio</h1><p>DMR radios, and analog FM radios with APRS</p></div><div class="ht"><span class="ant"></span><span class="led"></span><span class="knob"></span><div class="lcd"><small><span>OH2ABC-13</span><span>18:42</span></small><p>Yellow road weather warning: snow/sleet, Thu 14-Fri 12 (30 %)</p></div><div class="pad">{keys}</div></div>'
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox","--allow-file-access-from-files"]);g=b.new_page(viewport={"width":1920,"height":1080})
    for k,v in P.items():
        open("/tmp/v/bg/x.html","w",encoding="utf-8").write("<!doctype html><meta charset=utf-8>"+v);g.goto("file:///tmp/v/bg/x.html");g.wait_for_timeout(350);g.screenshot(path=f"/tmp/v/bg/{k}.png")
        if k=="title_intro":print(g.evaluate("(()=>{const r=document.querySelector('.mast').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()"))
