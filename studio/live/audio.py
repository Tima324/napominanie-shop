import soundfile as sf,numpy as np
sr=44100;c,_=sf.read('c_nu100.wav');q0,Q,e,T=16.0,13.6,41.35,60.6;o=np.zeros((int(T*sr),2));n=int(e*sr);o[int(Q*sr):int(Q*sr)+n]=c[int(q0*sr):int(q0*sr)+n]
import subprocess
subprocess.run(f'ffmpeg -v error -y -i ../../posts/nasheeds/100.m4a -ar {sr} -ac 2 nm.wav',shell=True,check=True);h,_=sf.read('nm.wav');h=h*10**(-23/20)/np.sqrt((h[int(19.55*sr):int(34*sr)]**2).mean())
def env(z,a,b):
    t=np.arange(len(z))/sr;d=len(z)/sr;return z*(np.sin(np.clip(t/a,0,1)*np.clip((d-t)/b,0,1)*np.pi/2)**2)[:,None]
z=env(h[int(19.55*sr):int((19.55+Q-.35)*sr)].copy(),.12,1.6);o[:len(z)]+=z;i=int((Q+e+.3)*sr);z=env(h[int(43.05*sr):int(43.05*sr)+len(o)-i].copy(),.4,2.0);o[i:i+len(z)]+=z;sf.write('c.wav',o,sr,subtype='FLOAT');print(abs(o).max())
