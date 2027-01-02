import soundfile as sf,numpy as np,subprocess
sr=44100;act=lambda z:np.sqrt((z[np.abs(z).max(1)>.02]**2).mean());ref,_=sf.read('../m27/i.wav')
def env(z,a,b):
    t=np.arange(len(z))/sr;d=len(z)/sr;return z*(np.sin(np.clip(t/a,0,1)*np.clip((d-t)/b,0,1)*np.pi/2)**2)[:,None]
def rec(src,st,e):
    subprocess.run(f'ffmpeg -loglevel error -y -ss {st} -t {e} -i {src} -ar {sr} -ac 2 q3.wav',shell=True,check=True);y,_=sf.read('q3.wav');y*=act(ref)/act(y);f=int(.03*sr);g=int(.18*sr);y[:f]*=np.linspace(0,1,f)[:,None];y[-g:]*=np.linspace(1,0,g)[:,None];return y
y=rec('ys025.mp3',988.92,14.25);o=np.zeros((int(15.4*sr),2));o[int(.1*sr):int(.1*sr)+len(y)]=y;sf.write('c_rd.wav',o,sr,subtype='FLOAT')
Q,e,T=8.3,18.6,34.3;y=rec('ys021.mp3',1100.78,e);o=np.zeros((int(T*sr),2));i=int(Q*sr);o[i:i+len(y)]+=y
h,_=sf.read('nm.wav');h=h*10**(-23/20)/np.sqrt((h[sr:14*sr]**2).mean())
z=env(h[int(.75*sr):int((.75+Q-.35)*sr)].copy(),.1,1.6);o[:len(z)]+=z;i=int((Q+e+.1)*sr);z=env(h[int(28.95*sr):int(28.95*sr)+len(o)-i].copy(),.4,2.2);o[i:i+len(z)]+=z;sf.write('c_ya.wav',o,sr,subtype='FLOAT')
def db(z):return ' '.join(f'{20*np.log10(np.sqrt((z[k:k+sr//10]**2).mean())+1e-6):.0f}' for k in range(0,len(z),sr//10))
r=sf.read('c_rd.wav')[0];print('rd',db(r[:sr]),'|',db(r[int(13.8*sr):]));y=sf.read('c_ya.wav')[0];print('ya',db(y[int(7.6*sr):int(8.9*sr)]),'|',db(y[int(26.2*sr):int(27.8*sr)]))
