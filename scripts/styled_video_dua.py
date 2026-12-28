import subprocess, sys
sys.argv=['x','none']
exec(open('make.py').read().split("which = sys.argv")[0])
I="/tmp/claude-0/s/858120509165/scratchpad/in5"
S=[(0.0,3.7,"О Аллах, изменяющий сердца,"),(3.9,7.2,"укрепи наши сердца в Твоей религии."),
(7.3,16.4,"О Аллах, очисти наши сердца от лицемерия,"),(16.8,20.8,"и дела наши — от показухи,"),
(20.9,24.0,"и языки наши — от лжи,"),(24.1,26.9,"и глаза наши — от вероломного взгляда,"),
(27.0,33.0,"ибо Ты знаешь вероломство взглядов и то, что скрывают груди.<div style='font-family:Mont;font-weight:400;font-size:24px;color:#d9b77a;margin-top:12px'>Сура «Гафир», 40:19</div>")]
END=33.0
SUBCSS=CSS+".s{position:absolute;left:70px;right:70px;top:0;text-align:center;font-family:Corm;font-weight:700;font-size:58px;line-height:1.2;color:#f6ead6;text-shadow:0 2px 14px rgba(0,0,0,.95)}"
items=[]
for i,(a,b,t) in enumerate(S):
    hp=f"{OUT}/du{i}.html"
    open(hp,"w").write(f"<html><head><meta charset=utf-8><style>{SUBCSS}html,body{{background:transparent}}</style></head><body><div id=c style='width:{W}px;height:330px;position:relative'><div class=s>{t}</div></div></body></html>")
    items.append([hp,f"{OUT}/du{i}.png"])
js="const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:%d,height:330}});for(const [h,o] of %s){await p.goto('file://'+h);await p.waitForTimeout(150);await (await p.$('#c')).screenshot({path:o,omitBackground:true})}await b.close()})()"%(W,str(items))
subprocess.run(["node","-e",js],check=True)
overlay_png("""
 <div class=box style="top:170px"><div class=lab>мольба</div><div class=orn></div>
 <div class=ar style="font-size:52px">يَا مُقَلِّبَ الْقُلُوبِ ثَبِّتْ قُلُوبَنَا عَلَى دِينِكَ</div></div>""", f"{OUT}/du_ov.png")
ins=["-i",f"{I}/a.mp4","-loop","1","-i",f"{OUT}/du_ov.png"]
f=(f"[0:v]trim=0:{END},setpts=PTS-STARTPTS,fps=30,split[a][b];"
   f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:3,eq=brightness=-0.08:saturation=0.9,curves=all=0/0 1/0.75[bg];"
   f"[b]crop=480:345:0:0,scale=960:-2,eq=contrast=1.04,pad=iw+6:ih+6:3:3:color=0xD9B77A[win];"
   f"[bg][win]overlay=(W-w)/2:470,colorbalance=rs=0.04:bs=-0.04,vignette=PI/5[g];[g][1:v]overlay=0:0[x0]")
last="x0"
for i,(a,b,t) in enumerate(S):
    ins+=["-loop","1","-i",f"{OUT}/du{i}.png"]
    f+=f";[{i+2}:v]format=rgba,fade=t=in:st={a}:d=0.2:alpha=1[s{i}];[{last}][s{i}]overlay=0:1250:enable='between(t,{a},{b})':shortest=1[x{i+1}]"
    last=f"x{i+1}"
f+=f";[{last}]format=yuv420p[v];[0:a]atrim=0:{END},afade=t=out:st={END-0.8}:d=0.8[au]"
subprocess.run(["ffmpeg","-v","error",*ins,"-filter_complex",f,"-map","[v]","-map","[au]","-t",str(END),"-c:v","libx264","-crf","20","-preset","medium",
  "-c:a","aac","-b:a","160k","-movflags","+faststart","-y",f"{OUT}/13_dua.mp4"],check=True)
print("ok")
