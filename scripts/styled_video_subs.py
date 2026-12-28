import subprocess, sys, os
sys.argv=['x','none']
exec(open('make.py').read().split("which = sys.argv")[0])
I="/tmp/claude-0/s/858120509165/scratchpad/in3"
S=[(4.16,5.5,"Есть один принцип."),(5.6,8.4,"Если ты его применишь, тебе станет легче."),
(8.64,12.9,"«Нас не постигнет ничего, кроме того, что предписал нам Аллах»."),
(13.24,16.6,"«Так предписал Аллах, и Он сделал то, что пожелал»."),
(16.66,19.7,"Если ты это применишь — всё, ты успокоишься."),(19.78,21.3,"Это предопределение."),
(21.44,23.7,"Аллах решил — и всё, конец."),
(23.88,28.62,"Аллах сказал: «Не постигнет вас никакая беда ни на земле, ни в вас самих…»"),
(28.64,30.5,"«…кроме как с дозволения Аллаха."),(30.5,34.5,"И она уже записана в Писании до того, как Мы сотворили её."),
(34.9,36.6,"Поистине, это для Аллаха легко,"),(36.66,41.5,"чтобы вы не печалились о том, что упустили, и не гордились тем, что вам дано»."),
(41.62,44.5,"Вера в предопределение — это нечто удивительное."),(44.74,45.75,"Почему?"),
(45.8,48.68,"Потому что, когда ты по-настоящему веришь в предопределение,"),(48.72,50.36,"все беды становятся лёгкими."),
(50.42,51.95,"Они не разрушают тебя."),(52.0,55.5,"Ты говоришь: «Так Аллах предопределил, это Аллах так решил»."),
(55.62,57.4,"Что я могу сделать? Ничего."),(57.46,58.86,"Всё в руках Аллаха."),(58.88,60.48,"И мой удел — в руках Аллаха."),
(60.5,64.6,"Но важно не просто терпеть — важно извлечь пользу из беды.")]
END=64.6
SUBCSS=CSS+".s{position:absolute;left:70px;right:70px;top:0;text-align:center;font-family:Corm;font-weight:700;font-size:54px;line-height:1.2;color:#f6ead6;text-shadow:0 2px 10px rgba(0,0,0,.9)}"
js_items=[]
for i,(a,b,t) in enumerate(S):
    hp=f"{OUT}/sub{i}.html"
    open(hp,"w").write(f"<html><head><meta charset=utf-8><style>{SUBCSS}html,body{{background:transparent}}</style></head><body><div id=c style='width:{W}px;height:300px;position:relative'><div class=s>{t}</div></div></body></html>")
    js_items.append((hp,f"{OUT}/sub{i}.png"))
js="const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:%d,height:300}});for(const [h,o] of %s){await p.goto('file://'+h);await p.waitForTimeout(150);await (await p.$('#c')).screenshot({path:o,omitBackground:true})}await b.close()})()"%(W,str([list(x) for x in js_items]))
subprocess.run(["node","-e",js],check=True)
overlay_png("""
 <div class=box style="top:150px"><div class=lab>вера в предопределение</div><div class=orn></div>
 <div class=ar style="font-size:46px">إِنَّا كُلَّ شَيْءٍ خَلَقْنَاهُ بِقَدَرٍ</div>
 <div class=q>«Воистину, Мы сотворили всё по предопределению»</div><div class=src>Сура «Аль-Камар», 54:49</div></div>""", f"{OUT}/qd_ov.png")
ins=["-i",f"{I}/v1.mp4","-loop","1","-i",f"{OUT}/qd_ov.png"]
f=(f"[0:v]trim=0:{END},setpts=PTS-STARTPTS,crop=616:470:52:405,fps=30,split[a][b];"
   f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:3,eq=brightness=-0.22:saturation=0.8,curves=all=0/0 1/0.45[bg];"
   f"[b]delogo=x=264:y=421:w=92:h=20,scale=960:-2,pad=iw+6:ih+6:3:3:color=0xD9B77A[win];"
   f"[bg][win]overlay=(W-w)/2:640,colorbalance=rs=0.04:bs=-0.04,vignette=PI/5[g];[g][1:v]overlay=0:0[x0]")
last="x0"
for i,(a,b,t) in enumerate(S):
    ins+=["-loop","1","-i",f"{OUT}/sub{i}.png"]
    f+=f";[{i+2}:v]format=rgba,fade=t=in:st={a}:d=0.15:alpha=1[s{i}];[{last}][s{i}]overlay=0:1420:enable='between(t,{a},{b})':shortest=1[x{i+1}]"
    last=f"x{i+1}"
f+=f";[{last}]format=yuv420p[v];[0:a]atrim=0:{END},asetpts=PTS-STARTPTS,afade=t=out:st={END-0.5}:d=0.5[au]"
subprocess.run(["ffmpeg","-v","error",*ins,"-filter_complex",f,"-map","[v]","-map","[au]","-t",str(END),"-c:v","libx264","-crf","20","-preset","medium",
  "-c:a","aac","-b:a","160k","-movflags","+faststart","-y",f"{OUT}/11_qadar.mp4"],check=True)
print("ok")
