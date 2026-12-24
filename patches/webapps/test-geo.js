// the page's half with a fake Chromium: best answer within the time, errors, no answer without the permission
const fs=require('fs'),vm=require('vm');class G{getCurrentPosition(a,b){setTimeout(()=>b({code:denied?1:3,message:'x'}),1)}}let denied=false,L={},sent=[];
const doc={addEventListener:(n,f)=>L[n]=f,dispatchEvent:e=>sent.push(JSON.parse(e.detail))};class N{};const nav=new N;nav.geolocation=new G;
const w={};Object.assign(w,{window:w,Geolocation:G,Navigator:N,navigator:nav,document:doc,CustomEvent:class{constructor(n,o){this.detail=o.detail}},setTimeout,clearTimeout,performance,JSON,Object,Map,TypeError});
vm.runInNewContext(fs.readFileSync(process.argv[2],'utf8'),w);const A=require('assert'),s=ms=>new Promise(r=>setTimeout(r,ms)),say=(a)=>L['op6t-geo']({detail:JSON.stringify({coords:{latitude:1,longitude:2,accuracy:a},timestamp:1})});
(async()=>{let got=[];nav.geolocation.getCurrentPosition(p=>got.push(p.coords.accuracy),null,{enableHighAccuracy:true});await s(10);say(240);await s(50);A.deepEqual(got,[]);say(12);A.deepEqual(got,[12]);A.equal(sent.at(-1).on,false);
got=[];nav.geolocation.getCurrentPosition(p=>got.push(p.coords.accuracy),null,{enableHighAccuracy:true});await s(10);say(240);await s(6100);A.deepEqual(got,[240]);
got=[];nav.geolocation.getCurrentPosition(p=>got.push(p.coords.accuracy));await s(10);say(240);A.deepEqual(got,[240]);
got=[];const id=nav.geolocation.watchPosition(p=>got.push(p.coords.accuracy));await s(10);say(240);say(9);nav.geolocation.clearWatch(id);say(5);A.deepEqual(got,[240,9]);
denied=true;const n=sent.length;nav.geolocation.getCurrentPosition(()=>A.fail(),e=>got=e.code);await s(10);A.equal(got,1);A.ok(!sent.slice(n).some(x=>x.on));console.log('ok')})()
