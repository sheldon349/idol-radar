// 网页里的数据逻辑：不开浏览器，把脚本里的函数取出来跑几种真实遇到过的情况
import assert from 'node:assert/strict';
import fs from 'node:fs';

function page(state,cast,{now,hash='',ls={}}={}){
  let src=fs.readFileSync(new URL('../radar/web/index.html',import.meta.url),'utf8').split('<script>')[1].split('</script>')[0].trim();
  src=src.slice(1,-1).replace(/^go\(view\);[\s\S]*$/m,'');
  const chain=()=>{const f=function(){return p};const p=new Proxy(f,{get:(t,k)=>k===Symbol.toPrimitive?()=>'':k===Symbol.iterator?function*(){}:k==='hidden'?false:k==='length'?0:k==='then'?undefined:k in store?store[k]:p,set:(t,k,v)=>{store[k]=v;return true},apply:()=>p,construct:()=>p});const store={};return p};
  const els={};
  const document={documentElement:Object.assign(Object.create(null),{dataset:{cloud:'https://github.com/x/y',ver:'v'},classList:{contains:()=>false,toggle(){},add(){},remove(){}},style:{setProperty(){}}}),hidden:false,getElementById:id=>els[id]??=chain(),querySelector:()=>null,querySelectorAll:()=>[],addEventListener(){},createElement:()=>chain(),fonts:{}};
  const localStorage={getItem:k=>ls[k]??null,setItem:(k,v)=>ls[k]=v},sessionStorage={getItem:()=>null,setItem(){},removeItem(){}};
  const RealDate=Date;class D extends RealDate{constructor(...a){a.length?super(...a):super(D.t)}static now(){return D.t}}D.t=now?RealDate.parse(now+'+08:00'):RealDate.now();
  const G=new Function('__state','__cast','env',`const {document,location,localStorage,sessionStorage,navigator,matchMedia,addEventListener,setInterval,setTimeout,clearTimeout,IntersectionObserver,Date,performance,history,CSS,fetch,scrollTo,scrollY,innerHeight,innerWidth}=env;`+src+`;S=mark(__state);W={v:S.cast,m:__cast};return {get S(){return S},set S(x){S=x},set city(x){city=x},set stage(x){stage=x},set view(x){view=x},set day(x){day=x},$,castOf,facesOf,card,detail,span,tail,over,ebb,clock,onNow,next1,due,mark,inStage,inCity,fresh1,onSale,tba,vague,weeks,program,hm,hall,goal,soon,ticket,drawNext,troupe,seenAt,dueDay,dueIn,isFree,buyOf,postOf,utc,today,at,perkOf,phase,town,asked,drawEvents,lined}`);
  return G(state,cast,{document,location:{hash,hostname:'x',protocol:'https:',href:'https://x/',pathname:'/',search:''},localStorage,sessionStorage,navigator:{userAgent:'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Safari',maxTouchPoints:5},matchMedia:()=>({matches:false}),addEventListener(){},setInterval(){},setTimeout(){},clearTimeout(){},IntersectionObserver:class{observe(){}disconnect(){}},Date:D,performance:{now:()=>5000},history:{pushState(){},replaceState(){}},CSS:{escape:x=>x},fetch:async()=>({}),scrollTo(){},scrollY:0,innerHeight:800,innerWidth:400});
}

const show=(o)=>({id:1,title:'某某公演',date:'2027-01-23',city:'上海',venue:'某某剧场',open:'13:30',start:'14:00',end:'18:00',lineup:['甲团','乙团'],prices:[],tags:[],sources:[{kind:'主催',author:'某主催',url:'https://weibo.com/1/A',at:'2027-01-01T00:00:00'}],who:{},...o});
const state=(...events)=>({now:'2027-01-23T15:00:00+08:00',events,homes:{},cast:'1',push:{cities:[]},accounts:[],log:[],config:{groups:[]}});

// 推送先到、网页还没更新：按同一段编号里最大的比（港台的编号从八十万起）
for(const [ids,want] of [[[698,800003,900006],true],[[699,900006],false],[[698],true]])
  assert.equal(page(state(...ids.map(id=>show({id}))),{m:{}},{hash:'#new=699',now:'2027-01-23T15:00:00'}).due(),want);

// 有一组当天没有任何在籍成员：照样画得出来
{const e=show({who:{甲团:'7',乙团:'8'}}),m={7:{m:[['1','甲一','','红','','','2027-01-17']]},8:{m:[['2','乙一','','蓝','']]}};
  const P=page(state(e),{m},{now:'2027-01-23T15:00:00'});assert.ok(P.facesOf(P.S.events[0],'甲团')[0].u);assert.match(P.card(P.S.events[0]),/甲团|某某公演/)}

// 写明的结束时间已经包括终演后特典：不再往后加两小时
{const P=page(state(),{m:{}},{now:'2027-01-23T20:00:00'}),f=o=>P.span(show({start:'19:00',last:1160,...o}));
  assert.deepEqual(f({end:'21:00',aft:[1170,1260]}),[1140,1160,1]);assert.deepEqual(f({end:'20:00'}),[1140,1200,1])}

// 两个舞台不是同时开门的：看哪个舞台，就写哪个的入场和开演；一样的不另写
{const t=(n,at)=>({pic:'',hall:n,rows:[{a:840,b:860,n:'甲团'}],...at&&{at}}),f=(...x)=>page(state(show({tt:[t('一厅',x[0]),t('二厅',x[1])]})),{m:{}});
  let P=f(['11:10','11:40'],['11:30','12:00']);assert.match(P.detail(P.S.events[0]),/入场 11:10，开演 11:40/);P=f();assert.doesNotMatch(P.detail(P.S.events[0]),/<p class="mt">入场/)}

// 主办还没出时间表：各团自己公布的上台时间写在她们的特典前面；出了时间表就不另外写
const words=(e,...t)=>{const m=Object.fromEntries(t.map((x,i)=>[7+i,{m:[],t:{'2027-01-23':[x]}}])),P=page(state(show({who:{甲团:'7',乙团:'8'},...e})),m,{now:'2027-01-23T12:00:00'});return P.detail(P.S.events[0]).replace(/<[^>]*>/g,'')};
{const t=[[1060,1180,'','',865,885],[1090,1180,'终','',950]];
  assert.match(words({},...t),/17:40–19:40甲团演出 14:25–14:45平特18:10–19:40乙团演出 15:50终特/);
  assert.doesNotMatch(words({tt:[{pic:'x',rows:[{n:'丙团',a:840,b:860}]}]},...t),/演出 1/);
  const m={7:{m:[],t:{'2027-01-23':[[900,960,'平','',865,885],[1060,1180,'终','',865,885]]}}},P=page(state(show({who:{甲团:'7'}})),m,{now:'2027-01-23T12:00:00'});  // 分两段特典的，只写一遍
  assert.equal(P.detail(P.S.events[0]).split('<i>演出</i>').length,2)}

// 总表整体顺延过，团还照旧表写着特典 19:40，那会儿别人还在演：听总表的终特 20:05。写明平特的、大半段都在终演以前的照旧
{const tt=[{pic:'x',rows:[{n:'甲团',a:845,b:870},{n:'乙团',a:1110,b:1200},{n:'终演后特典',a:1205,b:1380,rest:1}]}];
  for(const [a,z,k,want] of [[1180,1380,'','终特'],[1180,1320,'终','终特'],[1180,1380,'平','平特 19:40–23:00'],[900,1000,'','平特 15:00–16:40'],[1150,1220,'','平特 19:10–20:20'],[1210,1300,'终','终特 20:10–21:40']])
    assert.equal(words({end:null,last:1200,aft:[1205,1380],tt},[a,z,k,'',845]).match(/甲团正在演出(.*?)18:30/)[1],want);
  // 倒数第二组：刚下台就开特典，最后一组还在演，写的就是平特
  const late=[{pic:'x',rows:[{n:'甲团',a:1120,b:1140},{n:'乙团',a:1150,b:1200},{n:'终演后特典',a:1205,b:1380,rest:1}]}];
  assert.match(words({end:null,last:1200,aft:[1205,1380],tt:late},[1160,1300,'','',1120]),/甲团正在演出平特 19:20–21:40/)}
// 过节：祝福、装扮和整页配色同一张日期表，按北京时间，过了换回平常的
{const src=fs.readFileSync(new URL('../radar/web/index.html',import.meta.url),'utf8'),js=src.split('<script id="fest">')[1].split('</script>')[0],els={wear:{innerHTML:''},tip:{innerHTML:''}},metas=[{content:'#ffd0e4'},{content:'#53295f'}];
  const document={querySelectorAll:()=>metas,getElementById:i=>els[i]??null,createElement:()=>({}),head:{append:e=>els[e.id]=e}},w={};new Function('window','document','fete',js)(w,document,()=>{});const F=w.fete,at=(d,h='12:00')=>Date.parse(`${d}T${h}:00+08:00`),days=(...l)=>l.map(d=>F.key(at(d))).join();
  assert.equal(days('2026-12-30','2026-12-31','2027-01-01','2027-01-03','2027-01-04'),',eve,ny,ny,');
  // 农历：浏览器自带的历法在 2027 和 2030 年会差一天，用查好的表
  assert.equal(days('2027-02-04','2027-02-05','2027-02-06','2027-02-08','2027-02-09','2027-02-20','2030-02-02','2030-02-03','2030-02-17'),',chuxi,spring,spring,,lantern,chuxi,spring,lantern');
  assert.equal(days('2027-06-09','2027-08-08','2027-09-15','2028-08-08','2029-02-14','2029-06-16','2031-10-01'),'duan,qixi,mid,cat,spring,duan,mid');
  assert.equal(days('2027-02-14','2027-02-22','2027-03-08','2027-03-14','2027-04-01','2027-05-01','2027-05-03','2027-05-04','2027-06-01','2027-10-01','2027-10-04','2027-10-31','2027-12-24','2027-12-25','2027-12-26'),'love,cat,lady,white,fool,work,work,,kids,nation,,hallo,night,xmas,');
  assert.equal(F.key(at('2026-12-30','23:59')),'');assert.equal(F.key(at('2026-12-31','00:00')),'eve');assert.equal(F.key(at('2026-12-31','23:59')),'eve');assert.equal(F.key(at('2027-01-01','00:00')),'ny');
  const heart=els.tip.innerHTML;assert.equal(F(at('2026-12-29')),'');assert.equal(els.wear.innerHTML,'');
  assert.match(F(at('2026-12-31')),/^跨年夜.*2027/);assert.match(els.wear.innerHTML,/path/);assert.match(els.feteCss.textContent,/--pink:hsl/);assert.notEqual(metas[0].content,'#ffd0e4');
  assert.match(F(at('2027-01-01')),/^元旦.*2027 年/);assert.match(els.wear.innerHTML,/2027/);
  assert.match(F(at('2027-12-31')),/2028/);assert.match(F(at('2028-01-01')),/2028 年/);assert.match(els.wear.innerHTML,/2028/);  // 年份跟着日期走
  assert.equal(F(at('2027-01-04')),'');assert.equal(els.wear.innerHTML,'');assert.equal(els.feteCss.textContent,'');assert.match(els.tip.innerHTML,/#heart/);assert.deepEqual(metas.map(m=>m.content),['#ffd0e4','#53295f']);
  // 横条有贴纸、丝带和挂饰，详细页有探头的小猫和挂饰；平日都没有
  F(at('2026-12-31'));for(const x of ['.rod::before{','.rod::after{','#ticket>div::before{','#peek{display:block'])assert.ok(els.feteCss.textContent.includes(x),x);
  // 春节按生肖换装，十二年一轮；除夕还是旧的一年，照除夕的来
  const zoo=new Set();for(const [d,n] of [['2027-02-06','羊'],['2028-01-26','猴'],['2029-02-13','鸡'],['2030-02-03','狗'],['2031-01-23','猪'],['2032-02-11','鼠'],['2033-01-31','牛'],['2034-02-19','虎'],['2035-02-08','兔'],['2036-01-28','龙'],['2037-02-15','蛇'],['2038-02-04','马'],['2039-01-24','羊']]){
    assert.match(F(at(d)),new RegExp(`^春节.*${n}年大吉`));const x=els.wear.innerHTML+els.tip.innerHTML;assert.ok(!/undefined|NaN|\[object/.test(x+els.feteCss.textContent),n);assert.equal(zoo.has(x),d>'2039');zoo.add(x)}
  assert.match(F(at('2027-02-05')),/^除夕/);
  // 每个节日都有一句祝福、一套装扮、一个头顶图案和完整的配色
  const seen=new Set();for(let t=at('2027-01-01');t<at('2028-01-01');t+=864e5){const k=F.key(t);if(!k||seen.has(k))continue;seen.add(k);assert.match(F(t),/喵！.+～$/,k);for(const x of [els.wear.innerHTML,els.tip.innerHTML,els.feteCss.textContent])assert.ok(x&&!/undefined|NaN/.test(x),k)}
  assert.deepEqual([...seen].sort(),[...F.all].sort())}
console.log('ok');
