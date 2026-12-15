// SPDX-License-Identifier: MIT
import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeResearch } from '../scripts/research-source.mjs';
import { normalizeSource } from '../lib/core.mjs';

const examples = [
  ['youtube', 'youtu.be/aB3dEfg_hI-', 'www.youtube.com/watch?v=aB3dEfg_hI-'],
  ['instagram', 'instagram.com/user/reels/aB3dE/', 'www.instagram.com/reel/aB3dE/'],
  ['threads', 'threads.net/@user/post/abcD', 'www.threads.com/@user/post/abcD'],
  ['tiktok', 'm.tiktok.com/@creator/video/12345678', 'www.tiktok.com/@creator/video/12345678'],
  ['facebook', 'm.facebook.com/watch?v=123456', 'www.facebook.com/watch/?v=123456'],
  ['x', 'twitter.com/user/status/123456/video/1', 'x.com/user/status/123456'],
  ['vimeo', 'vimeo.com/123456/', 'vimeo.com/123456'],
  ['reddit', 'old.reddit.com/r/test/comments/ab345/test_title/', 'www.reddit.com/r/test/comments/ab345/'],
  ['bluesky', 'bsky.app/profile/user.example/post/3abc345678912', 'bsky.app/profile/user.example/post/3abc345678912'],
  ['bilibili', 'm.bilibili.com/video/BV1234567890?p=3', 'www.bilibili.com/video/BV1234567890/?p=3']
];
for (const [platform, path, expected] of examples) {
  test('research link normalization — '+platform, () => {
    const url = 'https://'+path+(path.includes('?')?'&':'?')+'utm_source=example#part';
    const result = normalizeResearch(url);
    assert.equal(result.platform, platform);
    assert.equal(result.url, 'https://'+expected);
    assert.deepEqual(normalizeResearch(result.url), result);
  });
}

test('shorts, watch pages and youtu.be refer to the same item', () => {
  const expected = normalizeResearch('https://youtu.be/aB3dEfg_hI-');
  for (const path of ['shorts/aB3dEfg_hI-', 'watch?v=aB3dEfg_hI-&list=example']) {
    assert.deepEqual(normalizeResearch('https://www.youtube.com/'+path), expected);
  }
});

test('reject profiles, ambiguous or indirect sources and arbitrary hosts', () => {
  for (const raw of [
    'https://www.instagram.com/creator/', 'https://www.youtube.com/playlist?list=abc',
    'https://www.youtube.com/watch?v=aB3dEfg_hI-&v=aB3dEfg_hI-',
    'https://www.tiktok.com/@creator', 'https://vm.tiktok.com/key123/',
    'https://fb.watch/key123/', 'https://www.instagram.com/share/reel/key123/',
    'https://youtube.com.example.org/watch?v=aB3dEfg_hI-', 'file:///sample.mp4',
    'https://vimeo.com:443/123456', 'https://x.com/user/status/123456/video/2',
    'http://vimeo.com/123456', 'https://user@vimeo.com/123456',
    'https://vimeo.com/../123456', 'https://vimeo.com/%2e%2e/123456',
    'https://127.0.0.1/video.mp4', 'https://www.bilibili.com/video/BV1234567890?p=0'
  ]) assert.throws(() => normalizeResearch(raw), raw);
});

test('new local platforms never extend the web service allowlist', () => {
  for (const [,path] of examples.slice(5)) assert.throws(() => normalizeSource('https://'+path));
});
