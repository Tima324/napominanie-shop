const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
(async()=>{const dir=process.argv[2];const b=await chromium.launch();const p=await b.newPage({viewport:{width:1080,height:1080}});
for(const f of fs.readdirSync(dir+'/html').filter(f=>f.endsWith('.html'))){await p.goto('file://'+path.resolve(dir,'html',f));await p.waitForTimeout(200);
await p.screenshot({path:path.resolve(dir,f.replace('.html','.jpg')),type:'jpeg',quality:90});}
await b.close();})();
