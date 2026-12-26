import soundfile as sf,numpy as np,subprocess
sr=44100
act=lambda z:np.sqrt((z[np.abs(z).max(1)>.02]**2).mean())
h,_=sf.read('hum2.wav');h=h[int(1.7*sr):];h*=10**(-24/20)/np.sqrt((h[:30*sr]**2).mean())
def env(z,a,b):
    t=np.arange(len(z))/sr;d=len(z)/sr;return z*(np.sin(np.clip(t/a,0,1)*np.clip((d-t)/b,0,1)*np.pi/2)**2)[:,None]
for v,src,st,e,Q,base in(('id','yd',803.5,25.9,22.5,'b4'),('il','lh',806.4,30.35,22.5,'b4'),('yd','yd',1061.6,39.1,27,'b2'),('yl','lh',1063.85,35.45,27,'b2')):
    subprocess.run(f'ffmpeg -loglevel error -y -ss {st} -t {e} -i ../m29/{src}.mp3 -ar {sr} -ac 2 q.wav',shell=True,check=True);y,_=sf.read('q.wav')
    ref,_=sf.read('i.wav' if base=='b4' else 'y.wav');y*=act(ref)/act(y);f=int(.03*sr);g=int(.18*sr);y[:f]*=np.linspace(0,1,f)[:,None];y[-g:]*=np.linspace(1,0,g)[:,None]
    b,_=sf.read(base+'.wav');T=Q+e+7.1 if 0 else Q+e+6.97;o=np.zeros((int(T*sr),2));q=int((Q-.05)*sr);o[:q]=b[:q]
    i=int(Q*sr);o[i:i+len(y)]+=y;i=int((Q+e+.45)*sr);z=env(h[24*sr:24*sr+len(o)-i].copy(),.9,2.4);o[i:i+len(z)]+=z;sf.write(f'c_{v}.wav',o,sr,subtype='FLOAT');print(v,round(T,2),round(T*30),abs(o).max())
