/* For a computer with an NVIDIA card but without NVIDIA's libraries: one button that fetches them in the background.
   Shows nothing on any other computer. Used by the welcome screen and Settings, Speech. */
import {useEffect, useRef, useState} from "react";
import {Banner} from "@astryxdesign/core/Banner";
import {Button} from "@astryxdesign/core/Button";
import {ProgressBar} from "@astryxdesign/core/ProgressBar";
import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp, send, api} from "./store";

export function GraphicsDownload({onReady}: {onReady?: () => void}) {
  const app = useApp();
  const [g, setG] = useState<any>(null);
  const asked = useRef(false);
  const take = (d: any) => {
    setG(d);
    if (d.ready && asked.current) { asked.current = false; onReady?.(); }
    if (d.doing) asked.current = true;
  };
  useEffect(() => { api("/api/speech/graphics").then(take).catch(() => {}); /* eslint-disable-next-line */ }, []);
  useEffect(() => {
    if (!g?.doing) return;
    const t = setInterval(() => api("/api/speech/graphics").then(take).catch(() => {}), 1500);
    return () => clearInterval(t);
    // eslint-disable-next-line
  }, [g?.doing]);
  // nothing to offer, and nothing that was just done: a computer without an NVIDIA card never sees this
  if (!g || (!g.offer && !g.doing && !asked.current && !g.percent)) return null;
  if (g.ready && !g.doing) return <Banner status="success" title="Your graphics card is ready. The next video uses it." />;
  return (
    <VStack gap={2}>
      <Text weight="semibold">Use your NVIDIA graphics card</Text>
      <Text color="secondary" size="sm">It writes down what is said several times faster: a 10 minute Nepali video takes about 3 minutes instead of 20. This needs NVIDIA's own libraries, a {g.gb} GB download that is done once. If this card also draws your screen, as on most laptops, the screen can stutter or freeze while a long video is being written down. Leave this off if that happens.</Text>
      {g.doing
        ? <><ProgressBar label="Downloading NVIDIA's libraries" isLabelHidden value={g.percent} /><Text color="secondary" size="sm">{g.percent}%. It carries on in the background, so you can start using RONB Clips.</Text></>
        : <>
            {g.error && <Banner status="error" title={g.error} />}
            <div><Button label={g.error ? "Try again" : "Download and install"} variant="secondary" clickAction={async () => {
              try { asked.current = true; take(await send("/api/speech/graphics/download")); } catch (e: any) { app.say(e.message, "bad"); }
            }} /></div>
          </>}
    </VStack>);
}
