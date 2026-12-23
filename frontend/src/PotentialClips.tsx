import {useEffect, useState} from "react";
import {Banner} from "@astryxdesign/core/Banner";
import {Button} from "@astryxdesign/core/Button";
import {HStack} from "@astryxdesign/core/HStack";
import {ProgressBar} from "@astryxdesign/core/ProgressBar";
import {Selector} from "@astryxdesign/core/Selector";
import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp, api, send} from "./store";
import {AiKeyForm, SavedKeys} from "./AiKeys";
import {Asset, stamp} from "./editorModel";

/* The AI clips panel (beside the rail): the AI listens to one video and suggests stretches worth cutting. It needs an AI key: with
   none saved, one is asked for first; with some saved, pick which to use or add another. */
export function PotentialClips({pid, assets, analysis, onProject, onAdd}: {
  pid: string; assets: Asset[]; analysis: Record<string, any>;
  onProject: (p: any) => void; onAdd: (asset: Asset, start: number, len: number) => void;
}) {
  const app = useApp();
  const [info, setInfo] = useState<any>(null);
  const [adding, setAdding] = useState(false);
  const videos = assets.filter(a => a.kind === "video" && a.has_audio);
  const [pickedVideo, setVideo] = useState("");
  const video = videos.find(a => a.id === pickedVideo) || videos[0];
  const [language, setLanguage] = useState("");
  const load = () => api("/api/ai").then(setInfo).catch(e => app.say(e.message, "bad"));
  useEffect(() => { load(); /* eslint-disable-next-line */ }, []);

  const state = video ? analysis[video.id] : null;
  const working = state?.state === "working";
  const ready = info && info.ready;
  const languages: any[] = app.status.languages || [];

  return (
    <>
      <VStack gap={4}>
        {!info ? <Text color="secondary">Loading…</Text> : !ready ? (
          <VStack gap={3}>
            <Banner status="info" title="Choose an AI first." description="Finding potential clips needs one. Use Claude Code or Codex if they are here, or add a key. You only do this once." />
            {info.programs.length > 0 && <SavedKeys info={info} onChange={setInfo} />}
            <AiKeyForm info={info} onDone={load} />
          </VStack>
        ) : (
          <VStack gap={4}>
            <VStack gap={2}>
              <Text weight="semibold">AI to use</Text>
              {(info.saved.length > 0 || info.programs.length > 0) && <SavedKeys info={info} onChange={setInfo} />}
              {!info.saved.length && !info.programs.some((p: any) => p.id === info.active) && <Text size="sm" color="secondary">The key from your .env file ({info.label}) is in use.</Text>}
              {adding ? <AiKeyForm info={info} onDone={() => { setAdding(false); load(); }} onCancel={() => setAdding(false)} />
                : <div><Button label="Add another API" size="sm" onClick={() => setAdding(true)} /></div>}
            </VStack>
            {!video ? <Banner status="warning" title="Import a video with talking in it first." /> : (
              <VStack gap={3}>
                <Selector label="Video" value={video.id} options={videos.map(a => ({value: a.id, label: a.name}))} onChange={setVideo} />
                <Selector label="Language spoken" value={language || app.status.language || "en"} options={languages.map(l => ({value: l.id, label: l.label}))} onChange={setLanguage} />
                <Button label={state?.clips ? "Look again" : "Find clips"} variant="primary" isDisabled={working} clickAction={async () => {
                  try { onProject(await send(`/api/editor/${pid}/potential`, {asset: video.id, language})); } catch (e: any) { app.say(e.message, "bad"); }
                }} />
              </VStack>
            )}
            {working && <VStack gap={1}><ProgressBar label={state.stage} value={Math.round((state.progress || 0) * 100)} /><Text size="sm" color="secondary">You can keep editing while it works.</Text></VStack>}
            {state?.state === "error" && <Banner status="error" title={state.error} />}
            {state?.state === "done" && video && (state.clips.length ? (
              <VStack gap={2}>
                {state.clips.map((c: any, n: number) => (
                  <div key={n} className="key-row">
                    <VStack gap={0}>
                      <Text weight="semibold">{c.title || c.hook || "Clip"}</Text>
                      <Text size="sm" color="secondary">{stamp(c.start)} to {stamp(c.end)} · score {c.score}{c.reason ? ` · ${c.reason}` : ""}</Text>
                    </VStack>
                    <span className="grow" />
                    <Button label="Add to timeline" size="sm" onClick={() => { onAdd(video, c.start, Math.round((c.end - c.start) * 1000) / 1000); app.say("Added to the end of the video track", "ok"); }} />
                  </div>
                ))}
              </VStack>
            ) : <Text color="secondary">The AI found nothing worth cutting in this video.</Text>)}
          </VStack>
        )}
      </VStack>
    </>
  );
}
