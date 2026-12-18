import {useEffect} from "react";
import {Banner} from "@astryxdesign/core/Banner";
import {Button} from "@astryxdesign/core/Button";
import {Avatar} from "@astryxdesign/core/Avatar";
import {Badge} from "@astryxdesign/core/Badge";
import {Heading} from "@astryxdesign/core/Heading";
import {Text} from "@astryxdesign/core/Text";
import {HStack} from "@astryxdesign/core/HStack";
import {VStack} from "@astryxdesign/core/VStack";
import {Tab, TabList} from "@astryxdesign/core/TabList";
import {useApp} from "./store";
import {Dock} from "./Dock";
import {AppUpdate} from "./AppUpdate";
import {Ic} from "./Ic";
import {Home} from "./Home";
import {Library} from "./Library";
import {CreatorPage} from "./CreatorPage";
import {SettingsPage} from "./Settings";
import {UsagePage} from "./Usage";
import {EditorPage, editingId} from "./Editor";
import {ClipDialog} from "./ClipDialog";
import {NewCreatorDialog} from "./NewCreatorDialog";
import {UpdateDialog} from "./UpdateDialog";
import {Welcome} from "./Welcome";
import {SelectionBar} from "./SelectionBar";
import {useActions} from "./actions";
import {avatarUrl, fmtK, greeting, liveOn, PLAT} from "./api";
import {useNoticeToasts} from "./notices";

function StatusBadge({c}: {c: any}) {
  if (c.live_job) return <Badge variant="error" label="Recording" />;
  const on = liveOn(c);
  if (on.length) { const [k, p] = on[0]; return <Badge variant="error" label={`Live on ${PLAT[k].name}${p.viewers ? " · " + fmtK(p.viewers) + " watching" : ""}`} />; }
  if (!Object.keys(c.channels || {}).length) return <Badge variant="neutral" label="No channel yet" />;
  return <Badge variant="neutral" label={`Offline${c.auto_watch ? " · records when live" : ""}`} />;
}

export default function App() {
  const app = useApp();
  const act = useActions();
  const {route, creator, status, jobs, creators} = app;
  useNoticeToasts();
  const editing = !!editingId(route) && !app.booting;
  useEffect(() => { document.body.toggleAttribute("data-dock", !editing); }, [editing]);
  useEffect(() => { document.title = (creator ? creator.name : {overview: "Home", library: "All videos", editor: "Editor", settings: "Settings", usage: "AI usage"}[route.view] || "RONB Clips") + " · RONB Clips"; }, [route.view, creator]);

  const titles: Record<string, [string, string]> = {
    overview: ["Home", `${greeting()}. ${creators.length} creator${creators.length === 1 ? "" : "s"}${creators.some(c => c.live_job) ? `, ${creators.filter(c => c.live_job).length} recording now` : ""}.`],
    library: ["All videos", "Every video and recording, with its clips."],
    editor: ["Editor", "Cut and arrange videos yourself."],
    settings: ["Settings", "AI, languages and connected apps."],
    usage: ["AI usage", "What the AI has been used for."],
  };
  const [title, sub] = creator ? [creator.name, ""] : titles[route.view] || ["", ""];
  const nJobs = creator ? jobs.filter(j => j.creator === creator.id).length : 0;

  const up = status.update;
  let seen = ""; try { seen = localStorage.getItem("ronbclips_update_seen") || ""; } catch { /* no storage */ }
  const ai = status.ai;
  const banner = status.no_ffmpeg
    ? <Banner status="error" title="RONB Clips can't make clips: its video tool (ffmpeg) is missing." description="Install RONB Clips again. If you run it from the source code, install ffmpeg (Windows: winget install Gyan.FFmpeg, Mac: brew install ffmpeg, Linux: sudo apt install ffmpeg) and start it again." />
    : status.disk_full && route.view !== "settings"
    ? <Banner status="error" title="The drive RONB Clips saves to is almost full, so it can't take new videos." description="Free up space on it, or move RONB Clips's folder to a bigger drive." endContent={<Button label="Open Storage" size="sm" variant="primary" onClick={() => app.go("settings", "storage")} />} />
    : ai?.problem && route.view !== "settings"
    ? <Banner status="warning" title="The AI isn't answering." description={`${ai.problem} Until then, clips are picked by loudness.`} endContent={<Button label="Open AI settings" size="sm" variant="primary" onClick={() => app.go("settings", "ai")} />} />
    : up && up.latest !== seen
    ? <Banner status="info" title={up.restart ? "The new version is downloaded." : `A new version of RONB Clips is out${up.behind ? `: ${up.behind} update${up.behind === 1 ? "" : "s"} since yours` : ""}.`}
        description={up.restart ? "Close RONB Clips and start it again to use it." : undefined}
        endContent={<HStack gap={2}><Button label={up.restart ? "What's new" : "How to update"} size="sm" variant="primary" onClick={app.openUpdate} /><Button label="Later" size="sm" variant="ghost" onClick={() => { try { localStorage.setItem("ronbclips_update_seen", up.latest || ""); } catch { /* no storage */ } app.refreshStatus(); }} /></HStack>} />
    : ai && ai.ready === false && route.view !== "usage" && route.view !== "settings" && route.view !== "editor"
    ? <Banner status="info" title="Add your AI key to let the AI pick clips and write titles." description="Until then, clips are picked by loudness. Codex or Claude Code can pick them too, with no key: see Settings." endContent={<Button label="Add AI key" size="sm" variant="primary" icon={<Ic n="plus" />} onClick={() => app.go("settings", "ai")} />} />
    : null;

  // the editor takes the whole window: no header, no dock, nothing to scroll
  if (editingId(route) && !app.booting) return <EditorPage />;

  return (
    <>
      <main id="main" className="main">
        <header className="topbar">
          <HStack gap={3} align="center" className="topbar-id">
            {creator && <Avatar name={creator.name} src={creator.profile?.pic && creator.profile.channel === creator.channel ? avatarUrl(creator) : undefined} size={40} tooltip={false} />}
            <VStack gap={0.5}>
              <Heading level={1} type="display-3" weight="bold">{title}</Heading>
              {creator ? <StatusBadge c={creator} /> : <Text color="secondary" size="sm">{sub}</Text>}
            </VStack>
          </HStack>
          {creator && (
            <div className="topbar-tabs">
              <TabList value={route.tab || "clips"} onChange={t => app.go("c:" + creator.id, t)} size="md">
                <Tab value="clips" label="Clips" icon={<Ic n="scissors" />} endContent={nJobs ? <Badge variant="neutral" label={String(nJobs)} /> : undefined} />
                <Tab value="setup" label="Setup" icon={<Ic n="cog" />} />
                <Tab value="activity" label="Activity" icon={<Ic n="clock" />} endContent={creator.log?.length ? <Badge variant="neutral" label={String(creator.log.length)} /> : undefined} />
              </TabList>
            </div>
          )}
          <HStack gap={2} className="topbar-act">
            {creator && (creator.live_job
              ? <Button label="Stop recording" variant="destructive" icon={<Ic n="stop" />} onClick={() => act.stopLive(creator.live_job)} />
              : <span className="go"><Button label={liveOn(creator).length ? "Record live stream" : "Start recording"} variant="primary" icon={<Ic n="radio" />} clickAction={async () => { await act.goLive(creator.id); }} /></span>)}
          </HStack>
        </header>
        <div className="page">
          {app.problem && <Banner status="error" title={app.problem} endContent={<Button label="Try again" size="sm" onClick={() => app.tick()} />} />}
          {app.booting && <Text color="secondary">{app.booting}</Text>}
          {banner}
          {route.view === "overview" && <Home />}
          {route.view === "library" && <Library />}
          {route.view === "editor" && <EditorPage />}
          {creator && <CreatorPage />}
          {route.view === "settings" && <SettingsPage />}
          {route.view === "usage" && <UsagePage />}
        </div>
      </main>
      <SelectionBar />
      <Dock />
      {app.status.version && <span className="app-version" aria-label={`Version ${app.status.version}`}>v{app.status.version}</span>}
      <AppUpdate />
      <ClipDialog />
      <NewCreatorDialog />
      <UpdateDialog />
      <Welcome />
    </>
  );
}
