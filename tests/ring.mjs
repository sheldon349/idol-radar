// 网页推送的发送部分：加密结果和标准文档里的例子一致；谁该收到、收到几条、失效的地址怎么处理
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {makeKeys, notes, open, pass, said, seal, send} from '../edge/ring.js';

const raw = x => Buffer.from(x, 'base64url');
assert.equal(seal('When I grow up, I want to be a watermelon', 'BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4', 'BTBZMqHH6r4Tts7J_aSIgg', raw('DGv6ra1nlYgDCS1FRnbzlw'), raw('yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw')).toString('base64url'),
  'DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN');

class Box {
  constructor() { this.m = new Map(); this.reads = 0; }
  async get(k) { this.reads++; return this.m.has(k) ? JSON.parse(this.m.get(k)) : null; }
  async setJSON(k, v, o) { if (!(o?.onlyIfNew && this.m.has(k))) this.m.set(k, JSON.stringify(v)); }
  async delete(k) { this.m.delete(k); }
  async list({prefix}) { return {blobs: [...this.m].filter(([k]) => k.startsWith(prefix)).map(([key, v]) => ({key, etag: crypto.createHash('md5').update(v).digest('hex')}))}; }
}
const box = new Box(), keys = await makeKeys(box);
assert.deepEqual(await makeKeys(box), keys);
const [head, body, sig] = /t=(\S+),/.exec(pass('https://web.push.apple.com/abc', keys, 'https://site.example', 0))[1].split('.');
const spki = crypto.createPublicKey({format: 'jwk', key: {kty: 'EC', crv: 'P-256', x: raw(keys.pub).subarray(1, 33).toString('base64url'), y: raw(keys.pub).subarray(33).toString('base64url')}});
assert.ok(crypto.verify('sha256', Buffer.from(`${head}.${body}`), {key: spki, dsaEncoding: 'ieee-p1363'}, raw(sig)));
assert.deepEqual(JSON.parse(raw(body)), {aud: 'https://web.push.apple.com', exp: 43200, sub: 'https://site.example'});

const device = async (name, c, at = 1) => { const e = crypto.createECDH('prime256v1'); e.generateKeys(); const to = {e: `https://web.push.apple.com/${name}`, p: e.getPublicKey().toString('base64url'), a: crypto.randomBytes(16).toString('base64url'), c, at}; await box.setJSON(`to/${name}`, to); return to; };
const bell = (n, city, more = {}) => ({n, id: n, c: [city], t: `新场次 ${n}`, b: '正文', ...more});
const got = [], go = async (u, o) => { got.push(u.split('/').pop()); assert.equal(o.headers['Content-Encoding'], 'aes128gcm'); return {ok: !u.endsWith('gone') && !u.endsWith('bad'), status: u.endsWith('gone') ? 410 : 400, text: async () => ''}; };
await device('sh', ['上海']); await device('all', []); await device('late', ['上海'], 50); await device('gone', ['上海']); await device('bad', ['北京']);
assert.equal(await send(box, [bell(5, '上海')], 'https://s', go), undefined);  // 刚装好：以前的不补发
assert.deepEqual(got, []);
assert.deepEqual(await send(box, [bell(5, '上海')], 'https://s', go), {news: 0});
assert.deepEqual(await send(box, [bell(5, '上海'), bell(10, '上海'), bell(11, '北京')], 'https://s', go), {news: 2, to: 5, ok: 3, bad: 1, gone: 1});
assert.deepEqual(got.sort(), ['all', 'all', 'bad', 'gone', 'sh']);
assert.equal(box.m.has('to/gone'), false);
got.length = box.reads = 0;
await send(box, [bell(10, '上海'), bell(60, '上海', {s: 1})], 'https://s', go);
assert.deepEqual([got.sort(), box.reads], [['all', 'late', 'sh'], 3]);  // 没变过的设备不重新读
const was = box.m.get('cursor');
assert.equal((await send(box, [bell(20, '上海', {k: '319456'})], 'https://s', go, true)).news, 1);  // 盯票查到的马上发，不影响别的
assert.equal(box.m.get('cursor'), was);
assert.equal(notes({c: [], at: 0}, [bell(20, '上海', {k: '319456'})])[0].h, 'e=20&t=319456');
const many = notes({c: ['上海'], at: 0}, [1, 2, 3, 4].map(n => bell(n, '上海')));
assert.deepEqual([many.length, many[0].t, many[0].h], [1, '4 条新消息', 'new=1,2,3,4']);
assert.deepEqual(notes({c: ['上海'], at: 0}, [bell(7, '上海', {s: 1})]), [{t: '新场次 7', b: '正文', h: 'e=7', g: '7s', s: 1}]);

// 访客写的反馈：最早的在前；手机收到了的、放了两周的删掉
const mail = new Box(), T = 1798000000000, put = (at, t) => mail.setJSON(`say/${at}-ab`, {t, w: '', n: '', at});
await put(T - 1000, '第二条'); await put(T - 5000, '第一条'); await put(T - 15 * 864e5, '太久的'); await mail.setJSON('keys', {pub: 'x'});
assert.deepEqual((await said(mail, [], T)).map(x => x.t), ['第一条', '第二条']);
assert.deepEqual((await said(mail, [`say/${T - 5000}-ab`, 'keys'], T)).map(x => x.k), [`say/${T - 1000}-ab`]);
assert.deepEqual([...mail.m.keys()], [`say/${T - 1000}-ab`, 'keys']);

// 打不开项目时，分清是令牌不对还是网络不通：cloud.py 照这句话告诉人要不要换令牌
const real = globalThis.fetch, none = async () => { throw new TypeError('fetch failed'); }, no = status => async () => new Response('{"Code": 1}', {status}), html = async () => new Response('<html>', {status: 502});
for (const [a, b, want] of [[none, none, '连不上 EdgeOne'], [html, none, '连不上 EdgeOne'], [no(200), no(401), '找不到 EdgeOne 项目'], [none, no(401), '找不到 EdgeOne 项目']]) {
  const turns = [a, b]; globalThis.fetch = (...x) => turns.shift()(...x);
  await assert.rejects(open('x'), {message: want});
}
globalThis.fetch = real;
console.log('ok');
