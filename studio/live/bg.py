import subprocess,os,sys
from concurrent.futures import ThreadPoolExecutor
A='/home/user/tima324/napominanie-shop/assets/fragments/';C,S,L,R=A+'clip6_campfire.mp4',A+'clip8_nightstorm.mp4',A+'clip7_rainlamps.mp4',A+'clip1.mp4'
Z='eq=contrast=1.12:brightness=.02:saturation=1.2:gamma=1.15';N='eq=contrast=1.12:brightness=.03:saturation=1.2:gamma=1.3';D='eq=contrast=1.1:brightness=-.12:saturation=.85';E='eq=contrast=1.1:brightness=-.02:saturation=1.05'
# начало, файл, секунда, скорость, кроп w:h:x:y, цвет
H,G,B,FL,LM=A+'clip9_cavebeach.mp4',A+'clip2.mp4',A+'clip3.mp4',A+'clip4.mp4',A+'clip5.mp4'
BN=A+'clip10_seabench.mp4';SEA=A+'clip11_seatable.mp4'
V=dict(rd=(16.8,[(0,SEA,.4,.75,'330:586:20:0',D),(3.6,B,1,1,'232:414:20:0',Z),(7.05,G,2,.8,'232:414:60:0',D),(9.62,FL,5,.8,'222:396:240:0',D),(13.3,B,5,.8,'232:414:200:0',Z)]),
ya=(32.0,[(0,S,27.6,1,'405:720:540:0',N),(2.7,SEA,.3,.8,'330:586:200:0',D),(5.5,BN,30,1,'405:720:430:0',E),(8.2,S,20.4,1,'405:720:480:0',N),(11.0,C,0,.9,'600:1066:0:214',Z),(15.0,S,44,1,'405:720:0:0',N),(20.25,C,6,.9,'428:760:20:500',Z),(24.75,H,2,.9,'320:568:60:240',E),(28.1,G,3.5,.8,'232:414:330:0',E)]))
def go(q):
    v,i=q;T,SH=V[v];a,f,s,sp,cr,c=SH[i];b=SH[i+1][0] if i+1<len(SH) else T;n0,n1=round(a*30),round(b*30)
    subprocess.run(['ffmpeg','-v','error','-y','-ss',str(s),'-i',f,'-an','-vf',f'crop={cr},setpts=(PTS-STARTPTS)/{sp},fps=30,hqdn3d=2:2:4:4,scale=1080:1920:flags=lanczos,unsharp=5:5:.6,{c}','-frames:v',str(n1-n0),'-start_number',str(n0),'-q:v','3',f'bg_{v}/%05d.jpg'],check=True)
    return v,i,n1-n0,sum(os.path.exists(f'bg_{v}/{k:05d}.jpg') for k in range(n0,n1))
for v in V:os.makedirs('bg_'+v,exist_ok=True)
with ThreadPoolExecutor(4) as p:
    for r in p.map(go,[(v,i) for v in V for i in range(len(V[v][1]))]):print(r,'' if r[2]==r[3] else 'НЕ ХВАТАЕТ')
