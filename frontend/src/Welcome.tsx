import {useEffect, useState} from "react";
import {Dialog, DialogHeader} from "@astryxdesign/core/Dialog";
import {Button} from "@astryxdesign/core/Button";
import {Text} from "@astryxdesign/core/Text";
import {HStack} from "@astryxdesign/core/HStack";
import {VStack} from "@astryxdesign/core/VStack";
import {ProgressBar} from "@astryxdesign/core/ProgressBar";
import {useApp, send} from "./store";
import {GraphicsDownload} from "./GraphicsDownload";

const STEPS: [string, string][] = [
  ["Welcome to RONB Clips", "Long videos and live streams go in. Short upright clips with captions come out."],
  ["Start with any video", "On Home, paste a YouTube, Twitch or Kick link, or add a video file from this computer. Then press Make clips."],
  ["The menu at the bottom", "Point at an icon to see its name. All videos holds your clips. Editor is for cutting by hand. Add a creator for a streamer you clip often, and RONB Clips can record them when they go live."],
  ["Set up the AI", "In Settings, AI, choose Claude Code or Codex if you have them, or add an AI key. The AI picks the moments and writes titles. Without one, clips are picked by loudness."],
];

/* The first-run welcome: a few short steps, shown once. */
export function Welcome() {
  const app = useApp();
  const [open, setOpen] = useState(false);
  const [i, setI] = useState(0);
  useEffect(() => { if (app.status.tour && !app.booting) { const t = setTimeout(() => setOpen(true), 500); return () => clearTimeout(t); } }, [app.status.tour, app.booting]);
  if (!open) return null;
  const close = () => { setOpen(false); send("/api/settings", {tour_done: true}, "PUT").catch(() => {}); app.refreshStatus().catch(() => {}); };
  const [t, x] = STEPS[i], last = i === STEPS.length - 1;
  return (
    <Dialog isOpen width={440} onOpenChange={o => { if (!o) close(); }}>
      <DialogHeader title={t} onOpenChange={o => { if (!o) close(); }} />
      <VStack gap={4} padding={4}>
        <Text color="secondary">{x}</Text>
        {last && <GraphicsDownload />}
        <ProgressBar label="Progress" isLabelHidden value={i + 1} max={STEPS.length} />
        <HStack gap={2} justify="between" align="center">
          <Text color="secondary" size="sm">{i + 1} of {STEPS.length}</Text>
          <HStack gap={2}>
            {i > 0 && <Button label="Back" variant="ghost" onClick={() => setI(i - 1)} />}
            <Button label={last ? "Start" : "Next"} variant="primary" onClick={() => last ? close() : setI(i + 1)} />
          </HStack>
        </HStack>
      </VStack>
    </Dialog>
  );
}
