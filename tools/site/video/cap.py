import json,urllib.request,sys
from playwright.sync_api import sync_playwright
C="/tmp/v/cap/";META={}
def post(B,d):
    r=urllib.request.Request(B+"/api/config",json.dumps(d).encode(),{"Content-Type":"application/json","Origin":B}); return urllib.request.urlopen(r).read()[:80]
def snap(g,n,sel={}):
    META[n]={}
    for k,s in sel.items():
        try:
            b=g.locator(s).first.bounding_box(timeout=1500); META[n][k]=[b["x"],b["y"],b["width"],b["height"]]
        except Exception as e: print("puuttuu",n,k)
    g.screenshot(path=C+n+".jpg",type="jpeg",quality=95)
def tab(g,t): g.evaluate("t=>document.querySelector(`button[data-tab=${t}]`).click()",t); g.wait_for_timeout(1200); g.evaluate("scrollTo(0,0)")
def ctx(b): return b.new_context(viewport={"width":1400,"height":700},device_scale_factor=2.4,timezone_id="Europe/Helsinki",locale="en-GB",reduced_motion="reduce")
def to(g,sel,off=110): g.evaluate("([s,o])=>{const e=document.querySelector(s);scrollTo(0,e.getBoundingClientRect().top+scrollY-o)}",[sel,off]); g.wait_for_timeout(500)
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox"])
    if "wiz" in sys.argv:
        B="http://127.0.0.1:9001"; post(B,{"language":"en"})
        g=ctx(b).new_page(); g.goto(B); g.wait_for_timeout(5000)
        N={"next":"#obNext","modal":"#obBg .modal"}
        print("wizard auki",g.is_visible("#obNext"))
        snap(g,"w1",{**N,"lang":"#obLang"}); g.click("#obNext"); g.wait_for_timeout(500)
        U={u:f'#obUse label:has([data-use={u}])' for u in("dmr","aprsrf","log","watch")}
        for u in("dmr","aprsrf","log","watch"):
            e=g.locator(f'#obUse [data-use={u}]')
            if e.is_checked(): e.uncheck()
        snap(g,"w2a",{**N,**U}); 
        for i,u in enumerate(U): g.check(f'#obUse [data-use={u}]'); snap(g,"w2"+"bcde"[i],{**N,**U})
        g.click("#obNext"); g.wait_for_timeout(500); snap(g,"w3a",{**N,"call":"#obCall","loc":"#obLoc"}); g.fill("#obCall","OH2ABC"); snap(g,"w3b",{**N,"call":"#obCall","loc":"#obLoc"}); g.fill("#obLoc","KP20LE"); snap(g,"w3c",{**N,"loc":"#obLoc"})
        g.click("#obNext"); g.wait_for_timeout(700); g.fill("#obTg",""); snap(g,"w4a",{**N,"tg":"#obTg"}); g.fill("#obTg","91, 244*"); snap(g,"w4b",{**N,"tg":"#obTg"})
        g.click("#obNext"); g.wait_for_timeout(700); snap(g,"w5",N); g.click("#obNext"); g.wait_for_timeout(1000); snap(g,"w6",{**N,"todo":"#obTodo"})
    if "main" in sys.argv:
        B="http://127.0.0.1:9000"; print(post(B,{"language":"en"}))
        g=ctx(b).new_page(); g.goto(B); g.wait_for_timeout(5000); g.evaluate("document.querySelector('#chgBadge')&&(document.querySelector('#chgBadge').style.visibility='hidden')")
        for i in range(24):
            snap(g,f"bm{i:02d}",{"add":"section[data-fold=bm-qso] button:has-text('Add to log')"} if i in(0,23) else {}); g.wait_for_timeout(350)
        META["bm"]={}
        for k,s in {"tg":"section:has(#tgBody),section:has(button[title*=isten])","listen":"button[title*=isten]","calls":"section:has(#calls)"}.items():
            try: r=g.locator(s).first.bounding_box(timeout=1000);META["bm"][k]=[r["x"],r["y"],r["width"],r["height"]]
            except Exception: print("bm",k)
        g.evaluate("""()=>{const s=document.querySelector('section[data-fold=bm-settings]');if(s.classList.contains('folded')||!s.querySelector('.setmain')?.offsetHeight)s.querySelector('h2').click()}"""); g.wait_for_timeout(700); to(g,"section[data-fold=bm-settings]"); snap(g,"bmset")
        g.evaluate("scrollTo(0,0)"); g.locator("section[data-fold=bm-qso] button:has-text('Add to log')").nth(2).click(); g.wait_for_timeout(800); snap(g,"qso",{"save":".modal-bg:visible button.primary","modal":".modal-bg:visible .modal"}); g.keyboard.press("Escape"); g.wait_for_timeout(300)
        g.reload(); g.wait_for_timeout(3000)
        tab(g,"lokit"); snap(g,"log")
        for t in("palvelut","radiosaa","satelliitit","aktivoinnit","aprs"):
            tab(g,t); g.wait_for_timeout(4000)
            if t=="aprs":
                g.evaluate("scrollTo(0,0)");snap(g,"aprs0"); to(g,"section[data-fold=aprs-cov]"); g.wait_for_timeout(3000)
            snap(g,t)
        g.evaluate("window.scrollBy(0,520)"); 
        tab(g,"palvelut"); g.evaluate("scrollBy(0,560)"); g.wait_for_timeout(400); snap(g,"palvelut2")
        json.dump(META,open(C+"m0.json","w"))
        g.goto(B+"/car"); g.wait_for_timeout(6000); snap(g,"car")
    json.dump({**(json.load(open(C+"m.json")) if __import__("os").path.exists(C+"m.json") else {}),**META},open(C+"m.json","w"))
    b.close()
