// SPDX-License-Identifier: MIT
// Local research CLI only. Do not expand the public server's allowlist.
import { readFileSync, createWriteStream } from 'node:fs';
import { pipeline } from 'node:stream/promises';
import { Transform } from 'node:stream';
import { pathToFileURL } from 'node:url';
import { isMediaURL, normalizeSource } from '../lib/core.mjs';
import { resolveMedia } from '../lib/providers.mjs';
import { openURL } from '../lib/network.mjs';

const failure = () => { throw new Error('Use an exact, public HTTPS video link.'); };
export function normalizeResearch(raw) {
  if (typeof raw !== 'string' || raw.length > 2048 || !/^https:\/\/[a-z0-9.-]+\//i.test(raw) ||
      /[\s\\\x00-\x1f]/.test(raw) || /\/\.{1,2}(?:\/|$)|%/i.test(raw.split(/[?#]/)[0])) failure();
  const u = new URL(raw);
  if (u.username || u.password || u.port || u.searchParams.getAll('v').length > 1) failure();
  const h = u.hostname, p = u.pathname;
  let m;
  if (['twitter.com','www.twitter.com','mobile.twitter.com','x.com','www.x.com'].includes(h) &&
      (m = p.match(/^\/([A-Za-z0-9_]{1,24}|i\/web)\/status\/(\d{5,24})(?:\/video\/1)?\/?$/))) {
    return {platform:'x', id:m[2], url:'https://x.com/'+m[1]+'/status/'+m[2]};
  }
  if (['vimeo.com','www.vimeo.com'].includes(h) && (m = p.match(/^\/(\d{3,15})\/?$/)))
    return {platform:'vimeo',id:m[1],url:'https://vimeo.com/'+m[1]};
  if (['bilibili.com','www.bilibili.com','m.bilibili.com'].includes(h) &&
      (m = p.match(/^\/video\/(BV[A-Za-z0-9]{10}|av\d{1,14})\/?$/))) {
    const part = u.searchParams.get('p') || '1';
    if (!/^[1-9]\d{0,3}$/.test(part) || u.searchParams.getAll('p').length > 1) failure();
    return {platform:'bilibili',id:m[1]+'-'+part,url:'https://www.bilibili.com/video/'+m[1]+'/?p='+part};
  }
  if (['reddit.com','www.reddit.com','old.reddit.com'].includes(h) &&
      (m=p.match(/^\/r\/([\w-]{2,40})\/comments\/([a-z0-9]{4,16})(?:\/[\w-]+)?\/?$/)))
    return {platform:'reddit',id:m[2],url:'https://www.reddit.com/r/'+m[1]+'/comments/'+m[2]+'/'};
  if (h === 'bsky.app' && (m=p.match(/^\/profile\/([a-z0-9.-]{3,160}|did:plc:[a-z0-9]{24})\/post\/([a-z0-9]{13})\/?$/)))
    return {platform:'bluesky',id:m[2],url:'https://bsky.app/profile/'+m[1]+'/post/'+m[2]};
  if (['www.facebook.com','facebook.com','m.facebook.com'].includes(h) && p==='/watch') u.pathname='/watch/';
  const s = normalizeSource(u.href);
  if (['vm.tiktok.com','vt.tiktok.com','fb.watch'].includes(h) ||
      (p.startsWith('/share/') && s.platform !== 'threads')) failure();
  if (s.platform === 'facebook' && !/^\/(reel\/[\w-]+|[\w.-]+\/videos\/\d+|watch)\/?$/.test(p)) failure();
  return s;
}
async function getThreads(s) {
  if (s.platform !== 'threads') failure();
  const {items} = await resolveMedia(s, {});
  const stream = await openURL(items[0].url,{validate: v => isMediaURL(v),timeoutMs:45000});
  let bytes = 0;
  const guard = new Transform({transform(chunk, enc, done){
    bytes += chunk.length;
    if (bytes > 500*1024*1024) return done(Object.assign(new Error('limit'),{code:'TOO_LARGE'}));
    done(null,chunk);
  }});
  await pipeline(stream, guard, createWriteStream('source.mp4',{flags:'wx',mode:0o600}));
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const source = normalizeResearch(readFileSync(0,'utf8').trim());
    if (process.argv[2] === '--threads') await getThreads(source);
    console.log(JSON.stringify(source));
  } catch (error) {
    console.error(['SOURCE_RATE_LIMITED','SOURCE_BLOCKED','TOO_LARGE'].includes(error.code) ? error.code : 'UNAVAILABLE');
    process.exitCode=1;
  }
}
