import SET from './settings.js';  // 上线时生成
// 数据和图片由扫描程序放在 GitHub。这里替访客去取，取到的在附近的节点留一会儿，下一位直接用
const TYPE = {json: 'application/json; charset=utf-8', ics: 'text/calendar; charset=utf-8', jpg: 'image/jpeg', webp: 'image/webp'};
export const shelf = () => caches.open('radar').catch(() => null);
// 同一个地址十分钟内最多几次
export async function often(what, request, most) {
  const box = await shelf(), key = `https://radar.cache/${what}/${encodeURIComponent(request.headers.get('eo-connecting-ip') || request.eo?.clientIp || 'x')}`;
  if (!box) return false;
  const r = await box.match(key).catch(() => null), n = r?.ok ? +await r.text() || 0 : 0;
  if (n >= most) return true;
  await box.put(key, new Response(String(n + 1), {headers: {'cache-control': 's-maxage=600'}})).catch(() => {});
  return false;
}
const wait = ms => ({signal: AbortSignal.timeout?.(ms)});

async function fetchFrom(name, ttl) {
  const urls = [`${SET.SOURCE}${name}?t=${Math.floor(Date.now() / ttl / 1000)}`];
  if (/^(state|cast)\.json$/.test(name)) urls.push(`https://raw.githubusercontent.com/${SET.REPO}/page/${name}`);
  let gone = false;
  for (const u of urls) try {
    const r = await fetch(u, wait(8000));
    if (r.ok) return [await r.arrayBuffer(), r.headers.get('etag')];
    gone = r.status === 404;
  } catch {}
  return [null, gone];
}

export async function relay({request, waitUntil}, name, ttl, keep = 'no-cache', change) {
  if (!/^(GET|HEAD)$/.test(request.method)) return new Response(null, {status: 405, headers: {allow: 'GET, HEAD'}});
  const key = `https://radar.cache/${name}`, box = await shelf();
  let r = box && await box.match(key).catch(() => null), body, tag;
  if (r?.ok) [body, tag] = [await r.arrayBuffer(), r.headers.get('etag')];
  else {
    [body, tag] = await fetchFrom(name, ttl);
    if (!body) return new Response(tag ? '未找到' : '暂时无法获取', {status: tag ? 404 : 502, headers: {'cache-control': 'no-store', 'content-type': 'text/plain; charset=utf-8'}});
    const put = box?.put(key, new Response(body.slice(0), {headers: {'cache-control': `s-maxage=${ttl}`, ...(tag ? {etag: tag} : {})}})).catch(() => {});
    if (put) waitUntil?.(put);
  }
  const headers = {'content-type': TYPE[name.split('.').pop()], 'cache-control': keep, 'x-content-type-options': 'nosniff'};
  if (change) return new Response(change(new TextDecoder().decode(body)), {headers});
  if (tag) headers.etag = tag;
  const plain = t => (t || '').replace(/^W\//, '');
  if (tag && plain(request.headers.get('if-none-match')) === plain(tag)) return new Response(null, {status: 304, headers});
  return new Response(request.method === 'HEAD' ? null : body, {headers});
}
