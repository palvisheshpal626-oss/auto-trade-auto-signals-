const { app, BrowserWindow, Menu, dialog, ipcMain, session, shell } = require("electron");
const { spawn, execSync } = require("child_process");
const fs = require("fs");
const http = require("http");
const path = require("path");

const BACKEND_HOST = "127.0.0.1";
const BACKEND_PORT = 8000;
const FRONTEND_HOST = "127.0.0.1";
const FRONTEND_PORT = 3000;
const BACKEND_URL = `http://${BACKEND_HOST}:${BACKEND_PORT}`;
const FRONTEND_URL = `http://${FRONTEND_HOST}:${FRONTEND_PORT}`;

const IS_DEV_MODE =
  process.argv.includes("--dev") ||
  process.env.AITS_DEV_MODE === "1" ||
  process.env.NODE_ENV === "development";

// Allow audible MOTI TTS and Web Audio playback inside the native desktop window without gesture blocks
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");

const STATES = {
  STARTING_APPLICATION: "STARTING_APPLICATION",
  BACKEND_STARTING: "BACKEND_STARTING",
  INITIALIZING_DATABASE: "INITIALIZING_DATABASE",
  CONNECTING_MT5: "CONNECTING_MT5",
  INITIALIZING_MARKET_DATA: "INITIALIZING_MARKET_DATA",
  BACKEND_READY: "BACKEND_READY",
  FRONTEND_STARTING: "FRONTEND_STARTING",
  FRONTEND_READY: "FRONTEND_READY",
  DASHBOARD_LOADING: "DASHBOARD_LOADING",
  APPLICATION_READY: "APPLICATION_READY",
  STARTUP_FAILED: "STARTUP_FAILED",
};

let loadingWindow = null;
let mainWindow = null;
let backendProc = null;
let frontendProc = null;
let backendOwned = false;
let frontendOwned = false;
let isQuitting = false;
let startupInFlight = false;
let monitorTimer = null;
let backendRestartCount = 0;
let frontendRestartCount = 0;
let currentState = STATES.STARTING_APPLICATION;

function resolveProjectRoot() {
  const candidates = [
    process.env.AITS_PROJECT_ROOT || "",
    path.resolve(__dirname, ".."),
    path.resolve(app.getAppPath(), ".."),
    path.resolve(process.resourcesPath || "", ".."),
    path.resolve(process.resourcesPath || "", "..", ".."),
    "E:\\AI tool for tr",
  ].filter(Boolean);
  for (const c of candidates) {
    if (
      fs.existsSync(path.join(c, "backend", "app", "main.py")) &&
      fs.existsSync(path.join(c, "frontend", "package.json"))
    ) {
      return c;
    }
  }
  return "E:\\AI tool for tr";
}

function getLogFilePath() {
  const root = resolveProjectRoot();
  const logDir = path.join(root, "logs");
  try {
    fs.mkdirSync(logDir, { recursive: true });
    return path.join(logDir, "desktop_launcher.log");
  } catch {
    return path.join(app.getPath("userData"), "desktop_launcher.log");
  }
}

function logLine(msg) {
  const line = `[${new Date().toISOString()}] ${msg}\n`;
  try {
    fs.appendFileSync(getLogFilePath(), line, "utf8");
  } catch {
    // ignore log write failure
  }
}

function emitState(state, extra = {}) {
  currentState = state;
  const payload = { state, ...extra };
  logLine(`STATE=${state} ${extra.message || ""}`);
  if (loadingWindow && !loadingWindow.isDestroyed()) {
    loadingWindow.webContents.send("launcher:status", payload);
  }
}

function httpGetRaw(url, timeoutMs = 2500) {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout: timeoutMs }, (res) => {
      let body = "";
      res.on("data", (chunk) => (body += chunk));
      res.on("end", () => {
        let json = null;
        try {
          json = JSON.parse(body);
        } catch {
          json = null;
        }
        resolve({
          ok: res.statusCode >= 200 && res.statusCode < 400,
          status: res.statusCode,
          body,
          data: json,
        });
      });
    });
    req.on("error", () => resolve({ ok: false, status: 0, body: "", data: null }));
    req.on("timeout", () => {
      req.destroy();
      resolve({ ok: false, status: 0, body: "", data: null });
    });
  });
}

async function verifyBackendReady() {
  const [h, sys] = await Promise.all([
    httpGetRaw(`${BACKEND_URL}/health`, 2000),
    httpGetRaw(`${BACKEND_URL}/api/v1/system/status`, 2500),
  ]);
  const validHealth = Boolean(h.ok && h.data && h.data.app_name === "AI Autonomous Trading System");
  const validSys = Boolean(sys.ok && sys.data && sys.data.status === "healthy");
  return { ready: validHealth && validSys, healthOk: validHealth, sysOk: validSys };
}

async function verifyFrontendReady() {
  const f = await httpGetRaw(FRONTEND_URL, 2000);
  const validHtml = Boolean(
    f.ok && f.body && (f.body.includes("AI Autonomous Trading") || f.body.includes("/_next/static"))
  );
  return { ready: validHtml, status: f.status };
}

function findListeningPid(port) {
  try {
    const out = execSync(`netstat -ano -p TCP | findstr :${port}`, {
      encoding: "utf8",
      windowsHide: true,
    });
    for (const rawLine of out.split(/\r?\n/)) {
      const parts = rawLine.trim().split(/\s+/);
      if (parts.length >= 5 && parts[1].endsWith(`:${port}`) && parts[3] === "LISTENING") {
        const pid = Number(parts[4]);
        if (Number.isFinite(pid) && pid > 0) return pid;
      }
    }
  } catch {
    // no listening process
  }
  return null;
}

function killTree(pid) {
  if (!pid) return;
  try {
    execSync(`taskkill /PID ${pid} /T /F`, { stdio: "ignore", windowsHide: true });
    logLine(`Terminated owned process tree PID=${pid}`);
  } catch {
    // process may already have exited
  }
}

function runFrontendBuild(frontendDir) {
  return new Promise((resolve) => {
    const npmCmd = process.platform === "win32" ? "npm.cmd" : "npm";
    const child = spawn(npmCmd, ["run", "build"], {
      cwd: frontendDir,
      windowsHide: true,
      shell: true,
    });
    let output = "";
    const push = (d) => {
      output += d.toString();
      if (output.length > 4000) output = output.slice(-4000);
    };
    child.stdout?.on("data", push);
    child.stderr?.on("data", push);
    child.on("close", (code) => resolve({ ok: code === 0, code, output }));
    child.on("error", (err) => resolve({ ok: false, code: -1, output: err.message }));
  });
}

function spawnBackend(root, pyExe) {
  const proc = spawn(
    pyExe,
    ["-m", "uvicorn", "app.main:app", "--host", BACKEND_HOST, "--port", String(BACKEND_PORT)],
    {
      cwd: path.join(root, "backend"),
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    }
  );
  proc._recentLogs = [];
  proc._spawnError = null;
  proc.on("error", (err) => {
    proc._spawnError = err.message;
    logLine(`[backend-spawn-error] ${err.message}`);
  });
  const pushLog = (chunk) => {
    const text = chunk.toString().trim();
    if (!text) return;
    for (const ln of text.split(/\r?\n/).slice(-5)) {
      proc._recentLogs.push(ln);
      if (proc._recentLogs.length > 30) proc._recentLogs.shift();
      logLine(`[backend] ${ln}`);
    }
  };
  proc.stdout?.on("data", pushLog);
  proc.stderr?.on("data", pushLog);
  return proc;
}

function spawnFrontend(feDir) {
  const nextBin = path.join(feDir, "node_modules", "next", "dist", "bin", "next");
  const useNodeDirect = fs.existsSync(nextBin);
  const nextCmd = IS_DEV_MODE ? "dev" : "start";
  const npmScript = IS_DEV_MODE ? "dev" : "start";
  const proc = useNodeDirect
    ? spawn("node", [nextBin, nextCmd, "-H", FRONTEND_HOST, "-p", String(FRONTEND_PORT)], {
        cwd: feDir,
        windowsHide: true,
        stdio: ["ignore", "pipe", "pipe"],
      })
    : spawn("cmd.exe", ["/c", "npm", "run", npmScript], {
        cwd: feDir,
        windowsHide: true,
        stdio: ["ignore", "pipe", "pipe"],
      });
  proc._recentLogs = [];
  proc._spawnError = null;
  proc.on("error", (err) => {
    proc._spawnError = err.message;
    logLine(`[frontend-spawn-error] ${err.message}`);
  });
  const pushLog = (chunk) => {
    const text = chunk.toString().trim();
    if (!text) return;
    for (const ln of text.split(/\r?\n/).slice(-5)) {
      proc._recentLogs.push(ln);
      if (proc._recentLogs.length > 30) proc._recentLogs.shift();
      logLine(`[frontend] ${ln}`);
    }
  };
  proc.stdout?.on("data", pushLog);
  proc.stderr?.on("data", pushLog);
  return proc;
}

async function ensureServicesAndLoadDashboard() {
  if (startupInFlight) return;
  startupInFlight = true;
  try {
    const root = resolveProjectRoot();
    const pyExe = path.join(root, "backend", ".venv", "Scripts", "python.exe");
    const backendMain = path.join(root, "backend", "app", "main.py");
    const feDir = path.join(root, "frontend");
    const nextBuildId = path.join(feDir, ".next", "BUILD_ID");

    // 1. STARTING_APPLICATION
    emitState(STATES.STARTING_APPLICATION, {
      message: `Starting application (${IS_DEV_MODE ? "Development" : "Production"} mode) in ${root}...`,
    });
    if (!fs.existsSync(backendMain)) {
      return emitState(STATES.STARTUP_FAILED, {
        failedStage: "app",
        service: "Backend Source",
        error: `Backend entrypoint not found: ${backendMain}`,
      });
    }
    if (!fs.existsSync(pyExe)) {
      return emitState(STATES.STARTUP_FAILED, {
        failedStage: "app",
        service: "Python Virtual Environment",
        error: `Python executable not found: ${pyExe}`,
      });
    }
    if (!fs.existsSync(path.join(feDir, "package.json"))) {
      return emitState(STATES.STARTUP_FAILED, {
        failedStage: "app",
        service: "Frontend Source",
        error: `Frontend package.json not found in ${feDir}`,
      });
    }
    if (!IS_DEV_MODE && !fs.existsSync(nextBuildId)) {
      emitState(STATES.STARTING_APPLICATION, { message: "frontend/.next missing — running production Next.js build..." });
      const bRes = await runFrontendBuild(feDir);
      if (!bRes.ok) {
        return emitState(STATES.STARTUP_FAILED, {
          failedStage: "app",
          service: "Next.js Production Build",
          error: `next build failed (exit ${bRes.code}).\n${bRes.output.slice(-800)}`,
        });
      }
    }

    // 2. BACKEND_STARTING -> INITIALIZING_DATABASE -> CONNECTING_MT5 -> INITIALIZING_MARKET_DATA -> BACKEND_READY
    emitState(STATES.BACKEND_STARTING, { message: "Starting Python FastAPI backend..." });
    const existingBe = await verifyBackendReady();
    if (existingBe.ready) {
      backendOwned = false;
      logLine("Reusing healthy existing FastAPI backend on port 8000.");
      emitState(STATES.INITIALIZING_DATABASE, { message: "Database stores verified." });
      emitState(STATES.CONNECTING_MT5, { message: "Checking MT5 DEMO connection..." });
      emitState(STATES.INITIALIZING_MARKET_DATA, { message: "Market data services active." });
    } else {
      const occupiedBePid = findListeningPid(BACKEND_PORT);
      if (occupiedBePid && (!backendProc || occupiedBePid !== backendProc.pid)) {
        return emitState(STATES.STARTUP_FAILED, {
          failedStage: "backend",
          service: "FastAPI Backend (8000)",
          error: `Port ${BACKEND_PORT} is occupied by PID ${occupiedBePid}, which is not a healthy AI Autonomous Trading System backend.`,
        });
      }
      if (!backendProc || backendProc.exitCode !== null) {
        backendProc = spawnBackend(root, pyExe);
        backendOwned = true;
        logLine(`Spawned FastAPI backend PID=${backendProc.pid}`);
      }

      const beDeadline = Date.now() + 120000;
      let beReady = false;
      let dbNotified = false;
      let mt5Notified = false;
      while (Date.now() < beDeadline) {
        if (backendProc && backendProc._spawnError) {
          return emitState(STATES.STARTUP_FAILED, {
            failedStage: "backend",
            service: "FastAPI Backend (8000)",
            error: `Failed to spawn Python backend: ${backendProc._spawnError}`,
          });
        }
        if (backendProc && backendProc.exitCode !== null) {
          const tail = (backendProc._recentLogs || []).slice(-12).join("\n");
          return emitState(STATES.STARTUP_FAILED, {
            failedStage: "backend",
            service: "FastAPI Backend (8000)",
            error: `Backend exited unexpectedly (code ${backendProc.exitCode}).\n${tail}`,
          });
        }
        const logsText = (backendProc?._recentLogs || []).join("\n");
        if (!dbNotified && logsText.includes("SQLite WAL store initialized")) {
          dbNotified = true;
          emitState(STATES.INITIALIZING_DATABASE, { message: "Initializing SQLite & DuckDB databases..." });
        }
        if (!mt5Notified && logsText.includes("MT5 IPC")) {
          mt5Notified = true;
          emitState(STATES.CONNECTING_MT5, { message: "Connecting to MT5 DEMO terminal..." });
        }
        const chk = await verifyBackendReady();
        if (chk.ready) {
          emitState(STATES.INITIALIZING_MARKET_DATA, { message: "Initializing M01–M24 market data services..." });
          beReady = true;
          break;
        }
        if (chk.healthOk) {
          emitState(STATES.INITIALIZING_MARKET_DATA, {
            message: "FastAPI HTTP up — initializing M01–M24 market data...",
          });
        }
        await new Promise((r) => setTimeout(r, 900));
      }
      if (!beReady) {
        const tail = (backendProc?._recentLogs || []).slice(-12).join("\n");
        return emitState(STATES.STARTUP_FAILED, {
          failedStage: "backend",
          service: "FastAPI Backend (8000)",
          error: `FastAPI did not pass /health + /api/v1/system/status within 120s.\n${tail}`,
        });
      }
    }
    const mt5Status = await httpGetRaw(`${BACKEND_URL}/api/v1/mt5/status`, 2500);
    const mt5Connected = Boolean(mt5Status.ok && mt5Status.data && mt5Status.data.connected);
    emitState(STATES.BACKEND_READY, {
      message: mt5Connected
        ? "Backend, MT5 DEMO & Market Data ready."
        : "Backend & Market Data ready (MT5 DEMO standby).",
    });

    // 3. FRONTEND_STARTING -> FRONTEND_READY
    emitState(STATES.FRONTEND_STARTING, {
      message: IS_DEV_MODE
        ? "Starting Next.js development server with hot reload (port 3000)..."
        : "Starting Next.js desktop frontend server (port 3000)...",
    });
    const existingFe = await verifyFrontendReady();
    if (existingFe.ready) {
      frontendOwned = false;
      logLine("Reusing healthy existing Next.js frontend on port 3000.");
    } else {
      const occupiedFePid = findListeningPid(FRONTEND_PORT);
      if (occupiedFePid && (!frontendProc || occupiedFePid !== frontendProc.pid)) {
        return emitState(STATES.STARTUP_FAILED, {
          failedStage: "frontend",
          service: "Next.js Frontend (3000)",
          error: `Port ${FRONTEND_PORT} is occupied by PID ${occupiedFePid}, which is not serving the trading dashboard.`,
        });
      }
      if (!frontendProc || frontendProc.exitCode !== null) {
        frontendProc = spawnFrontend(feDir);
        frontendOwned = true;
        logLine(`Spawned Next.js frontend PID=${frontendProc.pid}`);
      }

      const feDeadline = Date.now() + 45000;
      let feReady = false;
      while (Date.now() < feDeadline) {
        if (frontendProc && frontendProc._spawnError) {
          return emitState(STATES.STARTUP_FAILED, {
            failedStage: "frontend",
            service: "Next.js Frontend (3000)",
            error: `Failed to spawn Next.js frontend: ${frontendProc._spawnError}`,
          });
        }
        if (frontendProc && frontendProc.exitCode !== null) {
          const tail = (frontendProc._recentLogs || []).slice(-12).join("\n");
          return emitState(STATES.STARTUP_FAILED, {
            failedStage: "frontend",
            service: "Next.js Frontend (3000)",
            error: `Next.js exited unexpectedly (code ${frontendProc.exitCode}).\n${tail}`,
          });
        }
        const chk = await verifyFrontendReady();
        if (chk.ready) {
          feReady = true;
          break;
        }
        await new Promise((r) => setTimeout(r, 700));
      }
      if (!feReady) {
        const tail = (frontendProc?._recentLogs || []).slice(-12).join("\n");
        return emitState(STATES.STARTUP_FAILED, {
          failedStage: "frontend",
          service: "Next.js Frontend (3000)",
          error: `Next.js did not respond with valid dashboard HTML at ${FRONTEND_URL} within 45s.\n${tail}`,
        });
      }
    }
    emitState(STATES.FRONTEND_READY, { message: "Next.js Frontend verified ready." });

    // 4. DASHBOARD_LOADING -> APPLICATION_READY (in hidden mainWindow, then swap windows)
    emitState(STATES.DASHBOARD_LOADING, { message: "Loading Trading Terminal dashboard..." });
    if (!mainWindow || mainWindow.isDestroyed()) {
      createMainWindow();
    }

    await new Promise((resolve, reject) => {
      const onLoad = () => {
        cleanup();
        resolve();
      };
      const onFail = (_e, code, desc, url) => {
        cleanup();
        reject(new Error(`Dashboard failed to load ${url}: ${desc} (${code})`));
      };
      const cleanup = () => {
        mainWindow?.webContents.removeListener("did-finish-load", onLoad);
        mainWindow?.webContents.removeListener("did-fail-load", onFail);
      };
      mainWindow.webContents.once("did-finish-load", onLoad);
      mainWindow.webContents.once("did-fail-load", onFail);
      void mainWindow.loadURL(FRONTEND_URL);
    });

    emitState(STATES.APPLICATION_READY, { message: "Application ready." });
    startHealthMonitor();
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.show();
      mainWindow.focus();
    }
    if (loadingWindow && !loadingWindow.isDestroyed()) {
      loadingWindow.close();
      loadingWindow = null;
    }
  } catch (err) {
    emitState(STATES.STARTUP_FAILED, {
      failedStage: "dashboard",
      service: "Desktop Dashboard",
      error: err instanceof Error ? err.message : String(err),
    });
  } finally {
    startupInFlight = false;
  }
}

function startHealthMonitor() {
  if (monitorTimer) clearInterval(monitorTimer);
  monitorTimer = setInterval(() => {
    if (isQuitting) return;
    const root = resolveProjectRoot();
    if (backendOwned && backendProc && backendProc.exitCode !== null && backendRestartCount < 3) {
      backendRestartCount += 1;
      logLine(`Owned backend exited (code=${backendProc.exitCode}); restarting (${backendRestartCount}/3)...`);
      const pyExe = path.join(root, "backend", ".venv", "Scripts", "python.exe");
      if (fs.existsSync(pyExe)) backendProc = spawnBackend(root, pyExe);
    }
    if (frontendOwned && frontendProc && frontendProc.exitCode !== null && frontendRestartCount < 3) {
      frontendRestartCount += 1;
      logLine(`Owned frontend exited (code=${frontendProc.exitCode}); restarting (${frontendRestartCount}/3)...`);
      const feDir = path.join(root, "frontend");
      if (fs.existsSync(feDir)) frontendProc = spawnFrontend(feDir);
    }
  }, 5000);
}

function buildAppMenu() {
  const loginSettings = app.getLoginItemSettings();
  const template = [
    {
      label: "Terminal",
      submenu: [
        {
          label: "Launch on Windows Startup",
          type: "checkbox",
          checked: loginSettings.openAtLogin,
          click: (item) => app.setLoginItemSettings({ openAtLogin: item.checked }),
        },
        {
          label: "Open Launcher Log",
          click: () => void shell.openPath(getLogFilePath()),
        },
        { type: "separator" },
        { role: "quit", label: "Exit Trading Terminal" },
      ],
    },
    {
      label: "View",
      submenu: [
        { role: "reload" },
        { role: "forceReload" },
        { role: "toggleDevTools" },
        { type: "separator" },
        { role: "resetZoom" },
        { role: "zoomIn" },
        { role: "zoomOut" },
        { role: "togglefullscreen" },
      ],
    },
    {
      label: "Safety",
      submenu: [
        {
          label: "About MT5 DEMO Safety",
          click: () => {
            dialog.showMessageBox(mainWindow || loadingWindow, {
              type: "info",
              title: "AI Autonomous Trading Terminal",
              message: "MT5 DEMO Mode Enforced • M18 Risk Firewall Active",
              detail: "Closing this desktop window does NOT close open positions on your MT5 broker.",
            });
          },
        },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function createMainWindow() {
  const iconPath = path.join(__dirname, "assets", "icon.ico");
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1024,
    minHeight: 700,
    show: false,
    title: "AI Autonomous Trading Terminal",
    icon: fs.existsSync(iconPath) ? iconPath : undefined,
    backgroundColor: "#070b12",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      nodeIntegration: false,
      contextIsolation: true,
    },
  });
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
}

async function launchApp() {
  const iconPath = path.join(__dirname, "assets", "icon.ico");
  session.defaultSession.setPermissionCheckHandler((webContents, permission) => {
    const url = webContents?.getURL() || "";
    const isLocal = url.startsWith(FRONTEND_URL) || url.startsWith("http://localhost:3000") || url.startsWith("file://");
    return isLocal && (permission === "media" || permission === "audioCapture");
  });
  session.defaultSession.setPermissionRequestHandler((webContents, permission, callback) => {
    const url = webContents.getURL();
    const isLocal = url.startsWith(FRONTEND_URL) || url.startsWith("http://localhost:3000") || url.startsWith("file://");
    if (isLocal && (permission === "media" || permission === "audioCapture" || permission === "notifications")) {
      return callback(true);
    }
    return callback(false);
  });

  buildAppMenu();
  createMainWindow();

  loadingWindow = new BrowserWindow({
    width: 620,
    height: 440,
    resizable: false,
    frame: true,
    title: "AI Autonomous Trading Terminal — Starting",
    icon: fs.existsSync(iconPath) ? iconPath : undefined,
    backgroundColor: "#070b12",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      nodeIntegration: false,
      contextIsolation: true,
    },
  });
  loadingWindow.setMenuBarVisibility(false);
  await loadingWindow.loadFile(path.join(__dirname, "loading.html"));
  await ensureServicesAndLoadDashboard();
}

ipcMain.handle("launcher:retry", async () => {
  await ensureServicesAndLoadDashboard();
});

ipcMain.handle("launcher:open-logs", async () => {
  await shell.openPath(getLogFilePath());
});

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const target = mainWindow && mainWindow.isVisible() ? mainWindow : loadingWindow;
    if (target && !target.isDestroyed()) {
      if (target.isMinimized()) target.restore();
      target.focus();
    }
  });

  app.whenReady().then(() => void launchApp());

  app.on("before-quit", async (e) => {
    if (isQuitting) return;
    e.preventDefault();
    isQuitting = true;
    if (monitorTimer) clearInterval(monitorTimer);
    try {
      const posRes = await httpGetRaw(`${BACKEND_URL}/api/v1/mt5/positions`, 1500);
      const openCount = Array.isArray(posRes.data)
        ? posRes.data.filter((p) => p.status === "OPEN").length
        : 0;
      if (openCount > 0 && mainWindow && !mainWindow.isDestroyed() && mainWindow.isVisible()) {
        const choice = dialog.showMessageBoxSync(mainWindow, {
          type: "warning",
          buttons: ["Exit Anyway", "Stay Open"],
          defaultId: 1,
          title: "Open MT5 Positions Detected",
          message: `There are ${openCount} open MT5 position(s).`,
          detail: "Exiting the desktop app will NOT close broker positions; broker SL/TP levels remain active.",
        });
        if (choice === 1) {
          isQuitting = false;
          startHealthMonitor();
          return;
        }
      }
    } catch {
      // proceed with cleanup
    }
    if (frontendOwned && frontendProc?.pid) killTree(frontendProc.pid);
    if (backendOwned && backendProc?.pid) killTree(backendProc.pid);
    app.exit(0);
  });

  app.on("window-all-closed", () => {
    app.quit();
  });
}
