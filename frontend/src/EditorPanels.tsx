import {useState} from "react";
import {Banner} from "@astryxdesign/core/Banner";
import {Button} from "@astryxdesign/core/Button";
import {ProgressBar} from "@astryxdesign/core/ProgressBar";
import {Selector} from "@astryxdesign/core/Selector";
import {Switch} from "@astryxdesign/core/Switch";
import {Text} from "@astryxdesign/core/Text";
import {TextInput} from "@astryxdesign/core/TextInput";
import {VStack} from "@astryxdesign/core/VStack";
import {thumbUrl} from "./EditorStage";
import {E} from "./editorIcons";
import {READY, ShapeIcon} from "./shapes";
import {Asset, Drawn, SHAPES, Shape, Timeline, stamp} from "./editorModel";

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

/* What can be put on the picture: each a real object, to select, colour and keyframe. */
const LOOKS: [string, Partial<Drawn>][] = [
  ["Square", {shape: "rect"}], ["Rounded", {shape: "rect", ratio: 0.5, radius: 0.25}],
  ...Object.entries(READY).map(([shape, r]) => [r.name, {shape, ratio: r.ratio, ...(r.line ? {fill: "", stroke: "#ffffff"} : {})}] as [string, Partial<Drawn>]),
];
export function ShapesPanel({pen, onPen, onAdd, onPlane}: {pen: boolean; onPen: () => void; onAdd: (name: string, look: Partial<Drawn>) => void; onPlane: () => void}) {
  return (
    <VStack gap={3}>
      <div className="cv-shapes">
        {LOOKS.map(([name, look]) => <button key={name} type="button" onClick={() => onAdd(name, {...look, fill: look.fill ?? "#ffffff"})}><ShapeIcon look={{fill: "#ffffff", ...look}} /><b>{name}</b></button>)}
      </div>
      <Button label={pen ? "Now drag across the picture" : "Draw a line yourself"} variant={pen ? "primary" : "secondary"} onClick={onPen} />
      <Button label="Paper plane with a dotted trail" variant="secondary" onClick={onPlane} />
      <Text size="sm" color="secondary">They go at the playhead. Select one to change its colours, turn it, animate it or let it follow a line you drew. Several tied in a group speed up together.</Text>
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
