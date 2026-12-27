import {shelf} from '../relay.js';
import SET from '../settings.js';
// 问题反馈：发到邮箱。同一个地址十分钟内最多三条
const say = (status, error) => new Response(JSON.stringify(error ? {error} : {ok: true}), {status, headers: {'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store'}});
const host = u => { try { return new URL(u).host } catch { return '' } };

async function often(ip) {
  const box = await shelf(), key = `https://radar.cache/say/${encodeURIComponent(ip || 'x')}`;
  if (!box) return false;
  const r = await box.match(key).catch(() => null), n = r?.ok ? +await r.text() || 0 : 0;
  if (n >= 3) return true;
  await box.put(key, new Response(String(n + 1), {headers: {'cache-control': 's-maxage=600'}})).catch(() => {});
  return false;
}

export async function onRequestPost({request}) {
  if (!SET.RESEND_KEY || !SET.MAIL_TO) return say(503, '反馈功能暂未开放');
  if (host(request.headers.get('origin')) !== host(request.url)) return say(403, '请在网页内提交');
  let d;
  try {
    const raw = await request.text();
    if (raw.length > 6000) return say(413, '内容过长，请精简后重试');
    d = JSON.parse(raw);
  } catch { return say(400, '提交失败，请重试'); }
  if (d?.site) return say(200);  // 看不见的格子，只有自动程序会填
  const line = (v, n) => String(v ?? '').replace(/\s+/g, ' ').trim().slice(0, n), text = String(d?.text ?? '').trim().slice(0, 1000);
  if (text.length < 2) return say(400, '请填写问题描述');
  if (await often(request.headers.get('eo-connecting-ip') || request.eo?.clientIp)) return say(429, '提交过于频繁，请稍后再试');
  try {
    const r = await fetch('https://api.resend.com/emails', {method: 'POST', signal: AbortSignal.timeout?.(10000),
      headers: {Authorization: `Bearer ${SET.RESEND_KEY}`, 'Content-Type': 'application/json', 'User-Agent': 'idol-radar'},
      body: JSON.stringify({from: '地偶雷达 <onboarding@resend.dev>', to: [SET.MAIL_TO], subject: `问题反馈：${line(text, 30)}`,
        text: [text, d.who && `联系方式：${line(d.who, 80)}`, `—\n${line(d.note, 200)}`].filter(Boolean).join('\n\n')})});
    if (r.ok) return say(200);
    console.log('发信失败', r.status);
  } catch (e) { console.log('发信失败', e.name); }
  return say(502, '提交失败，请稍后重试');
}
