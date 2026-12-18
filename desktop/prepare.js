/* Puts the ffmpeg and ffprobe programs for this computer next to the server, ready to be packed into the app. */
const fs = require("fs"), path = require("path");
const out = path.join(__dirname, "build", "ffmpeg");
fs.mkdirSync(out, {recursive: true});
const exe = process.platform === "win32" ? ".exe" : "";
// ffprobe-static's Mac file for the Apple chip is really made for the older Intel chips, which new macOS warns about:
// on a Mac the ffprobe comes from a package whose file is genuinely built for the Apple chip.
const probe = process.platform === "darwin" ? require("@ffprobe-installer/ffprobe").path : require("ffprobe-static").path;
for (const [name, file] of [["ffmpeg", require("ffmpeg-static")], ["ffprobe", probe]]) {
  if (!file || !fs.existsSync(file)) { console.error(`${name} was not downloaded; run npm install again.`); process.exit(1); }
  fs.copyFileSync(file, path.join(out, name + exe));
  fs.chmodSync(path.join(out, name + exe), 0o755);
}
console.log("ffmpeg and ffprobe are ready in", out);
