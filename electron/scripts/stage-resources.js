'use strict';
// Copy the PyInstaller onedir backend into electron/resources/backend-dist so
// electron-builder can pick it up as an extraResource. Run before packaging.
const fs = require('fs');
const path = require('path');

const src = path.join(__dirname, '..', '..', 'dist', 'song-scrubber-backend');
const dst = path.join(__dirname, '..', 'resources', 'backend-dist');

if (!fs.existsSync(src)) {
  console.error(`Missing frozen backend at ${src}.\nBuild it first: pyinstaller packaging/song_scrubber.spec`);
  process.exit(1);
}
fs.rmSync(dst, { recursive: true, force: true });
fs.mkdirSync(path.dirname(dst), { recursive: true });
fs.cpSync(src, dst, { recursive: true });
console.log(`staged backend: ${src} -> ${dst}`);
