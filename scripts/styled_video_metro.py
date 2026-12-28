import subprocess, sys
sys.argv=['x','none']
exec(open('make.py').read().split("which = sys.argv")[0])
I="/tmp/claude-0/s/858120509165/scratchpad/in4"
S=[(0.0,1.55,"Да, тяжело… да, тяжело,"),(1.6,3.2,"но это <span style='color:#ecd29b'>ваше</span> испытание."),
(3.36,5.35,"Вы не проходите чужие испытания,"),(5.42,7.9,"и ваши испытания тоже никто проходить не будет."),
(8.48,11.4,"Всё, что должно было произойти, — <span style='color:#ecd29b'>произошло</span>."),
(11.96,13.8,"<span style='color:#ecd29b'>Альхамдулиллях</span> —<br>хвала Аллаху в любом положении")]
END=13.8
SUBCSS=CSS+".s{position:absolute;left:70px;right:70px;top:0;text-align:center;font-family:Corm;font-weight:700;font-size:62px;line-height:1.2;color:#f6ead6;text-shadow:0 2px 14px rgba(0,0,0,.95)}"
items=[]
for i,(a,b,t) in enumerate(S):
    hp=f"{OUT}/ms{i}.html"
    open(hp,"w").write(f"<html><head><meta charset=utf-8><style>{SUBCSS}html,body{{background:transparent}}</style></head><body><div id=c style='width:{W}px;height:300px;position:relative'><div class=s>{t}</div></div></body></html>")
    items.append([hp,f"{OUT}/ms{i}.png"])
js="const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:%d,height:300}});for(const [h,o] of %s){await p.goto('file://'+h);await p.waitForTimeout(150);await (await p.$('#c')).screenshot({path:o,omitBackground:true})}await b.close()})()"%(W,str(items))
subprocess.run(["node","-e",js],check=True)
overlay_png("""
 <div class=box style="top:200px"><div class=ar style="font-size:50px">لَا يُكَلِّفُ اللَّهُ نَفْسًا إِلَّا وُسْعَهَا</div><div class=orn></div>
 <div class=q>«Аллах не возлагает на душу сверх её возможностей»</div><div class=src>Сура «Аль-Бакара», 2:286</div></div>""", f"{OUT}/mt_ov.png")
ins=["-i",f"{I}/b.mp4","-i",f"{I}/a.mp4","-loop","1","-i",f"{OUT}/mt_ov.png"]
f=(f"[0:v]scale={W}:{H},setsar=1,fps=30,split[p][q];[q]reverse[r];[p][r]concat=n=2:v=1,trim=0:{END},setpts=PTS-STARTPTS,"
   f"eq=contrast=1.05:saturation=0.95,colorbalance=rs=0.05:bs=-0.05,vignette=PI/4,drawbox=x=0:y=0:w={W}:h={H}:color=0x140508@0.35:t=fill[g];"
   f"[g][2:v]overlay=0:0[x0]")
last="x0"
for i,(a,b,t) in enumerate(S):
    ins+=["-loop","1","-i",f"{OUT}/ms{i}.png"]
    f+=f";[{i+3}:v]format=rgba,fade=t=in:st={a}:d=0.15:alpha=1[s{i}];[{last}][s{i}]overlay=0:1250:enable='between(t,{a},{b})':shortest=1[x{i+1}]"
    last=f"x{i+1}"
f+=f";[{last}]format=yuv420p[v];[1:a]atrim=0:{END},afade=t=out:st={END-0.4}:d=0.4[au]"
subprocess.run(["ffmpeg","-v","error",*ins,"-filter_complex",f,"-map","[v]","-map","[au]","-t",str(END),"-c:v","libx264","-crf","20","-preset","medium",
  "-c:a","aac","-b:a","160k","-movflags","+faststart","-y",f"{OUT}/12_ispytanie.mp4"],check=True)
print("ok")
