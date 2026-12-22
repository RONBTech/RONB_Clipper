import {useState} from "react";
import {Banner} from "@astryxdesign/core/Banner";
import {Button} from "@astryxdesign/core/Button";
import {ProgressBar} from "@astryxdesign/core/ProgressBar";
import {Selector} from "@astryxdesign/core/Selector";
import {Switch} from "@astryxdesign/core/Switch";
import {Text} from "@astryxdesign/core/Text";
import {TextInput} from "@astryxdesign/core/TextInput";
import {VStack} from "@astryxdesign/core/VStack";
import {send, useApp} from "./store";
import {thumbUrl} from "./EditorStage";
import {E} from "./editorIcons";
import {ElementIcon, READY, ShapeIcon} from "./shapes";
import {Asset, Built, Drawn, SHAPES, Shape, Timeline, stamp} from "./editorModel";

/* What opens beside the rail (on a phone: the sheet above the bottom bar): the files, the text presets, the video's shape. */

export type Use = "main" | "overlays" | "sounds";

export function Uploads({pid, project, assets, videos, adding, onBrowse, onLink, onFromVideo, onUse, onRemove}: {
  pid: string; project: any; assets: Asset[]; videos: any[]; adding: string;
  onBrowse: () => void; onLink: (url: string) => Promise<boolean>; onFromVideo: (id: string) => void;
  onUse: (a: Asset, where: Use) => void; onRemove: (a: Asset) => void;
}) {
  const [link, setLink] = useState("");
  const linking = project.link?.state === "working";
  return (
    <VStack gap={3}>
      <Button label="Upload files" variant="primary" icon={<E n="upload" size={18} />} onClick={onBrowse} />
      <form className="ed-link" onSubmit={async e => { e.preventDefault(); if (link.trim() && await onLink(link.trim())) setLink(""); }}>
        <TextInput label="Video link" isLabelHidden placeholder="Paste a YouTube link" value={link} onChange={setLink} />
        <Button label="Get video" type="submit" size="sm" isDisabled={linking || !link.trim()} />
      </form>
      {linking && <ProgressBar label={project.link.stage} value={Math.round((project.link.progress || 0) * 100)} />}
      {project.link?.state === "error" && <Banner status="error" title={project.link.error} />}
      {videos.length > 0 && <Selector label="From my videos" value="" placeholder="Bring one in…" options={videos.map(j => ({value: j.id, label: j.title}))} onChange={onFromVideo} />}
      {adding && <Text size="sm" color="secondary">{adding}</Text>}
      {!assets.length && !adding && <Text size="sm" color="secondary">Videos, PNG or JPG pictures and music. You can also drag them onto the screen.</Text>}
      {assets.length > 0 && <Text size="sm" color="secondary">Add: next on the video row. On top: over the video. Audio: the sound only.</Text>}
      <div className="cv-files">
        {assets.map(a => (
          <figure key={a.id} className="cv-file">
            <button type="button" className="cv-pic" title={a.kind === "audio" ? "Add at the playhead" : "Add to the video row"}
              onClick={() => onUse(a, a.kind === "audio" ? "sounds" : a.kind === "anim" ? "overlays" : "main")}>
              {a.kind === "audio" ? <E n="music" size={26} /> : a.kind === "anim" && !a.ready ? <E n="spark" size={26} /> : <img src={thumbUrl(pid, a)} alt="" />}
              {a.kind !== "image" && <small>{stamp(a.duration)}</small>}
            </button>
            <div className="cv-file-body">
              <figcaption title={a.name}>{a.name}</figcaption>
              {a.preview?.state === "working" && <Text size="sm" color="secondary">Making a preview…</Text>}
              {a.preview?.state === "error" && <Text size="sm" color="secondary">{a.preview.error}</Text>}
              <div className="cv-file-act">
                <button type="button" className="cv-add" onClick={() => onUse(a, a.kind === "audio" ? "sounds" : a.kind === "anim" ? "overlays" : "main")}>Add</button>
                {a.kind !== "audio" && a.kind !== "anim" && <button type="button" onClick={() => onUse(a, "overlays")} title="Over the video, at the playhead">On top</button>}
                {a.kind === "video" && a.has_audio && <button type="button" onClick={() => onUse(a, "sounds")} title="Only its sound, at the playhead">Audio</button>}
                <button type="button" className="end" onClick={() => onRemove(a)} title="Remove file" aria-label={`Remove ${a.name}`}><E n="trash" size={15} /></button>
              </div>
            </div>
          </figure>
        ))}
      </div>
    </VStack>
  );
}

const PRESETS: [string, number, string][] = [["Add a heading", 120, "Heading"], ["Add a subheading", 80, "Subheading"], ["Add body text", 54, "Body text"]];

export function TextPanel({onAdd}: {onAdd: (size: number, words: string) => void}) {
  return (
    <VStack gap={2}>
      {PRESETS.map(([label, size, words]) => (
        <button key={label} type="button" className="cv-preset" style={{fontSize: 12 + size / 10}} onClick={() => onAdd(size, words)}>{label}</button>
      ))}
      <Text size="sm" color="secondary">It goes at the playhead. Press T to add one from the keyboard.</Text>
    </VStack>
  );
}

/* What can be put on the picture: each a real object, to select, colour and keyframe. The list starts with the basic
   ones; the other ready-made ones turn up in a search. Below them is what was built for this person, by the AI or by
   themselves (studio/elements.py), so the list grows with use. */
const BASIC = ["Square", "Rounded", "Circle", "Triangle", "Star", "Heart", "Line", "Arrow"];
const FEW = 30;                                      // so many of someone's own before they press "Show all"
const LOOKS: [string, Partial<Drawn>][] = [
  ["Square", {shape: "rect"}], ["Rounded", {shape: "rect", ratio: 0.5, radius: 0.25}],
  ...Object.entries(READY).map(([shape, r]) => [r.name, {shape, ratio: r.ratio, ...(r.line ? {fill: "", stroke: "#ffffff"} : {})}] as [string, Partial<Drawn>]),
];
export function ShapesPanel({pen, elements, onPen, onAdd, onPlane, onUse, onDesign, onElements}: {
  pen: boolean; elements: Built[] | null; onPen: () => void; onAdd: (name: string, look: Partial<Drawn>) => void; onPlane: () => void;
  onUse: (e: Built) => void; onDesign: (what: string, how: string) => void; onElements: () => void;
}) {
  const app = useApp();
  const [find, setFind] = useState(""), [designing, setDesigning] = useState(false), [tidying, setTidying] = useState(false), [all, setAll] = useState(false);
  const [what, setWhat] = useState(""), [how, setHow] = useState("layers");
  const parts = find.toLowerCase().split(/\s+/).filter(Boolean), has = (words: string) => parts.every(p => words.toLowerCase().includes(p));
  const ready = LOOKS.filter(([name]) => parts.length ? has(name) : BASIC.includes(name));
  const trail = !!parts.length && has("Paper plane with a dotted trail");
  const mine = (elements || []).filter(e => has(`${e.name} ${e.words}`)), shown = all || parts.length ? mine.slice(0, 120) : mine.slice(0, FEW);
  const design = (words: string) => { setWhat(words); setDesigning(true); };
  const act = async (fn: () => Promise<any>) => { try { await fn(); onElements(); } catch (e: any) { app.say(e.message, "bad"); } };
  return (
    <VStack gap={3}>
      <TextInput label="Search shapes" isLabelHidden placeholder="Search shapes" value={find} onChange={setFind} />
      {designing ? (
        <form className="cv-design" onSubmit={e => { e.preventDefault(); if (what.trim()) { onDesign(what.trim(), how); setDesigning(false); setWhat(""); setFind(""); } }}>
          <label htmlFor="cv-design-what">What should it be?</label>
          <textarea id="cv-design-what" rows={3} maxLength={600} autoFocus placeholder="A red subscribe button with a bell that rings" value={what} onChange={e => setWhat(e.target.value)} onKeyDown={e => e.stopPropagation()} />
          <Selector label="Made as" value={how} options={[{value: "layers", label: "Layers I can edit"}, {value: "video", label: "One video"}]} onChange={setHow} />
          <div><Button label="Design it" variant="primary" type="submit" isDisabled={!what.trim()} /><Button label="Cancel" variant="ghost" onClick={() => setDesigning(false)} /></div>
        </form>
      ) : <Button label="Design an element" variant="primary" icon={<E n="spark" size={18} />} onClick={() => design(find)} />}
      {(ready.length > 0 || trail) && <div className="cv-shapes">
        {ready.map(([name, look]) => <button key={name} type="button" onClick={() => onAdd(name, {...look, fill: look.fill ?? "#ffffff"})}><ShapeIcon look={{fill: "#ffffff", ...look}} /><b>{name}</b></button>)}
        {trail && <button type="button" onClick={onPlane}><ShapeIcon look={{shape: "plane", ratio: 0.8, fill: "#ffffff"}} /><b>Plane with trail</b></button>}
      </div>}
      {!parts.length && <Button label={pen ? "Now drag across the picture" : "Draw a line yourself"} variant={pen ? "primary" : "secondary"} onClick={onPen} />}
      {(!!elements?.length && (mine.length > 0 || !parts.length)) && <div className="cv-mine"><b>Made for you</b><button type="button" onClick={() => setTidying(!tidying)}>{tidying ? "Done" : "Edit"}</button></div>}
      {tidying ? shown.map(e => (
        <div key={e.id} className="cv-mine-row">
          <input aria-label={`Name of ${e.name}`} defaultValue={e.name} maxLength={40} onKeyDown={k => { k.stopPropagation(); if (k.key === "Enter") k.currentTarget.blur(); }}
            onBlur={k => { const name = k.target.value.trim(); if (name && name !== e.name) act(() => send(`/api/elements/${e.id}`, {name}, "PUT")); else k.target.value = e.name; }} />
          <button type="button" className="cv-ib" aria-label={`Delete ${e.name}`} onClick={async () => { if (await app.confirm(`Delete ${e.name}?`, "It leaves the Shapes list for good. Videos that use it keep it.", "Delete", true)) await act(() => send(`/api/elements/${e.id}`, undefined, "DELETE")); }}><E n="trash" size={16} /></button>
        </div>
      )) : shown.length > 0 && <div className="cv-shapes">
        {shown.map(e => <button key={e.id} type="button" title={e.name} onClick={() => onUse(e)}>{e.kind === "video" ? <span className="cv-film"><E n="play" size={20} />video</span> : <ElementIcon element={e} />}<b>{e.name}</b></button>)}
      </div>}
      {shown.length < mine.length && !parts.length && <Button label={`Show all ${mine.length}`} variant="ghost" onClick={() => setAll(true)} />}
      {parts.length > 0 && !ready.length && !trail && !mine.length && !designing && <Text size="sm" color="secondary">{`Nothing called "${find.trim()}" yet. Press Design an element and the AI makes it.`}</Text>}
      {!parts.length && <Text size="sm" color="secondary">{elements?.length ? "They go at the playhead. To keep something of your own here, select it and press Save shape." : "They go at the playhead. What the AI builds for you is added here, to use again in any video. To keep something of your own, select it and press Save shape."}</Text>}
    </VStack>
  );
}

const SHAPE_NAMES: [Shape, string][] = [
  ["9:16", "TikTok, Reels, Shorts"], ["16:9", "YouTube, wide"], ["1:1", "Square post"], ["4:5", "Instagram, Facebook feed"],
  ["1.91:1", "Facebook link"], ["4:3", "Classic"], ["3:4", "Tall photo"], ["2:3", "Pinterest"], ["21:9", "Cinema"],
];
/* A small drawing of the shape. */
const icon = (shape: Shape) => { const [w, h] = SHAPES[shape], k = 34 / Math.max(w, h * 1.3); return {width: w * k, height: h * k}; };

export function Design({timeline: t, styles, onChange}: {timeline: Timeline; styles: Record<string, string>; onChange: (t: Timeline) => void}) {
  return (
    <VStack gap={3}>
      <Text weight="semibold">Shape</Text>
      <div className="cv-shapes">
        {SHAPE_NAMES.map(([shape, name]) => (
          <button key={shape} type="button" aria-pressed={t.shape === shape} className={t.shape === shape ? "on" : ""} onClick={() => onChange({...t, shape})}>
            <em><i style={icon(shape)} /></em><b>{shape}</b><span>{name}</span>
          </button>
        ))}
      </div>
      <Switch label="Captions from the speech" value={t.captions.on} onChange={on => onChange({...t, captions: {...t.captions, on}})} />
      {t.captions.on && <Selector label="Caption style" value={t.captions.style} options={Object.entries(styles).map(([value, label]) => ({value, label}))} onChange={style => onChange({...t, captions: {...t.captions, style}})} />}
    </VStack>
  );
}
