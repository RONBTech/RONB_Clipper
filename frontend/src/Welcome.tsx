import {useEffect, useState} from "react";
import {Dialog, DialogHeader} from "@astryxdesign/core/Dialog";
import {Button} from "@astryxdesign/core/Button";
import {Text} from "@astryxdesign/core/Text";
import {HStack} from "@astryxdesign/core/HStack";
import {VStack} from "@astryxdesign/core/VStack";
import {ProgressBar} from "@astryxdesign/core/ProgressBar";
import {useApp, send} from "./store";

const STEPS: [string, string][] = [
  ["Welcome to RONB Clips", "Long videos and live streams go in, captioned vertical clips come out. Here is a quick look around."],
  ["Start with any video", "Paste a YouTube, Twitch or Kick link in the box on Home, or upload a file. RONB Clips finds the best moments and makes each one a short with captions."],
  ["Your day at a glance", "Home shows what is recording, how many clips were made and posted today, and what is waiting to go out."],
  ["The dock", "Home and All videos are on the left of the dock, then one icon for each creator, and a plus to add another. Give each creator a workspace with their channels, and RONB Clips can record them when they go live."],
  ["The AI picks the moments", "The lightning icon shows which AI this server uses and how much it has worked today. Open it to see what the AI was used for."],
  ["Settings and alerts", "The bell tells you when clips are ready or a recording ends. Settings is where you connect the accounts you post to."],
  ["You're ready to clip", "Paste your first link and press Make clips. Your clips stay in your private workspace."],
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
        <ProgressBar label="Progress" isLabelHidden value={i + 1} max={STEPS.length} />
        <HStack gap={2} justify="between" align="center">
          <Text color="secondary" size="sm">{i + 1} of {STEPS.length}</Text>
          <HStack gap={2}>
            {i > 0 && <Button label="Back" variant="ghost" onClick={() => setI(i - 1)} />}
            <Button label={last ? "Start clipping" : "Next"} variant="primary" onClick={() => last ? close() : setI(i + 1)} />
          </HStack>
        </HStack>
      </VStack>
    </Dialog>
  );
}
