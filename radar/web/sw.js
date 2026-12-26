// 没信号时也能打开：先走网络，连不上或等了 5 秒就用上次存下的
addEventListener('install',e=>{skipWaiting();e.waitUntil(caches.open('v1').then(c=>c.addAll(['./','kuaile.woff2','icon.svg'])))});
const pics=()=>caches.open('p'),keep=async(c,q,r)=>{await c.put(q,r);const k=await c.keys();if(k.length>900)for(const x of k.slice(0,60))await c.delete(x)};  // 海报取过一次就留着
addEventListener('fetch',e=>{const q=e.request,u=new URL(q.url);if(q.method==='GET'&&u.origin===location.origin&&/\/p\/[\w]+\.(jpg|webp)$/.test(u.pathname))return e.respondWith(pics().then(async c=>await c.match(q)||fetch(q).then(r=>{if(r.ok)e.waitUntil(keep(c,q,r.clone()));return r})));
  if(q.method==='GET'&&u.origin===location.origin&&/\/cast\.json$/.test(u.pathname))return e.respondWith(caches.open('cast').then(async c=>await c.match(q)||fetch(q).then(async r=>{if(r.ok){for(const x of await c.keys())await c.delete(x);await c.put(q,r.clone())}return r})));
  if(q.method!=='GET'||u.origin!==location.origin||/\.(json|ics)$/.test(u.pathname))return;
  const k=q.mode==='navigate'?'./':q,net=fetch(q).then(async r=>{if(r.ok)try{await (await caches.open('v1')).put(k,r.clone())}catch{}else if(r.status>499)throw Error(r.status);return r});e.waitUntil(net.catch(()=>0));
  e.respondWith(Promise.race([net,new Promise((_,no)=>setTimeout(no,5000))]).catch(()=>caches.match(k).then(r=>r||fetch(q))))});
