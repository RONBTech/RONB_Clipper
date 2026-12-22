import {useEffect, useRef, useState} from "react";
import {AnimCanvas} from "./anim";
import {ShapeAt, placed, smooth} from "./shapes";
import {Asset, Drawn, MainItem, Moving, Picked, Sel, SHAPES, Timeline, captionPlace, clamp, find, length, mainStarts, patch, place, round, valueAt} from "./editorModel";

/* The preview: what the video will look like at this moment. The browser lays the pieces on top of each other the same
   way the export does, so words and pictures can be dragged into place. */

export const mediaUrl = (pid: string, a: Asset) => `/media/editor/${pid}/${a.id}${a.preview?.state === "done" ? "?v=copy" : ""}`;
/* `at`: the picture from that second of a video (the first picture of a piece that was cut from it). */
export const thumbUrl = (pid: string, a: Asset, at?: number) => `/media/editor/${pid}/${a.id}.thumb${at !== undefined && a.kind === "video" ? `?at=${at.toFixed(1)}` : ""}`;

/* A page's player only goes up to 100%. Louder than that goes through the sound system's own volume control. */
let mixer: AudioContext | null = null;
const boosted = new WeakMap<HTMLMediaElement, GainNode>();
function loudness(el: HTMLMediaElement, volume: number) {
  let gain = boosted.get(el);
  if (!gain && volume > 1) {
    mixer ||= new AudioContext();
    gain = mixer.createGain();
    mixer.createMediaElementSource(el).connect(gain).connect(mixer.destination);
    boosted.set(el, gain);
  }
  el.volume = gain ? 1 : clamp(volume, 0, 1);
  if (gain) { gain.gain.value = volume; if (mixer!.state === "suspended") mixer!.resume().catch(() => {}); }
}

/* A video or sound that is kept in step with the timeline's clock. */
function Player({kind, src, want, playing, volume, rate = 1, style, master}: {kind: "video" | "audio"; src: string; want: number; playing: boolean; volume: number; rate?: number; style?: React.CSSProperties; master?: React.MutableRefObject<HTMLMediaElement | null>}) {
  const ref = useRef<HTMLMediaElement>(null);
  /* The main picture can lend its own clock to the timeline (see Stage). */
  useEffect(() => {
    if (!master) return;
    master.current = ref.current;
    return () => { master.current = null; };
  }, [master, src]);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const over = el.duration > 0 && want >= el.duration - 0.03;             // past its end (a clip going out): it stands still
    const to = over ? Math.max(0, el.duration - 0.03) : want;
    if (Math.abs(el.currentTime - to) > (playing && !over ? 0.3 * Math.max(1, rate) : 0.04)) el.currentTime = to;
    if (playing && !over && el.paused) el.play().catch(() => {});
    if ((!playing || over) && !el.paused) el.pause();
  }, [want, playing, src, rate]);
  /* Faster or slower. Browsers keep the voice at its own pitch, like the export does. */
  useEffect(() => {
    const el = ref.current;
    if (el) { el.defaultPlaybackRate = rate; el.playbackRate = rate; }
  }, [rate, src]);
  /* The volume only needs touching when it changes, not on every moment of playback. */
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    loudness(el, volume);
    el.muted = volume <= 0;
  }, [volume, src]);
  return kind === "video"
    ? <video ref={ref as React.RefObject<HTMLVideoElement>} src={src} style={style} playsInline preload="auto" />
    : <audio ref={ref as React.RefObject<HTMLAudioElement>} src={src} preload="auto" />;
}

/* How two clips look `p` of the way through a transition (0 to 1): styles for the one going out and the one coming in.
   The export uses ffmpeg's xfade; these are the same sums. */
function crossing(kind: string, p: number, width: number, height: number): [React.CSSProperties, React.CSSProperties, string?] {
  const left = 1 - p, share = `${left * 100}%`, ramp = (low: number, x: number) => { const v = clamp((x - low) / (1 - low), 0, 1); return v * v * (3 - 2 * v); };
  if (kind === "black" || kind === "white") {
    const a = left * ramp(0.8, left), b = p * (1 - ramp(0.2, left));
    return [{opacity: b < 1 ? a / (1 - b) : 0}, {opacity: b}, kind === "white" ? "#fff" : "#000"];
  }
  if (kind === "circle") {
    const far = Math.hypot(width, height) / 2, soft = (left - 0.5) * 3, mask = `radial-gradient(circle at center, #000 ${-soft * far}px, transparent ${(1 - soft) * far}px)`;
    return [{}, {maskImage: mask, WebkitMaskImage: mask}];
  }
  const wipe: Record<string, string> = {wipeleft: `inset(0 0 0 ${share})`, wiperight: `inset(0 ${share} 0 0)`, wipeup: `inset(${share} 0 0 0)`, wipedown: `inset(0 0 ${share} 0)`};
  if (wipe[kind]) return [{}, {clipPath: wipe[kind]}];
  const push: Record<string, [number, number]> = {slideleft: [-1, 0], slideright: [1, 0], slideup: [0, -1], slidedown: [0, 1]};
  if (push[kind]) {
    const [x, y] = push[kind];
    return [{transform: `translate(${x * p * 100}%, ${y * p * 100}%)`}, {transform: `translate(${-x * left * 100}%, ${-y * left * 100}%)`}];
  }
  return [{}, {opacity: p}];
}

const RANGE: Record<Moving, [number, number]> = {main: [1, 4], overlays: [0.05, 2], shapes: [0.005, 4], texts: [30, 220]};

export function Stage({pid, timeline, assets, time, playing, picks, clock, pen, onPen, onSelect, onLive, onDone, onEdit}: {
  pid: string; timeline: Timeline; assets: Asset[]; time: number; playing: boolean; picks: Picked[];
  clock: React.MutableRefObject<(() => number | null) | null>; pen: boolean; onPen: (d: string) => void;
  onSelect: (s: Sel, alone?: boolean) => void; onLive: (t: Timeline) => void; onDone: () => void; onEdit: (s: Sel) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(270);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const watch = new ResizeObserver(() => setWidth(el.clientWidth));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  const [W, H] = SHAPES[timeline.shape];
  const height = width * H / W, k = width / W;
  const byId = (id: string) => assets.find(a => a.id === id);

  const starts = mainStarts(timeline), end = length(timeline);
  const at = Math.min(time, Math.max(0, end - 0.01));
  const i = timeline.main.findIndex((x, n) => at >= starts[n] && at < starts[n] + x.len);
  const item = i >= 0 && !timeline.main[i].gap ? timeline.main[i] : null;
  const asset = item ? byId(item.asset) : undefined;

  /* While playing, the picture on screen sets the pace: the timeline's time follows the video, and waits when the video
     waits (loading, or catching up after a jump). A clock of its own would run on while the video stalled, then jump the
     video back and forth: it played, paused, played, paused. Nothing to follow (a gap, a still picture): null, so the
     timeline keeps its own time. */
  const mainEl = useRef<HTMLMediaElement | null>(null);
  clock.current = () => {
    const el = mainEl.current;
    if (!playing || !item || !asset || asset.kind !== "video" || !el || el.ended) return null;
    if (el.seeking || el.readyState < 3) return at;                       // waiting for the picture: hold still
    const t = starts[i] + (el.currentTime - item.in) / (item.speed || 1);
    return Math.abs(t - at) < 1.5 ? t : null;                              // far off: let the timeline's own clock decide
  };

  const on = (id: string) => picks.some(s => s.id === id);
  const drag = useRef<{px: number; py: number; x: number; y: number; from: Timeline; moved: boolean; with: Picked[]; fresh: boolean} | null>(null);
  /* Drag something across the screen; when several are chosen they go together. `spanX` and `spanY` are how many pixels
     one whole step of x or y is. */
  const mover = (kind: Moving, id: string, local: number, x: number, y: number, spanX: number, spanY: number) => ({
    onPointerDown: (e: React.PointerEvent) => {
      if (e.button !== 0) return;
      e.preventDefault(); e.stopPropagation();
      e.currentTarget.setPointerCapture(e.pointerId);
      const fresh = !on(id);
      if (fresh) onSelect({kind, id});
      const name = (find(timeline, {kind, id}) as any)?.group, several = fresh ? [] : picks.filter(s => s.kind !== "main" && s.kind !== "sounds");
      const group: Picked[] = fresh && name ? (["overlays", "shapes", "texts"] as const).flatMap(k => (timeline[k] as any[]).filter(z => z.group === name).map(z => ({kind: k, id: z.id}))) : several;
      drag.current = {px: e.clientX, py: e.clientY, x, y, from: timeline, moved: false, with: kind !== "main" && group.length > 1 ? group : [], fresh};
    },
    onPointerMove: (e: React.PointerEvent) => {
      const d = drag.current;
      if (!d) return;
      const dx = e.clientX - d.px, dy = e.clientY - d.py;
      if (!d.moved && Math.hypot(dx, dy) < 3) return;
      d.moved = true;
      if (d.with.length) {
        onLive(d.with.reduce((now, s) => {
          const z: any = find(now, s), l = clamp(at - z.start, 0, z.len), v = valueAt(s.kind as Moving, z, l);
          return patch(now, s.kind, s.id, place(s.kind as Moving, z, l, {x: round(clamp(v.x + dx / width, -1, 2)), y: round(clamp(v.y + dy / height, -1, 2))}));
        }, d.from));
        return;
      }
      let moving: any = find(d.from, {kind, id}), which = id, l = local;
      if (!moving) return;
      const lead = moving.along && d.from.shapes.find(z => z.id === moving.along);
      let [bx, by] = [d.x, d.y];
      if (lead) {                                      // it sits on a line: dragging it takes the line along
        moving = lead; which = lead.id; l = clamp(at - lead.start, 0, lead.len);
        const v = valueAt("shapes", lead, l); [bx, by] = [v.x, v.y];
      }
      const [low, high] = kind === "main" ? [0, 1] : [-1, 2];
      onLive(patch(d.from, kind, which, place(kind, moving, l, {
        x: Math.abs(spanX) > 1 ? round(clamp(bx + dx / spanX, low, high)) : bx,
        y: Math.abs(spanY) > 1 ? round(clamp(by + dy / spanY, low, high)) : by,
      })));
    },
    onPointerUp: () => {
      const d = drag.current;
      drag.current = null;
      if (d?.moved) onDone();
      else if (d && !d.fresh && picks.length > 1) onSelect({kind, id}, true);       // pressed again: just this one of the group
    },
    onPointerCancel: () => { drag.current = null; },
  });

  /* The two knobs on what is chosen: the corner makes it bigger or smaller, the one on top turns it. */
  const turn = useRef<{cx: number; cy: number; angle: number; far: number; s: number; r: number; from: Timeline; moved: boolean} | null>(null);
  const grip = (kind: Moving, item: any, local: number, cx: number, cy: number, how: "size" | "turn") => ({
    onPointerDown: (e: React.PointerEvent) => {
      e.preventDefault(); e.stopPropagation();
      e.currentTarget.setPointerCapture(e.pointerId);
      const r = box.current!.getBoundingClientRect(), v = valueAt(kind, item, local), x = r.left + cx, y = r.top + cy;
      turn.current = {cx: x, cy: y, angle: Math.atan2(e.clientY - y, e.clientX - x), far: Math.max(4, Math.hypot(e.clientX - x, e.clientY - y)), s: v.s, r: v.r, from: timeline, moved: false};
    },
    onPointerMove: (e: React.PointerEvent) => {
      const d = turn.current;
      if (!d) return;
      e.stopPropagation();
      d.moved = true;
      if (how === "size") {
        const s = round(clamp(d.s * Math.hypot(e.clientX - d.cx, e.clientY - d.cy) / d.far, ...RANGE[kind]));
        onLive(patch(d.from, kind, item.id, {...place(kind, item, local, {s}), ...(item.h && !item.keys?.length ? {h: round(item.h * s / item.w)} : {})}));
      } else {
        let r = d.r + (Math.atan2(e.clientY - d.cy, e.clientX - d.cx) - d.angle) * 180 / Math.PI;
        r = r > d.r + 180 ? r - 360 : r < d.r - 180 ? r + 360 : r;
        const near = Math.round(r / 45) * 45;
        onLive(patch(d.from, kind, item.id, place(kind, item, local, {r: Math.abs(near - r) < 4 ? near : Math.round(r)})));
      }
    },
    onPointerUp: (e: React.PointerEvent) => { e.stopPropagation(); if (turn.current?.moved) onDone(); turn.current = null; },
    onPointerCancel: () => { turn.current = null; },
  });
  const knobs = (kind: Moving, item: any, local: number, cx: number, cy: number) => picks.length === 1 && on(item.id) && !playing && <>
    <i className="ed-grip size" title="Drag to resize" {...grip(kind, item, local, cx, cy, "size")} />
    <i className="ed-grip turn" title="Drag to turn" {...grip(kind, item, local, cx, cy, "turn")} />
  </>;

  /* One clip of the video track, `local` seconds into it. `held`: how the transition it is in shows it. */
  const layer = (x: MainItem, a: Asset, local: number, key: string, held: React.CSSProperties, loud: number, lead: boolean) => {
    const want = x.in + local * (x.speed || 1), sw = a.width || W, sh = a.height || H, v = valueAt("main", x, local);
    const whole = x.fit === "fit" && !x.keys?.length;
    const s = whole ? Math.min(width / sw, height / sh) : Math.max(width / sw, height / sh) * v.s;
    const style: React.CSSProperties = whole ? {width: sw * s, height: sh * s, left: (width - sw * s) / 2, top: (height - sh * s) / 2}
      : {width: sw * s, height: sh * s, left: -v.x * (sw * s - width), top: -v.y * (sh * s - height)};
    const shown = a.kind === "video"
      ? <Player kind="video" src={mediaUrl(pid, a)} want={want} playing={playing} volume={x.volume * loud} rate={x.speed} style={style} master={lead ? mainEl : undefined} />
      : <img src={mediaUrl(pid, a)} alt="" style={style} draggable={false} />;
    return <div key={key} className="ed-layer" style={held}>
      {whole ? <><img className="ed-blur" src={thumbUrl(pid, a)} alt="" />{shown}</>
        : <div className="ed-fill" {...mover("main", x.id, local, v.x, v.y, -(sw * s - width), -(sh * s - height))}>{shown}</div>}
    </div>;
  };
  let picture = null;
  const change = item?.transition && i > 0 && at - starts[i] < item.transition.len ? item.transition : null;
  const before = change ? timeline.main[i - 1] : null, old = before && !before.gap ? byId(before.asset) : undefined;
  if (item && asset) {
    const part = change ? clamp((at - starts[i]) / change.len, 0, 1) : 1;
    const [out, come, behind] = change ? crossing(change.kind, part, width, height) : [{}, {}];
    picture = <>
      {behind && <div className="ed-layer" style={{background: behind}} />}
      {before && old && layer(before, old, before.len + at - starts[i], old.id === asset.id ? `${old.id} out` : old.id, out, 1 - part, false)}
      {layer(item, asset, at - starts[i], asset.id, come, part, true)}
    </>;
  }

  /* Drawing a line by hand across the picture. */
  const [stroke, setStroke] = useState<[number, number][]>([]);
  const penAt = (e: React.PointerEvent): [number, number] => { const r = box.current!.getBoundingClientRect(); return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height]; };
  const inked = useRef<[number, number][]>([]);
  const ink = (list: [number, number][]) => { inked.current = list; setStroke(list); };
  const drawing = {
    onPointerDown: (e: React.PointerEvent) => { e.preventDefault(); e.stopPropagation(); e.currentTarget.setPointerCapture(e.pointerId); ink([penAt(e)]); },
    onPointerMove: (e: React.PointerEvent) => { if (inked.current.length) ink([...inked.current, penAt(e)]); },
    onPointerUp: () => {
      const list = inked.current, [x, y] = list[0] || [0, 0];
      ink([]);
      if (list.some(p => Math.hypot(p[0] - x, p[1] - y) > 0.03)) onPen(smooth(list));       // a mere press draws nothing
    },
    onPointerCancel: () => ink([]),
  };
  const showing = (x: {start: number; len: number}) => at >= x.start && at < x.start + x.len && end > 0;

  return (
    <div className="ed-stage-wrap">
      <div ref={box} className="ed-stage" style={{width: `min(100cqw, calc(100cqh * ${W / H}))`, aspectRatio: `${W} / ${H}`}}>
        {picture || <span className="ed-empty">{timeline.main.length ? "" : "Add a video or picture to start"}</span>}
        {timeline.overlays.filter(showing).map(o => {
          const a = byId(o.asset);
          if (!a) return null;
          const v = valueAt("overlays", o, at - o.start);
          const boxed = o.h && !o.keys?.length;
          const file = o.in + (at - o.start) * (o.speed || 1);
          const fade = o.fade ? clamp(Math.min(at - o.start, o.start + o.len - at) / Math.min(o.fade, o.len / 2), 0, 1) : 1;
          const style: React.CSSProperties = {width: v.s * width, left: v.x * width, top: v.y * height, opacity: fade * (o.opacity ?? 1), transform: `translate(-50%,-50%) rotate(${v.r}deg)`, ...(boxed ? {height: o.h! * height} : {})};
          return <div key={o.id} className={`ed-over ${boxed ? "boxed" : ""} ${a.kind === "anim" ? "drawn" : ""} ${on(o.id) ? "on" : ""}`} style={style} {...mover("overlays", o.id, at - o.start, v.x, v.y, width, height)}>
            {a.kind === "anim" ? <AnimCanvas asset={a} t={file} />
              : a.kind === "video" ? <Player kind="video" src={mediaUrl(pid, a)} want={file} playing={playing} volume={o.volume} rate={o.speed} />
              : <img src={mediaUrl(pid, a)} alt={a.name} draggable={false} />}
            {knobs("overlays", o, at - o.start, v.x * width, v.y * height)}
          </div>;
        })}
        {timeline.shapes.some(showing) && <svg className="ed-shapes" viewBox={`0 0 ${W} ${H}`}>
          {timeline.shapes.filter(showing).map(x => {
            const v = valueAt("shapes", x, at - x.start);
            return <ShapeAt key={x.id} item={x} at={at} all={timeline.shapes} W={W} H={H} on={on(x.id)} hand={mover("shapes", x.id, at - x.start, v.x, v.y, width, height)} />;
          })}
        </svg>}
        {timeline.shapes.filter(x => showing(x) && picks.length === 1 && on(x.id)).map((x: Drawn) => {
          const v = placed(x, at, timeline.shapes, W, H);
          return <div key={x.id} className="ed-box" style={{left: v.x * width, top: v.y * height, width: v.s * width, height: v.s * width * x.ratio, transform: `translate(-50%,-50%) rotate(${v.r}deg)`}}>
            {knobs("shapes", x, at - x.start, v.x * width, v.y * height)}
          </div>;
        })}
        {timeline.texts.filter(showing).map(x => {
          const v = valueAt("texts", x, at - x.start);
          return (
            <div key={x.id} className={`ed-text ${x.style} ${on(x.id) ? "on" : ""}`}
              style={{transform: `translate(-50%,-50%) rotate(${v.r}deg)`, opacity: (x.opacity ?? 1) * (x.fade ? clamp(Math.min(at - x.start, x.start + x.len - at) / Math.min(x.fade, x.len / 2), 0, 1) : 1), left: v.x * width, top: v.y * height, fontSize: v.s * k, maxWidth: width * 0.92}} {...mover("texts", x.id, at - x.start, v.x, v.y, width, height)} onDoubleClick={() => onEdit({kind: "texts", id: x.id})}>
              {x.text}{knobs("texts", x, at - x.start, v.x * width, v.y * height)}
            </div>
          );
        })}
        {timeline.captions.on && <span className="frame-cap" style={{top: captionPlace(timeline.shape) * height}}>CAPTIONS</span>}
        {pen && <svg className="ed-pen" viewBox="0 0 1 1" preserveAspectRatio="none" {...drawing}>
          <polyline points={stroke.map(p => p.join(",")).join(" ")} fill="none" stroke="#fff" strokeWidth={4} strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        </svg>}
      </div>
      {timeline.sounds.filter(showing).map(s => {
        const a = byId(s.asset);
        return a ? <Player key={s.id} kind="audio" src={mediaUrl(pid, a)} want={s.in + (at - s.start) * (s.speed || 1)} playing={playing} volume={s.volume} rate={s.speed} /> : null;
      })}
    </div>
  );
}
