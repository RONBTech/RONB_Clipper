/* Animations the AI wrote. Their code never runs in this page: it runs in a sealed box (a hidden frame with no access
   to the app or the internet, see studio/anim_box.py) that only hands back pictures. */
import {useEffect, useRef} from "react";
import {api, send} from "./api";
import type {Asset} from "./editorModel";

export const ANIM_FPS = 30;

let box: Promise<HTMLIFrameElement> | null = null;
let count = 0;
const waiting = new Map<number, (answer: any) => void>();

function sealed(): Promise<HTMLIFrameElement> {
  return box ||= new Promise((ready, fail) => {
    /* The page's own rules seal it off (studio/anim_box.py). No sandbox attribute here: some app windows then refuse to load it. */
    const frame = document.createElement("iframe");
    const late = setTimeout(() => { box = null; frame.remove(); fail(new Error("The drawing box did not start. Reload the page and try again.")); }, 10000);
    frame.setAttribute("aria-hidden", "true");
    frame.tabIndex = -1;
    frame.style.cssText = "position:fixed;width:1px;height:1px;left:-9px;top:-9px;border:0;opacity:0;pointer-events:none";
    frame.src = "/media/anim-box";
    window.addEventListener("message", e => {
      if (e.source !== frame.contentWindow) return;
      if (e.data?.ready) { clearTimeout(late); ready(frame); return; }
      waiting.get(e.data?.id)?.(e.data);
      waiting.delete(e.data?.id);
    });
    document.body.appendChild(frame);
  });
}

async function draw(asset: Asset, t: number, scale: number, as: "bitmap" | "png"): Promise<any> {
  const frame = await sealed(), id = ++count;
  return new Promise((done, fail) => {
    waiting.set(id, a => a.error ? fail(new Error(a.error)) : done(as === "png" ? a.data : a.bitmap));
    frame.contentWindow!.postMessage({id, code: asset.code, t, w: asset.width, h: asset.height, duration: asset.duration, scale, as}, "*");
  });
}

/* The animation at moment `t`, drawn live in the preview. One drawing at a time; the newest moment wins. */
export function AnimCanvas({asset, t}: {asset: Asset; t: number}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const want = useRef(t), busy = useRef(false), shown = useRef("");
  const scale = Math.min(1, 720 / Math.max(asset.width, asset.height));
  want.current = t;
  useEffect(() => {
    const run = async () => {
      if (busy.current) return;
      const at = Math.max(0, Math.min(asset.duration, want.current)), key = `${asset.id} ${at.toFixed(3)}`;
      if (key === shown.current) return;
      busy.current = true;
      shown.current = key;
      try {
        const bitmap: ImageBitmap = await draw(asset, at, scale, "bitmap");
        const ctx = ref.current?.getContext("2d");
        if (ctx) { ctx.clearRect(0, 0, ctx.canvas.width, ctx.canvas.height); ctx.drawImage(bitmap, 0, 0); }
        bitmap.close();
      } catch { /* a mistake in the code: said when the frames are made */ }
      busy.current = false;
      if (`${asset.id} ${Math.max(0, Math.min(asset.duration, want.current)).toFixed(3)}` !== shown.current) run();
    };
    run();
  }, [asset, t, scale]);
  return <canvas ref={ref} width={Math.round(asset.width * scale)} height={Math.round(asset.height * scale)} aria-label={asset.name} />;
}

/* Draw every picture of an animation and hand them over, so that the export can lay it on the video. */
export async function makeAnimation(pid: string, asset: Asset, progress: (part: number) => void): Promise<any> {
  const frames = Math.max(1, Math.round(asset.duration * ANIM_FPS)), batch = 20;
  for (let from = 0; from < frames; from += batch) {
    const form = new FormData();
    for (let n = from; n < Math.min(frames, from + batch); n++)
      form.append("files", new Blob([await draw(asset, n / ANIM_FPS, 1, "png")], {type: "image/png"}), `${n}.png`);
    await api(`/api/editor/${pid}/assets/${asset.id}/frames`, {method: "POST", body: form});
    progress(Math.min(1, (from + batch) / frames));
  }
  return send(`/api/editor/${pid}/assets/${asset.id}/drawn`);
}
