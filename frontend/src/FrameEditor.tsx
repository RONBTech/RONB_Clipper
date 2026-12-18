import {useRef} from "react";
import {Button} from "@astryxdesign/core/Button";
import {Slider} from "@astryxdesign/core/Slider";
import {Text} from "@astryxdesign/core/Text";

/* The "Custom" layout, drawn by hand: a box as wide as the screen whose top and bottom edges move, with the video
   inside it dragged and enlarged like a picture being cropped. A sample picture stands in for the video. The numbers
   are worked out the same way as on the server (captions.py and render.py), so what shows here is what gets made. */

export type Frame = {top: number; bottom: number; zoom: number; x: number; y: number};
export const FULL_FRAME: Frame = {top: 0, bottom: 1, zoom: 1, x: 0.5, y: 0.5};

/* "Fill screen" was a layout of its own until Zoom did the same: older clips and creators show as Zoom. */
export const asLayout = (layout: string) => (layout === "crop" ? "zoom" : layout);

const W = 1080, H = 1920;          // the finished clip
const SRC_W = 1280, SRC_H = 720;   // the sample picture, shaped like most videos
const SHORTEST = 0.2;
const SAMPLE_PIC = {url: "", w: SRC_W, h: SRC_H};
export type Pic = {url: string; w: number; h: number};
export type Spot = {hook_y?: number; cap_y?: number};   // where the big text and the captions were put by hand, in pixels of the clip

const clamp = (v: number, low: number, high: number) => Math.max(low, Math.min(high, v));
const round = (v: number) => Math.round(v * 10000) / 10000;

/* A wide shot of two people with numbered columns, so it is easy to see which part is left after cropping. */
const person = (x: number, shirt: string, hair: string, name: string) =>
  `<g transform="translate(${x} 0)"><path d="M-190 720v-90c0-110 80-180 190-180s190 70 190 180v90z" fill="${shirt}"/>` +
  `<circle cx="0" cy="300" r="120" fill="#e8b48f"/><path d="M-122 292c0-92 52-138 122-138s122 46 122 138c-50-10-70-62-122-62s-72 52-122 62z" fill="${hair}"/>` +
  `<circle cx="-42" cy="300" r="12" fill="#1c2033"/><circle cx="42" cy="300" r="12" fill="#1c2033"/><path d="M-40 358q40 30 80 0" stroke="#8a3b3b" stroke-width="12" fill="none" stroke-linecap="round"/>` +
  `<rect x="-70" y="610" width="140" height="54" rx="12" fill="#fff"/><text x="0" y="648" font-family="sans-serif" font-size="34" font-weight="700" text-anchor="middle" fill="#1c2033">${name}</text></g>`;
const SAMPLE_SVG =
  `<svg xmlns="http://www.w3.org/2000/svg" width="${SRC_W}" height="${SRC_H}" viewBox="0 0 ${SRC_W} ${SRC_H}">` +
  `<rect width="${SRC_W}" height="${SRC_H}" fill="#7c86b8"/><rect y="520" width="${SRC_W}" height="200" fill="#5d6696"/>` +
  [0, 1, 2, 3, 4, 5, 6, 7].map(i =>
    `<rect x="${i * 160}" width="2" height="${SRC_H}" fill="#fff" opacity=".35"/><text x="${i * 160 + 80}" y="64" font-family="sans-serif" font-size="40" text-anchor="middle" fill="#fff" opacity=".75">${i + 1}</text>`).join("") +
  person(340, "#2f7d6d", "#3a2a22", "PERSON A") + person(940, "#b3563b", "#d8d3cc", "PERSON B") + `</svg>`;
SAMPLE_PIC.url = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(SAMPLE_SVG);

/* The box a layout makes by itself, so any layout can be shown, and dragged, as a box with a picture in it. */
export function boxOf(layout: string, pic: Pic): Frame {
  if (layout === "blur" && pic.h < pic.w) {
    const high = Math.min(H, Math.round(W * pic.h / pic.w / 2) * 2), top = (H - high) / 2;
    return {top: round(top / H), bottom: round((top + high) / H), zoom: 1, x: 0.5, y: 0.5};
  }
  return FULL_FRAME;
}

/* Where the box and the picture inside it sit, in pixels of the finished clip. */
function place(f: Frame, pic: Pic) {
  const top = f.top * H, height = (f.bottom - f.top) * H;
  const scale = Math.max(W / pic.w, height / pic.h) * f.zoom;
  const wide = pic.w * scale, high = pic.h * scale;
  return {top, height, wide, high, left: -f.x * (wide - W), up: -f.y * (high - height)};
}

type Grab = "top" | "bottom" | "picture";

export function FrameEditor({value, onChange, onCommit, hook, captions = true, image, layout = "custom", spot, onSpot, width = 240}: {
  value?: Frame | null; onChange: (f: Frame) => void; onCommit?: (f: Frame) => void; hook?: string; captions?: boolean;
  image?: Pic; layout?: string; spot?: Spot; onSpot?: (s: Spot) => void; width?: number;
}) {
  const pic = image || SAMPLE_PIC, K = width / W, VIEW_H = H * K;
  const f: Frame = layout === "custom" ? {...FULL_FRAME, ...(value || {})} : boxOf(layout, pic);
  const drag = useRef<{what: Grab; px: number; py: number; from: Frame; now: Frame} | null>(null);
  const p = place(f, pic);
  const bottom = p.top + p.height;
  // where the big text and the captions go, as captions.py puts them, unless they were put by hand
  const hookY = spot?.hook_y ?? (p.top >= 420 ? Math.max(230, p.top - 190) : Math.max(300, p.top + 60));
  const capY = spot?.cap_y ?? (bottom <= 1400 ? bottom + 180 : Math.min(1380, bottom - 200));
  const text = (key: "hook_y" | "cap_y", at: number) => !onSpot ? {} : {
    tabIndex: 0, role: "slider", "aria-valuemin": 100, "aria-valuemax": 1820, "aria-valuenow": Math.round(at),
    onPointerDown: (e: React.PointerEvent) => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); drag.current = {what: key as any, px: e.clientY, py: at, from: f, now: f}; },
    onPointerMove: (e: React.PointerEvent) => { const d = drag.current; if (d && (d.what as string) === key) onSpot({...spot, [key]: Math.round(clamp(d.py + (e.clientY - d.px) / K, 100, 1820))}); },
    onPointerUp: () => { drag.current = null; },
    onKeyDown: (e: React.KeyboardEvent) => {
      const step = e.key === "ArrowUp" ? -20 : e.key === "ArrowDown" ? 20 : 0;
      if (step) { e.preventDefault(); onSpot({...spot, [key]: Math.round(clamp(at + step, 100, 1820))}); }
    },
  };

  function moved(what: Grab, from: Frame, dx: number, dy: number): Frame {
    if (what === "top") {
      const top = clamp(from.top + dy / VIEW_H, 0, Math.min(0.8, from.bottom - SHORTEST));
      return {...from, top: top < 0.015 ? 0 : round(top)};
    }
    if (what === "bottom") {
      const low = clamp(from.bottom + dy / VIEW_H, from.top + SHORTEST, 1);
      return {...from, bottom: low > 0.985 ? 1 : round(low)};
    }
    const at = place(from, pic), spareW = at.wide - W, spareH = at.high - at.height;
    return {
      ...from,
      x: spareW > 1 ? round(clamp(from.x - dx / K / spareW, 0, 1)) : from.x,
      y: spareH > 1 ? round(clamp(from.y - dy / K / spareH, 0, 1)) : from.y,
    };
  }
  const grab = (what: Grab) => ({
    onPointerDown: (e: React.PointerEvent) => {
      e.preventDefault(); e.stopPropagation();
      e.currentTarget.setPointerCapture(e.pointerId);
      drag.current = {what, px: e.clientX, py: e.clientY, from: f, now: f};
    },
    onPointerMove: (e: React.PointerEvent) => {
      const d = drag.current;
      if (!d || d.what !== what) return;
      d.now = moved(what, d.from, e.clientX - d.px, e.clientY - d.py);
      onChange(d.now);
    },
    onPointerUp: () => { const d = drag.current; drag.current = null; if (d && d.now !== d.from) onCommit?.(d.now); },
    onPointerCancel: () => { drag.current = null; },
    onKeyDown: (e: React.KeyboardEvent) => {   // the same moves with the arrow keys
      const step = {ArrowUp: [0, -8], ArrowDown: [0, 8], ArrowLeft: [-8, 0], ArrowRight: [8, 0]}[e.key];
      if (!step) return;
      e.preventDefault();
      const next = moved(what, f, step[0], step[1]);
      onChange(next); onCommit?.(next);
    },
  });

  return (
    <div className="frame-ed" style={{width}}>
      <div className="frame-canvas" style={{width, height: VIEW_H}}>
        <img className="frame-bg" src={pic.url} alt="" />
        <div className="frame-box" style={{top: p.top * K, height: p.height * K}} tabIndex={0} role="group" aria-label="The video. Drag it, or use the arrow keys, to choose which part shows." {...grab("picture")}>
          <img src={pic.url} alt={image ? "A picture from the video" : "Sample video"} draggable={false} style={{width: p.wide * K, height: p.high * K, left: p.left * K, top: p.up * K}} />
        </div>
        {hook !== "" && <span className={onSpot ? "frame-hook movable" : "frame-hook"} style={{top: hookY * K}} {...text("hook_y", hookY)} aria-label="Big text. Drag it up or down, or use the arrow keys.">{hook || "BIG TEXT"}</span>}
        {captions && <span className={onSpot ? "frame-cap movable" : "frame-cap"} style={{top: capY * K}} {...text("cap_y", capY)} aria-label="Captions. Drag them up or down, or use the arrow keys.">CAPTIONS</span>}
        <button type="button" className="frame-edge" style={{top: p.top * K}} aria-label="Top edge of the video. Drag, or use the up and down arrows." {...grab("top")} />
        <button type="button" className="frame-edge" style={{top: bottom * K - 20}} aria-label="Bottom edge of the video. Drag, or use the up and down arrows." {...grab("bottom")} />
      </div>
      <Slider label="Zoom" min={1} max={4} step={0.05} value={f.zoom} formatValue={v => `${v.toFixed(2)}×`} valueDisplay="text"
        onChange={zoom => onChange({...f, zoom})} onChangeEnd={zoom => onCommit?.({...f, zoom})} />
      <Text size="sm" color="secondary">Drag the white bars to change the height of the video, and drag the picture to move it.</Text>
      <div><Button label="Fill the whole screen" onClick={() => { onChange(FULL_FRAME); onCommit?.(FULL_FRAME); }} /></div>
    </div>
  );
}
