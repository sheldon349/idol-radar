import {relay} from '../relay.js';
export function onRequest(c) { return relay(c, 'state.json', 60); }
