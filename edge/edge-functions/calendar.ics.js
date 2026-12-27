import {relay} from '../relay.js';
// 订阅日历。?city=上海 只留这个城市的场次
export function onRequest(c) {
  const city = new URL(c.request.url).searchParams.get('city');
  return relay(c, 'calendar.ics', 600, 'no-cache', city && (t => t.replace(/^X-WR-CALNAME:.*$/m, `X-WR-CALNAME:地偶场次 ${city.replace(/[^\p{L}\p{N}]/gu, '')}`).replace(/BEGIN:VEVENT\r\n[\s\S]*?END:VEVENT\r\n/g, e => e.includes(`\r\nCATEGORIES:${city}\r\n`) ? e : '')));
}
