import soundfile as sf,numpy as np,subprocess
sr=44100;act=lambda z:np.sqrt((z[np.abs(z).max(1)>.02]**2).mean());ref,_=sf.read('../m27/i.wav')
def env(z,a,b):
    t=np.arange(len(z))/sr;d=len(z)/sr;return z*(np.sin(np.clip(t/a,0,1)*np.clip((d-t)/b,0,1)*np.pi/2)**2)[:,None]
def rec(src,st,e):
    subprocess.run(f'ffmpeg -loglevel error -y -ss {st} -t {e} -i {src} -ar {sr} -ac 2 q3.wav',shell=True,check=True);y,_=sf.read('q3.wav');y*=act(ref)/act(y);f=int(.03*sr);g=int(.18*sr);y[:f]*=np.linspace(0,1,f)[:,None];y[-g:]*=np.linspace(1,0,g)[:,None];return y
Q,e,T=13.4,35.5,57.6;y=rec('ys020.mp3',72.78,e);o=np.zeros((int(T*sr),2));i=int(Q*sr);o[i:i+len(y)]+=y
subprocess.run(f'ffmpeg -v error -y -i ../../posts/nasheeds/100.m4a -ar {sr} -ac 2 nm.wav',shell=True,check=True);h,_=sf.read('nm.wav');h=h*10**(-23/20)/np.sqrt((h[sr:14*sr]**2).mean())
z=env(h[int(.75*sr):int((.75+Q-.35)*sr)].copy(),.1,1.6);o[:len(z)]+=z;i=int((Q+e+.3)*sr);z=env(h[int(28.95*sr):int(28.95*sr)+len(o)-i].copy(),.4,2.2);o[i:i+len(z)]+=z;sf.write('c_mu.wav',o,sr,subtype='FLOAT')
y=rec('ys042.mp3',533.72,12.4);o=np.zeros((int(13.6*sr),2));o[int(.1*sr):int(.1*sr)+len(y)]=y;sf.write('c_sh.wav',o,sr,subtype='FLOAT');print('ok')
