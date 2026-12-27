import subprocess, os, sys, json
R = "/home/user/love-for-Allah"
FR = f"{R}/assets/fragments"
FONTS = f"{R}/bot/daily/fonts"
OUT = "/tmp/claude-0/s/858120509165/scratchpad/build/out"
os.makedirs(OUT, exist_ok=True)
W, H = 1080, 1920

CSS = f"""
@font-face{{font-family:Corm;src:url(file://{FONTS}/Cormorant.ttf)}}
@font-face{{font-family:Mont;src:url(file://{FONTS}/Montserrat.ttf)}}
@font-face{{font-family:Sch;src:url(file://{FONTS}/ScheherazadeNew-Bold.ttf)}}
html,body{{margin:0;background:transparent}}
#c{{width:{W}px;height:{H}px;position:relative;color:#f6ead6;font-family:Mont}}
.box{{position:absolute;left:90px;right:90px;text-align:center}}
.lab{{font-family:Mont;font-size:26px;letter-spacing:8px;text-transform:uppercase;color:#d9b77a;opacity:.95}}
.orn{{width:180px;height:2px;margin:26px auto;background:linear-gradient(90deg,transparent,#d9b77a,transparent)}}
.ar{{font-family:Sch;font-size:50px;line-height:1.55;color:#ecd29b;direction:rtl}}
.t{{font-family:Corm;font-weight:600;font-size:56px;line-height:1.25}}
.p{{font-family:Mont;font-weight:400;font-size:33px;line-height:1.55}}
.q{{font-family:Corm;font-style:italic;font-weight:600;font-size:44px;line-height:1.3;color:#f2dfb8}}
.src{{font-family:Mont;font-size:24px;letter-spacing:1px;color:#d9b77a;margin-top:14px}}
.sig{{position:absolute;bottom:90px;left:0;right:0;text-align:center;font-size:22px;letter-spacing:6px;color:#d9b77a;opacity:.85}}
.sig b{{font-family:Sch;font-weight:700;letter-spacing:0;font-size:32px;margin-right:12px}}
.dk{{text-shadow:0 2px 14px rgba(0,0,0,.85),0 0 3px rgba(0,0,0,.6)}}
"""

def overlay_png(html, path):
    page = f"<html><head><meta charset=utf-8><style>{CSS}</style></head><body><div id=c class=dk>{html}" \
           f"<div class=sig><b>تذكير</b> НАПОМИНАНИЕ</div></div></body></html>"
    hp = path + ".html"
    open(hp, "w").write(page)
    js = f"""const {{chromium}}=require('playwright');(async()=>{{const b=await chromium.launch();const p=await b.newPage({{viewport:{{width:{W},height:{H}}}}});
await p.goto('file://{hp}');await p.waitForTimeout(400);await (await p.$('#c')).screenshot({{path:'{path}',omitBackground:true}});await b.close()}})()"""
    subprocess.run(["node", "-e", js], check=True)

def bg_filter(kind, src, dur):
    """Возвращает (входы, filter для фона -> [bg])"""
    if kind == "v":      # вертикальное видео во весь экран
        return (["-stream_loop", "-1", "-i", src],
                f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps=30,trim=0:{dur},setpts=PTS-STARTPTS[bg]")
    if kind == "h":      # горизонтальное: окно с рамкой на размытом фоне
        return (["-stream_loop", "-1", "-i", src],
                f"[0:v]fps=30,trim=0:{dur},setpts=PTS-STARTPTS,split[a][b];"
                f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:3,eq=brightness=-0.18:saturation=0.8[blur];"
                f"[b]scale=960:-2,pad=iw+6:ih+6:3:3:color=0xD9B77A[win];"
                f"[blur][win]overlay=(W-w)/2:300,setsar=1[bg]")
    if kind == "p":      # фото: медленное приближение
        return (["-loop", "1", "-i", src],
                f"[0:v]scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},"
                f"zoompan=z='1+0.06*on/({dur}*30)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(dur*30)}:s={W}x{H}:fps=30,setsar=1[bg]")
    if kind == "pw":     # широкое фото: окном на размытом фоне + лёгкое приближение
        return (["-loop", "1", "-i", src],
                f"[0:v]split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:3,eq=brightness=-0.2:saturation=0.8,fps=30,trim=0:{dur}[blur];"
                f"[b]scale=1920:-2,zoompan=z='1+0.05*on/({dur}*30)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(dur*30)}:s=960x540:fps=30,pad=iw+6:ih+6:3:3:color=0xD9B77A[win];"
                f"[blur][win]overlay=(W-w)/2:300:shortest=1,setsar=1[bg]")

def make(name, kind, src, html, dur, shade="bottom", pre=""):
    png = f"{OUT}/{name}_ov.png"
    overlay_png(html, png)
    ins, bgf = bg_filter(kind, src, dur)
    grade = "eq=contrast=1.05:saturation=1.05,colorbalance=rs=0.04:gs=0.0:bs=-0.04,vignette=PI/4.5"
    if shade == "full":
        sh = f"drawbox=x=0:y=0:w={W}:h={H}:color=0x140508@0.55:t=fill"
    elif shade == "bottom":
        sh = f"drawbox=x=0:y=0:w={W}:h={H}:color=0x140508@0.25:t=fill"
    else:
        sh = "null"
    f = (f"{bgf};[bg]{pre}{grade},{sh}[g];[1:v]format=rgba,fade=t=in:st=0.6:d=1.0:alpha=1[o];"
         f"[g][o]overlay=0:0:shortest=0,fade=t=in:st=0:d=0.6,fade=t=out:st={dur-0.7}:d=0.7,format=yuv420p[v]")
    cmd = ["ffmpeg", "-v", "error", *ins, "-loop", "1", "-i", png, "-filter_complex", f, "-map", "[v]",
           "-t", str(dur), "-an", "-c:v", "libx264", "-crf", "20", "-preset", "medium", "-movflags", "+faststart", "-y", f"{OUT}/{name}.mp4"]
    subprocess.run(cmd, check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-ss", str(dur - 1.2), "-i", f"{OUT}/{name}.mp4", "-frames:v", "1",
                    "-vf", "scale=360:-1", "-y", f"{OUT}/{name}_chk.jpg"], check=True)
    print("ok", name)

V = {
 "01_pravednik": ("v", f"{FR}/clip1.mp4", 13, "full", """
  <div class=box style="top:520px"><div class=lab>мудрость</div><div class=orn></div>
  <div class=p>Одного праведника спросили:</div><br>
  <div class=q>— Как ты думаешь, что люди говорят о тебе?</div><br>
  <div class=p>Он ответил:</div><br>
  <div class=t>«Я умру, и они умрут. Я отвечу за свои дела, а они — за свои. Так какое мне дело до того, что они говорят обо мне?»</div>
  </div>"""),
 "02_plachet": ("h", f"{FR}/clip2.mp4", 11, "bottom", """
  <div class=box style="top:960px"><div class=ar>أحياناً كلُّ ما في داخلك يبكي إلا عينيك..</div><div class=orn></div>
  <div class=t>Иногда всё внутри тебя плачет — кроме глаз…</div><div class=orn></div>
  <div class=q>«Я жалуюсь на свою печаль и горе только Аллаху»</div><div class=src>Сура «Юсуф», 12:86</div></div>"""),
 "03_chuvstvo": ("v", "IN3", 9, "bottom", """
  <div class=box style="top:330px"><div class=t>Не знаю, как объяснить это чувство…<br>надеюсь, вы просто почувствуете</div></div>
  <div class=box style="top:1330px"><div class=ar>رَبَّنَا مَا خَلَقْتَ هَٰذَا بَاطِلًا</div>
  <div class=q>«Господь наш! Ты не сотворил это напрасно»</div><div class=src>Сура «Аль Имран», 3:191</div></div>"""),
 "04_podobnoe": ("p", f"{FR}/photo5.jpg", 12, "none", """
  <div class=box style="top:250px"><div class=lab>подобное — подобному</div><div class=orn></div>
  <div class=p>Каждому человеку достанется только то, к чему он стремился. Поэтому соответствуй тому, что требуешь: нельзя требовать от человека того, от чего ты сам далёк.</div><div class=orn></div>
  <div class=q>«Хорошие женщины — для хороших мужчин, а хорошие мужчины — для хороших женщин»</div><div class=src>Сура «Ан-Нур», 24:26</div></div>"""),
 "05_terpenie": ("h", f"{FR}/clip5.mp4", 11, "bottom", """
  <div class=box style="top:960px"><div class=ar style="font-size:42px">دقيقة صبر في دقيقة غضب تنقذك من ألف دقيقة ندم</div><div class=orn></div>
  <div class=t>Минута терпения в минуту гнева спасёт от тысячи минут сожаления</div><div class=orn></div>
  <div class=ar style="font-size:44px">وَاصْبِرُوا ۚ إِنَّ اللَّهَ مَعَ الصَّابِرِينَ</div>
  <div class=q>«Будьте терпеливы, ведь Аллах — с терпеливыми»</div><div class=src>Сура «Аль-Анфаль», 8:46</div></div>"""),
 "06_mama": ("pw", f"{FR}/photo3c.jpg", 11, "bottom", """
  <div class=box style="top:930px"><div class=ar style="font-size:40px">البيتُ أمانٌ لأن أمي فيه، ومن دون أمي لا أمانٌ ولا بيت</div><div class=orn></div>
  <div class=t>Дом — это безопасность, потому что в нём мама. Без мамы нет ни безопасности, ни дома</div><div class=orn></div>
  <div class=p style="font-size:29px">Человек спросил Пророка ﷺ‎: «Кто больше всех достоин моего доброго отношения?» Он ответил: «Твоя мать» — и повторил это трижды, а затем: «Твой отец»</div><div class=src>Сахих аль-Бухари, 5971</div></div>"""),
 "07_iscelenie": ("pw", f"{FR}/photo4.jpg", 11, "bottom", """
  <div class=box style="top:930px"><div class=q>— Разве может один человек исцелить другого?</div><br>
  <div class=t>— Исцеляет только Аллах. Но иногда Он делает это через людей… через тебя</div><div class=orn></div>
  <div class=ar style="font-size:44px">وَإِذَا مَرِضْتُ فَهُوَ يَشْفِينِ</div>
  <div class=q>«Когда я заболеваю, Он исцеляет меня»</div><div class=src>Сура «Аш-Шуара», 26:80</div></div>"""),
 "08_blizost": ("p", f"{FR}/photo1.jpg", 16, "full", """
  <div class=box style="top:330px"><div class=lab>о близких людях</div><div class=orn></div>
  <div class=p>С истинно близким человеком душа не знает осторожности. С ним не страшно обронить лишнее слово, поделиться сокровенным или часами говорить о пустяках. Там, где есть искренность, нет места страху быть непонятым.</div><br>
  <div class=p>Но как печально, когда однажды слова начинают застревать в сердце, а лёгкий разговор превращается в череду недосказанностей.</div><br>
  <div class=t style="font-size:48px">Близость — не в том, чтобы всегда находить нужные слова, а в том, чтобы не бояться их произнести.</div><div class=orn></div>
  <div class=q style="font-size:38px">Пусть Всевышний хранит между людьми чистоту намерений, мягкость сердец и искренность, которой так не хватает этому миру</div></div>"""),
}
PRE = {"03_chuvstvo": "delogo=x=150:y=370:w=780:h=130,"}
which = sys.argv[1:] or list(V)
for k in which:
    kind, src, dur, shade, html = V[k]
    if src == "IN3":
        src = "/tmp/claude-0/s/858120509165/scratchpad/in2/in3.mp4"
    make(k, kind, src, html, dur, shade, PRE.get(k, ""))
