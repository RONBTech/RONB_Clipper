import {useState} from "react";
import {NumberInput} from "@astryxdesign/core/NumberInput";
import {Slider} from "@astryxdesign/core/Slider";
import {SegmentedControl, SegmentedControlItem} from "@astryxdesign/core/SegmentedControl";
import {Selector} from "@astryxdesign/core/Selector";
import {Switch} from "@astryxdesign/core/Switch";
import {Text} from "@astryxdesign/core/Text";
import {TextArea} from "@astryxdesign/core/TextArea";
import {VStack} from "@astryxdesign/core/VStack";
import {E, Tool} from "./editorIcons";
import {Asset, EASES, Ease, Key, Moving, NEAR, Picked, SPEEDS, Sel, TRANSITIONS, Timeline, clamp, drawnKind, eased, moveAt, patch, place, repace, resize, round, setEase, spanOf, stamp, timed, valueAt} from "./editorModel";

/* The bar over the picture (on a phone: the bottom bar) for whatever is selected, and the small card its buttons open. */

export type ToolName = "" | "words" | "size" | "look" | "zoom" | "volume" | "ease" | "timing" | "speed" | "paint" | "turn" | "see" | "along" | "animate" | "transition";
const TITLES: Record<string, string> = {words: "Words", size: "Size", look: "Look", zoom: "Zoom", volume: "Volume", ease: "Easing", timing: "Timing", speed: "Speed", paint: "Colours", turn: "Turn", see: "See-through", along: "Follow a line", animate: "Animate", transition: "Transition"};

/* The shape of an easing, drawn from the same numbers that move the picture: time goes right, distance goes up. */
const Curve = ({ease}: {ease: Ease}) => (
  <svg viewBox="-2 -2 36 28" width={36} height={28} fill="none" stroke="currentColor" strokeWidth={2.5} strokeLinecap="round" aria-hidden="true">
    <polyline points={Array.from({length: 25}, (_, i) => `${(i / 24) * 32},${24 - eased(ease, i / 24) * 24}`).join(" ")} />
  </svg>
);

/* How the item moves between two keyframes: the two on either side of the playhead. */
function Easing({item, local, onChange}: {item: any; local: number; onChange: (values: any) => void}) {
  const keys: Key[] = item.keys || [];
  if (keys.length < 2) return <Text size="sm" color="secondary">Easing shapes the move between two keyframes. Move the playhead, press K, then change the position or size.</Text>;
  const n = moveAt(keys, local), now: Ease = keys[n].e || "linear";
  return (
    <>
      <Text size="sm" color="secondary">For the move from {stamp(keys[n].t)} to {stamp(keys[n + 1].t)} of this item{keys.length > 2 ? ". Move the playhead to set another move" : ""}.</Text>
      <div className="cv-eases">
        {EASES.map(([id, name]) => <button key={id} type="button" aria-pressed={now === id} className={now === id ? "on" : ""} onClick={() => { if (now !== id) onChange({keys: setEase(keys, n, id)}); }}><Curve ease={id} />{name}</button>)}
      </div>
      <Text size="sm">{EASES.find(e => e[0] === now)![2]}</Text>
    </>
  );
}

/* Faster or slower, for one item or for everything chosen: all of it still happens, in less or more time. */
export function Pace({timeline: t, picks, assets, onChange}: {timeline: Timeline; picks: Picked[]; assets: Asset[]; onChange: (t: Timeline) => void}) {
  const [first, last] = spanOf(t, picks), one: any = picks.length === 1 ? (t[picks[0].kind] as any[]).find(x => x.id === picks[0].id) : null;
  const file = one && timed(one, assets), speed = one?.speed || 1;
  const go = (times: number) => { if (Math.abs(times - 1) > 0.001) onChange(repace(t, picks, times, assets)); };
  return (
    <>
      <div className="cv-paces">
        {(file ? [0.25, 0.5, 1, 1.5, 2, 4] : [0.5, 0.75, 1.25, 1.5, 2, 3]).map(v => <button key={v} type="button" className={file && Math.abs(speed - v) < 0.005 ? "on" : ""} aria-pressed={file ? Math.abs(speed - v) < 0.005 : undefined} onClick={() => go(file ? v / speed : v)}>{v}×</button>)}
      </div>
      {file && <NumberInput label="Speed (1 is normal)" value={round(speed)} min={SPEEDS[0]} max={SPEEDS[1]} step={0.1} onChange={v => go(clamp(v || 1, ...SPEEDS) / speed)} />}
      <NumberInput label={picks.length > 1 ? "All of it lasts (seconds)" : "Lasts (seconds)"} value={round(last - first)} min={0.1} step={0.1} onChange={v => go((last - first) / Math.max(0.1, v || 0.1))} />
      <Text size="sm" color="secondary">{file ? "Voices keep their pitch." : picks.length > 1 ? "Everything chosen speeds up together. Press one again on the timeline to change only that one." : "Its keyframes move closer together or further apart, so the movement always finishes."}</Text>
    </>
  );
}

/* Ready-made movement, put in as keyframes that can be changed afterwards. */
const MOVES: [string, string][] = [["pop", "Pop in"], ["left", "From the left"], ["right", "From the right"], ["up", "From below"], ["down", "From above"], ["spin", "Spin"], ["draw", "Draw the line"], ["fade", "Fade in and out"]];
function moves(kind: Moving, item: any, which: string): any {
  if (which === "fade") return {fade: item.fade ? undefined : Math.min(0.4, item.len / 3)};
  const v = valueAt(kind, item, item.len), long = round(Math.min(0.6, item.len / 2)), here: any = {x: round(v.x), y: round(v.y), s: round(v.s)};
  const from: any = {pop: {s: round(kind === "texts" ? 30 : v.s * 0.2)}, left: {x: -0.4}, right: {x: 1.4}, up: {y: 1.3}, down: {y: -0.3}, spin: {r: v.r - 360}, draw: {d: 0}}[which];
  const more = which === "spin" ? {r: round(v.r)} : which === "draw" ? {d: 1} : {};
  return {keys: [{t: 0, ...here, ...from, e: which === "draw" ? "inout" : "out"}, {t: which === "draw" ? round(item.len * 0.8) : long, ...here, ...more}]};
}

/* The bar when several items are chosen: only what makes sense for all of them. */
export function ManyBar({count, tied, tool, onKeep, onTool, onTie, onCopy, onDelete, onRipple, onDone}: {count: number; tied: boolean; tool: ToolName; onKeep?: () => void; onTool: (t: ToolName) => void; onTie: () => void; onCopy: () => void; onDelete: () => void; onRipple: () => void; onDone: () => void}) {
  return (
    <>
      <Tool icon="check" label="Done" hint="Esc" className="phone" onClick={onDone} />
      <span className="cv-count">{tied ? "Group" : `${count} selected`}</span>
      <Tool icon="speed" label="Speed" on={tool === "speed"} onClick={() => onTool(tool === "speed" ? "" : "speed")} />
      <Tool icon="group" label={tied ? "Ungroup" : "Group"} hint="G" onClick={onTie} />
      {onKeep && <Tool icon="keep" label="Save shape" hint="Keep it in your Shapes list" onClick={onKeep} />}
      <span className="cv-sep" />
      <Tool icon="copy" label="Duplicate" hint="Ctrl D" onClick={onCopy} />
      <Tool icon="trash" label="Delete" hint="Delete" danger onClick={onDelete} />
      <Tool icon="rippleTrash" label="Ripple delete" hint="Shift Delete" danger onClick={onRipple} />
      <Tool icon="close" label="Deselect" hint="Esc" className="desk" onClick={onDone} />
    </>
  );
}

export function ContextBar({sel, item, asset, first, tool, local, onTool, onChange, onSplit, onCopy, onDelete, onRipple, onKey, onStill, onExtract, onKeep, onDone}: {
  sel: NonNullable<Sel>; item: any; asset?: Asset; first: boolean; tool: ToolName; local: number; onTool: (t: ToolName) => void; onChange: (values: any) => void;
  onSplit: () => void; onCopy: () => void; onDelete: () => void; onRipple: () => void; onKey: () => void; onStill: () => void;
  onExtract: () => void; onKeep?: () => void; onDone: () => void;
}) {
  const open = (name: ToolName, icon: string) => <Tool icon={icon} label={TITLES[name]} on={tool === name} onClick={() => onTool(tool === name ? "" : name)} />;
  if (item.gap) return (
    <>
      <Tool icon="check" label="Done" hint="Esc" className="phone" onClick={onDone} />
      <Tool icon="rippleTrash" label="Close gap" hint="Delete" onClick={onRipple} />
    </>
  );
  const here = item.keys?.some((k: {t: number}) => Math.abs(k.t - local) <= NEAR);
  return (
    <>
      <Tool icon="check" label="Done" hint="Esc" className="phone" onClick={onDone} />
      {sel.kind === "texts" && <>{open("words", "text")}{open("size", "size")}{open("look", "style")}</>}
      {sel.kind === "main" && <>
        {!item.keys && <Tool icon="frame" label={item.fit === "fill" ? "Show all" : "Fill screen"} onClick={() => onChange({fit: item.fit === "fill" ? "fit" : "fill"})} />}
        {(item.fit === "fill" || item.keys) && open("zoom", "zoom")}
      </>}
      {sel.kind === "overlays" && open("size", "size")}
      {sel.kind === "shapes" && <>{open("paint", "style")}{open("size", "size")}</>}
      {(asset?.kind !== "image" || item.keys) && (sel.kind !== "texts" || item.keys) && open("speed", "speed")}
      {sel.kind !== "sounds" && sel.kind !== "main" && open("animate", "move")}
      {sel.kind === "shapes" && open("along", "pen")}
      {sel.kind !== "sounds" && sel.kind !== "main" && <>{open("turn", "turn")}{open("see", "see")}</>}
      {sel.kind === "main" && !first && open("transition", "transition")}
      {asset?.has_audio && open("volume", "volume")}
      {sel.kind !== "sounds" && <Tool icon={here ? "diamondOff" : "diamond"} label={here ? "Remove key" : "Keyframe"} hint="K" on={here} onClick={onKey} />}
      {sel.kind !== "sounds" && item.keys && open("ease", "ease")}
      {sel.kind !== "sounds" && item.keys && <Tool icon="close" label="Clear movement" onClick={onStill} />}
      {(sel.kind === "main" || sel.kind === "overlays") && asset?.kind === "video" && asset.has_audio && <Tool icon="music" label="Extract audio" hint="E" onClick={onExtract} />}
      {open("timing", "clock")}
      <span className="cv-sep" />
      <Tool icon="split" label="Split" hint="S" onClick={onSplit} />
      <Tool icon="copy" label="Duplicate" hint="Ctrl D" onClick={onCopy} />
      {onKeep && <Tool icon="keep" label="Save shape" hint="Keep it in your Shapes list" onClick={onKeep} />}
      <Tool icon="trash" label="Delete" hint="Delete" danger onClick={onDelete} />
      <Tool icon="rippleTrash" label="Ripple delete" hint="Shift Delete" danger onClick={onRipple} />
    </>
  );
}

export function ToolCard({sel, item, asset, assets, tool, local, timeline: t, onClose, onLive, onDone, onChange, onTimeline}: {
  sel: NonNullable<Sel>; item: any; asset?: Asset; assets: Asset[]; tool: ToolName; local: number; timeline: Timeline; onTimeline: (t: Timeline) => void;
  onClose: () => void; onLive: (t: Timeline) => void; onDone: () => void; onChange: (values: any) => void;
}) {
  const [how, setHow] = useState<"speed" | "cut">(drawnKind(sel.kind, item, assets) ? "speed" : "cut");      // what a new length does
  const kind = sel.kind as Moving, now = sel.kind !== "sounds" ? valueAt(kind, item, local) : null;
  /* A value that keyframes can hold: with keyframes, the slider sets it at the playhead. */
  const held = (label: string, name: "r" | "o" | "d" | "p", min: number, max: number, step: number, shown: (v: number) => string) => (
    <Slider label={label} min={min} max={max} step={step} value={clamp(now![name], min, max)} valueDisplay="text" formatValue={shown}
      onChange={v => onLive(patch(t, sel.kind, sel.id, place(kind, item, local, {[name]: v})))} onChangeEnd={onDone} />
  );
  const colour = (label: string, key: "fill" | "stroke") => (
    <div className="cv-colour">
      <Switch label={label} value={!!item[key]} onChange={on => onChange({[key]: on ? "#ffffff" : ""})} />
      {item[key] && <input type="color" aria-label={`${label}: colour`} value={item[key]} onChange={e => onLive(patch(t, "shapes", item.id, {[key]: e.target.value}))} onBlur={onDone} />}
    </div>
  );
  const slide = (label: string, key: string, min: number, max: number, step: number, shown: (v: number) => string) => (
    <Slider label={label} min={min} max={max} step={step} value={item[key]} valueDisplay="text" formatValue={shown}
      onChange={v => onLive(patch(t, sel.kind, sel.id, {[key]: v}))} onChangeEnd={onDone} />
  );
  const percent = (v: number) => `${Math.round(v * 100)}%`;
  /* Zoom and size: with keyframes, the slider sets them at the playhead. */
  const size = (label: string, min: number, max: number, step: number, shown: (v: number) => string) => (
    <Slider label={label} min={min} max={max} step={step} value={valueAt(sel.kind as Moving, item, local).s} valueDisplay="text" formatValue={shown}
      onChange={v => onLive(patch(t, sel.kind, sel.id, place(sel.kind as Moving, item, local, {s: v})))} onChangeEnd={onDone} />
  );
  return (
    <div className="cv-card" role="group" aria-label={TITLES[tool]}>
      <header><b>{TITLES[tool]}</b><button type="button" className="cv-ib" onClick={onClose} aria-label="Close"><E n="close" size={16} /></button></header>
      <VStack gap={2}>
        {tool === "words" && <TextArea label="Words" isLabelHidden value={item.text} rows={3} hasAutoFocus onChange={v => onLive(patch(t, "texts", item.id, {text: v}))} onBlur={onDone} />}
        {tool === "paint" && <>
          {!item.paths?.every((p: any) => p.fill || p.stroke) && <>{colour("Fill", "fill")}{colour("Line", "stroke")}</>}
          {item.paths?.map((p: any, n: number) => (p.fill || p.stroke) && <div key={n} className="cv-colour"><Text size="sm">Part {n + 1}</Text><input type="color" aria-label={`Part ${n + 1}: colour`} value={p.fill || p.stroke}
            onChange={e => onLive(patch(t, "shapes", item.id, {paths: item.paths.map((q: any, i: number) => i === n ? {...q, [q.fill ? "fill" : "stroke"]: e.target.value} : q)}))} onBlur={onDone} /></div>)}
          {(item.stroke || item.paths?.some((p: any) => p.stroke)) && <>
            {slide("Line thickness", "line", 1, 60, 1, v => String(Math.round(v)))}
            <Selector label="Line style" value={item.dash} options={[{value: "solid", label: "Solid"}, {value: "dashed", label: "Dashed"}, {value: "dotted", label: "Dotted"}]} onChange={dash => onChange({dash})} />
          </>}
          {item.shape === "rect" && slide("Round corners", "radius", 0, 0.5, 0.01, percent)}
          <Switch label="Shadow" value={!!item.shadow} onChange={shadow => onChange({shadow})} />
        </>}
        {tool === "turn" && held("Turned", "r", -180, 180, 1, v => `${Math.round(v)}°`)}
        {tool === "see" && <>
          {sel.kind === "shapes" ? held("Solid", "o", 0, 1, 0.01, percent)
            : <Slider label="Solid" min={0} max={1} step={0.01} value={item.opacity ?? 1} valueDisplay="text" formatValue={percent} onChange={v => onLive(patch(t, sel.kind, sel.id, {opacity: v}))} onChangeEnd={onDone} />}
          <Slider label="Fades in and out" min={0} max={3} step={0.1} value={item.fade || 0} valueDisplay="text" formatValue={v => `${v.toFixed(1)}s`} onChange={v => onLive(patch(t, sel.kind, sel.id, {fade: v || undefined}))} onChangeEnd={onDone} />
          {sel.kind === "shapes" && held("Drawn so far", "d", 0, 1, 0.01, percent)}
        </>}
        {tool === "animate" && <>
          <div className="cv-paces wide">{MOVES.filter(m => m[0] !== "draw" || (sel.kind === "shapes" && item.stroke)).map(([id, name]) => <button key={id} type="button" className={id === "fade" && item.fade ? "on" : ""} onClick={() => onChange(moves(kind, item, id))}>{name}</button>)}</div>
          <Text size="sm" color="secondary">These put in keyframes: the diamonds on the timeline. Drag them, or press K for your own.{item.keys ? " A new movement takes the place of the one it has." : ""}</Text>
        </>}
        {tool === "along" && <>
          <Selector label="Moves along" value={item.along || ""} options={[{value: "", label: "Nothing"}, ...t.shapes.filter(x => x.id !== item.id && x.along !== item.id).map(x => ({value: x.id, label: x.name || x.shape}))]}
            onChange={id => {
              if (!id) { onChange({along: undefined, turn: undefined, travel: undefined, keys: item.keys?.map(({p: _p, ...k}: Key) => k)}); return; }
              const s = {x: item.x, y: item.y, s: item.w};
              onChange({along: id, turn: true, keys: [{t: 0, ...s, p: 0, e: "inout"}, {t: round(item.len * 0.9), ...s, p: 1}]});
            }} />
          {item.along && <><Switch label="Point where it is going" value={!!item.turn} onChange={turn => onChange({turn})} />{held("Along the line", "p", 0, 1, 0.01, percent)}</>}
          <Text size="sm" color="secondary">Draw a line under Shapes, then choose it here. It moves from one end to the other.</Text>
        </>}
        {tool === "speed" && <Pace timeline={t} picks={[sel]} assets={assets} onChange={onTimeline} />}
        {tool === "transition" && <>
          <div className="cv-paces wide">{[["", "None"], ...TRANSITIONS].map(([id, name]) => { const on = (item.transition?.kind || "") === id; return <button key={id} type="button" aria-pressed={on} className={on ? "on" : ""} onClick={() => onChange({transition: id ? {kind: id, len: item.transition?.len || Math.min(0.5, item.len)} : undefined})}>{name}</button>; })}</div>
          {item.transition && <Slider label="Lasts" min={0.1} max={Math.max(0.2, Math.min(3, item.len))} step={0.1} value={item.transition.len} valueDisplay="text" formatValue={v => `${v.toFixed(1)}s`} onChange={v => onLive(patch(t, "main", item.id, {transition: {...item.transition, len: round(v)}}))} onChangeEnd={onDone} />}
          <Text size="sm" color="secondary">How this clip comes in from the one before it. That one plays on underneath, so nothing on the timeline moves.</Text>
        </>}
        {tool === "size" && (sel.kind === "texts" ? size("Size", 30, 220, 2, v => String(Math.round(v))) : size("Size", sel.kind === "shapes" ? 0.01 : 0.05, 2, 0.01, percent))}
        {tool === "look" && <div className="cv-looks">
          {(["box", "outline"] as const).map(style => <button key={style} type="button" aria-pressed={item.style === style} className={item.style === style ? "on" : ""} onClick={() => onChange({style})}><span className={`ed-text ${style}`}>Aa</span>{style === "box" ? "White box" : "Outline"}</button>)}
        </div>}
        {tool === "zoom" && <>{size("Zoom", 1, 4, 0.05, v => `${v.toFixed(2)}×`)}<Text size="sm" color="secondary">Drag the picture to choose which part shows.</Text></>}
        {tool === "ease" && <Easing item={item} local={local} onChange={onChange} />}
        {tool === "volume" && slide("Volume", "volume", 0, 2, 0.05, percent)}
        {tool === "timing" && <>
          {sel.kind !== "main" && <NumberInput label="Starts at (seconds)" value={item.start} min={0} step={0.1} onChange={v => onChange({start: round(Math.max(0, v || 0))})} />}
          <NumberInput label="Lasts (seconds)" value={item.len} min={0.2} step={0.1} onChange={v => {
            const len = Math.max(0.2, v || 0.2);
            onTimeline(how === "speed" ? repace(t, [sel], item.len / len, assets) : resize(t, sel.kind, sel.id, "right", len - item.len, false, assets));
          }} />
          <SegmentedControl label="A new length" value={how} onChange={v => setHow(v as any)}>
            <SegmentedControlItem value="speed" label="Changes speed" />
            <SegmentedControlItem value="cut" label="Cuts it" />
          </SegmentedControl>
          <Text size="sm" color="secondary">{how === "speed" ? "All of it still happens, faster or slower." : "It keeps its speed, and shows less or more of it."}</Text>
        </>}
      </VStack>
    </div>
  );
}
