exec(open("cap.py").read().split("with sync_playwright")[0])
B="http://127.0.0.1:9000"
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox"])
    g=ctx(b).new_page(); g.goto(B); g.wait_for_timeout(5000); g.evaluate("document.querySelector('#chgBadge')&&(document.querySelector('#chgBadge').style.visibility='hidden')")
    snap(g,"bmx",{"listen":"button.listen","add":"#nope"})
    print(g.evaluate("[...document.querySelectorAll('button.listen')].slice(0,4).map(e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,e.dataset.tg]})"))
    print(g.evaluate("[...document.querySelectorAll('section[data-fold=bm-qso] button')].slice(0,6).map(e=>e.innerText+e.getBoundingClientRect().x+','+e.getBoundingClientRect().y)"))
    for name,go in (("aprscfg","aprs-g-conn"),("lan","cfg-lan"),("doctor","cfg-doctor")):
        g.evaluate("k=>docGo(k)",go); g.wait_for_timeout(2000)
        snap(g,name,{"find":"#btnRadioFind","en":"#lanEnabled","pw":"#lanPw"})
        print(name,g.evaluate("scrollY"))
    g.evaluate("scrollTo(0,0)"); snap(g,"help0",{"btn":"#helpBtn"}); g.click("#helpBtn"); g.wait_for_timeout(700); snap(g,"help",{"m":"#helpBg .modal"})
    json.dump(META,open(C+"m2.json","w")); b.close()
