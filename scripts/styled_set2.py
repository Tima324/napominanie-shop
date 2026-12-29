import subprocess, sys
sys.argv=['x','none']
exec(open('make.py').read().split("which = sys.argv")[0])
FR="/home/user/love-for-Allah/assets/fragments"
# --- видео ---
import os
ONLY=os.environ.get("ONLY","").split()
_make=make
def make(name,*a,**k):
    if not ONLY or name in ONLY: _make(name,*a,**k)
make("14_znanie","v",f"{FR}/clip7_rainlamps.mp4","""
  <div class=box style="top:470px"><div class=lab>о знании</div><div class=orn></div>
  <div class=p>Можно выучить множество книг, знать множество доводов и много говорить о религии.</div><br>
  <div class=t style="font-size:52px">Но если это знание не сделало тебя мягче к людям, справедливее в споре и осторожнее в словах —</div><br>
  <div class=q>спроси себя: что же ты приобрёл из этого знания?</div></div>""",13.2,"full")
make("15_obeshanie","v",f"{FR}/clip6_campfire.mp4","""
  <div class=box style="top:380px"><div class=ar style="font-size:54px">وَأَوْفُوا بِالْعَهْدِ ۖ إِنَّ الْعَهْدَ كَانَ مَسْئُولًا</div><div class=orn></div>
  <div class=t>«Будьте верны обещаниям, ведь за обещания призовут к ответу»</div>
  <div class=src>Сура «Аль-Исра», 17:34</div></div>""",13,"bottom")
# --- карточки ---
def card(name, bg, body, pos="center 40%", shade=(0.3,0.6,0.9), top=300):
    if ONLY and name not in ONLY: return
    a,b,c=shade
    html=f"""<html><head><meta charset=utf-8><style>{CSS}
    body{{margin:0}}#k{{width:1080px;height:1350px;position:relative;overflow:hidden;color:#f6ead6;font-family:Mont}}
    .bg{{position:absolute;inset:0;background:url(file://{bg}) {pos}/cover}}
    .sh{{position:absolute;inset:0;background:linear-gradient(180deg,rgba(28,8,12,{a}),rgba(28,8,12,{b}) 45%,rgba(28,8,12,{c}))}}
    .fr{{position:absolute;inset:28px;border:1px solid rgba(217,183,122,.5)}}
    .box{{position:absolute;left:100px;right:100px;top:{top}px;text-align:center}}
    .sig{{bottom:56px}}</style></head><body><div id=k class=dk><div class=bg></div><div class=sh></div><div class=fr></div>
    {body}<div class=sig><b>تذكير</b> НАПОМИНАНИЕ</div></div></body></html>"""
    hp=f"{OUT}/{name}.html"; open(hp,"w").write(html)
    js=f"const {{chromium}}=require('playwright');(async()=>{{const b=await chromium.launch();const p=await b.newPage({{viewport:{{width:1080,height:1350}}}});await p.goto('file://{hp}');await p.waitForTimeout(600);await (await p.$('#k')).screenshot({{path:'{OUT}/{name}.jpg',type:'jpeg',quality:92}});await b.close()}})()"
    subprocess.run(["node","-e",js],check=True); print("ok",name)

card("16_ibn_masud",f"{FR}/photo9_tulips.jpg","""<div class=box style="top:180px">
 <div class=lab>о братьях по вере</div><div class=orn></div>
 <div class=p>Абдуллах ибн Мас‘уд رضي الله عنه однажды вышел к своим товарищам и сказал:</div>
 <div class=t style="font-size:78px;margin-top:22px;color:#f2dfb8">«Вы — исцеление моей печали»</div>
 <div class=src>Ибн Абу ад-Дунья, «аль-Ихван», 84</div></div>""", pos="center 60%", shade=(0.75,0.55,0.35), top=180)
card("17_hasan",f"{FR}/photo6_dandelions.jpg","""<div class=box style="top:170px">
 <div class=lab>хасан аль-басри رحمه الله</div><div class=orn></div>
 <div class=t style="font-size:64px">«Сердца переворачиваются сильнее, чем перо в ветреный день»</div>
 <div class=src>Абу Хатим, «аз-Зухд», 48</div></div>""", shade=(0.8,0.25,0.55), top=170)
card("18_cenit",f"{FR}/photo10_prayerrug.jpg","""<div class=box style="top:200px">
 <div class=lab>мудрость</div><div class=orn></div>
 <div class=q style="font-size:40px;opacity:.85">Kıymet bilene gönül de verilir, ömür de</div><div class=orn></div>
 <div class=t style="font-size:68px">«Тому, кто ценит, отдашь и сердце, и жизнь»</div></div>""", shade=(0.55,0.45,0.6), top=200)
# Рамадан — «переписка»
bub="""<style>.bb{position:absolute;padding:30px 54px;border-radius:70px;font-family:Corm;font-weight:600;font-size:62px;text-shadow:none}
.l{left:90px;border:1.5px solid rgba(236,210,155,.8);color:#f6ead6;background:rgba(28,8,12,.35);backdrop-filter:blur(6px)}
.r{right:90px;background:#f3e6cf;color:#3a1218;box-shadow:0 8px 30px rgba(0,0,0,.4)}</style>
<div class="bb l" style="top:300px">Чувствуешь?</div>
<div class="bb r" style="top:500px">Что?</div>
<div class="bb l" style="top:700px">Рамадан близко 🌙</div>
<div class=box style="top:960px"><div class=ar style="font-size:50px">اللَّهُمَّ بَلِّغْنَا رَمَضَانَ</div>
<div class=q style="font-size:38px">О Аллах, дай нам дожить до Рамадана</div></div>"""
card("19_ramadan",f"{FR}/photo7_carpetmap.jpg",bub, pos="center 45%", shade=(0.35,0.45,0.85))
