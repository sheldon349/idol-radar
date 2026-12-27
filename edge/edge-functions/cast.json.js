import {relay} from '../relay.js';
export function onRequest(c) { return relay(c, 'cast.json', 60); }
