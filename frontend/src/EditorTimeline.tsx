import {useEffect, useMemo, useRef, useState} from "react";
import {Asset, Key, Picked, Sel, TRANSITIONS, Timeline, TrackKind, clamp, drawnKind, find, lanes, length, mainStarts, moveMany, patch, repace, resize, round, spanOf, stamp, together, total} from "./editorModel";
import {thumbUrl} from "./EditorStage";
import {api} from "./store";
import {E} from "./editorIcons";

/* The timeline: a ruler, the video track and the rows that have something on them (words, pictures and video on top,
   audio below). Drag an item to move it, drag its ends to trim it (holding Shift closes or pushes: a ripple trim),
   press on the ruler to move the playhead. Dragging an item on the video track changes the order. The small diamonds
   are keyframes: drag one to another moment. With a finger, a tap selects first, so that swiping still scrolls.

   Dragging an end has two meanings, as in any editor. A cut shows less of the thing. A stretch shows all of it in less
   or more time. Video and sound are cut, drawn things are stretched (their movement always finishes); Alt does the
   other one, and the Stretch button stretches everything.

   Several at once: Shift-click chooses a run of items, Ctrl-click (⌘ on a Mac) adds or removes one, and dragging with
   the right mouse button draws a box that chooses everything it touches. A dark line marks every split. */

const HEIGHT: Record<TrackKind, number> = {texts: 26, shapes: 26, overlays: 30, main: 54, sounds: 52};
const ORDER: TrackKind[] = ["texts", "shapes", "overlays", "main", "sounds"];
const NAMES: Record<TrackKind, string> = {texts: "Text", shapes: "Shapes", overlays: "On top", main: "Video", sounds: "Audio"};
export const GUTTER = 58;                       // room at the left for each row's name

type Wave = {per_second: number; peaks: number[]};

/* The loudness of each file on the audio row, asked for once. */
function useWaves(pid: string, wanted: string[]) {
  const [waves, setWaves] = useState<Record<string, Wave>>({});
  const asked = useRef(new Set<string>());
  const list = [...new Set(wanted)].sort().join();
  useEffect(() => {
    list.split(",").filter(id => id && !asked.current.has(id)).forEach(id => {
      asked.current.add(id);
      api(`/api/editor/${pid}/assets/${id}/wave`).then((w: Wave) => setWaves(all => ({...all, [id]: w}))).catch(() => asked.current.delete(id));
    });
  }, [pid, list]);
  return waves;
}

/* The shape of the sound in one item, from the bottom up; turned down it gets lower, turned up taller. */
function Shape({wave, from, len, volume}: {wave?: Wave; from: number; len: number; volume: number}) {
  const d = useMemo(() => {
    if (!wave) return "";
    const a = from * wave.per_second, count = Math.max(2, Math.min(1500, Math.round(len * wave.per_second))), step = len * wave.per_second / count;
    let out = "M0 100";
    for (let i = 0; i < count; i++) {
      let top = 0;
      for (let n = Math.floor(a + i * step); n < Math.max(Math.floor(a + (i + 1) * step), Math.floor(a + i * step) + 1); n++) top = Math.max(top, wave.peaks[n] || 0);
      const y = (100 - Math.min(100, top * volume / 2)).toFixed(1);
      out += `L${i} ${y}L${i + 1} ${y}`;
    }
    return `${out}L${count} 100Z`;
  }, [wave, from, len, volume]);
  if (!d) return null;
  const count = Number(d.slice(d.lastIndexOf("L") + 1).split(" ")[0]);
  return <svg className="tl-wave" viewBox={`0 0 ${count} 100`} preserveAspectRatio="none" aria-hidden="true"><path d={d} /></svg>;
}

type Drag = {kind: TrackKind; id: string; mode: "move" | "left" | "right"; px: number; from: Timeline; moved: boolean; group: Set<string>; fresh: boolean};
type Area = {x: number; y: number; keep: Picked[]; hit: Picked | null; moved: boolean};

export function Tracks({pid, timeline, assets, time, pps, picks, box, stretch, onSelect, onPick, onSeek, onLive, onDone, onZoom, onAdd, onEdit, onTransition}: {
  pid: string; timeline: Timeline; assets: Asset[]; time: number; pps: number; picks: Picked[]; box: React.RefObject<HTMLDivElement | null>;
  stretch: boolean; onSelect: (s: Sel, alone?: boolean) => void; onPick: (list: Picked[]) => void; onSeek: (t: number) => void; onLive: (t: Timeline) => void; onDone: () => void;
  onZoom: (factor: number) => void; onAdd: () => void; onEdit: (s: Sel) => void;
  onTransition: (id: string) => void;
}) {
  const [told, setTold] = useState<{x: number; y: number; words: string} | null>(null);     // what an edge drag is doing, beside the mouse
  const drag = useRef<Drag | null>(null);
  const scrub = useRef(false);
  const inner = useRef<HTMLDivElement>(null);
  const area = useRef<Area | null>(null);
  const [drawn, setDrawn] = useState<{left: number; top: number; width: number; height: number} | null>(null);
  const finger = useRef(false);
  const has = (id: string) => picks.some(s => s.id === id);
  const waves = useWaves(pid, timeline.sounds.map(x => x.asset));
  const loud = useRef<{id: string; py: number; volume: number; from: Timeline; moved: boolean} | null>(null);
  const end = length(timeline);
  const wide = Math.max(end + 15, 30) * pps;
  const byId = (id: string) => assets.find(a => a.id === id);
  const starts = mainStarts(timeline);

  /* The wheel scrolls along the timeline; with Ctrl (or a pinch) it zooms. */
  const zoom = useRef(onZoom);
  zoom.current = onZoom;
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey) { e.preventDefault(); zoom.current(e.deltaY < 0 ? 1.15 : 1 / 1.15); }
      else if (el.scrollHeight <= el.clientHeight && Math.abs(e.deltaY) > Math.abs(e.deltaX)) { e.preventDefault(); el.scrollLeft += e.deltaY; }
    };
    el.addEventListener("wheel", wheel, {passive: false});
    return () => el.removeEventListener("wheel", wheel);
  }, [box]);

  /* The playhead stays in sight. */
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const x = time * pps;
    if (x < el.scrollLeft || x > el.scrollLeft + el.clientWidth - GUTTER - 48) el.scrollLeft = Math.max(0, x - 48);
  }, [time, pps, box]);

  /* Shift: everything from the last one chosen to this one, on its row. Ctrl or ⌘: just this one, in or out. */
  function pickWith(kind: TrackKind, id: string, run: boolean) {
    if (has(id)) return onPick(picks.filter(s => s.id !== id));
    const anchor = picks[picks.length - 1];
    let add: Picked[] = [{kind, id}];
    if (run && anchor?.kind === kind) {
      const list = [...timeline[kind] as any[]];
      if (kind !== "main") list.sort((a, b) => a.start - b.start);
      const a = list.findIndex(x => x.id === anchor.id), b = list.findIndex(x => x.id === id);
      const between = list.slice(Math.min(a, b), Math.max(a, b) + 1).filter(x => x.id !== anchor.id && (!x.gap || x.id === id));
      add = (b < a ? between.reverse() : between).map(x => ({kind, id: x.id}));     // the one clicked comes last
    }
    onPick([...picks.filter(s => !add.some(n => n.id === s.id)), ...add]);
  }

  /* The right button draws a box: whatever it touches is chosen. With Shift or Ctrl it adds to what already was. */
  const spot = (e: React.PointerEvent) => {
    const r = inner.current!.getBoundingClientRect();
    return {x: e.clientX - r.left, y: e.clientY - r.top};
  };
  const marquee = {
    onPointerDownCapture: (e: React.PointerEvent) => {
      if (e.button !== 2) return;
      e.preventDefault(); e.stopPropagation();
      e.currentTarget.setPointerCapture(e.pointerId);
      const on = (e.target as HTMLElement).closest<HTMLElement>("[data-item]");
      area.current = {...spot(e), keep: e.shiftKey || e.ctrlKey || e.metaKey ? picks : [], moved: false,
        hit: on ? {kind: on.dataset.kind as TrackKind, id: on.dataset.item!} : null};
    },
    onPointerMove: (e: React.PointerEvent) => {
      const a = area.current, el = box.current;
      if (!a || !el) return;
      const view = el.getBoundingClientRect();                     // near an edge, the timeline scrolls along
      if (e.clientX > view.right - 24) el.scrollLeft += 16;
      else if (e.clientX < view.left + GUTTER + 12) el.scrollLeft -= 16;
      const p = spot(e);
      if (!a.moved && Math.hypot(p.x - a.x, p.y - a.y) < 4) return;
      a.moved = true;
      const r = {left: Math.min(a.x, p.x), top: Math.min(a.y, p.y), width: Math.abs(p.x - a.x), height: Math.abs(p.y - a.y)};
      setDrawn(r);
      const base = inner.current!.getBoundingClientRect();
      const inside = [...inner.current!.querySelectorAll<HTMLElement>("[data-item]")].filter(x => {
        const b = x.getBoundingClientRect(), left = b.left - base.left, top = b.top - base.top;
        return left < r.left + r.width && left + b.width > r.left && top < r.top + r.height && top + b.height > r.top;
      }).map(x => ({kind: x.dataset.kind as TrackKind, id: x.dataset.item!}));
      onPick([...a.keep.filter(k => !inside.some(n => n.id === k.id)), ...inside]);
    },
    onPointerUp: () => {
      const a = area.current;
      area.current = null; setDrawn(null);
      if (!a || a.moved) return;                                   // a right-click without dragging
      if (a.hit) { if (!has(a.hit.id)) onSelect(a.hit); } else if (!a.keep.length) onSelect(null);
    },
    onPointerCancel: () => { area.current = null; setDrawn(null); },
    onContextMenu: (e: React.MouseEvent) => e.preventDefault(),
  };

  /* Within a few pixels of the playhead or another item's edge, snap to it. */
  const snap = (value: number, from: Timeline, skip: Set<string>) => {
    const marks = [0, time, ...mainStarts(from), total(from)];
    [...from.overlays, ...from.texts, ...from.sounds].forEach(x => { if (!skip.has(x.id)) marks.push(x.start, x.start + x.len); });
    const near = marks.reduce((best, m) => Math.abs(m - value) < Math.abs(best - value) ? m : best, Infinity);
    return Math.abs(near - value) * pps <= 7 ? near : value;
  };

  function moved(d: Drag, dx: number, ripple: boolean, other: boolean): Timeline {
    const {from, kind, id, mode} = d;
    const list = from[kind] as any[], i = list.findIndex(x => x.id === id);
    if (i < 0) return from;
    const item = list[i], delta = dx / pps;
    if (mode !== "move" && (stretch || drawnKind(kind, item, assets) !== other)) {
      const all = [...d.group].map(one => [...picks, ...together(from, {kind, id})].find(s => s.id === one) || {kind, id: one});
      const [first, last] = spanOf(from, all), starts = kind === "main" ? mainStarts(from)[i] : item.start, edge = mode === "left" ? starts : starts + item.len;
      const to = kind === "main" ? edge + delta : snap(edge + delta, from, d.group);
      const times = mode === "right" ? (edge - first) / Math.max(0.1, to - first) : (last - edge) / Math.max(0.1, last - Math.max(0, to));
      const next = repace(from, all, times, assets, mode === "right" || kind === "main" ? "start" : "end"), now: any = find(next, {kind, id});
      setTold(t => t && {...t, words: `${now.speed ? `${now.speed.toFixed(2)}× speed` : times > 1.004 ? `${times.toFixed(2)}× faster` : times < 0.996 ? `${(1 / times).toFixed(2)}× slower` : "Same speed"} · ${now.len.toFixed(1)}s`});
      return next;
    }
    if (mode !== "move") {
      let by = delta;
      if (kind !== "main") { const edge = mode === "left" ? item.start : item.start + item.len; by = snap(edge + delta, from, d.group) - edge; }
      const next = resize(from, kind, id, mode, by, ripple, assets), now: any = find(next, {kind, id});
      setTold(t => t && {...t, words: `Cut · ${(now?.len ?? 0).toFixed(1)}s`});
      return next;
    }
    if (d.group.size > 1) {
      let by = delta;
      if (kind !== "main") { const left = snap(item.start + by, from, d.group), right = snap(item.start + item.len + by, from, d.group) - item.len; by = (left !== item.start + by ? left : right) - item.start; }
      return moveMany(from, kind, id, d.group, by);
    }
    if (kind === "main") {                                             // a new place in the order
      const s = mainStarts(from), middle = s[i] + item.len / 2 + delta;
      const others = list.filter(x => x.id !== id);
      const before = list.filter((x, n) => x.id !== id && s[n] + x.len / 2 < middle).length;
      return {...from, main: [...others.slice(0, before), item, ...others.slice(before)]};
    }
    let start = item.start + delta;
    const left = snap(start, from, d.group), right = snap(start + item.len, from, d.group) - item.len;
    start = left !== start ? left : right;
    return patch(from, kind, id, {start: round(clamp(start, 0, 36000))});
  }

  const grab = (kind: TrackKind, id: string, mode: Drag["mode"]) => ({
    onClick: (e: React.MouseEvent) => { e.stopPropagation(); if (finger.current && !has(id)) onSelect({kind, id}); },
    onDoubleClick: () => onEdit({kind, id}),
    onPointerDown: (e: React.PointerEvent) => {
      if (e.button !== 0) return;
      finger.current = e.pointerType === "touch";
      if (finger.current && !has(id)) { e.stopPropagation(); return; }                    // a swipe scrolls
      e.preventDefault(); e.stopPropagation();
      if (mode === "move" && (e.shiftKey || e.ctrlKey || e.metaKey)) { pickWith(kind, id, e.shiftKey && !(e.ctrlKey || e.metaKey)); return; }
      e.currentTarget.setPointerCapture(e.pointerId);
      // dragging one of several takes them all, and so does stretching one; what is tied in a group is chosen together
      const cuts = mode !== "move" && !(stretch || drawnKind(kind, find(timeline, {kind, id}), assets) !== e.altKey);
      const fresh = !has(id), group = cuts ? [{kind, id}] : fresh ? together(timeline, {kind, id}) : picks;
      if (cuts) { if (picks.length !== 1 || fresh) onSelect({kind, id}, true); } else if (fresh) onSelect({kind, id});
      if (mode !== "move") setTold({x: e.clientX, y: e.clientY, words: cuts ? "Cut" : "Speed"});
      if (kind === "main" && mode === "move" && timeline.main.find(x => x.id === id)?.gap) return;     // empty time isn't dragged
      drag.current = {kind, id, mode, px: e.clientX, from: timeline, moved: false, group: new Set(group.map(s => s.id)), fresh};
    },
    onPointerMove: (e: React.PointerEvent) => {
      const d = drag.current;
      if (!d) return;
      e.stopPropagation();
      const dx = e.clientX - d.px;
      if (!d.moved && Math.abs(dx) < 3) return;
      d.moved = true;
      if (d.mode !== "move") setTold(t => t && {...t, x: e.clientX, y: e.clientY});
      onLive(moved(d, dx, e.shiftKey, e.altKey));
    },
    onPointerUp: (e: React.PointerEvent) => {
      const d = drag.current;
      if (!d) return;                                              // the right button's box is finished further out
      e.stopPropagation();
      if (d.moved) onDone();
      else if (d.group.size > 1 && !d.fresh) onSelect({kind, id}, true);             // a plain click on one of several keeps just it
      drag.current = null; setTold(null);
    },
    onPointerCancel: () => { drag.current = null; setTold(null); },
  });

  /* A keyframe: a press goes to it, a drag puts it at another moment of the item. */
  const key = useRef<{id: string; kind: TrackKind; n: number; px: number; from: Timeline; moved: boolean} | null>(null);
  const diamond = (kind: TrackKind, item: any, n: number, start: number) => ({
    onClick: (e: React.MouseEvent) => e.stopPropagation(),
    onPointerDown: (e: React.PointerEvent) => {
      if (e.button !== 0) return;
      e.preventDefault(); e.stopPropagation();
      e.currentTarget.setPointerCapture(e.pointerId);
      onSelect({kind, id: item.id}, true); onSeek(clamp(start + item.keys[n].t, 0, end));
      key.current = {id: item.id, kind, n, px: e.clientX, from: timeline, moved: false};
    },
    onPointerMove: (e: React.PointerEvent) => {
      const d = key.current;
      if (!d) return;
      e.stopPropagation();
      if (!d.moved && Math.abs(e.clientX - d.px) < 3) return;
      d.moved = true;
      const was: any = find(d.from, {kind: d.kind, id: d.id}), keys: Key[] = was.keys;
      const low = d.n ? keys[d.n - 1].t + 0.05 : 0, high = d.n < keys.length - 1 ? keys[d.n + 1].t - 0.05 : was.len;
      const t = round(clamp(keys[d.n].t + (e.clientX - d.px) / pps, low, Math.max(low, high)));
      onLive(patch(d.from, d.kind, d.id, {keys: keys.map((k, i) => i === d.n ? {...k, t} : k)}));
    },
    onPointerUp: (e: React.PointerEvent) => { e.stopPropagation(); if (key.current?.moved) onDone(); key.current = null; },
    onPointerCancel: () => { key.current = null; },
  });

  /* The line across a sound is its volume: drag it up or down. Dragging one of several chosen sounds sets them all. */
  const volumeLine = (id: string, volume: number) => ({
    onClick: (e: React.MouseEvent) => e.stopPropagation(),
    onDoubleClick: (e: React.MouseEvent) => e.stopPropagation(),
    onPointerDown: (e: React.PointerEvent) => {
      if (e.button !== 0 || (e.pointerType === "touch" && !has(id))) return;
      e.preventDefault(); e.stopPropagation();
      e.currentTarget.setPointerCapture(e.pointerId);
      if (!has(id)) onSelect({kind: "sounds", id});
      loud.current = {id, py: e.clientY, volume, from: timeline, moved: false};
    },
    onPointerMove: (e: React.PointerEvent) => {
      const d = loud.current;
      if (!d) return;
      e.stopPropagation();
      if (!d.moved && Math.abs(e.clientY - d.py) < 2) return;
      d.moved = true;
      let to = clamp(d.volume + (d.py - e.clientY) / (HEIGHT.sounds - 4) * 2, 0, 2);
      to = Math.abs(to - 1) < 0.07 ? 1 : Math.round(to * 100) / 100;         // it catches at 100%
      const all = has(d.id) ? picks.filter(s => s.kind === "sounds").map(s => s.id) : [d.id];
      onLive(all.reduce((now, one) => patch(now, "sounds", one, {volume: to}), d.from));
    },
    onPointerUp: (e: React.PointerEvent) => { e.stopPropagation(); if (loud.current?.moved) onDone(); loud.current = null; },
    onPointerCancel: () => { loud.current = null; },
  });

  const seekAt = (e: React.PointerEvent) => {
    const r = e.currentTarget.getBoundingClientRect();
    onSeek(clamp((e.clientX - r.left) / pps, 0, end));
  };
  const scrubber = {
    onPointerDown: (e: React.PointerEvent) => { if (e.button !== 0) return; e.currentTarget.setPointerCapture(e.pointerId); scrub.current = true; onSelect(null); seekAt(e); },
    onPointerMove: (e: React.PointerEvent) => { if (scrub.current) seekAt(e); },
    onPointerUp: () => { scrub.current = false; },
    onPointerCancel: () => { scrub.current = false; },
  };
  /* Empty room on a track: a mouse scrubs there, a finger scrolls (and a tap moves the playhead). */
  const lane = {
    ...scrubber,
    onPointerDown: (e: React.PointerEvent) => { if (e.pointerType !== "touch") scrubber.onPointerDown(e); },
    onClick: (e: React.MouseEvent) => {
      const r = e.currentTarget.getBoundingClientRect();
      onSelect(null); onSeek(clamp((e.clientX - r.left) / pps, 0, end));
    },
  };

  const step = [0.5, 1, 2, 5, 10, 30, 60, 300, 600, 1800].find(s => s * pps >= 60) || 3600;
  const ticks = Array.from({length: Math.floor(wide / pps / step) + 1}, (_, n) => n * step);

  return (
    <div className="tl" ref={box} {...marquee}>
      <div className="tl-inner" ref={inner} style={{width: GUTTER + wide}}>
        <div className="tl-row top">
          <span className="tl-name" />
          <div className="tl-ruler" {...scrubber}>
            {ticks.map(t => <span key={t} style={{left: t * pps}}>{step < 1 ? stamp(t) : `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`}</span>)}
          </div>
        </div>
        {ORDER.filter(kind => kind === "main" || timeline[kind].length).map(kind => {
          const list = timeline[kind] as any[];
          const rows = kind === "main" ? {row: {} as Record<string, number>, count: 1} : lanes(list);
          // drawn in a fixed order, so an item being dragged is never moved in the page (that would drop the drag)
          const fixed = [...list].sort((a, b) => a.id < b.id ? -1 : 1);
          // where one piece stops and the next starts on the same line: a split, marked so it can't be missed
          const places = list.map((x, i) => ({id: x.id, start: kind === "main" ? starts[i] : x.start as number, len: x.len as number, row: rows.row[x.id] || 0}));
          const splits = places.filter(a => places.some(b => b !== a && b.row === a.row && Math.abs(b.start + b.len - a.start) < 0.02));
          return (
            <div key={kind} className="tl-row">
            <span className="tl-name">{NAMES[kind]}</span>
            <div className={`tl-track k-${kind}`} style={{height: rows.count * HEIGHT[kind]}} {...lane}>
              {fixed.map(item => {
                if (item.gap) return (
                  <div key={item.id} data-item={item.id} data-kind={kind} className={`tl-item gap ${has(item.id) ? "on" : ""}`} title="Empty: black and silent"
                    style={{left: starts[list.indexOf(item)] * pps + 3, width: Math.max(6, item.len * pps - 6), top: 2, height: HEIGHT[kind] - 4}} {...grab(kind, item.id, "move")}>
                    {item.len * pps > 36 && <span>Gap</span>}
                  </div>
                );
                const asset = item.asset ? byId(item.asset) : undefined;
                const start = kind === "main" ? starts[list.indexOf(item)] : item.start;
                const label = kind === "texts" ? item.text || "Text" : kind === "shapes" ? item.name || item.shape : asset?.name || "Missing file";
                const strip = kind !== "sounds" && asset && asset.kind !== "audio" && (asset.kind !== "anim" || asset.ready) ? {backgroundImage: `url("${thumbUrl(pid, asset, kind === "main" || kind === "overlays" ? item.in : undefined)}")`} : {};
                const number = kind === "main" ? list.slice(0, list.indexOf(item) + 1).filter(x => !x.gap).length : 0;
                return (
                  <div key={item.id} data-item={item.id} data-kind={kind} className={`tl-item k-${kind} ${has(item.id) ? (picks.length > 1 ? "on" : "on only") : ""}`} title={label}
                    style={{left: start * pps + 3, width: Math.max(10, item.len * pps - 6), top: (rows.row[item.id] || 0) * HEIGHT[kind] + 2, height: HEIGHT[kind] - 4, ...strip}}
                    {...grab(kind, item.id, "move")}>
                    {asset?.kind === "anim" && <em className="tl-tag" title="Drawn by code as one video. Its speed, place and size can be changed; for parts you can edit, use shapes">video</em>}
                    {item.speed && <em className="tl-tag" title={`Plays at ${item.speed}× speed`}>{Number(item.speed.toFixed(2))}×</em>}
                    <span>{kind !== "main" ? label : `${number} · ${item.len < 60 ? `${item.len.toFixed(1)}s` : `${Math.floor(item.len / 60)}:${String(Math.floor(item.len % 60)).padStart(2, "0")}`}`}</span>
                    {kind === "sounds" && <>
                      <Shape wave={waves[item.asset]} from={item.in} len={item.len} volume={item.volume} />
                      <b className="tl-vol" style={{top: `${clamp((1 - item.volume / 2) * 100, 6, 94)}%`}} title="Volume: drag up or down" {...volumeLine(item.id, item.volume)}>
                        <em>{Math.round(item.volume * 100)}%</em>
                      </b>
                    </>}
                    {item.keys?.map((k: {t: number}, n: number) => k.t <= item.len + 0.001 && <b key={n} className="tl-key" style={{left: clamp(k.t * pps, 7, Math.max(7, item.len * pps - 7))}} title="Keyframe: drag to move it in time" {...diamond(kind, item, n, start)} />)}
                    <i className="tl-h left" {...grab(kind, item.id, "left")} />
                    <i className="tl-h right" {...grab(kind, item.id, "right")} />
                  </div>
                );
              })}
              {splits.map(a => <b key={a.id} className="tl-cut" aria-hidden="true" style={{left: a.start * pps, top: a.row * HEIGHT[kind], height: HEIGHT[kind]}} />)}
              {kind === "main" && timeline.main.map((x, n) => n > 0 && !x.gap && !timeline.main[n - 1].gap && x.len * pps > 24 && (
                <button key={`t${x.id}`} type="button" className={`tl-trans ${x.transition ? "set" : ""}`} style={{left: starts[n] * pps}}
                  title={x.transition ? `${TRANSITIONS.find(k => k[0] === x.transition!.kind)?.[1]}, ${x.transition.len}s` : "Add a transition"} aria-label={x.transition ? "Change the transition" : "Add a transition"}
                  onPointerDown={e => e.stopPropagation()} onClick={e => { e.stopPropagation(); onTransition(x.id); }}><E n="transition" size={12} /></button>
              ))}
              {kind === "main" && <button type="button" className="tl-add" style={{left: total(timeline) * pps + 6}} title="Add media" aria-label="Add media"
                onPointerDown={e => e.stopPropagation()} onClick={e => { e.stopPropagation(); onAdd(); }}><E n="plus" /></button>}
            </div>
            </div>
          );
        })}
        <div className="tl-head" style={{left: GUTTER + time * pps}} />
        {drawn && <div className="tl-area" style={drawn} />}
        {told && <div className="tl-told" style={{left: told.x, top: told.y}}>{told.words}</div>}
      </div>
    </div>
  );
}
