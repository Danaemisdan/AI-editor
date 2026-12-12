const { app, BrowserWindow, Menu, dialog, shell, session } = require('electron');
const { spawn, execSync } = require('child_process');
const fs = require('fs');
const http = require('http');
const net = require('net');
const path = require('path');
const { getHardwareFingerprint } = require('./hardware_id');

let mainWindow = null;
let pyProc = null;
let serverPort = 8001;

function resolveEngineDir() {
  const packaged = path.join(process.resourcesPath || '', 'engine');
  if (fs.existsSync(path.join(packaged, 'main.py'))) return packaged;
  const sibling = path.resolve(__dirname, '..', 'dist_protected');
  if (fs.existsSync(path.join(sibling, 'main.py'))) return sibling;
  return path.resolve(__dirname, '..');
}

function findFreePort() {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

function findPythonBinary(engineDir) {
  const venvPy = process.platform === 'win32'
    ? path.join(engineDir, '.venv', 'Scripts', 'python.exe')
    : path.join(engineDir, '.venv', 'bin', 'python');
  if (fs.existsSync(venvPy)) return venvPy;
  const cands = process.platform === 'win32'
    ? ['python', 'python3']
    : ['/Library/Frameworks/Python.framework/Versions/3.13/bin/python3', '/opt/homebrew/bin/python3', 'python3', 'python'];
  for (const bin of cands) {
    try {
      execSync(`"${bin}" --version`, { stdio: 'ignore' });
      return bin;
    } catch (_) {}
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

function waitForBackend(port, retries = 80) {
  return new Promise((resolve, reject) => {
    let attempts = 0;
    const poll = () => {
      attempts += 1;
      const req = http.get(`http://127.0.0.1:${port}/api/health`, (res) => {
        if (res.statusCode === 200) return resolve();
        retry();
      });
      req.on('error', retry);
      req.setTimeout(900, () => { req.destroy(); retry(); });
    };
    const retry = () => {
      if (attempts >= retries) return reject(new Error('Backend failed to start on port ' + port));
      setTimeout(poll, 450);
    };
    poll();
  });
}

function buildMenu(baseUrl) {
  const template = [
    {
      label: 'CineCut Studio',
      submenu: [
        { label: 'Editor Workspace', click: () => mainWindow && mainWindow.loadURL(`${baseUrl}/studio`) },
        { label: 'Template Store & Packs', click: () => mainWindow && mainWindow.loadURL(`${baseUrl}/`) },
        { type: 'separator' },
        {
          label: 'Open Workspace Folder',
          click: () => shell.openPath(resolveEngineDir()),
        },
        { role: 'quit' },
      ],
    },
    {
      label: 'View',
      submenu: [
        { role: 'reload' },
        { role: 'toggleDevTools' },
        { type: 'separator' },
        { role: 'togglefullscreen' },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

async function bootDesktopApp() {
  const engineDir = resolveEngineDir();
  const hw = getHardwareFingerprint();
  serverPort = await findFreePort();
  const baseUrl = `http://127.0.0.1:${serverPort}`;

  session.defaultSession.webRequest.onBeforeSendHeaders((details, callback) => {
    details.requestHeaders['X-Device-Fingerprint'] = hw.fingerprint;
    details.requestHeaders['X-Device-Hostname'] = hw.hostname;
    callback({ requestHeaders: details.requestHeaders });
  });

  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1080,
    minHeight: 720,
    backgroundColor: '#0b0d12',
    title: 'CineCut Studio',
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
    },
  });

  mainWindow.loadFile(path.join(__dirname, 'splash.html'));
  buildMenu(baseUrl);

  const pyBin = findPythonBinary(engineDir);
  try {
    execSync(`"${pyBin}" desktop_app/launcher.py --update-only`, { cwd: engineDir, timeout: 20000, stdio: 'ignore' });
  } catch (_) {}

  pyProc = spawn(pyBin, ['main.py', 'web', '--port', String(serverPort)], {
    cwd: engineDir,
    env: {
      ...process.env,
      PYTHONUNBUFFERED: '1',
      CINECUT_BUYER_APP: '1',
      CINECUT_HW_FINGERPRINT: hw.fingerprint,
      CINECUT_HW_HOST: hw.hostname,
      CINECUT_HW_OS: hw.os_platform,
    },
    stdio: 'pipe',
  });

  pyProc.on('error', (err) => {
    dialog.showErrorBox('CineCut Engine Error', `Could not launch Python engine (${pyBin}): ${err.message}`);
  });

  try {
    await waitForBackend(serverPort);
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.loadURL(`${baseUrl}/studio`);
    }
  } catch (err) {
    dialog.showErrorBox(
      'CineCut Engine Startup Timeout',
      `Ensure Python 3.10+, FastAPI dependencies, and FFmpeg are installed.\n\n${err.message}`
    );
  }
}

function stopBackend() {
  if (!pyProc) return;
  try {
    if (process.platform === 'win32') {
      execSync(`taskkill /pid ${pyProc.pid} /T /F`, { stdio: 'ignore' });
    } else {
      pyProc.kill('SIGTERM');
    }
  } catch (_) {}
  pyProc = null;
}

app.whenReady().then(bootDesktopApp);
app.on('will-quit', stopBackend);
app.on('window-all-closed', () => {
  stopBackend();
  app.quit();
});
