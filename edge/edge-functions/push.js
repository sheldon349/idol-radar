import blob from '@edgeone/pages-blob';
import {often} from '../relay.js';
// 开启、改城市、关闭推送。每台设备一份：接收地址、加密用的公钥、选的城市
const say = (status, error) => new Response(JSON.stringify(error ? {error} : {ok: true}), {status, headers: {'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store'}});
const host = u => { try { return new URL(u).host } catch { return '' } };
const PUSH = /^https:\/\/([\w-]+\.push\.apple\.com|fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|[\w-]+\.notify\.windows\.com)\/\S{10,900}$/;  // 只往这几家的推送服务发

export async function onRequestPost({request}) {
  if (host(request.headers.get('origin')) !== host(request.url)) return say(403, '请在网页内操作');
  let d;
  try {
    const text = await request.text();
    if (text.length > 4000) return say(413, '内容过长');
    d = JSON.parse(text);
  } catch { return say(400, '操作失败，请重试'); }
  const e = String(d?.endpoint || ''), {p256dh: p, auth: a} = d?.keys || {}, c = d?.cities;
  if (!PUSH.test(e)) return say(400, '此浏览器暂不支持推送');
  if (!d.off && !(/^[\w-]{86,88}=?$/.test(p) && /^[\w-]{21,24}={0,2}$/.test(a) && Array.isArray(c) && c.length < 41 && c.every(x => typeof x === 'string' && /^[\p{L}]{1,12}$/u.test(x)))) return say(400, '操作失败，请重试');
  if (await often('push', request, 30)) return say(429, '操作过于频繁，请稍后再试');
  const key = 'to/' + [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(e)))].map(x => x.toString(16).padStart(2, '0')).join('');
  try {
    const store = blob.getStore('push');
    if (d.off) await store.delete(key);
    else await store.setJSON(key, {e, p: p.replace(/=+$/, ''), a: a.replace(/=+$/, ''), c: [...new Set(c)], at: Date.now()});
    return say(200);
  } catch (x) { console.log('推送设置没有存成', x.name, x.code, x.message); }
  return say(502, '暂时无法保存，请稍后重试');
}
