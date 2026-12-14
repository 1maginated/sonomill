// Renders the real listener page (Front room) with demo data: real, freely licensed netlabel releases and their covers
// from site/img/covers (made by real_covers.py, credits in site/img/covers/CREDITS.md), each cover used once on the site.
// Usage: node listener.cjs home|find dark|light out.png  (serves sonoweb/static itself, Dusk wallpaper)
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const ROOT=path.resolve(__dirname,'../../..'),HERE=__dirname;
const days=[];const base=Date.now()-29*86400e3;const pv=[8,12,5,0,14,18,9,11,16,7,13,21,10,6,15,19,12,9,17,22,14,8,11,18,24,13,10,16,20,12];
for(let i=0;i<30;i++)days.push([new Date(base+i*86400e3).toISOString().slice(0,10),pv[i]]);
const hrs=[2,1,0,0,0,0,1,4,9,7,5,6,10,8,6,7,9,14,18,21,19,15,9,4];
const ME={user:{name:"alex",listener:true,is_admin:false},admin_dashboard:false,onboarding:{enabled:true,done:true},requests:{enabled:true,youtube_music:true,soundcloud:true,max_minutes:15}};
const HOME={enabled:true,name:"Alex",self_sources:true,platforms:[{id:"youtube",name:"YouTube"},{id:"soundcloud",name:"SoundCloud"},{id:"bandcamp",name:"Bandcamp"}],
 numbers:{plays_7d:96,plays_14d:181,plays_all:1240,library_songs:612,in_sources:640,on_disk:631},
 stats:{ready:true,age_s:7*3600,plays_browser:38,skip_rate:.12,skipped:151,starts:1262,days,by_hour:hrs,
  genres:[{genre:"Ambient",plays:310,lift:1.8},{genre:"Dub techno",plays:244},{genre:"IDM",plays:198},{genre:"Deep house",plays:121,lift:1.3},{genre:"Post-punk",plays:88}],
  artists:[{artist:"Dmitriy Samoylenko",plays:84},{artist:"Softspace",plays:71},{artist:"Cold Colours",plays:55},{artist:"CellarDoor",plays:43},{artist:"Teague Cullen",plays:38}]},
 taste:{ready:true,age_s:5*3600,rotation:["Softspace","Cold Colours"],groups:[{label:"Warm synths, steady beat",share:.34,trend:"rising"},{label:"Soft and slow",share:.26,trend:"steady"},{label:"Fast and bright",share:.18,trend:"cooling"},{label:"Guitar-led indie",share:.14,trend:"steady"}],genres:[{genre:"Synthwave",weight:.31},{genre:"Lo-fi",weight:.22},{genre:"Indie Pop",weight:.17}],evidence:{plays:1240,likes:86,skips:151}},
 mixes:[{kind:"daily",name:"Daily Mix 1",songs:40,changed:"today",cover:"hiding-place"},{kind:"daily",name:"Daily Mix 2",songs:38,changed:"today",cover:"cat-eating-crickets"},{kind:"discovery",name:"Discovery",songs:10,changed:"Monday",cover:"ghost-of-john"}],
 now:{playing:true,id:"n1",title:"Chant to Being",artist:"Dmitriy Samoylenko",album:"The Elements of Knowledge",cover:"elements-of-knowledge",duration:480,player:"AmpSonic",minutes_ago:0},
 discovery:{on:true,per_week:15,age_s:2*86400,outcomes:{trial:9,kept:4,dropped:2},picks:[{title:"Still",artist:"Cold Colours"},{title:"Lure",artist:"Dsum"},{title:"Spinner",artist:"Softspace"}]},
 prefs:{discovery:true,discovery_per_week:15,discovery_max:50,onboarding_pool:"default",pool_default:"shared"},
 sources:[{id:"1",state:"ok",name:"Night Drive",platform_name:"YouTube",text:"checked 4 min ago",downloaded:212,songs:214,removable:true},{id:"2",state:"ok",name:"Study Beats",platform_name:"SoundCloud",text:"checked 6 min ago",downloaded:98,songs:98,removable:true}]};
const REQ={quota:{day:7},items:[{id:1,title:"Gestalts",artist:"Softspace",state:"downloading"},{id:2,title:"Astral Body",artist:"deafness",state:"ready"}]};
const SONGS=[["I Dreamt for a Brighter Sky","Maelstrom","The Passage",294,"the-passage"],["Night Dreaming","Dmitriy Samoylenko","Apple Juice in My Mixer",444,"apple-juice"],["Day Dreamer","PsychoSID","ACIDplanet Collection",281,"acidplanet"],["Recurring Dreams","Softspace","Room With A View",562,"room-with-a-view"]].map(s=>({title:s[0],artist:s[1],album:s[2],duration:s[3],cover:s[4]}));
const ONL=[];  // no online results: titles there would have to be invented
(async()=>{
 const [mode,theme,out]=process.argv.slice(2);
 const b=await chromium.launch();const ctx=await b.newContext({viewport:{width:390,height:780},deviceScaleFactor:2,colorScheme:theme,isMobile:true,hasTouch:true});
 await ctx.route('**/api/**',async r=>{const p=new URL(r.request().url()).pathname;
  if(p.startsWith('/api/cover/')){return r.fulfill({status:200,contentType:'image/webp',body:fs.readFileSync(path.join(ROOT,'site/img/covers',path.basename(decodeURIComponent(p.slice(11)))+'.webp'))})}
  const m={'/api/me':ME,'/api/home':HOME,'/api/requests':REQ,'/api/box':{enabled:true,length:30,lists:[]},'/api/route':{},'/api/search':{server:SONGS},'/api/search/online':{results:ONL},'/api/genres':{genres:[]}};
  await r.fulfill({status:200,contentType:'application/json',body:JSON.stringify(m[p]||{})})});
 await ctx.route(/^http:\/\/sonomill\.demo\/(?!api\/)/,async r=>{const p=new URL(r.request().url()).pathname;
  const f=p==='/'?path.join(ROOT,'sonoweb/static/index.html'):path.join(ROOT,'sonoweb',path.normalize(p));
  const t={'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.woff2':'font/woff2','.jpg':'image/jpeg','.png':'image/png'}[path.extname(f)]||'application/octet-stream';
  await r.fulfill({status:200,contentType:t,body:fs.readFileSync(f)})});
 await ctx.addInitScript(th=>localStorage.setItem('sono.look',JSON.stringify({theme:th,wall:'dusk',glass:60,large:false,calm:true})),theme);
 const pg=await ctx.newPage();await pg.goto('http://sonomill.demo/');await pg.waitForTimeout(1500);
 if(mode==='find'){await pg.click('button.tab[data-view=find]');await pg.fill('#q','dream');await pg.waitForTimeout(1800);await pg.evaluate(()=>document.activeElement.blur());}
 if(mode==='mixes'){await pg.evaluate(()=>{const s=document.querySelector('.shelfwrap');window.scrollTo(0,s.getBoundingClientRect().top+scrollY-96)});await pg.waitForTimeout(600);}
 if(mode==='taste'){await pg.evaluate(()=>document.querySelector('#hTaste').scrollIntoView());await pg.evaluate(()=>window.scrollBy(0,-70));}
 await pg.waitForTimeout(400);await pg.screenshot({path:out});await b.close();})();
