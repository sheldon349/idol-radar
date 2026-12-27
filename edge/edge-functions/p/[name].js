import {relay} from '../../relay.js';
export function onRequest(c) {
  const name = decodeURIComponent(new URL(c.request.url).pathname).split('/').pop();
  if (!/^(a_)?\w{1,60}\.(jpg|webp)$/.test(name)) return new Response('未找到', {status: 404});
  return relay(c, `p/${name}`, 604800, 'public, max-age=31536000, immutable');  // 图片的名字就是编号，内容不会变
}
