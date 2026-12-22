import {useEffect, useRef, useState} from "react";
import {Button} from "@astryxdesign/core/Button";
import {ProgressBar} from "@astryxdesign/core/ProgressBar";
import {Text} from "@astryxdesign/core/Text";
import {HStack} from "@astryxdesign/core/HStack";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp, api, send} from "./store";
import {Ic} from "./Ic";

/* "Update available": a small panel at the left edge of the window (the desktop app only).
   Install now downloads the new version; then the panel asks to restart, and Restart now puts it in place and opens the app again. Later slides the panel out of sight and leaves a
   small tab with the update icon at the edge; the tab slides the panel back out. Each time the app opens, the panel
   is shown again. */
export function AppUpdate() {
  const app = useApp();
  const [away, setAway] = useState(false);          // "Later" was pressed: only the tab shows
  const [live, setLive] = useState<any>(null);       // fresher than the status while a download runs
  const panel = useRef<HTMLDivElement>(null);
  const known = app.status.app_update;
  const u = live && known && live.version === known.version ? live : known;
  const phase = u?.phase;
  const busy = phase === "downloading" || phase === "installing";

  useEffect(() => { setLive(null); }, [known?.version]);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => { api("/api/update").then(d => d && setLive(d)).catch(() => { /* the app is restarting */ }); }, 700);
    return () => clearInterval(t);
  }, [busy]);

  if (!u) return null;
  const install = async () => {
    try { setLive(await send("/api/update/install")); }
    catch (e: any) { app.say(e.message, "bad"); }
  };
  const restart = async () => {
    try { setLive(await send("/api/update/restart")); }
    catch (e: any) { app.say(e.message, "bad"); }
  };
  const notes: string[] = u.notes || [];
  const title = phase === "installing" ? "Installing the update" : phase === "downloading" ? "Downloading the update" : phase === "ready" ? "Restart to finish the update" : phase === "failed" ? "The update did not work" : "Update available";

  return (
    <>
      <div ref={panel} className={"upd" + (away ? " away" : "")} role="region" aria-label="Update available"
        onKeyDown={e => { if (e.key === "Escape" && !busy) setAway(true); }}>
        <HStack gap={3} align="start">
          <span className="upd-ic"><Ic n="down" size={20} /></span>
          <VStack gap={1} className="upd-body">
            <Text weight="semibold">{title}</Text>
            <Text color="secondary" size="sm">
              {busy ? (phase === "installing" ? "RONB Clips closes and opens again by itself in a moment." : `Getting RONB Clips ${u.version}. Keep the app open.`)
                : phase === "ready" ? `RONB Clips ${u.version} is downloaded. Restart to install it.${u.password ? " Your computer asks for its password to install it." : ""} RONB Clips closes and opens again by itself.`
                : phase === "failed" ? u.error
                : `RONB Clips ${u.version} is ready. You have ${u.current}. ${u.summary || ""}`}
            </Text>
            {!busy && phase !== "failed" && phase !== "ready" && notes.length > 0 && <ul className="upd-notes">{notes.slice(0, 3).map((n, i) => <li key={i}>{n}</li>)}</ul>}
            {phase === "downloading" && <ProgressBar label="Download" isLabelHidden value={u.percent || 0} />}
            {phase === "installing" && <ProgressBar label="Installing" isLabelHidden />}
          </VStack>
        </HStack>
        {!busy && (
          <HStack gap={2} justify="end" className="upd-act">
            <Button label="Later" size="sm" variant="ghost" onClick={() => setAway(true)} />
            {phase === "ready"
              ? <Button label="Restart now" size="sm" variant="primary" icon={<Ic n="down" />} clickAction={restart} />
              : u.can_install
              ? <Button label={phase === "failed" ? "Try again" : "Install now"} size="sm" variant="primary" icon={<Ic n="down" />} clickAction={install} />
              : <Button label="Download" size="sm" variant="primary" icon={<Ic n="down" />} href={u.url} target="_blank" rel="noopener" />}
            {phase === "failed" && u.can_install && <Button label="Release page" size="sm" variant="ghost" href={u.url} target="_blank" rel="noopener" />}
          </HStack>
        )}
      </div>
      <button type="button" className={"upd-tab" + (away ? " show" : "")} aria-label={`Update available: RONB Clips ${u.version}. Open`} title="Update available"
        onClick={() => { setAway(false); setTimeout(() => panel.current?.querySelector<HTMLElement>("button")?.focus(), 380); }}>
        <Ic n="down" size={18} />
      </button>
    </>
  );
}
