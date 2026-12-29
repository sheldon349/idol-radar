// 网页推送。node ring.js key：取公钥（第一次会生成一对）；node ring.js send state.json：发给订阅了那个城市的设备；node ring.js check 网址：走一遍全程；node ring.js said 文件：取访客写的反馈
import crypto from 'node:crypto';
import fs from 'node:fs';

const b64 = x => Buffer.from(x).toString('base64url'), raw = x => Buffer.from(x, 'base64url'), sleep = ms => new Promise(r => setTimeout(r, ms));
const hkdf = (salt, key, info, n) => Buffer.from(crypto.hkdfSync('sha256', key, salt, info, n));

// RFC 8291：内容只有那台设备解得开
export function seal(text, p256dh, auth, salt = crypto.randomBytes(16), mine = null) {
  const me = crypto.createECDH('prime256v1');
  if (mine) me.setPrivateKey(mine); else me.generateKeys();
  const them = raw(p256dh), pub = me.getPublicKey();
  const ikm = hkdf(raw(auth), me.computeSecret(them), Buffer.concat([Buffer.from('WebPush: info\0'), them, pub]), 32);
  const key = hkdf(salt, ikm, 'Content-Encoding: aes128gcm\0', 16), nonce = hkdf(salt, ikm, 'Content-Encoding: nonce\0', 12);
  const c = crypto.createCipheriv('aes-128-gcm', key, nonce), body = Buffer.concat([c.update(text), c.update(Buffer.from([2])), c.final(), c.getAuthTag()]);
  return Buffer.concat([salt, Buffer.from([0, 0, 16, 0, pub.length]), pub, body]);
}

// RFC 8292：说明是谁发的
export function pass(endpoint, keys, site, now = Date.now()) {
  const pub = raw(keys.pub), key = crypto.createPrivateKey({format: 'jwk', key: {kty: 'EC', crv: 'P-256', d: keys.priv, x: b64(pub.subarray(1, 33)), y: b64(pub.subarray(33))}});
  const head = `${b64('{"typ":"JWT","alg":"ES256"}')}.${b64(JSON.stringify({aud: new URL(endpoint).origin, exp: Math.floor(now / 1000) + 43200, sub: site}))}`;
  return `vapid t=${head}.${b64(crypto.sign('sha256', Buffer.from(head), {key, dsaEncoding: 'ieee-p1363'}))}, k=${keys.pub}`;
}

// 返回 1 送到了；0 这次没成；-1 这台设备已经不收了
export async function post(to, note, keys, site, go = fetch) {
  for (let i = 0; i < 3; i++) {
    try {
      const r = await go(to.e, {method: 'POST', signal: AbortSignal.timeout(10000), body: seal(JSON.stringify(note), to.p, to.a),
        headers: {Authorization: pass(to.e, keys, site), 'Content-Encoding': 'aes128gcm', 'Content-Type': 'application/octet-stream', TTL: note.s ? '1800' : '86400', Urgency: 'high'}});
      if (r.ok) return 1;
      if (r.status === 404 || r.status === 410) return -1;
      if (r.status !== 429 && r.status < 500) { console.log('未送达', new URL(to.e).host, r.status, (await r.text()).slice(0, 120)); return 0; }
    } catch {}
    await sleep(1000 * (i + 1));
  }
  return 0;
}

// 这台设备该收到什么：只要它选的城市、开启之后的；一次超过三条就并成一条
export function notes(to, news) {
  const mine = news.filter(x => x.n > to.at && (!to.c.length || x.c.some(c => to.c.includes(c))));
  if (mine.length < 4) return mine.map(x => ({t: x.t, b: x.b, h: `e=${x.id}${x.k ? `&t=${x.k}` : ''}`, g: `${x.id}${x.s ? 's' : ''}`, ...(x.s ? {s: 1} : {})}));
  return [{t: `${mine.length} 条新消息`, b: mine.slice(0, 8).map(x => x.t).join('\n') + (mine[8] ? `\n还有 ${mine.length - 8} 条，点按查看` : ''), h: `new=${[...new Set(mine.map(x => x.id))].join(',')}`, g: `n${mine[0].n}`}];
}

// now：盯票程序查到的，这几条马上发，不动 cursor
export async function send(store, rung, site, go = fetch, now = false) {
  const last = now ? 0 : (await store.get('cursor', {type: 'json', consistency: 'strong'}))?.n, top = Math.max(0, ...rung.map(x => x.n));
  if (last == null) return void await store.setJSON('cursor', {n: top});
  const news = rung.filter(x => x.n > last);
  if (!news.length) return {news: 0};
  const [keys, old, {blobs}] = await Promise.all([store.get('keys', {type: 'json', consistency: 'strong'}), store.get('book', {type: 'json', consistency: 'strong'}), store.list({prefix: 'to/', consistency: 'strong'})]);
  const book = {}, all = f => Promise.all(Array.from({length: 24}, async (_, i) => { for (let k = i; k < blobs.length; k += 24) await f(blobs[k]); }));
  await all(async ({key, etag}) => { const v = old?.[key]?.tag === etag ? old[key] : await store.get(key, {type: 'json', consistency: 'strong'}); if (v?.e) book[key] = {...v, tag: etag}; });  // 没变过的不用再读一遍
  const sum = {news: news.length, to: Object.keys(book).length, ok: 0, bad: 0, gone: 0};
  await all(async ({key}) => {
    for (const x of book[key] ? notes(book[key], news) : []) {
      const r = await post(book[key], x, keys, site, go);
      if (r < 0) { sum.gone++; delete book[key]; await store.delete(key); return; }
      sum[r ? 'ok' : 'bad']++;
    }
  });
  if (!now) await store.setJSON('cursor', {n: top});
  if (JSON.stringify(book) !== JSON.stringify(old || {})) await store.setJSON('book', book);
  return sum;
}

export async function makeKeys(store) {
  let k = await store.get('keys', {type: 'json', consistency: 'strong'});
  if (k) return k;
  const e = crypto.createECDH('prime256v1'); e.generateKeys();
  k = {pub: b64(e.getPublicKey()), priv: b64(Buffer.concat([Buffer.alloc(32), e.getPrivateKey()]).subarray(-32))};
  await store.setJSON('keys', k, {onlyIfNew: true});
  return k;
}

// 访客写的反馈：手机已经收到的先删掉，其余的交出去，最早的在前。放了两周的不再留
export async function said(store, done = [], now = Date.now()) {
  const {blobs} = await store.list({prefix: 'say/', consistency: 'strong'}), out = [];
  for (const {key} of blobs.sort((a, b) => a.key < b.key ? -1 : 1)) {
    if (done.includes(key) || now - parseInt(key.slice(4)) > 14 * 864e5) { await store.delete(key); continue; }
    const v = out.length < 20 && await store.get(key, {type: 'json', consistency: 'strong'});
    if (v?.t) out.push({k: key, ...v});
  }
  return out;
}

// 在 Mozilla 的推送服务上开一个临时地址，当成一台设备，从订阅到收到走一遍
async function check(store, site) {
  const keys = await makeKeys(store), me = crypto.createECDH('prime256v1'); me.generateKeys();
  const auth = crypto.randomBytes(16), ws = new WebSocket('wss://push.services.mozilla.com/'), got = [], more = [];
  ws.onmessage = m => { const d = JSON.parse(m.data); (more.shift() || (x => got.push(x)))(d); };
  const next = async kind => { for (;;) { const d = got.shift() || await Promise.race([new Promise(r => more.push(r)), sleep(15000).then(() => { throw Error(`等不到 ${kind}`); })]); if (d.messageType === kind) return d; } };
  await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = e => no(Error(`推送服务连不上 ${e.message || ''} ${e.error?.cause?.message || ''}`)); });
  ws.send(JSON.stringify({messageType: 'hello', uaid: '', use_webpush: true})); await next('hello');
  ws.send(JSON.stringify({messageType: 'register', channelID: crypto.randomUUID(), key: keys.pub}));
  const {pushEndpoint: endpoint} = await next('register');
  const call = async d => { const r = await fetch(`${site}/push`, {method: 'POST', headers: {origin: site, 'content-type': 'application/json'}, body: JSON.stringify(d)}); if (!r.ok) throw Error(`订阅接口 ${r.status} ${(await r.text()).slice(0, 200)}`); };
  const key = `to/${crypto.createHash('sha256').update(endpoint).digest('hex')}`;
  await call({endpoint, keys: {p256dh: b64(me.getPublicKey()), auth: b64(auth)}, cities: ['自检']});
  const to = await store.get(key, {type: 'json', consistency: 'strong'});
  if (to?.e !== endpoint || to.c[0] !== '自检') throw Error('订阅没有存下来');
  if (await post(to, {t: '自检'}, keys, site) !== 1) throw Error('推送服务没有接收');
  const d = raw((await next('notification')).data), pub = d.subarray(21, 86);
  const ikm = hkdf(auth, me.computeSecret(pub), Buffer.concat([Buffer.from('WebPush: info\0'), me.getPublicKey(), pub]), 32), s = d.subarray(0, 16);
  const c = crypto.createDecipheriv('aes-128-gcm', hkdf(s, ikm, 'Content-Encoding: aes128gcm\0', 16), hkdf(s, ikm, 'Content-Encoding: nonce\0', 12));
  c.setAuthTag(d.subarray(-16));
  if (JSON.parse(Buffer.concat([c.update(d.subarray(86, -16)), c.final()]).subarray(0, -1)).t !== '自检') throw Error('收到的内容不对');
  await call({endpoint, off: 1});
  if (await store.get(key, {consistency: 'strong'})) throw Error('退订没有生效');
  ws.close();
}

export async function open(token, name = 'idol-radar') {
  let heard = false;  // EdgeOne 有没有回过话。一次都没有的，是网络不通，不是令牌的事
  for (const u of ['https://pages-api.edgeone.ai/v1', 'https://pages-api.cloud.tencent.com/v1']) try {
    const r = await fetch(u, {method: 'POST', signal: AbortSignal.timeout(15000), headers: {'Content-Type': 'application/json', Authorization: `Bearer ${token}`}, body: JSON.stringify({Action: 'DescribePagesProjects', PageNumber: 1, PageSize: 10, Filters: [{Name: 'Name', Values: [name]}]})});
    heard ||= r.status < 500;
    const d = await r.json(), id = (d.Data?.Response || d).Projects?.find(p => p.Name === name)?.ProjectId;
    if (id) return (await import('@edgeone/pages-blob')).default.getStore({name: 'push', projectId: id, token});
  } catch {}
  throw Error(heard ? '找不到 EdgeOne 项目' : '连不上 EdgeOne');
}

if (process.argv[1] === import.meta.filename) {
  const [, , what, arg] = process.argv, site = process.env.SITE || 'https://www.diouleida.com';
  try {
    const store = await open(process.env.TOKEN);
    if (what === 'key') { console.log((await makeKeys(store)).pub); if (!await store.get('cursor', {consistency: 'strong'})) await store.setJSON('cursor', {n: Date.now()}); }  // 从这一刻起的都会发
    if (what === 'check') { await check(store, arg || site); console.log('推送自检通过'); }
    if (what === 'send' || what === 'now') console.log(JSON.stringify(await send(store, JSON.parse(fs.readFileSync(arg, 'utf8')).rung || [], site, fetch, what === 'now') || '从下一条开始发送'));
    if (what === 'said') fs.writeFileSync(arg, JSON.stringify(await said(store, JSON.parse(fs.readFileSync(arg, 'utf8')))));  // 内容只写进文件，不打印
    process.exit(0);
  } catch (e) { console.error(`${e.name}: ${e.message}`.replaceAll(process.env.TOKEN || '\0', '***').slice(0, 400)); process.exit(1); }
}
