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
console.log('ok');
