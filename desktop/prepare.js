/* Puts the ffmpeg and ffprobe programs for this computer next to the server, ready to be packed into the app. */
const fs = require("fs"), path = require("path");
const out = path.join(__dirname, "build", "ffmpeg");
fs.mkdirSync(out, {recursive: true});
const exe = process.platform === "win32" ? ".exe" : "";
for (const [name, file] of [["ffmpeg", require("ffmpeg-static")], ["ffprobe", require("ffprobe-static").path]]) {
  if (!file || !fs.existsSync(file)) { console.error(`${name} was not downloaded; run npm install again.`); process.exit(1); }
  fs.copyFileSync(file, path.join(out, name + exe));
  fs.chmodSync(path.join(out, name + exe), 0o755);
}
console.log("ffmpeg and ffprobe are ready in", out);
