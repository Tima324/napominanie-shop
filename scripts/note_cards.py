from playwright.sync_api import sync_playwright
F="file:///home/user/love-for-Allah/bot/daily/fonts"
cards=[("01_ryadom","Не печалься,<br>ведь Аллах с нами.","сура «Ат-Тауба», 9:40"),
("02_blizok","Он ближе, чем<br>тебе кажется.","сура «Аль-Бакара», 2:186"),
("03_alhamd","Альхамдулиллях<br>за всё, что есть,<br>и за всё, чего нет.",""),]
css=f"""@font-face{{font-family:H;src:url({F}/MarckScript.ttf)}}@font-face{{font-family:M;src:url({F}/Montserrat.ttf)}}@font-face{{font-family:A;src:url({F}/ScheherazadeNew-Regular.ttf)}}
body{{margin:0;width:1080px;height:1080px;background:#fbfaf7;display:flex;align-items:center;justify-content:center;position:relative;overflow:hidden}}
body:before{{content:'';position:absolute;inset:0;background:radial-gradient(ellipse at 50% 45%,transparent 55%,rgba(120,110,90,.08));}}
.t{{font-family:H;font-size:92px;line-height:1.25;color:#2b2b2e;text-align:left;transform:rotate(-1.5deg);padding:0 110px;filter:url(#ink)}}
.s{{position:absolute;bottom:150px;left:0;right:0;text-align:center;font-family:M;font-size:22px;letter-spacing:.12em;color:#9b968c}}
.g{{position:absolute;bottom:60px;left:0;right:0;text-align:center;font-family:M;font-size:17px;letter-spacing:.35em;color:#c2bdb2}}
.g b{{font-family:A;font-weight:400;font-size:24px;letter-spacing:0;margin-right:10px}}"""
svg='<svg width=0 height=0><filter id=ink><feTurbulence baseFrequency="0.9" numOctaves="2" seed="3"/><feDisplacementMap in="SourceGraphic" scale="2.2"/></filter></svg>'
with sync_playwright() as p:
    b=p.chromium.launch();pg=b.new_page(viewport={"width":1080,"height":1080})
    for n,t,s in cards:
        pg.set_content(f"<style>{css}</style>{svg}<div class=t>{t}</div><div class=s>{s}</div><div class=g><b>تذكير</b>НАПОМИНАНИЕ</div>");pg.wait_for_timeout(400)
        pg.screenshot(path=f"{n}.jpg",type="jpeg",quality=93)
    b.close()
