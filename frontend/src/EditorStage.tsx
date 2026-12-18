import {useEffect, useRef, useState} from "react";
import {Asset, Sel, SHAPES, Timeline, captionPlace, clamp, length, mainStarts, patch, place, round, valueAt} from "./editorModel";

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
function Player({kind, src, want, playing, volume, style, master}: {kind: "video" | "audio"; src: string; want: number; playing: boolean; volume: number; style?: React.CSSProperties; master?: React.MutableRefObject<HTMLMediaElement | null>}) {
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
    if (Math.abs(el.currentTime - want) > (playing ? 0.3 : 0.04)) el.currentTime = want;
    if (playing && el.paused) el.play().catch(() => {});
    if (!playing && !el.paused) el.pause();
  }, [want, playing, src]);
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

export function Stage({pid, timeline, assets, time, playing, sel, clock, onSelect, onLive, onDone, onEdit}: {
  pid: string; timeline: Timeline; assets: Asset[]; time: number; playing: boolean; sel: Sel;
  clock: React.MutableRefObject<(() => number | null) | null>;
  onSelect: (s: Sel) => void; onLive: (t: Timeline) => void; onDone: () => void; onEdit: (s: Sel) => void;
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
    const t = starts[i] + (el.currentTime - item.in);
    return Math.abs(t - at) < 1.5 ? t : null;                              // far off: let the timeline's own clock decide
  };

  const drag = useRef<{px: number; py: number; x: number; y: number; from: Timeline; moved: boolean} | null>(null);
  /* Drag something across the screen. `spanX` and `spanY` are how many pixels one whole step of x or y is. */
  const mover = (kind: "main" | "overlays" | "texts", id: string, local: number, x: number, y: number, spanX: number, spanY: number) => ({
    onPointerDown: (e: React.PointerEvent) => {
      e.preventDefault(); e.stopPropagation();
      e.currentTarget.setPointerCapture(e.pointerId);
      onSelect({kind, id});
      drag.current = {px: e.clientX, py: e.clientY, x, y, from: timeline, moved: false};
    },
    onPointerMove: (e: React.PointerEvent) => {
      const d = drag.current;
      if (!d) return;
      const dx = e.clientX - d.px, dy = e.clientY - d.py;
      if (!d.moved && Math.hypot(dx, dy) < 3) return;
      d.moved = true;
      const moving = (d.from[kind] as any[]).find(z => z.id === id);
      if (!moving) return;
      onLive(patch(d.from, kind, id, place(kind, moving, local, {
        x: Math.abs(spanX) > 1 ? round(clamp(d.x + dx / spanX, 0, 1)) : d.x,
        y: Math.abs(spanY) > 1 ? round(clamp(d.y + dy / spanY, 0, 1)) : d.y,
      })));
    },
    onPointerUp: () => { if (drag.current?.moved) onDone(); drag.current = null; },
    onPointerCancel: () => { drag.current = null; },
  });

  let picture = null;
  if (item && asset) {
    const want = item.in + (at - starts[i]);
    const sw = asset.width || W, sh = asset.height || H;
    const local = at - starts[i], v = valueAt("main", item, local);
    if (item.fit === "fit" && !item.keys?.length) {
      const s = Math.min(width / sw, height / sh);
      const style: React.CSSProperties = {width: sw * s, height: sh * s, left: (width - sw * s) / 2, top: (height - sh * s) / 2};
      picture = <>
        <img className="ed-blur" src={thumbUrl(pid, asset)} alt="" />
        {asset.kind === "video" ? <Player key={asset.id} kind="video" src={mediaUrl(pid, asset)} want={want} playing={playing} volume={item.volume} style={style} master={mainEl} />
          : <img src={mediaUrl(pid, asset)} alt="" style={style} draggable={false} />}
      </>;
    } else {
      const s = Math.max(width / sw, height / sh) * v.s;
      const style: React.CSSProperties = {width: sw * s, height: sh * s, left: -v.x * (sw * s - width), top: -v.y * (sh * s - height)};
      picture = <div className="ed-fill" {...mover("main", item.id, local, v.x, v.y, -(sw * s - width), -(sh * s - height))}>
        {asset.kind === "video" ? <Player key={asset.id} kind="video" src={mediaUrl(pid, asset)} want={want} playing={playing} volume={item.volume} style={style} master={mainEl} />
          : <img src={mediaUrl(pid, asset)} alt="" style={style} draggable={false} />}
      </div>;
    }
  }
  const showing = (x: {start: number; len: number}) => at >= x.start && at < x.start + x.len && end > 0;

  return (
    <div className="ed-stage-wrap">
      <div ref={box} className="ed-stage" style={{width: `min(100cqw, calc(100cqh * ${W / H}))`, aspectRatio: `${W} / ${H}`}}>
        {picture || <span className="ed-empty">{timeline.main.length ? "" : "Add a video or picture to start"}</span>}
        {timeline.overlays.filter(showing).map(o => {
          const a = byId(o.asset);
          if (!a) return null;
          const v = valueAt("overlays", o, at - o.start);
          const style: React.CSSProperties = {width: v.s * width, left: v.x * width, top: v.y * height};
          return <div key={o.id} className={`ed-over ${sel?.id === o.id ? "on" : ""}`} style={style} {...mover("overlays", o.id, at - o.start, v.x, v.y, width, height)}>
            {a.kind === "video" ? <Player kind="video" src={mediaUrl(pid, a)} want={o.in + (at - o.start)} playing={playing} volume={o.volume} />
              : <img src={mediaUrl(pid, a)} alt={a.name} draggable={false} />}
          </div>;
        })}
        {timeline.texts.filter(showing).map(x => {
          const v = valueAt("texts", x, at - x.start);
          return (
            <div key={x.id} className={`ed-text ${x.style} ${sel?.id === x.id ? "on" : ""}`}
              style={{left: v.x * width, top: v.y * height, fontSize: v.s * k, maxWidth: width * 0.92}} {...mover("texts", x.id, at - x.start, v.x, v.y, width, height)} onDoubleClick={() => onEdit({kind: "texts", id: x.id})}>
              {x.text}
            </div>
          );
        })}
        {timeline.captions.on && <span className="frame-cap" style={{top: captionPlace(timeline.shape) * height}}>CAPTIONS</span>}
      </div>
      {timeline.sounds.filter(showing).map(s => {
        const a = byId(s.asset);
        return a ? <Player key={s.id} kind="audio" src={mediaUrl(pid, a)} want={s.in + (at - s.start)} playing={playing} volume={s.volume} /> : null;
      })}
    </div>
  );
}
