import {useState} from "react";
import {Button} from "@astryxdesign/core/Button";
import {Heading} from "@astryxdesign/core/Heading";
import {HStack} from "@astryxdesign/core/HStack";
import {Selector} from "@astryxdesign/core/Selector";
import {Switch} from "@astryxdesign/core/Switch";
import {Text} from "@astryxdesign/core/Text";
import {TextInput} from "@astryxdesign/core/TextInput";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp, send} from "./store";
import {Ic} from "./Ic";
import {CaptionPreview} from "./CaptionPreview";
import {FrameEditor, FULL_FRAME, Frame, Spot, boxOf, asLayout} from "./FrameEditor";

const opts = (m: Record<string, string>) => Object.entries(m || {}).map(([value, label]) => ({value, label: String(label)}));

/* The edit screen of a finished clip. The clip keeps its start and end: only what is drawn on it changes. A picture
   from the video stands in for it, so the big text, the captions and the crop can be put where they should be. */
export function ClipEdit({job, clip, onClose}: {job: any; clip: any; onClose: () => void}) {
  const app = useApp();
  const [f, setF] = useState({
    hook: clip.hook || "", captions: clip.captions !== false, style: clip.style, layout: asLayout(clip.layout),
    frame: (clip.frame || FULL_FRAME) as Frame, place: (clip.place || {}) as Spot,
  });
  const [pic, setPic] = useState<boolean>(true), [busy, setBusy] = useState(false);
  const base = `/api/jobs/${job.id}/clips/${encodeURIComponent(clip.id)}`;
  const image = pic ? {url: `${base}/still?v=${clip.version}`, w: job.width || 1280, h: job.height || 720} : undefined;
  const set = (k: string, v: any) => setF(x => ({...x, [k]: v}));
  const moved = Object.keys(f.place).length > 0;
  const hand = f.layout === "speaker" || f.layout === "gameplay";
  async function make() {
    setBusy(true);
    try {
      await send(`${base}/render`, {hook: f.hook, captions: f.captions, style: f.style, layout: f.layout, place: moved ? f.place : null, ...(f.layout === "custom" ? {frame: f.frame} : {})});
      app.say("Making the clip again…", "ok");
      await app.tick();
      onClose();
    } catch (e: any) { app.say(e.message, "bad"); setBusy(false); }
  }
  return (
    <div className="editor">
      <div className="edit-left">
        <img src={image?.url} alt="" hidden onError={() => setPic(false)} />
        <FrameEditor width={280} image={image} layout={f.layout} value={f.frame} hook={f.hook} captions={f.captions} spot={f.place}
          onChange={v => setF(x => ({...x, layout: "custom", frame: v}))} onSpot={s => set("place", s)} />
      </div>
      <VStack gap={4} className="panel">
        <VStack gap={1}><Heading level={3}>Edit clip</Heading>
          <Text color="secondary" size="sm">The clip keeps the same start and end. Drag the big text and the captions up or down, and drag the picture to choose which part of the video shows.</Text></VStack>
        <TextInput label="Big text at the top" value={f.hook} onChange={v => set("hook", v)} />
        <Switch label="Add captions" value={f.captions} onChange={v => set("captions", v)} />
        <div className="cap-row"><div className="fields">
          <Selector label="Caption style" value={f.style} isDisabled={!f.captions} options={opts(app.status.styles)} onChange={v => set("style", v)} />
          <Selector label="Picture layout" value={f.layout} options={opts(app.status.layouts)}
            onChange={v => setF(x => ({...x, layout: v, ...(v === "custom" && x.layout !== "custom" ? {frame: boxOf(x.layout, image || {url: "", w: 1280, h: 720})} : {})}))} />
        </div><CaptionPreview style={f.style} on={f.captions} hook={f.hook} /></div>
        {hand && <Text color="secondary" size="sm">This layout follows the action by itself, so the picture here is only a guide. Drag the picture to place it by hand instead.</Text>}
        {moved && <div><Button label="Put the text back where it was" onClick={() => set("place", {})} /></div>}
        <HStack gap={2} className="panel-foot">
          <Button label="Make the clip" variant="primary" icon={<Ic n="scissors" />} isDisabled={busy} clickAction={make} />
          <Button label="Back" onClick={onClose} />
        </HStack>
      </VStack>
    </div>
  );
}
