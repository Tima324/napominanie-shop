import subprocess,os,sys
from concurrent.futures import ThreadPoolExecutor
A='/home/user/tima324/napominanie-shop/assets/fragments/';C,S,L,R=A+'clip6_campfire.mp4',A+'clip8_nightstorm.mp4',A+'clip7_rainlamps.mp4',A+'clip1.mp4'
Z='eq=contrast=1.12:brightness=.02:saturation=1.2:gamma=1.15';N='eq=contrast=1.12:brightness=.03:saturation=1.2:gamma=1.3';D='eq=contrast=1.1:brightness=-.12:saturation=.85';E='eq=contrast=1.1:brightness=-.02:saturation=1.05'
# начало, файл, секунда, скорость, кроп w:h:x:y, цвет
H,G,B,FL,LM=A+'clip9_cavebeach.mp4',A+'clip2.mp4',A+'clip3.mp4',A+'clip4.mp4',A+'clip5.mp4'
BN=A+'clip10_seabench.mp4';SEA='/root/.claude/uploads/97b721a1-4511-5447-82df-53661a17ecbd/b67e4456-4347523808737554873.mp4'
K=lambda n:A+n+'.mp4'
Y='eq=contrast=1.08:brightness=-.01:saturation=1.1';W='eq=contrast=1.08:brightness=.02:saturation=1.05:gamma=1.15'
V=dict(rd=(15.4,[(0,K('clip26_lilac_fog'),.3,.8,'232:414:330:0',Y),(2.5,K('clip28_pink_bush'),5,.7,'222:396:180:0',Y),(6.55,K('clip25_petals_water'),.5,.8,'232:414:200:0',W),(10.3,K('clip26_lilac_fog'),12.3,.85,'232:414:300:0',Y)]),
ya=(34.3,[(0,K('clip23_foggy_lake'),1,.8,'720:1280:0:0',W),(2.7,K('clip14_rain_leaves'),2,.8,'720:1280:0:0',Y),(5.5,K('clip19_night_bench'),2,.8,'720:1280:0:0',W),(8.3,K('clip32_sea_sunset'),2,.7,'232:414:460:0',W),(12.9,K('clip29_gulls_storm'),1,.7,'232:414:250:0',Y),(17.15,K('clip14_rain_leaves'),14,.7,'720:1280:0:0',Y),(21.5,K('clip32_sea_sunset'),16,.7,'232:414:430:0',W),(26.9,K('clip20_mountain_stream'),1,.8,'720:1280:0:0',W),(30.3,K('clip12_forest_stream'),2,.8,'720:1280:0:0',W)]))
def go(q):
    v,i=q;T,SH=V[v];a,f,s,sp,cr,c=SH[i];b=SH[i+1][0] if i+1<len(SH) else T;n0,n1=round(a*30),round(b*30)
    subprocess.run(['ffmpeg','-v','error','-y','-ss',str(s),'-i',f,'-an','-vf',f'crop={cr},setpts=(PTS-STARTPTS)/{sp},fps=30,hqdn3d=2:2:4:4,scale=1080:1920:flags=lanczos,unsharp=5:5:.6,{c}','-frames:v',str(n1-n0),'-start_number',str(n0),'-q:v','3',f'bg_{v}/%05d.jpg'],check=True)
    return v,i,n1-n0,sum(os.path.exists(f'bg_{v}/{k:05d}.jpg') for k in range(n0,n1))
for v in V:os.makedirs('bg_'+v,exist_ok=True)
with ThreadPoolExecutor(4) as p:
    for r in p.map(go,[(v,i) for v in V for i in range(len(V[v][1]))]):print(r,'' if r[2]==r[3] else 'НЕ ХВАТАЕТ')
