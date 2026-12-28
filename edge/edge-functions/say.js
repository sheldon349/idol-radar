import blob from '@edgeone/pages-blob';
import {often} from '../relay.js';
// 问题反馈：先存下来，由扫描程序取走，发到开发者的手机上。同一个地址十分钟内最多三条
const say = (status, error) => new Response(JSON.stringify(error ? {error} : {ok: true}), {status, headers: {'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store'}});
const host = u => { try { return new URL(u).host } catch { return '' } };

export async function onRequestPost({request}) {
  if (host(request.headers.get('origin')) !== host(request.url)) return say(403, '请在网页内提交');
  let d;
  try {
    const raw = await request.text();
    if (raw.length > 6000) return say(413, '内容过长，请精简后重试');
    d = JSON.parse(raw);
  } catch { return say(400, '提交失败，请重试'); }
  if (d?.site) return say(200);  // 看不见的格子，只有自动程序会填
  const clean = v => v.replace(/[\ud800-\udbff][\udc00-\udfff]|[\ud800-\udfff]|[\0-\x09\x0b-\x1f\x7f]/g, m => m.length > 1 ? m : '');  // 半个表情和控制字符，手机推送会退回来
  const line = (v, n) => clean(String(v ?? '').replace(/\s+/g, ' ').trim().slice(0, n)), t = clean(String(d?.text ?? '').replace(/\r\n?/g, '\n').trim().slice(0, 800));
  if (t.length < 2) return say(400, '请填写问题描述');
  if (await often('say', request, 3)) return say(429, '提交过于频繁，请稍后再试');
  try {
    const store = blob.getStore('push'), {blobs} = await store.list({prefix: 'say/', consistency: 'strong'});
    if (blobs.length >= 100) return say(429, '近期反馈较多，请稍后再试');
    const at = Date.now();
    await store.setJSON(`say/${at}-${[...crypto.getRandomValues(new Uint8Array(6))].map(x => x.toString(16).padStart(2, '0')).join('')}`, {t, w: line(d.who, 80), n: line(d.note, 200), at});
    return say(200);
  } catch (x) { console.log('反馈没有存成', x.name, x.code, x.message); }
  return say(502, '提交失败，请稍后重试');
}
