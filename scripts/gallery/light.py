import json, numpy as np
from PIL import Image
spec=json.load(open('spec_all.json'))
out={}
for c in spec:
    for k in c['goods'][:4]:
        a=np.asarray(Image.open(f'cut/{k}.png').convert('RGBA')).astype(float)
        m=a[...,3]>128
        if m.sum()==0: continue
        rgb=a[...,:3][m]; L=rgb@[.299,.587,.114]
        sat=rgb.max(1)-rgb.min(1)
        out[k]=round(float(((L>195)&(sat<45)).mean()),3)
json.dump(out,open('light.json','w'))
v=sorted(out.items(),key=lambda x:-x[1]);print(len(v));print(v[:60])
print(sum(1 for k,x in v if x>.35))
