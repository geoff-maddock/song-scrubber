'use strict';
// Electron main process: own the lifecycle of the Python backend sidecar and
// show it in a window. Additive to the existing web app — `uvicorn` dev mode is
// untouched; in SS_DEV mode this just attaches to a manually-run uvicorn.
const { app, BrowserWindow, dialog, shell, Menu, ipcMain } = require('electron');
const path = require('path');
const fs = require('fs');
const net = require('net');
const http = require('http');
const { spawn } = require('child_process');

// Native "Save scrubbed song" dialog, invoked from the renderer via preload.
ipcMain.handle('ss:saveExport', async (_e, { filename, bytes }) => {
  const { canceled, filePath } = await dialog.showSaveDialog(win || undefined, {
    title: 'Save clean song',
    defaultPath: filename || 'song_scrubbed.mp3',
    filters: [{ name: 'MP3 audio', extensions: ['mp3'] }],
  });
  if (canceled || !filePath) return { canceled: true };
  await fs.promises.writeFile(filePath, Buffer.from(bytes));
  return { canceled: false, path: filePath };
});

const DEV = process.env.SS_DEV === '1';
const SMOKE = process.env.SS_SMOKE === '1'; // headless self-test: load then quit
const isWin = process.platform === 'win32';

let backend = null;       // sidecar child process (prod mode)
let backendPort = null;
let win = null;

// Append our own + the backend's output to a log file under userData/logs, so
// problems are debuggable even though the packaged app has no console.
let logStream = null;
function logPath() {
  return path.join(app.getPath('userData'), 'logs', 'electron.log');
}
function logLine(s) {
  const line = `${new Date().toISOString()} ${s}\n`;
  try {
    if (!logStream) {
      fs.mkdirSync(path.dirname(logPath()), { recursive: true });
      logStream = fs.createWriteStream(logPath(), { flags: 'a' });
    }
    logStream.write(line);
  } catch (_) {}
  process.stdout.write(line);
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

function sidecarBin() {
  if (process.env.SS_SIDECAR_BIN) return process.env.SS_SIDECAR_BIN; // local prod test
  const exe = 'song-scrubber-backend' + (isWin ? '.exe' : '');
  // stage-resources.js copies the PyInstaller onedir CONTENTS into
  // resources/backend-dist/, so the exe sits directly there (next to _internal/).
  return path.join(process.resourcesPath, 'backend-dist', exe);
}

function waitForHealth(port, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolve, reject) => {
    const attempt = () => {
      const req = http.get(
        { host: '127.0.0.1', port, path: '/api/health', timeout: 1500 },
        (res) => {
          res.resume();
          if (res.statusCode === 200) resolve();
          else retry();
        }
      );
      req.on('error', retry);
      req.on('timeout', () => { req.destroy(); retry(); });
    };
    const retry = () => {
      if (Date.now() > deadline) reject(new Error('Backend did not become healthy in time'));
      else setTimeout(attempt, 300);
    };
    attempt();
  });
}

async function startBackend() {
  if (DEV) {
    // Attach to a developer's `uvicorn backend.main:app --reload`. Never spawn
    // or kill it — that process is owned by the developer.
    const url = process.env.SS_DEV_URL || 'http://127.0.0.1:8000';
    backendPort = Number(new URL(url).port) || 8000;
    await waitForHealth(backendPort, 30000);
    return `http://127.0.0.1:${backendPort}`;
  }
  const bin = sidecarBin();
  const port = await getFreePort();
  backendPort = port;
  const env = Object.assign({}, process.env, {
    SS_HOST: '127.0.0.1',
    SS_PORT: String(port),
    SS_DATA_DIR: app.getPath('userData'),
  });
  logLine(`[main] spawning backend: ${bin} (port ${port}, data ${env.SS_DATA_DIR})`);
  backend = spawn(bin, [], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  backend.stdout.on('data', (d) => logLine('[backend] ' + d.toString().trimEnd()));
  backend.stderr.on('data', (d) => logLine('[backend] ' + d.toString().trimEnd()));
  backend.on('error', (err) => logLine(`[main] backend spawn error: ${err.message}`));
  backend.on('exit', (code) => {
    backend = null;
    logLine(`[main] backend exited (code ${code})`);
    if (!app.isQuitting) {
      dialog.showErrorBox(
        'Song Scrubber',
        `The audio engine stopped unexpectedly (exit ${code}).\n\nLog: ${logPath()}`
      );
      app.quit();
    }
  });
  // First launch loads heavy native libs (ctranslate2/onnx) — allow a generous budget.
  await waitForHealth(port, 60000);
  return `http://127.0.0.1:${port}`;
}

function killBackend() {
  if (!backend || backend.killed) return;
  const pid = backend.pid;
  if (isWin) {
    try { spawn('taskkill', ['/pid', String(pid), '/T', '/F']); } catch (_) {}
  } else {
    try { backend.kill('SIGTERM'); } catch (_) {}
    setTimeout(() => { try { backend && backend.kill('SIGKILL'); } catch (_) {} }, 3000);
  }
}

function createWindow(url) {
  win = new BrowserWindow({
    width: 1100, height: 840, minWidth: 880, minHeight: 600,
    backgroundColor: '#0e1116',
    title: 'Song Scrubber',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  // Pin the renderer to the localhost backend; send any external links to the OS browser.
  const sameOrigin = (u) => u.startsWith(`http://127.0.0.1:${backendPort}`);
  win.webContents.setWindowOpenHandler(({ url: u }) => {
    if (!sameOrigin(u)) shell.openExternal(u);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (e, u) => {
    if (!sameOrigin(u)) { e.preventDefault(); shell.openExternal(u); }
  });

  if (SMOKE) {
    win.webContents.on('console-message', (_e, level, message) => {
      if (level >= 2 || /Refused|Content Security|CSP/i.test(message)) {
        console.log('[renderer] ' + message);
      }
    });
    win.webContents.once('did-finish-load', async () => {
      let probe = '{}';
      try {
        probe = await win.webContents.executeJavaScript(
          'JSON.stringify({ws: typeof window.WaveSurfer, regions: typeof window.RegionsPlugin, ss: !!(window.ss && window.ss.saveExport)})'
        );
      } catch (e) { probe = 'eval-failed: ' + e.message; }
      console.log('SS_ELECTRON_SMOKE_OK ' + probe);
      setTimeout(() => app.quit(), 400);
    });
    win.webContents.once('did-fail-load', (_e, code, desc) => {
      console.log(`SS_ELECTRON_SMOKE_FAIL ${code} ${desc}`);
      app.quit();
    });
  }

  win.loadURL(url);
  win.on('closed', () => { win = null; });
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (win) { if (win.isMinimized()) win.restore(); win.focus(); }
  });

  app.whenReady().then(async () => {
    try {
      const url = await startBackend();
      createWindow(url);
    } catch (err) {
      dialog.showErrorBox(
        'Song Scrubber failed to start',
        `${(err && err.message) || err}\n\nLogs: ${app.getPath('logs')}`
      );
      app.quit();
    }
    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0 && backendPort) {
        createWindow(`http://127.0.0.1:${backendPort}`);
      }
    });
  });

  app.on('before-quit', () => { app.isQuitting = true; });
  app.on('will-quit', killBackend);
  app.on('window-all-closed', () => { app.quit(); });
}
