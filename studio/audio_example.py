import soundfile as sf,numpy as np,subprocess
sr=44100;act=lambda z:np.sqrt((z[np.abs(z).max(1)>.02]**2).mean())
ref,_=sf.read('i.wav');h,_=sf.read('hum2.wav');h=h[int(1.7*sr):];h*=10**(-24/20)/np.sqrt((h[:30*sr]**2).mean())
def env(z,a,b):
    t=np.arange(len(z))/sr;d=len(z)/sr;return z*(np.sin(np.clip(t/a,0,1)*np.clip((d-t)/b,0,1)*np.pi/2)**2)[:,None]
def rec(src,st,e):
    subprocess.run(f'ffmpeg -loglevel error -y -ss {st} -t {e} -i ../m30/{src} -ar {sr} -ac 2 q3.wav',shell=True,check=True);y,_=sf.read('q3.wav');y*=act(ref)/act(y);f=int(.03*sr);g=int(.18*sr);y[:f]*=np.linspace(0,1,f)[:,None];y[-g:]*=np.linspace(1,0,g)[:,None];return y
Q,e=15.5,36.72;y=rec('ys26.mp3',490.5,e);T=59.2;o=np.zeros((int(T*sr),2));z=env(h[:int((Q-.35)*sr)].copy(),.35,1.6);o[:len(z)]+=z;i=int(Q*sr);o[i:i+len(y)]+=y
i=int((Q+e+.45)*sr);z=env(h[24*sr:24*sr+len(o)-i].copy(),.9,2.4);o[i:i+len(z)]+=z;sf.write('c_mu.wav',o,sr,subtype='FLOAT');print('mu',T,abs(o).max())
y=rec('lh93.mp3',.0,15.6);o=np.zeros((int(17.6*sr),2));o[int(.1*sr):int(.1*sr)+len(y)]=y;sf.write('c_du.wav',o,sr,subtype='FLOAT');print('du',abs(o).max())
