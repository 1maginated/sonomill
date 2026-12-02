// Renders the site's dashboard screenshot.  the real dashboard UI with invented demo data (no owner data), as a public Admin-tab user would see it.
const {chromium}=require('playwright');const fs=require('fs');
const HID=new Set(["review","agent","camera","immich","laptop","laptop_power","git_sync","overview","next","design_lab","model_bench","covers_rect","covers_redo","covers_v7","inset_rest"]);
const now=Math.floor(Date.now()/1000);
const day=i=>new Date((now-86400*(13-i))*1000).toISOString().slice(0,10);
const plays=[22,31,18,40,36,27,44,52,29,33,47,38,41,24];
const feed={t:now,age:0,ms:31,refreshing:false,
 health:{state:"ok",bad:0,warn:0,sentence:"",tiers:{},tooling:0},
 badges:{tasks:0,stuck:0,events:0,navidrome:"ok",server:"ok"},
 services:[["Navidrome",4533,7],["Listener page",4541,4],["Scheduler",null,null],["AudioMuse-AI",8010,12]].map(([n,p,ms])=>({name:n,port:p,state:"up",tone:"ok",ms,path:null,source:"serverhealth"})),
 tasks:[{title:"Playlist sync",state:"running",age:40,link:"#/system/jobs",pct:62,done:5,total:8},{title:"Covers",state:"waiting",age:300,link:"#/system/jobs"}],
 events:[],journal:[],quick:[],panels:{},metric_conflicts:[],
 metrics:Object.fromEntries(Object.entries({nav_up:true,nav_ms:7,starts_24h:41,uptime_s:6*86400+3*3600,cpu_pct:9,ram_pct:34,temp_max_c:48,cpu_package_w:14,
   containers:{up:3,total:3,docker_ok:true},disks:{"Music":{free_gb:812},"System":{free_gb:96}},disk_low_gb:{},immich_up:null,
   safety_checks:[{key:"stability",name:"Hardware stability",level:"ok",text:"No unclean stops in the last 7 days"},
     {key:"feed:nd-backup",name:"Music database backup",level:"ok",text:"Newest Navidrome backup is 9 h old"},
     {key:"feed:cloud-backup",name:"Sonomill backup",level:"ok",text:"restic snapshot 6 h ago, 0 errors"},
     {key:"feed:tasks",name:"Scheduled tasks",level:"ok",text:"12 jobs, all last results fine"},
     {key:"feed:poller",name:"Plays recorded",level:"ok",text:"Navidrome plugin: last song start 3 min ago"}],
   scheduled_tasks:[{name:"Playlist sync",state:"Running",last:"40 s ago",next:"in 8 min"},{name:"Covers",state:"Ready",last:"5 min ago",next:"in 25 min"}]}).map(([k,v])=>[k,{value:v,owner:"demo"}]))};
const P={
 listening_now:{now:{title:"Low Tide",artist:"Mara Vell",state:"playing"}},
 listening:{last7:plays.slice(-7).reduce((a,b)=>a+b),skip_rate:.13,skipped:58,starts:446,never_played:388,songs:2214,distinct:271,days:plays.map((n,i)=>[day(i),n,0])},
 pipeline:{library:2214,verdicts:2214,current:2190,artist_tiers:{verified:1964},evidence_songs:2214,rg_measured:2201},
 covers:{made:2041,to_outpaint:31},
 review:null};
const hist=()=>{const L=[],c=[],r=[];for(let i=0;i<300;i++){L.push(now-86400+i*288);c.push(+(6+4*Math.sin(i/9)+Math.random()*5+(i%60<4?25:0)).toFixed(1));r.push(+(33+2*Math.sin(i/30)).toFixed(1))}return {range:"24h",bucket_s:288,rows:2,labels:L,series:{cpu:c,ram_pct:r}}};
// Usage: start the dashboard (DASH_PORT=4599 python dashboard/server.py), then: node dashboard.cjs light out.png
(async()=>{
 const theme=process.argv[2]||'light',out=process.argv[3]||'dashboard-today.png';
 const panels=(await (await fetch('http://127.0.0.1:4599/api/panels')).json()).filter(p=>!HID.has(p.id));
 const b=await chromium.launch();const ctx=await b.newContext({viewport:{width:1440,height:900},colorScheme:theme,deviceScaleFactor:1.25});
 await ctx.route('**/api/**',async r=>{const u=new URL(r.request().url());const p=u.pathname;let body=null;
  if(p==='/api/info')body={local:false,global:[],viewer:"admin",bound:["127.0.0.1"],version:"ui-phase1"};
  else if(p==='/api/panels')body=panels;
  else if(p==='/api/feed')body=feed;
  else if(p.startsWith('/api/history'))body=hist();
  else if(p.startsWith('/api/panel/')){const id=p.slice(11);body={status:"ok",summary:"",blocks:[],alerts:[],folders:[],id,title:id,ttl:60,updated:now,ms:1,data:P[id]||null}}
  else body={};
  await r.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)})});
 const pg=await ctx.newPage();await pg.goto('http://127.0.0.1:4599/#/today');await pg.waitForTimeout(3500);
 await pg.addStyleTag({content:'a.sub-line[href="#/photos"],.side a[href="#/photos"],.side a[href="#/project"],.side a[href="#/todo"]{display:none!important}'});
 await pg.waitForTimeout(300);await pg.screenshot({path:out});await b.close();})();
