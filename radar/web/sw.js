// 没信号时也能打开。自己的站点连不上或太慢，就换别的线路取同一份数据
addEventListener('install',e=>{skipWaiting();e.waitUntil(caches.open('v1').then(c=>c.addAll(['./','kuaile.woff2','icon.svg'])))});
Promise.any=Promise.any||(l=>new Promise((yes,no)=>{let k=l.length;l.forEach(p=>Promise.resolve(p).then(yes,()=>--k||no()))}));  // 旧内核没有
let slow=0;  // 上次发现自己的站点不通是什么时候：十分钟内不再久等
const wait=ms=>new Promise(r=>setTimeout(r,Date.now()-slow<6e5?Math.min(ms,500):ms)),
  own=q=>fetch(q,q.mode==='navigate'?{}:{signal:AbortSignal.timeout?.(2e4)}).then(r=>{if(r.status>499)throw Error(r.status);slow=0;return r}),
  repo='%REPO%',fresh={cache:'no-store',credentials:'omit',referrerPolicy:'no-referrer'};
// 先走自己的站点；失败了马上换，或者过了几毫秒还没回来就一起试，谁先回来用谁
const first=(net,more)=>{let done=0;const fail=net.then(()=>{done=1;return new Promise(()=>{})},()=>0);
  return Promise.any([net,...more.map(([ms,go])=>Promise.race([wait(ms),fail]).then(()=>{if(done)throw 0;slow=Date.now();return go()}).then(r=>{if(!r.ok&&r.type!=='opaque')throw 0;done=1;return r}))])};
const lines=n=>[...['fastly','gcore','testingcf','cdn'].map((h,i)=>[2500+i*1200,()=>fetch(`https://${h}.jsdelivr.net/gh/${repo}@page/${n}`,fresh)]),
  [4300,()=>fetch(`https://api.github.com/repos/${repo}/contents/${n}?ref=page`,{...fresh,headers:{Accept:'application/vnd.github.raw'}})]],data=(q,n)=>first(own(q),lines(n));
// 页面要换新版，自己的站点又不通：从别的线路取，版本对得上才用
const shell=v=>Promise.race([Promise.any(lines('index.html').map(([,go])=>go().then(r=>r.ok?r.text():Promise.reject()).then(t=>t.includes(`data-ver="${v}"`)?t:Promise.reject()))),new Promise((_,no)=>setTimeout(no,8000))])
  .then(async t=>{const r=new Response(t.replace(' data-ver=','%OWN% data-ver='),{headers:{'content-type':'text/html; charset=utf-8'}});try{await (await caches.open('v1')).put('./',r.clone())}catch{}return r});
const pic=(q,[,id,ext])=>first(own(q),id.length>20?[[4000,()=>fetch(`https://wx1.sinaimg.cn/${ext==='webp'?'mw2000':'orj360'}/${id}.jpg`,{mode:'no-cors',credentials:'omit',referrerPolicy:'no-referrer'})]]:[]);
const pics=()=>caches.open('p'),keep=async(c,q,r)=>{await c.put(q,r);const k=await c.keys();if(k.length>900)for(const x of k.slice(0,60))await c.delete(x)};  // 海报取过一次就留着
addEventListener('fetch',e=>{const q=e.request,u=new URL(q.url);if(q.method!=='GET'||u.origin!==location.origin)return;
  if(/\/p\/o_/.test(u.pathname))return;  // 时间表原图：保存、分享的时候才取，不留
  const p=/\/p\/(?:a_)?(\w+)\.(jpg|webp)$/.exec(u.pathname);
  if(p)return e.respondWith(pics().then(async c=>await c.match(q)||pic(q,p).then(r=>{if(r.ok)e.waitUntil(keep(c,q,r.clone()));return r})));
  if(/\/state\.json$/.test(u.pathname))return e.respondWith(data(q,'state.json'));
  if(/\/cast\.json$/.test(u.pathname))return e.respondWith(caches.open('cast').then(async c=>await c.match(q)||data(q,'cast.json').then(async r=>{if(r.ok){for(const x of await c.keys())await c.delete(x);await c.put(q,r.clone())}return r})));
  if(/\.json$/.test(u.pathname))return;
  const k=q.mode==='navigate'?'./':q,v=k==='./'&&u.searchParams.get('v'),net=own(q).then(async r=>{if(r.ok)try{await (await caches.open('v1')).put(k,r.clone())}catch{}return r});e.waitUntil(net.catch(()=>0));
  e.respondWith(Promise.race([net,wait(4000).then(()=>{throw 0})]).catch(()=>caches.match(k).then(async r=>{if(r)slow=Date.now();if(v&&!(r&&(await r.clone().text()).includes(`data-ver="${v}"`)))r=await shell(v).catch(()=>r);return r||fetch(q)})))});
// 收到推送：显示出来；点开直接到那一场
addEventListener('push',e=>{let d={};try{d=e.data.json()}catch{}e.waitUntil(registration.showNotification(d.t||'地偶雷达',{body:d.b||'',icon:'icon-192.png',tag:d.g||'radar',renotify:true,data:d.h||''}))});
addEventListener('notificationclick',e=>{e.notification.close();const h=/^new=/.test(e.notification.data)?e.notification.data+'&n':e.notification.data||'';
  e.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(l=>{const c=l.find(c=>c.visibilityState==='visible')||l[0];if(!c)return clients.openWindow('./'+(h&&'#'+h));if(h)c.postMessage({go:h});return c.focus()}))});
