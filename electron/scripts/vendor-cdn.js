'use strict';
// Download the exact-pinned wavesurfer assets into frontend/vendor/ so the app
// runs fully offline (no unpkg CDN). Run from electron/:  npm run vendor
// Re-run to refresh; the files are committed so CI/offline builds don't fetch.
const fs = require('fs');
const path = require('path');
const https = require('https');

const VERSION = '7.8.6';
const OUT = path.join(__dirname, '..', '..', 'frontend', 'vendor');
const FILES = [
  // UMD build — defines the global `WaveSurfer` used by index.html.
  { url: `https://unpkg.com/wavesurfer.js@${VERSION}/dist/wavesurfer.min.js`, name: 'wavesurfer.umd.js', must: 'WaveSurfer' },
  // Self-contained ESM regions plugin (no sibling imports).
  { url: `https://unpkg.com/wavesurfer.js@${VERSION}/dist/plugins/regions.esm.js`, name: 'regions.esm.js', must: 'region' },
];

function download(url, redirects = 0) {
  return new Promise((resolve, reject) => {
    if (redirects > 5) return reject(new Error('too many redirects: ' + url));
    https.get(url, (res) => {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
        res.resume();
        const next = new URL(res.headers.location, url).toString();
        return resolve(download(next, redirects + 1));
      }
      if (res.statusCode !== 200) { res.resume(); return reject(new Error(`${res.statusCode} for ${url}`)); }
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => resolve(Buffer.concat(chunks)));
    }).on('error', reject);
  });
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  for (const f of FILES) {
    process.stdout.write(`fetching ${f.name} … `);
    const buf = await download(f.url);
    if (!buf.toString('utf8').includes(f.must)) {
      throw new Error(`sanity check failed for ${f.name}: missing "${f.must}"`);
    }
    fs.writeFileSync(path.join(OUT, f.name), buf);
    console.log(`${buf.length} bytes ✓`);
  }
  console.log(`vendored wavesurfer ${VERSION} into ${OUT}`);
})().catch((e) => { console.error('vendor failed:', e.message); process.exit(1); });
