import subprocess,os,sys
from concurrent.futures import ThreadPoolExecutor
A='../../assets/fragments/';C,S,L,R=A+'clip6_campfire.mp4',A+'clip8_nightstorm.mp4',A+'clip7_rainlamps.mp4',A+'clip1.mp4'
Z='eq=contrast=1.12:brightness=.02:saturation=1.2:gamma=1.15';N='eq=contrast=1.12:brightness=.03:saturation=1.2:gamma=1.3';D='eq=contrast=1.1:brightness=-.12:saturation=.85';E='eq=contrast=1.1:brightness=-.02:saturation=1.05'
# начало, файл, секунда, скорость, кроп w:h:x:y, цвет
V=dict(mu=(57.6,[(0,C,0,1,'428:760:20:500',Z),(2.7,S,5,1,'405:720:0:0',N),(5.3,C,3,1,'600:1066:0:214',Z),(8.1,C,6,1,'306:544:70:690',Z),(10.6,S,27.6,1,'405:720:540:0',N),(13.4,C,0,.7,'600:1066:0:214',Z),(20.2,S,44.9,1,'405:720:540:0',N),(24,C,5,.7,'428:760:20:500',Z),(30.4,S,20.4,1,'405:720:480:0',N),(35.1,C,9,.6,'600:1066:0:214',Z),(43.1,C,1,.7,'428:760:20:500',Z),(48.95,C,5,.95,'600:1066:0:214',Z)]),
sh=(13.6,[(0,R,8,1,'430:764:240:20',E),(3.2,L,0,1,'720:1280:0:0',D),(5.6,L,4,1,'560:996:160:0',D),(8.05,R,1.5,1,'400:710:290:10',E)]))
def go(q):
    v,i=q;T,SH=V[v];a,f,s,sp,cr,c=SH[i];b=SH[i+1][0] if i+1<len(SH) else T;n0,n1=round(a*30),round(b*30)
    subprocess.run(['ffmpeg','-v','error','-y','-ss',str(s),'-i',f,'-an','-vf',f'crop={cr},setpts=(PTS-STARTPTS)/{sp},fps=30,hqdn3d=2:2:4:4,scale=1080:1920:flags=lanczos,unsharp=5:5:.6,{c}','-frames:v',str(n1-n0),'-start_number',str(n0),'-q:v','3',f'bg_{v}/%05d.jpg'],check=True)
    return v,i,n1-n0,sum(os.path.exists(f'bg_{v}/{k:05d}.jpg') for k in range(n0,n1))
for v in V:os.makedirs('bg_'+v,exist_ok=True)
with ThreadPoolExecutor(4) as p:
    for r in p.map(go,[(v,i) for v in V for i in range(len(V[v][1]))]):print(r,'' if r[2]==r[3] else 'НЕ ХВАТАЕТ')
