import SET from '../../settings.js';  // 上线时生成
// 推送里的小图标：替手机去 GitHub 取，取过几次就是收到了几条。有的地方手机打不开 GitHub，自己去取会取不到，被当成没收到
export async function onRequestGet({request}) {
  const u = new URL(request.url), name = u.pathname.split('/').pop();
  if (!/^\d{1,2}\.png$/.test(name)) return new Response('未找到', {status: 404});
  for (let i = 0; i < 2; i++) try {
    const r = await fetch(`https://github.com/${SET.REPO}/releases/download/icon/${name}?${u.search.replace(/\D/g, '').slice(0, 12)}`, {signal: AbortSignal.timeout?.(6000)});
    if (r.ok) return new Response(await r.arrayBuffer(), {headers: {'content-type': 'image/png', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff'}});
    if (r.status === 404) break;
  } catch {}
  return new Response(null, {status: 302, headers: {location: '/icon-192.png', 'cache-control': 'no-store'}});
}
