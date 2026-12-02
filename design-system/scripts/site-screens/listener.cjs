// Renders the real listener page with invented demo data (fictional artists, generated covers).
// Usage: node listener.cjs home|search dark out.png  (serves sonoweb/static itself; covers are made by covers.py)
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const ROOT=path.resolve(__dirname,'../../..'),HERE=__dirname;
const days=[];const base=Date.now()-29*86400e3;const pv=[8,12,5,0,14,18,9,11,16,7,13,21,10,6,15,19,12,9,17,22,14,8,11,18,24,13,10,16,20,12];
for(let i=0;i<30;i++)days.push([new Date(base+i*86400e3).toISOString().slice(0,10),pv[i]]);
const hrs=[2,1,0,0,0,0,1,4,9,7,5,6,10,8,6,7,9,14,18,21,19,15,9,4];
const ME={user:{name:"alex",listener:true,is_admin:false},admin_dashboard:false,onboarding:{enabled:true,done:true},requests:{enabled:true,youtube_music:true,soundcloud:true,max_minutes:15}};
const HOME={enabled:true,name:"Alex",self_sources:true,platforms:[{id:"youtube",name:"YouTube"},{id:"soundcloud",name:"SoundCloud"},{id:"bandcamp",name:"Bandcamp"}],
 numbers:{plays_7d:96,plays_14d:181,plays_all:1240,library_songs:612,in_sources:640,on_disk:631},
 stats:{ready:true,age_s:7*3600,plays_browser:38,skip_rate:.12,skipped:151,starts:1262,days,by_hour:hrs,
  genres:[{genre:"Synthwave",plays:310,lift:1.8},{genre:"Lo-fi",plays:244},{genre:"Indie Pop",plays:198},{genre:"Drum & Bass",plays:121,lift:1.3},{genre:"Ambient",plays:88}],
  artists:[{artist:"Mara Vell",plays:84},{artist:"Night Arcade",plays:71},{artist:"Tidepool",plays:55},{artist:"Juno Park",plays:43},{artist:"The Low Lanterns",plays:38}]},
 taste:{ready:true,age_s:5*3600,rotation:["Night Arcade","Tidepool"],groups:[{label:"Warm synths, steady beat",share:.34,trend:"rising"},{label:"Soft and slow",share:.26,trend:"steady"},{label:"Fast and bright",share:.18,trend:"cooling"},{label:"Guitar-led indie",share:.14,trend:"steady"}],genres:[{genre:"Synthwave",weight:.31},{genre:"Lo-fi",weight:.22},{genre:"Indie Pop",weight:.17}],evidence:{plays:1240,likes:86,skips:151}},
 mixes:[{kind:"rotation",name:"New in your rotation",songs:25,changed:"today"},{kind:"daily",name:"Daily · Night Drive",songs:40,changed:"today"},{kind:"daily",name:"Daily · Focus",songs:40,changed:"today"},{kind:"daily",name:"Daily · Wind Down",songs:35,changed:"today"},{kind:"discovery",name:"Discovery",songs:14,changed:"Monday"}],
 discovery:{on:true,per_week:15,age_s:2*86400,outcomes:{trial:9,kept:4,dropped:2},picks:[{title:"Glasshouse",artist:"Juno Park"},{title:"Paper Moons",artist:"Tidepool"},{title:"Overpass",artist:"Night Arcade"}]},
 prefs:{discovery:true,discovery_per_week:15,discovery_max:50,onboarding_pool:"default",pool_default:"shared"},
 sources:[{id:"1",state:"ok",name:"Night Drive",platform_name:"YouTube",text:"checked 4 min ago",downloaded:212,songs:214,removable:true},{id:"2",state:"ok",name:"Study Beats",platform_name:"SoundCloud",text:"checked 6 min ago",downloaded:98,songs:98,removable:true}]};
const REQ={quota:{day:7},items:[{id:1,title:"Afterglow (Live)",artist:"Mara Vell",state:"downloading"},{id:2,title:"Static Bloom",artist:"Juno Park",state:"ready"}]};
const SONGS=[["Low Tide","Mara Vell","Harbour Lights",214],["Low Tide (Night Edit)","Mara Vell","Singles",248],["Low Tide","Tidepool","Paper Moons",187],["Low Tide, High Sky","Night Arcade","Neon Atlas",231],["Lowlight","The Low Lanterns","Lanterns",202],["Tidal","Juno Park","Glasshouse",176]].map((s,i)=>({title:s[0],artist:s[1],album:s[2],duration:s[3],cover:"c"+i}));
const ONL=[{title:"Low Tide (Acoustic)",artist:"Mara Vell",duration:198,token:"a"},{title:"Low Tide (Remix)",artist:"Night Arcade",duration:256,token:"b"}];
(async()=>{
 const [mode,theme,out]=process.argv.slice(2);
 const b=await chromium.launch();const ctx=await b.newContext({viewport:{width:390,height:780},deviceScaleFactor:2,colorScheme:theme,isMobile:true,hasTouch:true});
 await ctx.route('**/api/**',async r=>{const p=new URL(r.request().url()).pathname;
  if(p.startsWith('/api/cover/')){return r.fulfill({status:200,contentType:'image/png',body:fs.readFileSync(path.join(HERE,'covers',path.basename(decodeURIComponent(p.slice(11)))+'.png'))})}
  const m={'/api/me':ME,'/api/home':HOME,'/api/requests':REQ,'/api/box':{enabled:true,length:30,lists:[]},'/api/route':{},'/api/search':{server:SONGS},'/api/search/online':{results:ONL},'/api/genres':{genres:[]}};
  await r.fulfill({status:200,contentType:'application/json',body:JSON.stringify(m[p]||{})})});
 await ctx.route(/^http:\/\/sonomill\.demo\/(?!api\/)/,async r=>{const p=new URL(r.request().url()).pathname;
  const f=p==='/'?path.join(ROOT,'sonoweb/static/index.html'):path.join(ROOT,'sonoweb',path.normalize(p));
  const t={'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.woff2':'font/woff2'}[path.extname(f)]||'application/octet-stream';
  await r.fulfill({status:200,contentType:t,body:fs.readFileSync(f)})});
 const pg=await ctx.newPage();await pg.goto('http://sonomill.demo/');await pg.waitForTimeout(1500);
 if(mode==='search'){await pg.click('button.tab[data-view=search]');await pg.fill('#q','low tide');await pg.waitForTimeout(1800);await pg.evaluate(()=>document.activeElement.blur());}
 if(mode==='taste'){await pg.evaluate(()=>document.querySelector('#hTaste').scrollIntoView());await pg.evaluate(()=>window.scrollBy(0,-70));}
 await pg.waitForTimeout(400);await pg.screenshot({path:out});await b.close();})();
