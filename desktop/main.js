/* RONB Clips desktop app: starts the RONB Clips server on this computer, waits until it is ready, and shows it in a
   window of its own. The server only listens on this computer, on a random port, and only answers this window. */
const {app, BrowserWindow, shell, dialog, session, ipcMain, Menu} = require("electron");
const {spawn} = require("child_process");
const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");

const DEV = !app.isPackaged;
const ROOT = path.resolve(__dirname, "..");                      // the repository, when run from source
let server = null, win = null, port = 0, quitting = false, setupError = "";
const token = crypto.randomBytes(24).toString("hex");

const lock = app.requestSingleInstanceLock();
if (!lock) app.quit();
app.on("second-instance", () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.once("error", reject);
    s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => resolve(p)); });
  });
}

function serverCommand() {
  const exe = process.platform === "win32" ? "ronbclips-server.exe" : "ronbclips-server";
  const bundled = path.join(process.resourcesPath || "", "server", exe);
  if (!DEV && fs.existsSync(bundled)) return {cmd: bundled, args: [], cwd: path.dirname(bundled)};
  const py = process.env.RONBCLIPS_PYTHON || (process.platform === "win32" ? "python" : "python3");   // from source
  return {cmd: py, args: ["-m", "studio.server"], cwd: ROOT};
}

function startServer() {
  const data = path.join(app.getPath("userData"), "data");
  fs.mkdirSync(data, {recursive: true});
  const ffmpeg = path.join(process.resourcesPath || "", "ffmpeg");
  const env = {
    ...process.env,
    RONBCLIPS_HOST: "127.0.0.1",
    RONBCLIPS_PORT: String(port),
    RONBCLIPS_DESKTOP_TOKEN: token,
    RONBCLIPS_DATA: process.env.RONBCLIPS_DATA || data,
    RONBCLIPS_STORAGE_FILE: path.join(app.getPath("userData"), "storage.json"),
    RONBCLIPS_UPDATE_CHECK: "0",                                 // updates come as new installers, not git pulls
    RONBCLIPS_PUBLIC_URL: `http://127.0.0.1:${port}`,
    PYTHONUNBUFFERED: "1",
  };
  if (!DEV && fs.existsSync(ffmpeg)) env.RONBCLIPS_FFMPEG_DIR = ffmpeg;
  const models = path.join(process.resourcesPath || "", "models");   // the speech model that comes inside the app
  if (!DEV && fs.existsSync(models) && !env.RONBCLIPS_MODELS && !env.RONBCLIPS_ASR_MODEL) env.RONBCLIPS_MODELS = models;
  const {cmd, args, cwd} = serverCommand();
  const log = fs.createWriteStream(path.join(app.getPath("userData"), "server.log"), {flags: "a"});
  server = spawn(cmd, args, {cwd, env, windowsHide: true});
  server.stdout.pipe(log); server.stderr.pipe(log);
  server.on("exit", code => { server = null; if (!quitting) { dialog.showErrorBox("RONB Clips stopped", `The RONB Clips server stopped (code ${code}). Details are in ${path.join(app.getPath("userData"), "server.log")}`); app.quit(); } });
  server.on("error", err => { dialog.showErrorBox("RONB Clips could not start", String(err.message || err)); app.quit(); });
}

function ready() {
  return new Promise(resolve => {
    const started = Date.now();
    const tryOnce = () => {
      const req = http.get({host: "127.0.0.1", port, path: "/readyz", timeout: 1500}, res => { res.resume(); res.statusCode === 200 ? resolve(true) : retry(); });
      req.on("error", retry); req.on("timeout", () => { req.destroy(); retry(); });
    };
    const retry = () => Date.now() - started > 120000 ? resolve(false) : setTimeout(tryOnce, 400);
    tryOnce();
  });
}

// First start: the speech model (about 480 MB) is fetched by the server. Show how far it is on the loading screen and
// open the app only when it is all there, so nothing fails later for a missing download.
function setupStatus() {
  return new Promise(resolve => {
    const req = http.get({host: "127.0.0.1", port, path: "/api/setup", timeout: 3000, headers: {Cookie: `ronb_desktop=${token}`}}, res => {
      let body = ""; res.on("data", d => body += d);
      res.on("end", () => { try { resolve(JSON.parse(body)); } catch { resolve(null); } });
    });
    req.on("error", () => resolve(null)); req.on("timeout", () => { req.destroy(); resolve(null); });
  });
}

async function waitForSetup() {
  let failures = 0;
  for (;;) {
    const s = await setupStatus();
    if (s && s.ready) return true;
    if (s && s.error) { setupError = s.error; if (++failures > 3) return false; }
    if (win && !win.isDestroyed()) {
      const text = s && s.doing ? `Getting the speech model (one time, about 480 MB): ${s.percent}%` : "Getting ready…";
      win.webContents.executeJavaScript(`document.getElementById("m").textContent = ${JSON.stringify(text)}`).catch(() => {});
    }
    await new Promise(r => setTimeout(r, 1000));
  }
}

function stopServer() {
  quitting = true;
  if (!server) return;
  try { server.kill(process.platform === "win32" ? undefined : "SIGTERM"); } catch { /* already gone */ }
  const s = server; setTimeout(() => { try { s.kill("SIGKILL"); } catch { /* gone */ } }, 5000).unref();
}

function makeWindow(loadHome = false) {
  win = new BrowserWindow({
    width: 1360, height: 860, minWidth: 420, minHeight: 600, backgroundColor: "#0A0B14", title: "RONB Clips",
    icon: path.join(__dirname, "icon.png"), autoHideMenuBar: true,
    webPreferences: {contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false},
  });
  const home = `http://127.0.0.1:${port}`;
  if (loadHome) win.loadURL(home + "/"); else win.loadFile(path.join(__dirname, "loading.html"));
  // Links to other websites open in the normal browser; only RONB Clips itself stays in this window.
  const outside = url => { try { return new URL(url).origin !== home; } catch { return true; } };
  win.webContents.setWindowOpenHandler(({url}) => { if (/^https?:/.test(url)) shell.openExternal(url); return {action: "deny"}; });
  win.webContents.on("will-navigate", (e, url) => { if (outside(url) && !url.startsWith("file:")) { e.preventDefault(); if (/^https?:/.test(url)) shell.openExternal(url); } });
  win.on("closed", () => { win = null; });
}

app.whenReady().then(async () => {
  if (!lock) return;
  Menu.setApplicationMenu(process.platform === "darwin" ? Menu.buildFromTemplate([{role: "appMenu"}, {role: "editMenu"}, {role: "viewMenu"}, {role: "windowMenu"}]) : null);
  port = await freePort();
  startServer();
  makeWindow();
  if (!await ready()) { dialog.showErrorBox("RONB Clips could not start", "The server did not answer in time. See server.log in " + app.getPath("userData")); return app.quit(); }
  if (!await waitForSetup()) {
    dialog.showErrorBox("RONB Clips could not get its speech model", "The one-time download (about 480 MB) failed. Check the internet connection and free disk space, then open RONB Clips again.\n\nDetails: " + setupError);
    return app.quit();
  }
  await session.defaultSession.cookies.set({url: `http://127.0.0.1:${port}`, name: "ronb_desktop", value: token, httpOnly: true, sameSite: "strict"});
  win.loadURL(`http://127.0.0.1:${port}/`);
});

// "Choose folder" on the storage page asks this window instead of opening a separate program.
ipcMain.handle("pick-folder", async () => { const r = await dialog.showOpenDialog(win, {properties: ["openDirectory", "createDirectory"]}); return r.canceled ? "" : r.filePaths[0]; });

app.on("activate", () => { if (!win && port) makeWindow(true); });
app.on("before-quit", stopServer);
app.on("window-all-closed", () => app.quit());
