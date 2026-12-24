/**
 * Loom 工作台 · Electron 主进程
 * 负责：拉起本地 Python 后端 → 等待健康检查 → 打开窗口
 */
const { app, BrowserWindow, Menu, dialog, shell, nativeTheme } = require("electron");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const net = require("net");
const http = require("http");

let backend = null;
let win = null;
let baseUrl = "";

const isWin = process.platform === "win32";

function freePort() {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.listen(0, "127.0.0.1", () => {
      const p = srv.address().port;
      srv.close(() => resolve(p));
    });
  });
}

function waitForHealth(url, timeoutMs = 45000) {
  const started = Date.now();
  return new Promise((resolve, reject) => {
    const tick = () => {
      http
        .get(`${url}/api/health`, (res) => {
          let body = "";
          res.on("data", (c) => (body += c));
          res.on("end", () => {
            if (res.statusCode === 200) return resolve();
            retry();
          });
        })
        .on("error", retry);
    };
    const retry = () => {
      if (Date.now() - started > timeoutMs) return reject(new Error("后端启动超时"));
      setTimeout(tick, 400);
    };
    tick();
  });
}

function logFile() {
  const dir = app.getPath("userData");
  fs.mkdirSync(dir, { recursive: true });
  return path.join(dir, "backend.log");
}

async function startBackend() {
  const port = await freePort();
  baseUrl = `http://127.0.0.1:${port}`;
  const dataDir = path.join(app.getPath("userData"), "data");
  const out = fs.openSync(logFile(), "a");

  let cmd, args, cwd;
  if (app.isPackaged) {
    const exe = path.join(process.resourcesPath, "backend", isWin ? "loom-backend.exe" : "loom-backend");
    if (!fs.existsSync(exe)) throw new Error(`找不到后端程序：${exe}`);
    cmd = exe;
    args = ["--port", String(port)];
    cwd = path.dirname(exe);
  } else {
    // 开发模式：直接用本机 Python（仓库根目录就是后端）
    const root = path.join(__dirname, "..");
    cmd = isWin ? "python" : "python3";
    args = ["-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", String(port)];
    cwd = root;
  }

  backend = spawn(cmd, args, {
    cwd,
    env: { ...process.env, LOOM_DATA_DIR: dataDir, PYTHONIOENCODING: "utf-8" },
    stdio: ["ignore", out, out],
    windowsHide: true,
  });
  backend.on("exit", (code) => {
    if (code && code !== 0 && win && !win.isDestroyed()) {
      dialog.showMessageBox(win, {
        type: "error",
        title: "后端已退出",
        message: `Loom 后端进程退出（代码 ${code}）`,
        detail: `日志：${logFile()}`,
      });
    }
  });
  await waitForHealth(baseUrl);
}

function createWindow() {
  win = new BrowserWindow({
    width: 1320,
    height: 880,
    minWidth: 900,
    minHeight: 620,
    title: "Loom 工作台",
    backgroundColor: nativeTheme.shouldUseDarkColors ? "#0e0f12" : "#f5f4f0",
    titleBarStyle: process.platform === "darwin" ? "hiddenInset" : "default",
    trafficLightPosition: { x: 14, y: 16 },
    icon: path.join(__dirname, "build", "icon.png"),
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      spellcheck: false,
    },
  });
  win.loadURL(baseUrl);
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/.test(url) && !url.startsWith(baseUrl)) {
      shell.openExternal(url);
      return { action: "deny" };
    }
    return { action: "allow" };
  });
  win.on("closed", () => (win = null));
}

function buildMenu() {
  const template = [
    ...(process.platform === "darwin"
      ? [{ label: "Loom 工作台", submenu: [{ role: "about", label: "关于" }, { type: "separator" }, { role: "hide", label: "隐藏" }, { role: "quit", label: "退出" }] }]
      : []),
    {
      label: "文件",
      submenu: [
        { label: "重新载入", accelerator: "CmdOrCtrl+R", click: () => win && win.reload() },
        { label: "打开数据目录", click: () => shell.openPath(app.getPath("userData")) },
        { type: "separator" },
        { role: "quit", label: "退出" },
      ],
    },
    { label: "编辑", submenu: [{ role: "undo", label: "撤销" }, { role: "redo", label: "重做" }, { type: "separator" }, { role: "cut", label: "剪切" }, { role: "copy", label: "复制" }, { role: "paste", label: "粘贴" }, { role: "selectAll", label: "全选" }] },
    {
      label: "视图",
      submenu: [
        { label: "放大", role: "zoomIn" },
        { label: "缩小", role: "zoomOut" },
        { label: "实际大小", role: "resetZoom" },
        { type: "separator" },
        { label: "全屏", role: "togglefullscreen" },
        { label: "开发者工具", accelerator: "CmdOrCtrl+Alt+I", click: () => win && win.webContents.openDevTools({ mode: "detach" }) },
      ],
    },
    { label: "帮助", submenu: [{ label: "查看后端日志", click: () => shell.openPath(logFile()) }, { label: "项目主页", click: () => shell.openExternal("https://github.com/justningjx") }] },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });

  app.whenReady().then(async () => {
    try {
      await startBackend();
      buildMenu();
      createWindow();
    } catch (err) {
      dialog.showMessageBoxSync({
        type: "error",
        title: "启动失败",
        message: "Loom 后端没有启动成功",
        detail: `${err.message}\n\n开发模式请确认已安装 Python 3.10+ 与依赖：pip install -r requirements.txt\n\n日志：${logFile()}`,
      });
      app.quit();
    }
    app.on("activate", () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow();
    });
  });

  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") app.quit();
  });

  app.on("before-quit", () => {
    if (backend && !backend.killed) {
      backend.kill();
      backend = null;
    }
  });
}