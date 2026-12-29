const {chromium}=require('playwright');const S='/tmp/claude-0/s/858120509165/scratchpad/build';
(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1080,height:1080}});
for(const n of require(S+'/notes.json')){await p.goto('file://'+S+'/'+n+'.html');await p.waitForTimeout(500);await p.screenshot({path:n+'.jpg',type:'jpeg',quality:93});}
await b.close();})();
