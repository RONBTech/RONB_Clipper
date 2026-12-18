import {NumberInput} from "@astryxdesign/core/NumberInput";
import {Slider} from "@astryxdesign/core/Slider";
import {Text} from "@astryxdesign/core/Text";
import {TextArea} from "@astryxdesign/core/TextArea";
import {VStack} from "@astryxdesign/core/VStack";
import {E, Tool} from "./editorIcons";
import {Asset, EASES, Ease, Key, Moving, NEAR, Sel, Timeline, eased, moveAt, patch, place, round, setEase, stamp, valueAt} from "./editorModel";

/* The bar over the picture (on a phone: the bottom bar) for whatever is selected, and the small card its buttons open. */

export type ToolName = "" | "words" | "size" | "look" | "zoom" | "volume" | "ease" | "timing";
const TITLES: Record<string, string> = {words: "Words", size: "Size", look: "Look", zoom: "Zoom", volume: "Volume", ease: "Easing", timing: "Timing"};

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

/* The bar when several items are chosen: only what makes sense for all of them. */
export function ManyBar({count, onCopy, onDelete, onRipple, onDone}: {count: number; onCopy: () => void; onDelete: () => void; onRipple: () => void; onDone: () => void}) {
  return (
    <>
      <Tool icon="check" label="Done" hint="Esc" className="phone" onClick={onDone} />
      <span className="cv-count">{count} selected</span>
      <span className="cv-sep" />
      <Tool icon="copy" label="Duplicate" hint="Ctrl D" onClick={onCopy} />
      <Tool icon="trash" label="Delete" hint="Delete" danger onClick={onDelete} />
      <Tool icon="rippleTrash" label="Ripple delete" hint="Shift Delete" danger onClick={onRipple} />
      <Tool icon="close" label="Deselect" hint="Esc" className="desk" onClick={onDone} />
    </>
  );
}

export function ContextBar({sel, item, asset, tool, local, onTool, onChange, onSplit, onCopy, onDelete, onRipple, onKey, onStill, onExtract, onDone}: {
  sel: NonNullable<Sel>; item: any; asset?: Asset; tool: ToolName; local: number; onTool: (t: ToolName) => void; onChange: (values: any) => void;
  onSplit: () => void; onCopy: () => void; onDelete: () => void; onRipple: () => void; onKey: () => void; onStill: () => void;
  onExtract: () => void; onDone: () => void;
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
      {sel.kind !== "texts" && asset?.has_audio && open("volume", "volume")}
      {sel.kind !== "sounds" && <Tool icon={here ? "diamondOff" : "diamond"} label={here ? "Remove key" : "Keyframe"} hint="K" on={here} onClick={onKey} />}
      {sel.kind !== "sounds" && item.keys && open("ease", "ease")}
      {sel.kind !== "sounds" && item.keys && <Tool icon="close" label="Clear movement" onClick={onStill} />}
      {(sel.kind === "main" || sel.kind === "overlays") && asset?.kind === "video" && asset.has_audio && <Tool icon="music" label="Extract audio" hint="E" onClick={onExtract} />}
      {open("timing", "clock")}
      <span className="cv-sep" />
      <Tool icon="split" label="Split" hint="S" onClick={onSplit} />
      <Tool icon="copy" label="Duplicate" hint="Ctrl D" onClick={onCopy} />
      <Tool icon="trash" label="Delete" hint="Delete" danger onClick={onDelete} />
      <Tool icon="rippleTrash" label="Ripple delete" hint="Shift Delete" danger onClick={onRipple} />
    </>
  );
}

export function ToolCard({sel, item, asset, tool, local, timeline: t, onClose, onLive, onDone, onChange}: {
  sel: NonNullable<Sel>; item: any; asset?: Asset; tool: ToolName; local: number; timeline: Timeline;
  onClose: () => void; onLive: (t: Timeline) => void; onDone: () => void; onChange: (values: any) => void;
}) {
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
        {tool === "size" && (sel.kind === "texts" ? size("Size", 30, 220, 2, v => String(Math.round(v))) : size("Size", 0.05, 2, 0.01, percent))}
        {tool === "look" && <div className="cv-looks">
          {(["box", "outline"] as const).map(style => <button key={style} type="button" aria-pressed={item.style === style} className={item.style === style ? "on" : ""} onClick={() => onChange({style})}><span className={`ed-text ${style}`}>Aa</span>{style === "box" ? "White box" : "Outline"}</button>)}
        </div>}
        {tool === "zoom" && <>{size("Zoom", 1, 4, 0.05, v => `${v.toFixed(2)}×`)}<Text size="sm" color="secondary">Drag the picture to choose which part shows.</Text></>}
        {tool === "ease" && <Easing item={item} local={local} onChange={onChange} />}
        {tool === "volume" && slide("Volume", "volume", 0, 2, 0.05, percent)}
        {tool === "timing" && <>
          {sel.kind !== "main" && <NumberInput label="Starts at (seconds)" value={item.start} min={0} step={0.1} onChange={v => onChange({start: round(Math.max(0, v || 0))})} />}
          <NumberInput label="Lasts (seconds)" value={item.len} min={0.2} step={0.1} onChange={v => onChange({len: round(Math.max(0.2, Math.min(v || 0.2, asset && asset.kind !== "image" ? asset.duration - item.in : 36000)))})} />
        </>}
      </VStack>
    </div>
  );
}
