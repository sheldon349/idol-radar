// 网页里的数据逻辑：不开浏览器，把脚本里的函数取出来跑几种真实遇到过的情况
import assert from 'node:assert/strict';
import fs from 'node:fs';

function page(state,cast,{now,hash='',ls={},env={}}={}){
  let src=fs.readFileSync(new URL('../radar/web/index.html',import.meta.url),'utf8').split('<script>')[1].split('</script>')[0].trim();
  src=src.slice(1,-1).replace(/^go\(view\);[\s\S]*$/m,'');
  const chain=()=>{const f=function(){return p};const p=new Proxy(f,{get:(t,k)=>k===Symbol.toPrimitive?()=>'':k===Symbol.iterator?function*(){}:k==='hidden'?store.hidden??false:k==='length'?0:k==='then'?undefined:k in store?store[k]:p,set:(t,k,v)=>{store[k]=v;return true},apply:()=>p,construct:()=>p});const store={};return p};
  const els={};
  const document={documentElement:Object.assign(Object.create(null),{dataset:{cloud:'https://github.com/x/y',ver:'v'},classList:{contains:()=>false,toggle(){},add(){},remove(){}},style:{setProperty(){}}}),hidden:false,getElementById:id=>els[id]??=chain(),querySelector:()=>null,querySelectorAll:()=>[],addEventListener(){},createElement:()=>chain(),fonts:{}};
  const localStorage={getItem:k=>ls[k]??null,setItem:(k,v)=>ls[k]=v},sessionStorage={getItem:()=>null,setItem(){},removeItem(){}};
  const RealDate=Date;class D extends RealDate{constructor(...a){a.length?super(...a):super(D.t)}static now(){return D.t}}D.t=now?RealDate.parse(now+'+08:00'):RealDate.now();
  const G=new Function('__state','__cast','env',`const {document,location,localStorage,sessionStorage,navigator,matchMedia,addEventListener,setInterval,setTimeout,clearTimeout,IntersectionObserver,Date,performance,history,CSS,fetch,scrollTo,scrollY,innerHeight,innerWidth}=env;`+src+`;S=mark(__state);W={v:S.cast,m:__cast};return {turn(v){tab=v},perksOf,get S(){return S},set S(x){S=x},set city(x){city=x},set stage(x){stage=x},set view(x){view=x},set day(x){day=x},$,castOf,facesOf,card,tower,detail,span,tail,over,ebb,clock,onNow,next1,due,mark,inStage,inCity,fresh1,onSale,tba,vague,weeks,program,hm,hall,goal,soon,ticket,drawNext,troupe,seenAt,dueDay,dueIn,byId,told,isFree,buyOf,postOf,utc,today,at,perkOf,phase,town,asked,drawEvents,lined,way,enter,leave,seek,renew,get again(){return again},get pick(){return pick},set pick(x){pick=x},set touched(x){touched=x}}`);
  return G(state,cast,{document,location:{hash,hostname:'x',protocol:'https:',href:'https://x/',pathname:'/',search:''},localStorage,sessionStorage,navigator:{userAgent:'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Safari',maxTouchPoints:5},matchMedia:()=>({matches:false}),addEventListener(){},setInterval(){},setTimeout(){},clearTimeout(){},IntersectionObserver:class{observe(){}disconnect(){}},Date:D,performance:{now:()=>5000},history:{pushState(){},replaceState(){}},CSS:{escape:x=>x},fetch:async()=>({}),scrollTo(){},scrollY:0,innerHeight:800,innerWidth:400,...env});
}

const show=(o)=>({id:1,title:'某某公演',date:'2027-01-23',city:'上海',venue:'某某剧场',open:'13:30',start:'14:00',end:'18:00',lineup:['甲团','乙团'],prices:[],tags:[],sources:[{kind:'主催',author:'某主催',url:'https://weibo.com/1/A',at:'2027-01-01T00:00:00'}],who:{},...o});
const state=(...events)=>({now:'2027-01-23T15:00:00+08:00',events,homes:{},cast:'1',push:{cities:[]},accounts:[],log:[],config:{groups:[]}});

// 改过时间、场馆的，卡片上写「已调整」；取消的只写取消，演完的不写；没改过的照旧
{const c=(o,now='2027-01-22T15:00:00')=>{const P=page(state(show(o)),{m:{}},{now});return P.card(P.S.events[0]).replace(/<[^>]*>/g,'|')};
  for(const o of [{old:{start:'13:00'}},{tt_at:'2027-01-22T10:00:00'},{old:{date:'2027-01-22'}}])assert.match(c(o),/\|已调整\|/);
  for(const o of [{},{old:{}},{old:{start:'13:00'},status:'cancelled'}])assert.doesNotMatch(c(o),/已调整/);assert.match(c({old:{start:'13:00'},status:'cancelled'}),/已取消/);
  for(const x of [c({old:{start:'13:00'},new:['甲团']}),c({tt_at:'2027-01-22T10:00:00',new:['甲团']})]){assert.match(x,/初披露.*已调整/);assert.doesNotMatch(x,/\|新\|/)}assert.match(c({new:['甲团']}),/\|初披露\|/);assert.match(c({new:['甲团'],old:{start:'13:00'},status:'cancelled'}),/初披露.*已取消/);
  assert.doesNotMatch(c({old:{start:'13:00'}},'2027-01-23T21:00:00'),/已调整/)}

// 各团演完了，时间表后面还排着跨年SP、倒计时：这时候不是终特；中间换气的照旧写下一组几点登台
{const tt=[{rows:[{a:1380,b:1400,n:'甲团'},{a:1400,b:1410,n:'换气',rest:1},{a:1410,b:1415,n:'乙团'},{a:1415,b:1445,n:'跨年SP环节',rest:1},{a:1460,b:1550,n:'特典会',rest:1}]}],at=t=>{const P=page(state(show({date:'2026-12-31',open:null,start:'23:00',end:'00:05',tt,aft:[1460,1550],last:1445})),{m:{}},{now:t});return P.card(P.S.events[0]).replace(/<[^>]*>/g,'|').replace(/\|+/g,'|')};
  assert.match(at('2026-12-31T23:10:00'),/正在演出\|甲团/);assert.match(at('2026-12-31T23:25:00'),/23:30 登台\|乙团/);
  for(const t of ['2026-12-31T23:50:00','2027-01-01T00:03:00']){assert.match(at(t),/正在进行\|跨年SP环节/);assert.doesNotMatch(at(t),/终特/)}
  tt[0].rows.splice(4,0,{a:1448,b:1455,n:'随机舞蹈',rest:1});const late=t=>{const P=page(state(show({date:'2026-12-31',open:null,start:'23:00',end:'00:15',tt,aft:[1460,1550],last:1455})),{m:{}},{now:t});return P.card(P.S.events[0]).replace(/<[^>]*>/g,'|').replace(/\|+/g,'|')};
  assert.match(late('2027-01-01T00:06:00'),/0:08 开始\|随机舞蹈/);assert.match(late('2027-01-01T00:10:00'),/正在进行\|随机舞蹈/);tt[0].rows.splice(4,1);
  assert.match(at('2027-01-01T00:07:00'),/终特 0:20 开始/);assert.match(at('2027-01-01T00:30:00'),/终特中 至 1:50/)}

// 过节时一天由小猫的尾巴串起来：小猫趴在第一场上，挂饰三样轮着来；演完的留在前面，小猫挪到下一场上；夹在中间演完的退成一行字，连着的几行合起来占尾巴的一弯，后面靠左排。o 是单数排，u 是这一排只有一场，a、b、c 说最后一段从哪来
{const hm=i=>`${String(10+(i>>2)).padStart(2,'0')}:${String(i%4*15).padStart(2,'0')}`,build=(l,now)=>{const P=page(state(...l),{m:{}},{now});return P.tower(P.S.events)},row=n=>[...Array(n)].map((_,i)=>show({id:i+1,start:hm(i*4),end:hm(i*4+3),open:null})),
    see=h=>{const [out,end='',inn='']=h.split(/<div class="tw([abc ]*)">/),f=x=>[...x.matchAll(/class="(fin)"|class="(run|duo)" data-f="([^"]*)"/g)].map(m=>m[1]||(m[2]==='run'?'连着演完的 ':'')+m[3]);return [f(out).join('|'),f(inn).join('|')+(end&&' ;'+end)]};
  assert.deepEqual(see(build(row(1),'2027-01-22T15:00:00')),['','top p r l o u ; a b c']);assert.deepEqual(see(build(row(6),'2027-01-22T15:00:00')),['','top p r l o|k0 p o|k1 p r l|k2 p|k0 p r l o|k1 p o ; b']);
  const later=[...Array(20)].map((_,i)=>see(build(row(3),`2027-01-23T${hm(i*2)}:00`)).join(' / ')).filter((x,i,l)=>x!==l[i-1]);assert.deepEqual(later,[' / top p r l o|k0 p o|k1 p r l ; a','fin / top p r l o|k0 p o ; b','fin|fin / top p r l o u ; a b c','fin|fin|fin / ']);
  const l=row(4);l[0].end='22:00';assert.deepEqual(see(build(l,'2027-01-23T15:05:00')),['','top p r l o u|连着演完的 p v w|fin|fin|k0 p r l o u ; a b c'])}

// 尾巴只挂在过节的那天：今天，加上明天的另一个节日（挂它自己的东西）；别的日子是平常的卡片
{const days=now=>{const P=page(state(...['12-31','01-01','01-03','01-04','02-14'].map((d,i)=>show({id:i+1,date:(i?'2027-':'2026-')+d}))),{m:{}},{now});P.city='';P.view='events';P.drawEvents();return P.$('list').innerHTML.split('<div class="day">').slice(1).map(x=>/class="tw[abc ]*?( n)?"/.exec(x)?.[0].replace(/.* n"$|.*"$/,m=>m.endsWith(' n"')?'换':'有')||'-').join('')};
  const key=t=>{const d=new Date(t+288e5).toISOString().slice(5,10);return d==='12-31'?'夜':/^01-0[123]$/.test(d)?'元':d==='02-14'?'情':''};globalThis.fete=Object.assign(()=>'',{key,next:t=>key(t+864e5)===key(t)?'':key(t+864e5)});
  assert.deepEqual(['2026-12-31T09:00:00','2027-01-03T09:00:00','2027-01-04T09:00:00','2027-02-14T09:00:00'].map(days),['有换---','有--','--','有']);delete globalThis.fete}

// 卡片上只写场馆叫什么：省名、整段括号、括号里的门牌都不带
{const h=(city,venue)=>{const P=page(state(show({city,venue})),{m:{}},{now:'2027-01-22T15:00:00'});return P.hall(P.S.events[0])};
 assert.equal(h('黄石','湖北省黄石市交通路步行街'),'交通路步行街');
  for(const [c,v,w] of [['乌鲁木齐','新疆乌鲁木齐某某小镇-1层','某某小镇-1层'],['大连','辽宁大连 · 某某空间','某某空间'],['广州','广州市荔湾区某某路333号某某广场3号楼(某某唐人馆)','某某唐人馆'],['乌鲁木齐','新疆乌鲁木齐市某某广场','某某广场'],['徐州','徐州市云龙区某某大道58号(某某荣耀门口)','某某荣耀门口'],['香港','某某 Livehouse（某某道368号某某中心1楼A室）','某某 Livehouse'],['广州','MAO Livehouse广州中大店（二号馆）','MAO Livehouse广州中大店（二号馆）']])assert.equal(h(c,v),w)}

// 编号先认现在的那一场，再认并进来的那几条原来的
{const P=page(state(show({id:8,was:['678|2026-12-28T17:35:14','12|2026-12-20T00:00:00']}),show({id:678,title:'最终场',date:'2027-02-17'})),{m:{}},{now:'2027-01-22T15:00:00',hash:'#new=678,12'});
  assert.deepEqual([678,12,8,5].map(i=>P.byId(i)?.id),[678,8,8,undefined]);assert.deepEqual(P.S.events.map(P.told),[true,true])}
{const P=page(state(show({id:8,was:['678|2026-12-28T17:35:14']}),show({id:678,title:'最终场',date:'2027-02-17'})),{m:{}},{now:'2027-01-22T15:00:00',hash:'#new=678'});assert.deepEqual(P.S.events.map(P.told),[false,true])}

// 成员页：点头像出来的按钮写清楚去哪；详情页的按钮写的是动作
{const P=page(state(show({})),{m:{}},{now:'2027-01-22T15:00:00'}),[a,b]=['7','https://www.instagram.com/abc/'].map(u=>P.way({u,n:'甲一'}));
  assert.match(a,/href="https:\/\/m\.weibo\.cn\/u\/7".*aria-label="前往 甲一 的微博">前往微博</);assert.match(b,/href="https:\/\/www\.instagram\.com\/abc\/".*>前往 Instagram</);
  assert.match(P.detail(P.S.events[0]),/>查看(微博原文|主办公告)</)}

// 推送先到、网页还没更新：按同一段编号里最大的比（港台的编号从八十万起）
for(const [ids,want] of [[[698,800003,900006],true],[[699,900006],false],[[698],true]])
  assert.equal(page(state(...ids.map(id=>show({id}))),{m:{}},{hash:'#new=699',now:'2027-01-23T15:00:00'}).due(),want);

// 有一组当天没有任何在籍成员：照样画得出来
{const e=show({who:{甲团:'7',乙团:'8'}}),m={7:{m:[['1','甲一','','红','','','2027-01-17']]},8:{m:[['2','乙一','','蓝','']]}};
  const P=page(state(e),m,{now:'2027-01-23T15:00:00'});assert.ok(P.facesOf(P.S.events[0],'甲团')[0].u);assert.match(P.card(P.S.events[0]),/甲团|某某公演/)}

// 还没有成员表的团，时间表上一样是箭头，点开是它自己的主页
{const e=show({who:{甲团:'7',乙团:'8'},lineup:['甲团','乙团']}),m={7:{m:[['1','甲一','','红',''],['2','甲二','','蓝','']]}};
  const P=page(state(e),m,{now:'2027-01-22T15:00:00'}),h=P.detail(P.S.events[0]);assert.match(h,/<button class="to[^>]*data-n="甲团"[^>]*查看成员/);assert.match(h,/<button class="to[^>]*data-n="乙团"[^>]*查看主页/);assert.equal(P.facesOf(P.S.events[0],'乙团')[0].u,'8')}

// 写明的结束时间已经包括终演后特典：不再往后加两小时
// 写明演过零点的照写的显示
{const P=page(state(),{m:{}},{now:'2027-01-23T12:00:00'}),f=o=>P.span(show({open:null,start:'13:30',end:'14:00',...o}));  // 只有一个团、写明演半小时的
  assert.deepEqual([...f({title:'甲团 某某客厅演出',lineup:['甲团']})],[810,840,1]);
  assert.ok(f({title:'某某剧场 拼盘演出',lineup:['甲团']})[1]>840);assert.ok(f({title:'某某祭',lineup:['甲团','乙团']})[1]>840)}
{const P=page(state(),{m:{}},{now:'2027-01-23T12:00:00'}),f=(start,end)=>P.span(show({open:null,start,end}));
  assert.deepEqual([f('21:00','24:30'),f('21:00','00:30'),f('14:00','18:00')],[[1260,1470,1],[1260,1470,1],[840,1080,1]]);
  assert.match(P.detail(show({start:'21:00',end:'24:30'})).replace(/<[^>]*>/g,''),/结束 次日 0:30/)}
{const P=page(state(),{m:{}},{now:'2027-01-23T20:00:00'}),f=o=>P.span(show({start:'19:00',last:1160,...o}));
  assert.deepEqual(f({end:'21:00',aft:[1170,1260]}),[1140,1160,1]);assert.deepEqual(f({end:'20:00'}),[1140,1200,1])}

// 两个舞台不是同时开门的：看哪个舞台，就写哪个的入场和开演；一样的不另写
{const t=(n,at)=>({pic:'',hall:n,rows:[{a:840,b:860,n:'甲团'}],...at&&{at}}),f=(...x)=>page(state(show({tt:[t('一厅',x[0]),t('二厅',x[1])]})),{m:{}},{now:'2027-01-23T12:00:00'});
  let P=f(['11:10','11:40'],['11:30','12:00']);assert.match(P.detail(P.S.events[0]),/入场 11:10，开演 11:40/);P=f();assert.doesNotMatch(P.detail(P.S.events[0]),/<p class="mt">入场/)}

// 时间表上没有的团：自己公布的上台时间写在她们的特典前面；时间表上有的就不另外写
const words=(e,...t)=>words1('tt',e,...t),words1=(v,e,...t)=>{const m=Object.fromEntries(t.map((x,i)=>[7+i,{m:[],t:{'2027-01-23':[x]}}])),P=page(state(show({who:{甲团:'7',乙团:'8'},...e})),m,{now:'2027-01-23T12:00:00'});P.turn(v);return P.detail(P.S.events[0]).replace(/<[^>]*>/g,'')};
{const t=[[1060,1180,'','',865,885],[1090,1180,'终','',950]];
  assert.match(words({},...t),/17:40–19:40甲团演出 14:25–14:45平特18:10–19:40乙团演出 15:50终特/);
  assert.match(words1('all',{tt:[{pic:'x',rows:[{n:'丙团',a:840,b:860}]}]},...t),/17:40–19:40甲团演出 14:25–14:45平特18:10–19:40乙团演出 15:50终特/);
  assert.doesNotMatch(words1('all',{tt:[{pic:'x',rows:[{n:'甲团',a:865,b:885},{n:'乙团',a:950,b:970}]}]},...t),/演出 1/);
  // 总表写 22:10–24:00，团自己写 22:10–23:10：在那一段里面的听团的；往前往后挪过的、写得特别短的（多半是打错）还是听总表的
  {const tt=[{pic:'x',rows:[{n:'甲团',a:900,b:920,pa:950,pb:1070,p:'平特C区'}]}],f=(a,b,r=900)=>{const P=page(state(show({who:{甲团:'7'},tt})),{7:{m:[],t:{'2027-01-23':[[a,b,'','',r]]}}},{now:'2027-01-23T12:00:00'});return P.perksOf(P.S.events[0]).of(tt[0].rows[0]).map(x=>[...x.slice(0,3),x[4]].join()).join(';')};
   assert.deepEqual([f(950,1010),f(960,1070),f(930,1010),f(970,1090),f(950,970),f(1000,1070)],['950,1010,平特,C区','960,1070,平特,C区',...Array(4).fill('950,1070,平特,C区')])}
  // 时间表上印着她的特典，她自己只写了另一个时间、没说是平特还是终特：听时间表的；她把表上那段也写了的，两段都是
  {const tt=[{pic:'x',rows:[{n:'甲团',a:900,b:920,pa:950,pb:1070,p:'C区'}]}],f=(...m)=>{const P=page(state(show({who:{甲团:'7'},tt})),{7:{m:[],t:{'2027-01-23':m}}},{now:'2027-01-23T12:00:00'});return P.perksOf(P.S.events[0]).of(tt[0].rows[0]).map(x=>x[0])};
    assert.deepEqual([f([1170,1290,'','',900,920]),f([1170,1290,'终','',900,920]),f([950,1070,'','',900,920],[1170,1290,'','',900,920])],[[950],[950,1170],[950,1170]])}
  // 「终特至 20:00」：只写了几点结束的，网页写到几点；散场早过它的，从散场算起亮着
  {const f=(end,...m)=>{const P=page(state(show({who:{甲团:'7'},end,tt:[{pic:'x',rows:[{n:'甲团',a:900,b:920}]}]})),{7:{m:[],t:{'2027-01-23':m}}},{now:'2027-01-23T12:00:00'});return P.perksOf(P.S.events[0]).of({n:'甲团',a:900,b:920}).map(x=>x.slice(0,4))};
    assert.deepEqual([f('19:30',[null,1200,'终','',900]),f('20:30',[null,1200,'终','',900]),f('19:30',[null,1360,'平','',900]),f('19:30',[null,1200,'终','',900],[950,1070,'平','',900])],[[[1170,1200,'终特',2]],[[0,1200,'终特',2]],[[0,1360,'平特',2]],[[950,1070,'平特',1],[1170,1200,'终特',2]]])}
  // 几点散场没公布：没写平特还是终特的，跟同场写明的、同一时间的一样；时间不同的、有人写了平特的照旧
  for(const [x,y,want] of [[[1320,1440,'','',1175],[1320,1440,'终','',1115],'终特'],[[1320,1440,'','',1175],[1330,1440,'终','',1115],'平特'],[[1320,1440,'','',1175],[1320,1440,'平','',1115],'平特'],[[1320,1440,'平','',1175],[1320,1440,'终','',1115],'平特']])
    assert.match(words({open:null,start:null,end:null},x,y),new RegExp(`甲团演出 19:35${want}`));
  assert.match(words({end:null},[900,960,'','',850],[900,960,'终','',870]),/甲团演出 14:10终特/);
  assert.match(words({},[1070,1100,'','',1000],[1070,1100,'终','',980]),/甲团演出 16:40平特/);
  const m={7:{m:[],t:{'2027-01-23':[[900,960,'平','',865,885],[1060,1180,'终','',865,885]]}}},P=page(state(show({who:{甲团:'7'}})),m,{now:'2027-01-23T12:00:00'});  // 分两段特典的，只写一遍
  assert.equal(P.detail(P.S.events[0]).split('<i>演出</i>').length,2)}

// 只写了几点上台、没说特典的：另列「演出时间」，不冒出「特典」；写明没有特典的写「无特典」
{const play=[null,null,'','',865,885],no=[null,null,'无','',865];
  const h=words({},play,[1060,1180,'','',900]);assert.match(h,/演出时间14:25–14:45甲团特典时间17:40–19:40乙团/);
  assert.doesNotMatch(words({},play).replace(/切换内容|终特/g,''),/特典/);
  assert.match(words({},no),/演出时间14:25甲团无特典/);
  assert.match(words({start:'14:00'},[null,null,'','',865]),/演出时间14:25甲团/);assert.doesNotMatch(words({start:'14:25'},[null,null,'','',865]),/演出时间/);  // 几点上台就是几点开演的，不再写一遍
  const later={start:'15:00',old:{start:'14:30'},end:null},early=[1050,null,'','',870];  // 主办后来把开演推迟了，团早先写的「14:30 上台、17:30 特典」：上台时间作废，特典照列
  assert.match(words(later,early),/特典时间17:30甲团/);assert.doesNotMatch(words(later,early),/演出 ?14:30|演出时间/);
  assert.doesNotMatch(words({...later,old:null},early),/17:30甲团/);
  const tt=[{pic:'x',rows:[{n:'甲团',a:865,b:885},{n:'乙团',a:885,b:905}]}];
  assert.doesNotMatch(words({tt},play),/特典|演出时间/);assert.match(words({tt},no),/甲团正在演出无特典/)}
// 来演的团都写明没有特典：演完就结束，不列终特
{const f=(...t)=>{const m=Object.fromEntries(t.map((x,i)=>[7+i,{m:[],t:{'2027-01-23':[x]}}])),P=page(state(show({tt:null,who:{甲团:'7',乙团:'8'},lineup:['甲团','乙团'],start:'14:00',end:'16:00'})),m,{now:'2027-01-23T16:30:00'});return [P.over(P.S.events[0]),/终特/.test(P.detail(P.S.events[0]))]},no=[null,null,'无','',null];
  assert.deepEqual([f(no,no),f(no)],[[true,false],[false,true]])}
// 同一天赶两场、来的人不一样：看哪一场，列的就是那一场的人和衣装
{const m={7:{m:[['1','甲一','','红',''],['2','甲二','','蓝',''],['3','甲三','','黄','']],s:{'2027-01-23':{h:[0,1,2],m:[[860,{h:[0,1],w:'打歌服'}],[1290,{h:[0,1,2],w:'中华风'}]]}}}},who={甲团:'7'};
  const f=o=>{const P=page(state(show({who,lineup:['甲团'],...o})),m,{now:'2027-01-23T12:00:00'}),c=P.castOf(P.S.events[0],'甲团');return c.list.map(x=>x.n).join('')+(c.wear||'')};
  assert.deepEqual([f({tt:null,start:'14:00',end:'17:00'}),f({tt:null,start:'21:00',end:'23:30'}),f({tt:[{pic:'x',rows:[{n:'甲团',a:1295,b:1310}]}],start:'14:00'}),f({tt:null,start:'14:00',end:'23:30'})],['甲一甲二打歌服','甲一甲二甲三中华风','甲一甲二甲三中华风','甲一甲二甲三']);
  m[7].s['2027-01-23'].m[1][0]=-1;  // 第二场还没说几点：跟第一场对不上的就是它
  assert.deepEqual([f({tt:null,start:'14:00',end:'17:00'}),f({tt:null,start:'18:00',end:'20:00'}),f({tt:null,start:null,open:null,end:null})],['甲一甲二打歌服','甲一甲二甲三中华风','甲一甲二甲三'])}
// 请来的嘉宾只上台、不参加特典：在嘉宾里照样有她，下面写明
{const m={7:{m:[['1','甲一','','红',''],['2','甲二','','蓝','']],s:{'2027-01-23':{h:[0,1],g:[['9','小治','','','',''],['8','小雨','','','','']],u:[0,5]}}}},P=page(state(show({who:{甲团:'7'},lineup:['甲团']})),m,{now:'2027-01-23T12:00:00'}),c=P.castOf(P.S.events[0],'甲团');
  assert.deepEqual([c.list.map(x=>x.n),c.skip.map(x=>[x.n,x.at,x.fly])],[['甲一','甲二','小治','小雨'],[['小治','',1]]])}

// 特典从上台前一直开到上台以后：是平特；上台前就收的是前特
{const tt=[{pic:'x',rows:[{n:'甲团',a:1130,b:1150},{n:'乙团',a:1150,b:1180}]}];
  for(const [x,want] of [[[1080,1230,'','',1130],/甲团.*平特 18:00–20:30/],[[1080,1120,'','',1130],/甲团.*前特 18:00–18:40/]])assert.match(words({tt},x),want)}
// 总表上一行写了两段：「前特 2楼 21:15–23:15 & 平特 5楼 1:00–2:00」，两段都写出来；团自己又说了一遍的不重复
{const tt=[{pic:'x',rows:[{n:'甲团',a:1130,b:1150,pa:1000,pb:1100,p:'前特 2楼',pc:[1170,1230,'平特 5楼']},{n:'乙团',a:1150,b:1180}]}];
  for(const x of [[],[1170,1230,'平','5楼',1130]])assert.match(words({tt},x),/甲团.*前特 16:40–18:20，\s*2楼平特 19:30–20:30，\s*5楼/),assert.equal(words({tt},x).split('19:30–20:30').length,2);
  assert.equal(page(state(show({tt})),{m:{}},{now:'2027-01-23T12:00:00'}).perkOf(show({tt}),[1130,1180]),1230)}

// 总表整体顺延过，团还照旧表写着特典 19:40，那会儿别人还在演：听总表的终特 20:05。写明平特的、大半段都在终演以前的照旧
{const tt=[{pic:'x',rows:[{n:'甲团',a:845,b:870},{n:'乙团',a:1110,b:1200},{n:'终演后特典',a:1205,b:1380,rest:1}]}];
  for(const [a,z,k,want] of [[1180,1380,'','终特'],[1180,1320,'终','终特'],[1180,1380,'平','平特 19:40–23:00'],[900,1000,'','平特 15:00–16:40'],[1150,1220,'','平特 19:10–20:20'],[1210,1300,'终','终特 20:10–21:40']])
    assert.equal(words({end:null,last:1200,aft:[1205,1380],tt},[a,z,k,'',845]).match(/甲团正在演出(.*?)18:30/)[1],want);
  // 倒数第二组：刚下台就开特典，最后一组还在演，写的就是平特
  const late=[{pic:'x',rows:[{n:'甲团',a:1120,b:1140},{n:'乙团',a:1150,b:1200},{n:'终演后特典',a:1205,b:1380,rest:1}]}];
  assert.match(words({end:null,last:1200,aft:[1205,1380],tt:late},[1160,1300,'','',1120]),/甲团正在演出平特 19:20–21:40/)}
// 主办写了「统一后特 16:30-18:00」：每个团都是这个时间。自己另外写了平特的照旧，只写「终特」没写几点的补上；跟场地一样的那几个字不重复
{const tt=[{pic:'x',rows:[{n:'甲团',a:1140,b:1160},{n:'乙团',a:1160,b:1180}]}],o={end:null,last:1180,city:'上海',venue:'某某城1F中庭2号厅室内舞台',aft:[1180,1270],uni:[1180,1270,'上海某某城1F中庭2号厅舞台旁'],tt};
  assert.match(words(o),/甲团正在演出终特 19:40–21:10，舞台旁.*乙团正在演出终特 19:40–21:10，舞台旁/s);
  assert.match(words(o,[null,null,'终','',null],[1200,1240,'平','A',null]),/甲团正在演出终特 19:40–21:10，舞台旁.*乙团正在演出平特 20:00–20:40，A区/s);
  assert.doesNotMatch(words({...o,uni:null}),/终特 19:40–21:10，舞台旁/);
  assert.match(words({...o,uni:[...o.uni,[1080,1125,'某某咖啡内']]}),/前特 18:00–18:45，某某咖啡内/)}
// 日本场次：票价写日元，时间是当地时间，地图跟港澳台一起记
{const P=page(state(show({tt:null,city:'日本',venue:'东京 某某SEATA',start:'19:00',prices:[{name:'一般票',price:1000,cur:'日元'}]})),{m:{}},{now:'2027-01-23T17:30:00'}),h=P.detail(P.S.events[0]);
  assert.match(h,/一般票 1000 日元/);assert.match(h,/当地时间/);assert.match(h,/<option value="google"[^]*<option value="apple"/)}
// 照当天行程推断的团：一起列在阵容里，排在写明的后面，数字一起算；没有另外的说明
{const see=(o,...t)=>{const P=page(state(show({tt:null,...o})),{m:{}},{now:'2027-01-22T12:00:00'}),h=P.detail(P.S.events[0]);return h.replace(/<[^>]*>/g,'|').replace(/\|+/g,'|')};
  assert.match(see({lineup:['甲团','乙团','丙团'],near:['丙团']}),/阵容 3\|.*甲团\|乙团\|丙团\|\s*\|来自/s);
  assert.match(see({lineup:['丙团','甲团','乙团'],near:['丙团'],venue:null,start:null,open:null}),/阵容 3\|.*甲团\|乙团\|丙团\|\s*\|来自/s);
  assert.match(see({}),/阵容 2\|.*甲团\|乙团\|(?!.*当天)/s);
  for(const o of [{act:'拼',venue:null,start:null,open:null},{near:['甲团','乙团']}]){const h=see(o);assert.match(h,/阵容 2\|.*甲团\|乙团\|\s*\|来自/s);assert.doesNotMatch(h,/当天/)}}
// 上部免费、下部另外卖票：下部几点写出来，免费的写「免费」；在微信小程序里买票的，按钮点一下就复制
{const D=o=>{const P=page(state(show({tt:null,...o})),{m:{}},{now:'2027-01-22T12:00:00'});return P.detail(P.S.events[0])},e={shop:'微信小程序',ticket_hint:'微信小程序搜「某某计划」',part:['18:50','19:00'],prices:[{name:'上部',price:0},{name:'下部预售票',price:68}]};
  const say=D(e).replace(/<[^>]*>/g,'|').replace(/\|+/g,'|');assert.match(say,/开演 \|14:00\|下部 入场 18:50\|开演 19:00\|/);assert.match(say,/上部 免费\|下部预售票 68\|/);
  for(const x of [{part:1},{part:null,ing:1}])assert.doesNotMatch(D({...e,...x}),/下部 入场/);  // 「部分票种在售」另有自己的记号，不会画出一段空的「下部」
assert.match(say,/前往购票：\|微信小程序\|/);
  assert.match(D(e),/data-copy="某某计划" data-m="[^"]*搜索此小程序"/);assert.match(D({...e,mini:'#小程序://某某计划/8fqneIlYQw'}),/data-copy="#小程序:\/\/某某计划\/8fqneIlYQw" data-m="[^"]*聊天中粘贴发送/);
  assert.match(D({...e,ticket_hint:null}).replace(/<[^>]*>/g,'|'),/购票平台：\|+微信小程序/)}
// 地址：点文字就是复制，旁边的地图按钮照旧；改过场地的，划掉的旧地址不在复制的内容里
{const D=o=>{const P=page(state(show({tt:null,...o})),{m:{}},{now:'2027-01-22T12:00:00'});return P.detail(P.S.events[0])},h=D({city:'广州',venue:'某某剧场(某路1号)',old:{venue:'旧剧场'},site:'某某广场1F'});
  assert.match(h,/data-copy="[^"]*某某剧场\(某路1号\)" data-m="已复制地址"/);assert.match(h,/data-copy="某某广场1F" data-m="已复制地址"/);assert.doesNotMatch(h,/data-copy="[^"]*旧剧场/);assert.doesNotMatch(fs.readFileSync(new URL('../radar/web/index.html',import.meta.url),'utf8'),/label\.to\{position:static/);assert.match(h,/<div class="maps/)}
// 地图：内地和港澳台各记各的默认。港澳台没选过的列出全部，Google 在最前面；有门牌号按门牌号找，画面缩得很远、坐标不准的也一样
{const see=(o,ls={})=>{const P=page(state(show({tt:null,...o})),{m:{}},{now:'2027-01-22T12:00:00',ls});return P.detail(P.S.events[0]).match(/<div class="maps.*?<\/div>/s)[0]},order=h=>[...h.matchAll(/<option value="(\w+)"/g)].map(m=>m[1]).join();
  const tw={city:'台湾',venue:'台北 某音樂',spot:[25.1,121.5,'某音樂','100臺北市某區某路一段94號B1']},cn={spot:[31.2,121.4,'某某剧场','某路1号']},far={map:'"amap"'};
  assert.equal(order(see(cn)),'apple,amap,baidu,qq,google');assert.equal(order(see(tw)),'google,apple,amap,baidu,qq');assert.equal(order(see(tw,far)),'google,apple,amap,baidu,qq');
  assert.match(see(cn,far),/href="iosamap:/);assert.match(see(tw,{...far,map2:'"google"'}),/href="comgooglemaps:\/\/\?q=100%E8%87%BA/);assert.equal(order(see(cn,{map2:'"google"'})),'apple,amap,baidu,qq,google');
  assert.match(see(cn),/comgooglemaps:\/\/\?q=31\.2%2C121\.4"/);assert.match(see({...tw,spot:[null,null,...tw.spot.slice(2)]}),/iosamap:\/\/poi\?[^"]*name=100%E8%87%BA/);
  assert.match(see({city:'香港',venue:'某某 Livehouse（观塘道368号某某中心1楼）'}),/comgooglemaps:\/\/\?q=%E9%A6%99%E6%B8%AF%20[^"]*368/)}
// 过节：祝福、装扮和整页配色同一张日期表，按北京时间，过了换回平常的
{const src=fs.readFileSync(new URL('../radar/web/index.html',import.meta.url),'utf8'),js=src.split('<script id="fest">')[1].split('</script>')[0],els={wear:{innerHTML:''},tip:{innerHTML:''},lit:{innerHTML:'应援棒'}},metas=[{content:'#ffd0e4'},{content:'#53295f'}];
  const document={querySelectorAll:()=>metas,getElementById:i=>els[i]??null,createElement:()=>({}),head:{append:e=>els[e.id]=e}},w={};new Function('window','document','fete',js)(w,document,()=>{});const F=w.fete,at=(d,h='12:00')=>Date.parse(`${d}T${h}:00+08:00`),days=(...l)=>l.map(d=>F.key(at(d))).join();
  assert.equal(days('2026-12-30','2026-12-31','2027-01-01','2027-01-03','2027-01-04'),',eve,ny,ny,');
  // 农历：浏览器自带的历法在 2027 和 2030 年会差一天，用查好的表
  assert.equal(days('2027-02-04','2027-02-05','2027-02-06','2027-02-08','2027-02-09','2027-02-20','2030-02-02','2030-02-03','2030-02-17'),',chuxi,spring,spring,,lantern,chuxi,spring,lantern');
  assert.equal(days('2027-06-09','2027-08-08','2027-09-15','2028-08-08','2029-02-14','2029-06-16','2031-10-01'),'duan,qixi,mid,cat,spring,duan,mid');
  assert.equal(days('2027-02-14','2027-02-22','2027-03-08','2027-03-14','2027-04-01','2027-05-01','2027-05-03','2027-05-04','2027-06-01','2027-10-01','2027-10-04','2027-10-31','2027-12-24','2027-12-25','2027-12-26'),'love,cat,lady,white,fool,work,work,,kids,nation,,hallo,night,xmas,');
  assert.equal(F.key(at('2026-12-30','23:59')),'');assert.equal(F.key(at('2026-12-31','00:00')),'eve');assert.equal(F.key(at('2026-12-31','23:59')),'eve');assert.equal(F.key(at('2027-01-01','00:00')),'ny');
  const heart=els.tip.innerHTML;assert.equal(F(at('2026-12-29')),'');assert.equal(els.wear.innerHTML,'');
  assert.match(F(at('2026-12-31')),/^跨年夜.*2027/);assert.match(els.wear.innerHTML,/path/);assert.match(els.feteCss.textContent,/--pink:hsl/);assert.deepEqual([...els.feteCss.textContent.matchAll(/--top:([^;]+)/g)].map(m=>m[1]),metas.map(m=>m.content));  // 状态栏跟页面最上面一个颜色
  assert.match(F(at('2027-01-01')),/^元旦.*2027 年/);assert.match(els.wear.innerHTML,/2027/);
  assert.match(F(at('2027-12-31')),/2028/);assert.match(F(at('2028-01-01')),/2028 年/);assert.match(els.wear.innerHTML,/2028/);  // 年份跟着日期走
  assert.equal(F(at('2027-01-04')),'');assert.equal(els.wear.innerHTML,'');assert.equal(els.feteCss.textContent,'');assert.match(els.tip.innerHTML,/#heart/);assert.equal(els.lit.innerHTML,'应援棒');assert.deepEqual(metas.map(m=>m.content),['#ffd0e4','#53295f']);
  // 横条由小猫的尾巴串起来，详细页有探头的小猫和挂饰；平日都没有
  F(at('2026-12-31'));for(const x of ['.tw{','.tw::before{','.tw::after{','--tl:url(','[data-f~=top]::after{','#ticket>div::before{','#peek{display:block'])assert.ok(els.feteCss.textContent.includes(x),x);
  // 春节按生肖换装，十二年一轮；除夕还是旧的一年，照除夕的来
  const zoo=new Set();for(const [d,n] of [['2027-02-06','羊'],['2028-01-26','猴'],['2029-02-13','鸡'],['2030-02-03','狗'],['2031-01-23','猪'],['2032-02-11','鼠'],['2033-01-31','牛'],['2034-02-19','虎'],['2035-02-08','兔'],['2036-01-28','龙'],['2037-02-15','蛇'],['2038-02-04','马'],['2039-01-24','羊']]){
    assert.match(F(at(d)),new RegExp(`^春节.*${n}年大吉`));const x=els.wear.innerHTML+els.tip.innerHTML;assert.ok(!/undefined|NaN|\[object/.test(x+els.feteCss.textContent),n);assert.equal(zoo.has(x),d>'2039');zoo.add(x)}
  assert.match(F(at('2027-02-05')),/^除夕/);
  // 每个节日都有一句祝福、一套装扮、一个头顶图案、一样手里举着的和完整的配色
  const seen=new Set(),held=new Set();for(let t=at('2027-01-01');t<at('2028-01-01');t+=864e5){const k=F.key(t);if(!k||seen.has(k))continue;seen.add(k);assert.match(F(t),/喵！.+～$/,k);for(const x of [els.wear.innerHTML,els.tip.innerHTML,els.lit.innerHTML,els.feteCss.textContent])assert.ok(x&&!/undefined|NaN/.test(x),k);held.add(els.lit.innerHTML)}
  assert.deepEqual([...seen].sort(),[...F.all].sort());assert.equal(held.size,F.all.length)}
// 点开一场记一步：返回手势收起的就是这一层；同一下里收起两层、收起后马上又点开，都不会错步。苹果的浏览器把连着的几次后退并成一次，这里照它的来
{globalThis.getComputedStyle=()=>({transform:'none',opacity:1,getPropertyValue:()=>''});globalThis.DOMMatrix=class{m42=0};
  const phone=(opt={})=>{const l=opt.l||[null];let i=opt.i||0,step=0,pop;const clock={t:5000},timers=[],box=opt.box||{},disk={},gone=[];const on={},history={get state(){return l[i]},get length(){return l.length},pushState(s){l.splice(++i);l[i]=s},replaceState(s){l[i]=s},go(n){step=n},back(){step=-1}};
    const P=page(state(show({id:1}),show({id:2})),{m:{}},{now:'2027-01-22T15:00:00',hash:opt.hash,env:{history,setTimeout:f=>timers.push(f),addEventListener:(k,f)=>{on[k]=f;if(k==='popstate')pop=f},performance:{now:()=>clock.t},sessionStorage:{getItem:k=>box[k]??null,setItem:(k,v)=>box[k]=v,removeItem:k=>delete box[k]},localStorage:{getItem:k=>disk[k]??null,setItem:(k,v)=>disk[k]=v},fetch:opt.fetch||(async()=>({ok:true,text:async()=>''})),location:{hash:opt.hash||'',pathname:'/',search:'',replace:u=>gone.push(u)}}});
    P.$('ticket').contains=()=>false;P.$('tell').hidden=true;
    const settle=()=>{for(let k=9;k--;){for(const f of timers.splice(0))f();if(step){i=Math.max(0,i+step);step=0;pop({state:l[i]})}}};
    return {P,box,disk,gone,l,on,clock,get i(){return i},settle,open:k=>{if(!P.pick)P.enter();P.pick=k},swipe:(n=1)=>{i-=n;pop({state:l[i]})}}};
  let q=phone();q.open(1);assert.equal(q.i,1);q.swipe();assert.deepEqual([q.P.pick,q.i],[0,0]);
  q=phone();q.open(1);q.P.leave();q.open(2);q.settle();assert.deepEqual([q.P.pick,q.i],[2,1]);q.swipe();assert.deepEqual([q.P.pick,q.i],[0,0]);  // 刚收起就点下一场
  q=phone();q.open(1);q.P.enter();assert.equal(q.i,2);q.P.leave();q.P.leave();q.settle();assert.equal(q.i,0);q.open(2);assert.equal(q.i,1);q.swipe();assert.deepEqual([q.P.pick,q.i],[0,0]);  // 连着收起两层以后再点开
  q=phone();q.open(1);q.P.enter();q.P.leave();q.P.leave();q.open(2);q.settle();assert.deepEqual([q.P.pick,q.i,q.l.at(-1)],[2,1,{deep:1}]);
  // 网页换了新版、被手机收走重开：还停在那一场，返回一次就回到列表；刚接着打开又被收走的，不再自己打开
  const again1={l:[null,{deep:1}],i:1},kept=n=>({back:JSON.stringify({view:'events',stage:'all',city:'',day:'',tab:'tt',room:'',y:0,at:Date.parse('2027-01-22T14:59:00+08:00'),pick:2,n})});
  q=phone({box:kept(0),l:[null,{deep:1}],i:1});q.P.seek();assert.deepEqual([q.P.pick,q.i],[2,1]);assert.equal(JSON.parse(q.box.back).n,1);q.swipe();assert.deepEqual([q.P.pick,q.i,q.box.back],[0,0,undefined]);
  // 连着点了两下：第二下落在刚升上来的「收起」上，不算；过一会儿再点才收，键盘按的照常
  const press=(q,after,detail=1)=>{let no=0;q.clock.t+=after;q.on.click({detail,timeStamp:q.clock.t,preventDefault(){no=1},stopImmediatePropagation(){}});return no};
  q=phone();assert.equal(press(q,0),0);q.open(1);assert.equal(press(q,300),1);assert.equal(press(q,0,0),0);assert.equal(press(q,500),0);q.P.enter();q.clock.t+=900;q.P.leave();assert.equal(press(q,200),1);assert.equal(press(q,400),0);
  // 点推送进来看新增的，不把上次开着的那场盖在上面；自己换新版带过来的照常接着开
  assert.equal(phone({box:{back:JSON.stringify({...JSON.parse(kept(0).back),swap:0})},hash:'#new=1',...again1}).P.again,0);assert.equal(phone({box:{back:JSON.stringify({...JSON.parse(kept(0).back),swap:1})},hash:'#new=1'}).P.again,2);
  q=phone({box:kept(1),...again1});q.P.seek();assert.equal(q.P.pick,0);
  q=phone({box:kept(0)});q.P.seek();assert.equal(q.P.pick,0);  // 从书签重新打开网址的，从列表开始
  q=phone({box:kept(0),l:[null,{deep:1},{deep:2},{deep:3}],i:3});q.P.seek();q.settle();assert.deepEqual([q.P.pick,q.i],[2,1]);q.swipe();assert.deepEqual([q.P.pick,q.i],[0,0]);  // 开着大图时重开的，多出来的步数退掉
  // 往前划不动开着的；一次退两步就收两层
  q=phone();q.open(1);q.P.enter();q.P.leave();q.P.pick=1;q.settle();q.swipe(-1);q.settle();assert.deepEqual([q.P.pick,q.i],[1,1]);q.P.pick=1;q.P.enter();q.swipe(2);assert.deepEqual([q.P.pick,q.i],[0,0]);
  q=phone({box:kept(0),hash:'#e=1'});q.P.seek();assert.equal(q.P.pick,1);  // 从推送点进来的，看推送的那场
  // 有新版：先取到手再换；正开着、刚点过、新的还没发布好，都先不换
  const fresh=(text,act=()=>{})=>async()=>{act();return {ok:true,text:async()=>text}},swap=async(f,act)=>{const q=phone({fetch:fresh('<html data-ver="w">',()=>act?.(q))});f?.(q);await q.P.renew('w');return q.gone};
  assert.deepEqual(await swap(),['/?v=w']);assert.deepEqual(await swap(q=>q.open(1)),[]);assert.deepEqual(await swap(null,q=>q.open(1)),[]);assert.deepEqual(await swap(q=>q.P.touched=Date.parse('2027-01-22T14:59:58+08:00')),[]);
  q=phone({fetch:fresh('<html data-ver="v">')});await q.P.renew('w');assert.deepEqual(q.gone,[]);q=phone({fetch:async()=>{throw Error('断网')}});await q.P.renew('w');assert.deepEqual(q.gone,[]);  // 断着网不硬换，也不耽误下一次
  let bad=1;q=phone({fetch:async()=>({ok:true,text:async()=>{if(bad--)throw Error('断在半路');return '<html data-ver="w">'}})});await q.P.renew('w');assert.deepEqual(q.gone,[]);await q.P.renew('w');assert.deepEqual(q.gone,['/?v=w']);
  assert.deepEqual(await swap(q=>{q.open(1);q.swipe()}),[]);  // 刚用手机的返回关掉一场，多半马上要点下一场
  q=phone({fetch:fresh('<html data-ver="w">')});await q.P.renew('w','{"now":"2"}');assert.deepEqual([q.gone,q.disk.last],[['/?v=w'],'{"now":"2"}']);  // 换过去以前先把场次存好，新网页一打开就有列表
  for(const f of ['.hh','.tx p'])assert.match(fs.readFileSync(new URL('../radar/web/index.html',import.meta.url),'utf8'),new RegExp(`[,}]${f.replace('.','\\.')}[^{}]*\\{pointer-events:none\\}`))}  // 整张卡片都点得开
console.log('ok');
