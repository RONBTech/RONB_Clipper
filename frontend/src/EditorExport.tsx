import {useState} from "react";
import {Button} from "@astryxdesign/core/Button";
import {Dialog, DialogHeader} from "@astryxdesign/core/Dialog";
import {Selector} from "@astryxdesign/core/Selector";
import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {SHAPES, Shape} from "./editorModel";

/* What to make: video and audio, only the video, or only the audio, and in which kind of file. */

export type What = "av" | "video" | "audio";
export type Formats = {video: {id: string; label: string}[]; audio: {id: string; label: string}[]};
const WHAT: [What, string][] = [["av", "Video + audio"], ["video", "Video only"], ["audio", "Audio only"]];

export function ExportDialog({open, onClose, formats, shape, onExport}: {
  open: boolean; onClose: () => void; formats: Formats; shape: Shape; onExport: (what: What, format: string) => void;
}) {
  const [what, setWhat] = useState<What>("av");
  const [picked, setPicked] = useState({video: "mp4", audio: "mp3"});       // remembered for next time
  if (!open) return null;
  const group = what === "audio" ? "audio" : "video";
  const list = formats[group];
  const format = list.some(f => f.id === picked[group]) ? picked[group] : list[0]?.id || "";
  const [W, H] = SHAPES[shape];
  return (
    <Dialog isOpen onOpenChange={v => { if (!v) onClose(); }} width={420}>
      <div className="ed-dialog">
        <DialogHeader title="Export" onOpenChange={onClose} />
        <VStack gap={3}>
          <div className="cv-what" role="group" aria-label="What to export">
            {WHAT.map(([id, label]) => <button key={id} type="button" aria-pressed={what === id} className={what === id ? "on" : ""} onClick={() => setWhat(id)}>{label}</button>)}
          </div>
          <Selector label={what === "audio" ? "Audio format" : "Video format"} value={format} options={list.map(f => ({value: f.id, label: f.label}))}
            onChange={id => setPicked({...picked, [group]: id})} />
          {what !== "audio" && <Text size="sm" color="secondary">{W} × {H} pixels ({shape}). Change the shape under Design.</Text>}
          <Button label="Export" variant="primary" isDisabled={!format} onClick={() => onExport(what, format)} />
        </VStack>
      </div>
    </Dialog>
  );
}
