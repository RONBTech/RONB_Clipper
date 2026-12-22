"""The sealed box the AI's drawing code runs in.

It is a tiny page of its own, shown in a hidden frame by the editor. The rules sent with it (CSP, below) make it a
stranger to the app: it has no origin, so it cannot read anything of RONB Clips, and it may not load or send anything
over the network. Without those rules it refuses to run any code.
The code runs on a separate thread, so one that never finishes can be stopped. All that comes out are pictures.
"""

PATH = "/media/anim-box"
CSP = (
    "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' blob:; worker-src blob:; "
    "frame-ancestors 'self'; base-uri 'none'; form-action 'none'"
)

PAGE = """<!doctype html><meta charset="utf-8"><title>animation</title><script>
"use strict";
// What runs on the drawing thread: compile the code once, then draw any moment of it.
function thread() {
  const made = new Map();
  self.onmessage = async e => {
    const q = e.data;
    try {
      let draw = made.get(q.code);
      if (!draw) {
        draw = new Function(q.code + "\\n;return draw;")();
        if (made.size > 20) made.clear();
        made.set(q.code, draw);
      }
      const canvas = new OffscreenCanvas(Math.round(q.w * q.scale), Math.round(q.h * q.scale));
      const ctx = canvas.getContext("2d");
      ctx.scale(q.scale, q.scale);
      draw(ctx, q.t, q.w, q.h, q.duration);
      if (q.as === "png") {
        const data = await (await canvas.convertToBlob({type: "image/png"})).arrayBuffer();
        self.postMessage({id: q.id, data}, [data]);
      } else {
        const bitmap = canvas.transferToImageBitmap();
        self.postMessage({id: q.id, bitmap}, [bitmap]);
      }
    } catch (error) {
      self.postMessage({id: q.id, error: String(error && error.message || error).slice(0, 300)});
    }
  };
}
let worker = null, timer = 0;
const waiting = [];
let busy = null;
function answer(a) {
  clearTimeout(timer);
  busy = null;
  parent.postMessage(a, "*", a.bitmap ? [a.bitmap] : a.data ? [a.data] : []);
  next();
}
function start() {
  worker = new Worker(URL.createObjectURL(new Blob(["(" + thread + ")()"], {type: "text/javascript"})));
  worker.onmessage = e => answer(e.data);
}
function next() {
  if (busy || !waiting.length) return;
  busy = waiting.shift();
  if (!worker) start();
  timer = setTimeout(() => {  // code that never finishes: stop its thread and start a fresh one
    worker.terminate();
    worker = null;
    answer({id: busy.id, error: "The animation's code took too long to draw."});
  }, 8000);
  worker.postMessage(busy);
}
addEventListener("message", e => {
  if (e.source !== parent || self.origin !== "null") return;  // not sealed off (no origin of its own): run nothing
  waiting.push(e.data);
  next();
});
if (self.origin === "null") parent.postMessage({ready: true}, "*");
</script>
"""
