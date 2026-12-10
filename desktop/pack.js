/* Makes the installer for this computer. Run it with "npm run dist", after the server and the speech model are in
   desktop/build (see docs/desktop.md). The finished file lands in desktop/dist.

   On a Mac and on Linux the server, ffmpeg and the speech model are put into the app here rather than by Tauri: Tauri
   copies links between files as whole files, which makes the app much bigger, and its Linux packer changes programs
   that must stay as they are. */
const fs = require("fs"), path = require("path"), {execFileSync} = require("child_process");
const here = __dirname, build = path.join(here, "build"), dist = path.join(here, "dist");
const parts = ["server", "ffmpeg", "models"];
const target = path.join(process.env.CARGO_TARGET_DIR || path.join(here, "src-tauri", "target"), "release", "bundle");
const run = (cmd, args, more = {}) => execFileSync(cmd, args, {stdio: "inherit", cwd: here, ...more});
const tauri = (args, env = process.env) =>
  run(process.execPath, [path.join(here, "node_modules", "@tauri-apps", "cli", "tauri.js"), "build", ...args], {env});
const one = (folder, ending) => {
  const found = fs.readdirSync(folder).filter(f => f.endsWith(ending));
  if (found.length !== 1) throw new Error(`expected one ${ending} in ${folder}, found ${found.length}`);
  return path.join(folder, found[0]);
};
const putIn = folder => {
  fs.mkdirSync(folder, {recursive: true});
  for (const p of parts) run("cp", ["-a", path.join(build, p), folder]);
};

require("./prepare.js");
for (const p of parts) {
  if (!fs.existsSync(path.join(build, p))) { console.error(`desktop/build/${p} is missing; see docs/desktop.md.`); process.exit(1); }
}
fs.rmSync(target, {recursive: true, force: true});
fs.rmSync(dist, {recursive: true, force: true});
fs.mkdirSync(dist, {recursive: true});

if (process.platform === "win32") {
  tauri(["--bundles", "nsis", "--config", "src-tauri/tauri.pack.conf.json"]);
  const made = one(path.join(target, "nsis"), ".exe");
  fs.copyFileSync(made, path.join(dist, path.basename(made)));
} else if (process.platform === "darwin") {
  tauri(["--bundles", "app"]);
  const app = one(path.join(target, "macos"), ".app"), staging = path.join(build, "dmg");
  putIn(path.join(app, "Contents", "Resources"));
  run("codesign", ["--force", "--sign", "-", app]);  // free signature: an Apple chip refuses to run an app with none
  run("codesign", ["--verify", "--verbose", app]);
  fs.rmSync(staging, {recursive: true, force: true});
  fs.mkdirSync(staging, {recursive: true});
  run("cp", ["-a", app, staging]);
  fs.symlinkSync("/Applications", path.join(staging, "Applications"));
  run("hdiutil", ["create", "-volname", "RONB Clips", "-srcfolder", staging, "-ov", "-format", "UDZO", path.join(dist, "RONB Clips.dmg")]);
} else {
  // The parts that play clips and stream previews on Linux, so they play on computers that do not have them.
  const media = "/usr/lib/x86_64-linux-gnu/gstreamer-1.0", some = path.join(build, "gstreamer");
  const wanted = ["alsa", "app", "audioconvert", "audiofx", "audioparsers", "audioresample", "autodetect", "coreelements", "gio",
    "interleave", "isomp4", "libav", "matroska", "mpegtsdemux", "mpg123", "ogg", "opengl", "opus", "opusparse", "playback",
    "pulseaudio", "typefindfunctions", "videoconvert", "videoconvertscale", "videofilter", "videoparsersbad", "videoscale",
    "volume", "vorbis", "vpx", "wavparse"];
  fs.rmSync(some, {recursive: true, force: true});
  fs.mkdirSync(some, {recursive: true});
  for (const n of wanted) {
    if (fs.existsSync(`${media}/libgst${n}.so`)) fs.copyFileSync(`${media}/libgst${n}.so`, path.join(some, `libgst${n}.so`));
  }
  for (const n of ["app", "isomp4", "libav", "playback", "videoparsersbad"]) {
    if (!fs.existsSync(path.join(some, `libgst${n}.so`))) throw new Error(`GStreamer's "${n}" part is not installed; see docs/desktop.md`);
  }
  const env = {...process.env, APPIMAGE_EXTRACT_AND_RUN: "1", ARCH: "x86_64", NO_STRIP: "true", GSTREAMER_PLUGINS_DIR: some};
  tauri(["--bundles", "appimage"], env);
  const folder = path.join(target, "appimage"), app = one(folder, ".AppDir"), tools = path.join(folder, "tools");
  putIn(path.join(app, "usr", "lib", "RONB Clips"));
  // Tauri has already made an AppImage of the empty app; make it again now that everything is in it.
  const deploy = fs.readdirSync(tools).find(f => /^linuxdeploy-.*\.AppImage$/.test(f) && !f.includes("plugin"));
  run(path.join(tools, deploy), ["--appimage-extract"], {cwd: tools, env, stdio: "ignore"});
  const out = path.join(dist, "RONB Clips.AppImage");
  run(path.join(tools, "squashfs-root/usr/bin/linuxdeploy-plugin-appimage"), ["--appdir", app], {env: {...env, OUTPUT: out, LDAI_OUTPUT: out}});
}
console.log("Made:", fs.readdirSync(dist).join(", "));
