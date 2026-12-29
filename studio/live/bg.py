import subprocess,os,shutil
from concurrent.futures import ThreadPoolExecutor
A='../../assets/fragments/';S,W,G=A+'clip8_nightstorm.mp4',A+'clip10_seabench.mp4',A+'clip2.mp4'
D='eq=contrast=1.18:brightness=-.10:saturation=.75,colorbalance=bs=.06:rs=-.03';N='eq=contrast=1.12:brightness=.03:saturation=1.2:gamma=1.3';O='eq=contrast=1.1:brightness=-.05:saturation=1.1'
# начало, файл, с какой секунды, скорость, x кропа, цвет
SH=[(0,S,44.95,1,560,N),(2.7,W,3.2,1,840,D),(5.4,S,12.5,1,480,N),(8.0,W,8.5,1,20,D),(10.6,S,27.6,1,540,N),(13.6,S,69.0,1,520,N),(16.75,S,20.4,1,500,N),(21.85,S,44.45,.8,560,N),(27.2,W,0,1,850,D),(31.35,G,0,.45,60,O),(35.05,W,4.2,.9,30,D),(41.65,W,13,.9,840,D),(47.45,G,2.6,.55,330,O)]
T=60.6;os.makedirs('bg',exist_ok=True)
pass
def go(i):
    a,f,s,v,x,c=SH[i];b=SH[i+1][0] if i+1<len(SH) else T;n0,n1=round(a*30),round(b*30);h=414 if f==G else 720;w=round(h*9/16/2)*2
    mi=',minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc' if v<.7 else ',fps=30'
    subprocess.run(['ffmpeg','-v','error','-y','-ss',str(s),'-i',f,'-an','-vf',f'crop={w}:{h}:{x}:0,setpts=(PTS-STARTPTS)/{v}{mi},hqdn3d=2:2:4:4,scale=1080:1920:flags=lanczos,unsharp=5:5:.6,{c}','-frames:v',str(n1-n0),'-start_number',str(n0),'-q:v','3','bg/%05d.jpg'],check=True)
    return i,n1-n0,sum(os.path.exists(f'bg/{k:05d}.jpg') for k in range(n0,n1))
if __name__=='__main__':
    with ThreadPoolExecutor(3) as p:
        for r in p.map(go,[i for i in range(len(SH)) ]):print(r)
