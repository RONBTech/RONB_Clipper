/* What a timeline is, and the changes that can be made to it. No screens here: every change takes a timeline and
   gives back a new one, which is also what makes undo simple. */

export type Shape = "9:16" | "16:9" | "1:1" | "4:5" | "4:3" | "3:4" | "2:3" | "1.91:1" | "21:9";
export const SHAPES: Record<Shape, [number, number]> = {
  "9:16": [1080, 1920], "16:9": [1920, 1080], "1:1": [1080, 1080], "4:5": [1080, 1350], "4:3": [1440, 1080],
  "3:4": [1080, 1440], "2:3": [1080, 1620], "1.91:1": [1200, 628], "21:9": [2520, 1080],
};

/* Where the captions sit on each shape, as a share of its height from the top. The same place as caption_screen() in
   editor.py. */
export function captionPlace(shape: Shape): number {
  const [w, h] = SHAPES[shape], down = h / (Math.min(w, h) / 1080);
  return (down - 195 - (down - 1080) * 345 / 840) / down;
}

export type Asset = {
  id: string; kind: "video" | "image" | "audio"; name: string; duration: number; width: number; height: number; has_audio: boolean;
  preview?: {state: string; file?: string; error?: string};
};
/* A keyframe: where the item is (x, y) and how big (s), `t` seconds after it starts. In between, it glides. */
/* `e` is how the move from this keyframe to the next one goes. Without it: at one speed. */
export type Ease = "linear" | "in" | "out" | "inout" | "outin";
export type Key = {t: number; x: number; y: number; s: number; e?: Exclude<Ease, "linear">};
/* On the video track, a "gap" is empty time left by a delete: black and silent. */
export type MainItem = {id: string; asset: string; in: number; len: number; fit: "fill" | "fit"; x: number; y: number; zoom: number; volume: number; keys?: Key[]; gap?: boolean};
export type Overlay = {id: string; asset: string; in: number; len: number; start: number; x: number; y: number; w: number; volume: number; keys?: Key[]};
export type TextItem = {id: string; text: string; start: number; len: number; x: number; y: number; size: number; style: "box" | "outline"; keys?: Key[]};
export type Sound = {id: string; asset: string; in: number; len: number; start: number; volume: number};
export type Timeline = {
  shape: Shape; main: MainItem[]; overlays: Overlay[]; texts: TextItem[]; sounds: Sound[]; captions: {on: boolean; style: string};
};
export type TrackKind = "main" | "overlays" | "texts" | "sounds";
export type Sel = {kind: TrackKind; id: string} | null;

export const MIN_LEN = 0.2;
export const uid = () => Math.random().toString(36).slice(2, 10);
export const round = (n: number) => Math.round(n * 1000) / 1000;
export const clamp = (n: number, low: number, high: number) => Math.max(low, Math.min(high, n));

export const total = (t: Timeline) => round(t.main.reduce((sum, x) => sum + x.len, 0));
/* How long the finished file is: as long as the video track, or without one, as the last thing on any other. */
export const length = (t: Timeline) => t.main.length ? total(t) : round(Math.max(0, ...[...t.overlays, ...t.texts, ...t.sounds].map(x => x.start + x.len)));
/* On the video track each item starts where the one before it ends; empty time is an item of its own (a gap). */
export function mainStarts(t: Timeline): number[] {
  let at = 0;
  return t.main.map(x => { const s = at; at = round(at + x.len); return s; });
}
export const startOf = (t: Timeline, kind: TrackKind, index: number) => kind === "main" ? mainStarts(t)[index] : (t[kind][index] as any).start;
export const find = (t: Timeline, sel: Sel) => sel ? (t[sel.kind] as any[]).find(x => x.id === sel.id) || null : null;

export function patch(t: Timeline, kind: TrackKind, id: string, change: any): Timeline {
  return {...t, [kind]: (t[kind] as any[]).map(x => x.id === id ? {...x, ...change} : x)};
}

export const emptyTime = (len: number): MainItem => ({id: uid(), gap: true, asset: "", in: 0, len: round(len), fit: "fill", x: 0.5, y: 0.5, zoom: 1, volume: 0});

/* Gaps side by side become one, and a gap with nothing after it goes. */
export function tidy(t: Timeline): Timeline {
  const main: MainItem[] = [];
  for (const x of t.main) {
    if (x.gap && x.len < 0.02) continue;
    const last = main[main.length - 1];
    if (x.gap && last?.gap) main[main.length - 1] = {...last, len: round(last.len + x.len)};
    else main.push(x);
  }
  while (main[main.length - 1]?.gap) main.pop();
  return {...t, main};
}

/* ---- keyframes */

const SIZE = {main: "zoom", overlays: "w", texts: "size"} as const;
export type Moving = keyof typeof SIZE;
export const NEAR = 0.1;                       // a keyframe this close to the playhead is "here"

export const EASES: [Ease, string, string][] = [
  ["linear", "Linear", "Moves at the same speed all the way."],
  ["in", "Ease in", "Starts slowly, then speeds up."],
  ["out", "Ease out", "Starts fast, then slows to a stop."],
  ["inout", "Ease in out", "Slow at the start and at the end."],
  ["outin", "Ease out in", "Fast at both ends, slow in the middle."],
];
/* How far along a move is, for `p` of its time gone (0 to 1). The same curves as _eased() in editor.py. */
export function eased(ease: Ease | undefined, p: number): number {
  if (ease === "in") return p ** 3;
  if (ease === "out") return 1 - (1 - p) ** 3;
  if (ease === "inout") return p < 0.5 ? 4 * p ** 3 : 1 - 4 * (1 - p) ** 3;
  if (ease === "outin") return 0.5 + 4 * (p - 0.5) ** 3;
  return p;
}
/* Which move the playhead is in, as the number of the keyframe it starts at. Past either end: the first or last move. */
export function moveAt(keys: Key[], local: number): number {
  let n = 0;
  while (n < keys.length - 2 && keys[n + 1].t <= local + NEAR) n++;
  return n;
}
export const setEase = (keys: Key[], n: number, ease: Ease): Key[] =>
  keys.map(({e, ...k}, i) => {
    const now = i === n ? ease : e;
    return now && now !== "linear" ? {...k, e: now} : k;
  });

/* Where an item is and how big, `local` seconds after it starts. */
export function valueAt(kind: Moving, item: any, local: number): {x: number; y: number; s: number} {
  const keys: Key[] = item.keys || [];
  if (!keys.length) return {x: item.x, y: item.y, s: item[SIZE[kind]]};
  if (local <= keys[0].t) return keys[0];
  const n = keys.findIndex(k => local < k.t);
  if (n < 0) return keys[keys.length - 1];
  const a = keys[n - 1], b = keys[n], part = eased(a.e, clamp((local - a.t) / Math.max(0.001, b.t - a.t), 0, 1));
  return {x: a.x + (b.x - a.x) * part, y: a.y + (b.y - a.y) * part, s: a.s + (b.s - a.s) * part};
}
const keyFrom = (kind: Moving, item: any, local: number, change: {x?: number; y?: number; s?: number} = {}): Key => {
  const v = {...valueAt(kind, item, local), ...change};
  // a new keyframe in the middle of a move keeps that move's easing
  const e = [...(item.keys || [])].reverse().find((k: Key) => k.t <= local + NEAR)?.e;
  return {t: round(Math.max(0, local)), x: round(v.x), y: round(v.y), s: round(v.s), ...(e ? {e} : {})};
};
const withKey = (keys: Key[], key: Key) => [...keys.filter(k => Math.abs(k.t - key.t) > NEAR), key].sort((a, b) => a.t - b.t);

/* Move or resize an item: with keyframes, that sets one at this moment; without, it changes the item itself. */
export function place(kind: Moving, item: any, local: number, change: {x?: number; y?: number; s?: number}): any {
  if (item.keys?.length) return {keys: withKey(item.keys, keyFrom(kind, item, local, change))};
  const out: any = {};
  if (change.x !== undefined) out.x = change.x;
  if (change.y !== undefined) out.y = change.y;
  if (change.s !== undefined) out[SIZE[kind]] = change.s;
  return out;
}

/* Put a keyframe at this moment, or take away the one that is here. */
export function toggleKey(kind: Moving, item: any, local: number): any {
  const keys: Key[] = item.keys || [];
  if (keys.some(k => Math.abs(k.t - local) <= NEAR)) {
    const rest = keys.filter(k => Math.abs(k.t - local) > NEAR);
    return rest.length ? {keys: rest} : noKeys(kind, item, local);
  }
  return {keys: withKey(keys, keyFrom(kind, item, local)), ...(kind === "main" ? {fit: "fill"} : {})};
}
/* Stop the movement, staying as it looks now. */
export function noKeys(kind: Moving, item: any, local: number): any {
  const v = valueAt(kind, item, local);
  return {keys: undefined, x: round(v.x), y: round(v.y), [SIZE[kind]]: round(v.s)};
}

/* The keyframes of the part of an item that begins `from` seconds in and lasts `len`. */
function cutKeys(kind: TrackKind, item: any, from: number, len: number): Key[] | undefined {
  if (kind === "sounds" || !item.keys?.length) return undefined;
  let out: Key[] = item.keys.filter((k: Key) => k.t >= from && k.t <= from + len).map((k: Key) => ({...k, t: round(k.t - from)}));
  if (item.keys.some((k: Key) => k.t < from) && !out.some(k => k.t <= NEAR)) out = [{...keyFrom(kind, item, from), t: 0}, ...out];
  if (item.keys.some((k: Key) => k.t > from + len) && !out.some(k => k.t >= len - NEAR)) out = [...out, {...keyFrom(kind, item, from + len), t: round(len)}];
  return out.length ? out : [{...keyFrom(kind, item, from), t: 0}];
}

export function addToMain(t: Timeline, asset: Asset, from = 0, len?: number): Timeline {
  const length = len ?? (asset.kind === "image" ? 4 : asset.duration);
  return {...t, main: [...t.main, {id: uid(), asset: asset.id, in: round(from), len: round(length), fit: "fill", x: 0.5, y: 0.5, zoom: 1, volume: 1}]};
}
export function addOverlay(t: Timeline, asset: Asset, at: number): Timeline {
  const len = asset.kind === "image" ? 4 : Math.min(asset.duration, 10);
  return {...t, overlays: [...t.overlays, {id: uid(), asset: asset.id, in: 0, len: round(len), start: round(at), x: 0.5, y: 0.3, w: 0.6, volume: 0}]};
}
export function addSound(t: Timeline, asset: Asset, at: number): Timeline {
  return {...t, sounds: [...t.sounds, {id: uid(), asset: asset.id, in: 0, len: round(asset.duration), start: round(at), volume: 1}]};
}
export function addText(t: Timeline, at: number, size = 80, text = "Your text"): Timeline {
  return {...t, texts: [...t.texts, {id: uid(), text, start: round(at), len: 3, x: 0.5, y: 0.18, size, style: "box"}]};
}

/* One item with its beginning or end moved by `delta` seconds. `file` is how long its file is (0 for pictures and
   text). */
export function trim(kind: TrackKind, item: any, edge: "left" | "right", delta: number, file: number): any {
  const inFile = file > 0;
  if (edge === "right") {
    const most = inFile ? file - item.in : 36000;
    const len = round(clamp(item.len + delta, MIN_LEN, Math.max(MIN_LEN, most)));
    return {...item, len, keys: cutKeys(kind, item, 0, len)};
  }
  let d = Math.min(delta, item.len - MIN_LEN);
  if (inFile) d = Math.max(d, -item.in);          // no earlier than the file's own beginning
  if (kind !== "main") d = Math.max(d, -item.start);
  const out = {...item, len: round(item.len - d)};
  if (inFile) out.in = round(item.in + d);
  if (kind !== "main") out.start = round(item.start + d);
  // stretched at the front, the movement stays with the picture it was made for
  out.keys = d < 0 ? item.keys?.map((k: Key) => ({...k, t: round(k.t - d)})) : cutKeys(kind, item, d, out.len);
  return out;
}

const fileLength = (item: any, assets: Asset[]) => {
  const asset = item.asset ? assets.find(a => a.id === item.asset) : undefined;
  return asset && asset.kind !== "image" ? asset.duration : 0;
};

/* Everything on the other tracks that starts at `from` or later slides by `by` seconds. */
function slide(t: Timeline, from: number, by: number): Timeline {
  const move = <T extends {start: number}>(list: T[]) => list.map(x => x.start >= from - 0.05 ? {...x, start: round(Math.max(0, x.start + by))} : x);
  return {...t, overlays: move(t.overlays), texts: move(t.texts), sounds: move(t.sounds)};
}

/* Trim one end of an item on the timeline by `delta` seconds (right: later is longer; left: later is shorter).
   A plain trim leaves empty time where the piece was. A ripple trim closes it up: what comes after slides along. */
export function resize(t: Timeline, kind: TrackKind, id: string, edge: "left" | "right", delta: number, ripple: boolean, assets: Asset[]): Timeline {
  const list = t[kind] as any[], i = list.findIndex(x => x.id === id), item = list[i];
  if (!item || item.gap) return t;
  const start = startOf(t, kind, i), end = start + item.len;
  const next = trim(kind, item, edge, delta, fileLength(item, assets));
  const shorter = round(item.len - next.len);
  if (kind !== "main") {
    if (!ripple) return patch(t, kind, id, next);
    const moved = list.map(x => x.id === id ? {...next, start: item.start} : x.start >= end - 0.05 ? {...x, start: round(Math.max(0, x.start - shorter))} : x);
    return {...t, [kind]: moved};
  }
  const main = [...t.main];
  main[i] = next;
  if (ripple) return tidy(slide({...t, main}, edge === "left" && shorter > 0 ? start + shorter : end, -shorter));
  const side = edge === "left" ? i - 1 : i + 1, beside = main[side];
  if (shorter > 0) main.splice(edge === "left" ? i : i + 1, 0, emptyTime(shorter));
  else if (beside?.gap) main[side] = {...beside, len: round(Math.max(0, beside.len + shorter))};   // grow into the empty time
  return tidy({...t, main});
}

/* Take the selected item away. A plain delete leaves empty time behind; a ripple delete closes it up. */
export function erase(t: Timeline, sel: Sel, ripple: boolean): Timeline {
  const item: any = find(t, sel);
  if (!sel || !item) return t;
  if (sel.kind !== "main") {
    const rest = (t[sel.kind] as any[]).filter(x => x.id !== sel.id);
    const moved = ripple ? rest.map(x => x.start >= item.start + item.len - 0.05 ? {...x, start: round(Math.max(0, x.start - item.len))} : x) : rest;
    return {...t, [sel.kind]: moved};
  }
  const i = t.main.findIndex(x => x.id === sel.id);
  if (!ripple && !item.gap) return tidy({...t, main: t.main.map((x, n) => n === i ? emptyTime(item.len) : x)});
  return tidy(takeOut(t, sel.id));
}

/* A clip taken off the video track, with everything after it moved up to close the space. */
function takeOut(t: Timeline, id: string): Timeline {
  const i = t.main.findIndex(x => x.id === id), item = t.main[i];
  if (!item) return t;
  const start = mainStarts(t)[i], end = start + item.len;
  // its own sound, taken out onto the audio track, goes with it
  const sounds = t.sounds.filter(x => item.gap || !(x.asset === item.asset && x.start >= start - 0.05 && x.start + x.len <= end + 0.05));
  return slide({...t, sounds, main: t.main.filter((_, n) => n !== i)}, end, -item.len);
}

/* The video's sound as its own item on the audio track; the video itself goes quiet. */
export function extractAudio(t: Timeline, sel: Sel): {t: Timeline; sel: Sel} {
  const item: any = find(t, sel);
  if (!sel || !item || (sel.kind !== "main" && sel.kind !== "overlays")) return {t, sel};
  const start = sel.kind === "main" ? mainStarts(t)[t.main.findIndex(x => x.id === sel.id)] : item.start;
  const sound: Sound = {id: uid(), asset: item.asset, in: item.in, len: item.len, start: round(start), volume: item.volume > 0 ? item.volume : 1};
  return {t: {...patch(t, sel.kind, sel.id, {volume: 0}), sounds: [...t.sounds, sound]}, sel: {kind: "sounds", id: sound.id}};
}

/* Cut an item in two at `at` seconds. With nothing selected, the main track is cut. */
export function split(t: Timeline, sel: Sel, at: number, assets: Asset[]): Timeline {
  const kind: TrackKind = sel?.kind || "main";
  const list = t[kind] as any[];
  const starts = list.map((_, i) => startOf(t, kind, i));
  const within = (i: number) => !list[i].gap && at > starts[i] + MIN_LEN && at < starts[i] + list[i].len - MIN_LEN;
  let i = sel ? list.findIndex(x => x.id === sel.id) : -1;
  if (i < 0 || !within(i)) i = list.findIndex((_, n) => within(n));
  if (i < 0) return kind === "main" ? t : split(t, null, at, assets);
  const item = list[i], first = round(at - starts[i]);
  const one: any = {...item, len: first, keys: cutKeys(kind, item, 0, first)};
  const two: any = {...item, id: uid(), len: round(item.len - first), keys: cutKeys(kind, item, first, round(item.len - first))};
  if (fileLength(item, assets)) two.in = round(item.in + first);
  if (kind !== "main") two.start = round(at);
  return {...t, [kind]: [...list.slice(0, i), one, two, ...list.slice(i + 1)]};
}

/* ---- the same actions from the keyboard */

export type Clip = {kind: TrackKind; item: any; from: number};        // `from`: where it began on the timeline

/* Everything on screen or playing at `at`, top layer first. */
export function under(t: Timeline, at: number): {kind: TrackKind; id: string}[] {
  const out: {kind: TrackKind; id: string}[] = [];
  (["texts", "overlays", "main", "sounds"] as TrackKind[]).forEach(kind => (t[kind] as any[]).forEach((x, i) => {
    const s = startOf(t, kind, i);
    if (at >= s - 0.001 && at < s + x.len - 0.001) out.push({kind, id: x.id});
  }));
  return out;
}

/* Put a copy in: on the video track after the clip at `at`, elsewhere starting at `at`. */
export function paste(t: Timeline, clip: Clip, at: number): {t: Timeline; sel: Sel} {
  const item: any = {...clip.item, id: uid()};
  if (clip.kind === "main") {
    const starts = mainStarts(t);
    const g = t.main.findIndex((x, i) => x.gap && at >= starts[i] - 0.05 && at < starts[i] + x.len - 0.05);
    if (g >= 0) {                                   // into empty time: it fills what it needs and pushes nothing
      const before = Math.max(0, at - starts[g]), after = t.main[g].len - before - item.len;
      const parts = [...(before > 0.02 ? [emptyTime(before)] : []), item, ...(after > 0.02 ? [emptyTime(after)] : [])];
      return {t: tidy({...t, main: [...t.main.slice(0, g), ...parts, ...t.main.slice(g + 1)]}), sel: {kind: "main", id: item.id}};
    }
    const n = t.main.filter((x, i) => starts[i] + x.len / 2 <= at).length;
    return {t: {...t, main: [...t.main.slice(0, n), item, ...t.main.slice(n)]}, sel: {kind: "main", id: item.id}};
  }
  item.start = round(at);
  return {t: {...t, [clip.kind]: [...(t[clip.kind] as any[]), item]}, sel: {kind: clip.kind, id: item.id}};
}

export function duplicate(t: Timeline, sel: Sel): {t: Timeline; sel: Sel} {
  const item: any = find(t, sel);
  if (!sel || !item) return {t, sel};
  const list = t[sel.kind] as any[], i = list.indexOf(item), copy: any = {...item, id: uid()};
  if (sel.kind !== "main") copy.start = round(item.start + item.len);
  return {t: {...t, [sel.kind]: [...list.slice(0, i + 1), copy, ...list.slice(i + 1)]}, sel: {kind: sel.kind, id: copy.id}};
}

/* Cut off everything left or right of the playhead, on the selected item or the video clip there.
   Gives back where the playhead belongs afterwards. */
export function cutAway(t: Timeline, sel: Sel, at: number, side: "left" | "right", ripple: boolean, assets: Asset[]): {t: Timeline; at: number} {
  const here = under(t, at);
  const target = here.find(x => x.id === sel?.id) || here.find(x => x.kind === "main");
  if (!target) return {t, at};
  const list = t[target.kind] as any[], i = list.findIndex(x => x.id === target.id), item = list[i];
  const start = startOf(t, target.kind, i);
  if (item.gap || at - start < MIN_LEN || start + item.len - at < MIN_LEN) return {t, at};
  const next = resize(t, target.kind, target.id, side, side === "left" ? at - start : at - (start + item.len), ripple, assets);
  return {t: next, at: side === "left" && ripple ? start : at};
}

/* Move the selected item along the timeline. On the video track that means swapping places with a neighbour. */
export function shift(t: Timeline, sel: Sel, by: number): Timeline {
  const item: any = find(t, sel);
  if (!sel || !item) return t;
  if (sel.kind !== "main") return patch(t, sel.kind, sel.id, {start: round(clamp(item.start + by, 0, 36000))});
  const list = [...t.main], i = list.findIndex(x => x.id === sel.id), j = i + Math.sign(by);
  if (j < 0 || j >= list.length) return t;
  [list[i], list[j]] = [list[j], list[i]];
  return {...t, main: list};
}

/* ---- the same actions on several chosen items at once */

export type Picked = {kind: TrackKind; id: string};

const beginsAt = (t: Timeline, s: Picked) => startOf(t, s.kind, (t[s.kind] as any[]).findIndex(x => x.id === s.id));

export function eraseAll(t: Timeline, picks: Picked[], ripple: boolean): Timeline {
  if (picks.length < 2) return erase(t, picks[0] || null, ripple);
  const latest = [...picks].sort((a, b) => beginsAt(t, b) - beginsAt(t, a));   // latest first: what is before stays put
  const clips = latest.filter(s => s.kind === "main");
  let out = t;
  // when clips go too, the other rows close up once, by the length of the clips
  for (const s of latest) if (s.kind !== "main") out = erase(out, s, ripple && !clips.length);
  if (!clips.length) return out;
  const real = clips.filter(s => !(find(t, s) as any)?.gap);
  if (ripple || !real.length) return tidy(clips.reduce((now, s) => takeOut(now, s.id), out));
  const gone = new Set(real.map(s => s.id));
  return tidy({...out, main: out.main.map(x => gone.has(x.id) ? emptyTime(x.len) : x)});
}

export function copyAll(t: Timeline, picks: Picked[]): Clip[] {
  const all = picks.map(s => ({kind: s.kind, item: find(t, s) as any, from: beginsAt(t, s)})).filter(c => c.item);
  return (all.length > 1 ? all.filter(c => !c.item.gap) : all).sort((a, b) => a.from - b.from);
}

/* Put copies in at `at`, keeping how they sat to each other. */
export function pasteAll(t: Timeline, clips: Clip[], at: number): {t: Timeline; picks: Picked[]} {
  if (!clips.length) return {t, picks: []};
  let out = t, lead = at - Math.min(...clips.map(c => c.from)), next = at;
  const picks: Picked[] = [];
  clips.filter(c => c.kind === "main").forEach((c, n) => {
    const got = paste(out, c, next);
    out = got.t;
    const start = beginsAt(out, got.sel!);
    if (!n) lead = start - c.from;              // the other rows follow where the first clip landed
    next = start + c.item.len;
    picks.push(got.sel!);
  });
  clips.filter(c => c.kind !== "main").forEach(c => {
    const got = paste(out, c, Math.max(0, c.from + lead));
    out = got.t;
    picks.push(got.sel!);
  });
  return {t: out, picks};
}

/* Copies right after what was chosen: clips after the last chosen clip, the rest after the whole stretch chosen. */
export function duplicateAll(t: Timeline, picks: Picked[]): {t: Timeline; picks: Picked[]} {
  if (picks.length < 2) { const got = duplicate(t, picks[0] || null); return {t: got.t, picks: got.sel ? [got.sel] : []}; }
  const clips = copyAll(t, picks);
  if (!clips.length) return {t, picks};
  const span = Math.max(...clips.map(c => c.from + c.item.len)) - Math.min(...clips.map(c => c.from));
  const made: Picked[] = [];
  const out: any = {...t, main: [...t.main], overlays: [...t.overlays], texts: [...t.texts], sounds: [...t.sounds]};
  const after = Math.max(-1, ...clips.filter(c => c.kind === "main").map(c => t.main.findIndex(x => x.id === c.item.id)));
  let put = after + 1;
  clips.forEach(c => {
    const copy = {...c.item, id: uid()};
    if (c.kind === "main") out.main.splice(put++, 0, copy);
    else out[c.kind].push({...copy, start: round(c.item.start + span)});
    made.push({kind: c.kind, id: copy.id});
  });
  return {t: out, picks: made};
}

/* Cut every chosen item that the playhead is inside. With none under it, the cut goes where a single cut would. */
export function splitAll(t: Timeline, picks: Picked[], at: number, assets: Asset[]): Timeline {
  const inside = picks.filter(s => {
    const x: any = find(t, s), from = x ? beginsAt(t, s) : 0;
    return x && !x.gap && at > from + MIN_LEN && at < from + x.len - MIN_LEN;
  });
  if (!inside.length) return split(t, picks[picks.length - 1] || null, at, assets);
  return inside.reduce((now, s) => split(now, s, at, assets), t);
}

/* Move several chosen items together, when the one being dragged (`kind`, `id`) goes `by` seconds. Chosen clips on
   the video track travel as one block to a new place in the order; what is chosen on other rows goes the same way. */
export function moveMany(t: Timeline, kind: TrackKind, id: string, ids: Set<string>, by: number): Timeline {
  let main = t.main, delta = by;
  if (kind === "main") {
    const starts = mainStarts(t), i = main.findIndex(x => x.id === id);
    const block = main.filter(x => ids.has(x.id) && !x.gap), others = main.filter(x => !block.includes(x));
    const middle = starts[i] + main[i].len / 2 + by;
    const before = main.filter((x, n) => !block.includes(x) && starts[n] + x.len / 2 < middle).length;
    main = [...others.slice(0, before), ...block, ...others.slice(before)];
    delta = mainStarts({...t, main})[main.findIndex(x => x.id === id)] - starts[i];
  }
  // none may go before the beginning, and they keep their distance from each other
  delta = Math.max(delta, -Math.min(Infinity, ...[...t.overlays, ...t.texts, ...t.sounds].filter(x => ids.has(x.id)).map(x => x.start)));
  const go = <T extends {id: string; start: number}>(list: T[]) => list.map(x => ids.has(x.id) ? {...x, start: round(x.start + delta)} : x);
  return {...t, main, overlays: go(t.overlays), texts: go(t.texts), sounds: go(t.sounds)};
}

/* Every moment where something begins or ends, and every keyframe, for jumping between them. */
export function cuts(t: Timeline): number[] {
  const starts = mainStarts(t), marks = [...starts, length(t)];
  t.main.forEach((x, i) => x.keys?.forEach(k => marks.push(starts[i] + k.t)));
  [...t.overlays, ...t.texts, ...t.sounds].forEach((x: any) => { marks.push(x.start, x.start + x.len); x.keys?.forEach((k: Key) => marks.push(x.start + k.t)); });
  return [...new Set(marks.map(round))].filter(m => m <= length(t)).sort((a, b) => a - b);
}

/* Items that overlap in time go on separate rows of their track. */
export function lanes(items: {id: string; start: number; len: number}[]): {row: Record<string, number>; count: number} {
  const ends: number[] = [], row: Record<string, number> = {};
  [...items].sort((a, b) => a.start - b.start).forEach(x => {
    let n = ends.findIndex(end => end <= x.start + 0.001);
    if (n < 0) n = ends.length;
    ends[n] = x.start + x.len;
    row[x.id] = n;
  });
  return {row, count: Math.max(1, ends.length)};
}

export const stamp = (s: number) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;
