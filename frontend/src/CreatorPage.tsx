import {useEffect, useRef, useState} from "react";
import {Button} from "@astryxdesign/core/Button";
import {Card} from "@astryxdesign/core/Card";
import {CheckboxInput} from "@astryxdesign/core/CheckboxInput";
import {EmptyState} from "@astryxdesign/core/EmptyState";
import {Heading} from "@astryxdesign/core/Heading";
import {HStack} from "@astryxdesign/core/HStack";
import {NumberInput} from "@astryxdesign/core/NumberInput";
import {Selector} from "@astryxdesign/core/Selector";
import {Switch} from "@astryxdesign/core/Switch";
import {Text} from "@astryxdesign/core/Text";
import {TextInput} from "@astryxdesign/core/TextInput";
import {VStack} from "@astryxdesign/core/VStack";
import {Badge} from "@astryxdesign/core/Badge";
import {Avatar} from "@astryxdesign/core/Avatar";
import {useApp, send, api} from "./store";
import {Composer} from "./Composer";
import {JobList} from "./Jobs";
import {StreamPanel, PlatLogo} from "./StreamPanel";
import {Ic} from "./Ic";
import {CaptionPreview} from "./CaptionPreview";
import {FrameEditor, asLayout} from "./FrameEditor";
import {PLAT, avatarUrl, fmtK, when} from "./api";

const opts = (m: Record<string, string>) => Object.entries(m || {}).map(([value, label]) => ({value, label: String(label)}));
const costHint = (every: number) => `About ${Math.round(60 / (Number(every) || 3) * 2)} AI calls per live hour at most. Each check covers everything since the last one, so slower checks don't miss moments; they find them later.`;

function Channels({c}: {c: any}) {
  const app = useApp();
  const [vals, setVals] = useState<Record<string, string>>({});
  const chs = c.channels || {}, many = Object.keys(chs).length > 1;
  const connect = (k: string) => { const v = (vals[k] || "").trim(); if (!v) return app.say(`Paste their ${PLAT[k].name} channel link.`, "bad"); save({...chs, [k]: /^https?:\/\//.test(v) ? v : "https://" + v}); };
  const save = async (channels: any, main?: string) => {
    const body: any = {name: c.name, channels}; if (main) body.channel = main;
    try { await send(`/api/creators/${c.id}`, body, "PUT"); await app.tick(); } catch (e: any) { app.say(e.message, "bad"); }
  };
  return (
    <VStack gap={2}>
      {Object.keys(PLAT).map(k => {
        const url = chs[k], pr = (c.profiles || {})[k];
        if (!url) return (
          <HStack gap={2} align="center" key={k} className="chan-add"><PlatLogo k={k} size={36} />
            <TextInput label={`${PLAT[k].name} channel link`} isLabelHidden placeholder={PLAT[k].hint} value={vals[k] || ""} onChange={v => setVals({...vals, [k]: v})}
              onEnter={() => connect(k)} />
            <Button label="Connect" onClick={() => connect(k)} /></HStack>);
        const ok = pr && pr.channel === url;
        return (
          <HStack gap={3} align="center" key={k} className="chan"><PlatLogo k={k} size={36} />
            {ok && pr.pic ? <Avatar src={avatarUrl(c, k)} name={pr.name} size={36} tooltip={false} /> : null}
            <VStack gap={0}><Text weight="semibold">{ok && pr.name ? pr.name : url}</Text><Text color="secondary" size="sm">{[PLAT[k].name, ok ? pr.followers : "Looking it up…"].filter(Boolean).join(" · ")}</Text></VStack>
            <span className="grow" />
            {ok && pr.live_at ? (pr.live ? <Badge variant="error" label={`Live${pr.viewers ? " · " + fmtK(pr.viewers) : ""}`} /> : <Badge variant="neutral" label="Offline" />) : null}
            {many && <label className="radio-main" title="Start recording uses this channel unless another one is live"><input type="radio" name="mainch" checked={c.channel === url} onChange={() => save(chs, url)} />Record from</label>}
            <Button label={`Remove ${PLAT[k].name} channel`} isIconOnly variant="ghost" size="sm" icon={<Ic n="x" />} onClick={() => { const n = {...chs}; delete n[k]; save(n); }} />
          </HStack>);
      })}
    </VStack>
  );
}

function SetupForm({c}: {c: any}) {
  const app = useApp();
  const [f, setF] = useState<any>(null), [dirty, setDirty] = useState(false), [fine, setFine] = useState(false);
  const idRef = useRef("");
  useEffect(() => { app.setUnsaved(dirty); return () => app.setUnsaved(false); /* eslint-disable-next-line */ }, [dirty]);
  useEffect(() => { if (idRef.current !== c.id || !dirty) { setF({...c, accounts: [...(c.accounts || [])]}); idRef.current = c.id; setDirty(false); } /* eslint-disable-next-line */ }, [c]);
  if (!f) return null;
  const A = app.accounts;
  const FIELDS = ["auto_watch", "ai_every_min", "live_per_hour", "decide_mode", "min_score", "must_clip_min", "min_gap_min", "trigger_words", "captions", "style", "layout", "frame", "game", "min_len", "max_len", "max_clips", "buffer_min", "accounts", "autopost", "post_min_score", "post_gap_min", "daily_cap", "privacy", "rate_per_1k", "post_footer"];
  const body = (x: any) => ({name: c.name, ...Object.fromEntries(FIELDS.map(k => [k, x[k]]))});
  async function save(x: any, quiet = false) {
    try { await send(`/api/creators/${c.id}`, body(x), "PUT"); setDirty(false); if (!quiet) app.say("Saved", "ok"); await app.tick(); return true; }
    catch (e: any) { app.say(e.message, "bad"); return false; }
  }
  const text = (k: string, v: any) => { setF({...f, [k]: v}); setDirty(true); };               // typed values wait for Save
  const now = async (k: string, v: any) => { const n = {...f, [k]: v}; setF(n); if (k === "autopost" && v && !await app.confirm("Turn on auto-posting?", "Clips that score high enough will be posted to the ticked accounts without you seeing them first.", "Turn on")) { setF({...f, autopost: false}); return; } save(n, true); };
  const num = (k: string, label: string, min?: number, max?: number, step?: number) => <NumberInput label={label} value={f[k]} min={min} max={max} step={step} onChange={v => text(k, v)} />;
  const sec = (title: string, help: string, children: React.ReactNode, tone?: string) => (
    <Card padding={5} variant={tone as any}><VStack gap={4}><VStack gap={0.5}><Heading level={3}>{title}</Heading><Text color="secondary" size="sm">{help}</Text></VStack>{children}</VStack></Card>);
  return (
    <VStack gap={5}>
      {sec("Their channels", "Where to record from, and whether to start by itself.", <>
        <Channels c={c} />
        <Switch label="Record automatically when they go live" description="Checks straight away, then every two minutes." value={!!f.auto_watch} onChange={v => now("auto_watch", v)} /></>)}
      {sec("When to clip a live stream", "The AI checks two things: what was said, and how big the reaction was (how loud it got and how busy chat was).", <>
        <div className="fields">
          <Selector label="Make a clip when" value={f.decide_mode} options={opts({both: "Words and reaction are both good", either: "Both are good, or the words alone are great (90+)"})} onChange={v => now("decide_mode", v)} />
          {num("live_per_hour", "Most live clips per hour", 1, 60)}
          <Selector label="Make sure there's a live clip at least every" value={String(f.must_clip_min)} options={opts({0: "Off", 15: "15 minutes", 30: "30 minutes", 60: "1 hour", 120: "2 hours"})} onChange={v => now("must_clip_min", Number(v))} />
        </div>
        <div><Button label={fine ? "Hide fine-tuning" : "Show fine-tuning"} variant="ghost" size="sm" icon={<Ic n="sliders" />} onClick={() => setFine(!fine)} /></div>
        {fine && <>
          <div className="fields">
            <Selector label="Check the live stream every" description={costHint(f.ai_every_min)} value={String(f.ai_every_min || 3)} options={opts({1: "1 minute", 2: "2 minutes", 3: "3 minutes", 5: "5 minutes", 10: "10 minutes"})} onChange={v => now("ai_every_min", Number(v))} />
            {num("min_score", "Lowest score for what was said (0 to 100)", 0, 100)}
            {num("min_gap_min", "Minimum gap between live clips (minutes)", 0, 60)}
          </div>
          <Text color="secondary" size="sm">On top of that, the AI always looks straight away when the stream suddenly gets louder or chat gets busier, and when someone says "clip" or "clip it".</Text>
          <TextInput label="Always clip the last 30 seconds when someone says" description="Separate phrases with commas. Matched on the transcript, so it needs no AI call." placeholder="clip that, clip it" value={f.trigger_words || ""} onChange={v => text("trigger_words", v)} />
        </>}</>)}
      {sec("Clips", "How this creator's clips look.", <>
        <Switch label="Add captions" value={f.captions !== false} onChange={v => now("captions", v)} />
        <div className="cap-row"><div className="fields">
          <Selector label="Caption style" value={f.style} isDisabled={f.captions === false} options={opts(app.status.styles)} onChange={v => now("style", v)} />
          <Selector label="Picture layout" value={asLayout(f.layout)} options={opts(app.status.layouts)} onChange={v => now("layout", v)} />
          {num("min_len", "Shortest clip (seconds)")}{num("max_len", "Longest clip (seconds)")}{num("max_clips", "Clips per video")}{num("buffer_min", "Minutes of live stream to keep")}
        </div>{f.layout === "custom"
          ? <FrameEditor value={f.frame} captions={f.captions !== false} onChange={v => setF((x: any) => ({...x, frame: v}))} onCommit={v => now("frame", v)} />
          : <CaptionPreview style={f.style} on={f.captions !== false} />}</div>
        <TextInput label="Game" description="Left empty, the game is read from the stream's title. Set it for a streamer whose title says nothing: GTA 6, Fortnite, Elden Ring." placeholder="Read from the title" value={f.game || ""} onChange={v => text("game", v)} /></>)}
      {sec("Posting", A.length ? "Choose the accounts this creator's clips go to. One account can be shared by several creators." : "No accounts are connected yet. Connect one in Settings, then come back.", <>
        {A.length ? <HStack gap={4} wrap="wrap">{A.map((a: any) => <CheckboxInput key={a.id} label={`${a.label} · ${a.name}`} value={f.accounts.includes(a.id)} onChange={v => now("accounts", v ? [...f.accounts, a.id] : f.accounts.filter((x: string) => x !== a.id))} />)}</HStack>
          : <div><Button label="Open Settings" icon={<Ic n="cog" />} onClick={() => app.go("settings", "apps")} /></div>}
        <Switch label="Post new clips automatically" description="Clips that score high enough go out without you approving them." value={!!f.autopost} onChange={v => now("autopost", v)} />
        <div className="fields">
          {num("post_min_score", "Only auto-post clips scoring at least", 0, 100)}{num("post_gap_min", "Minutes between posts on one account")}{num("daily_cap", "Most posts per account per day")}
          <Selector label="Who can see posts (YouTube, TikTok)" value={f.privacy} options={opts({public: "Public", unlisted: "Unlisted", private: "Private"})} onChange={v => now("privacy", v)} />
          {num("rate_per_1k", "Campaign pay per 1,000 views ($)", 0, undefined, 0.1)}
        </div>
        <TextInput label="Line added to every post (credit, campaign tag)" placeholder="Clipped from @streamer" value={f.post_footer || ""} onChange={v => text("post_footer", v)} /></>)}
      <Card padding={5}><VStack gap={3}><VStack gap={0.5}><Heading level={3}>Delete this creator</Heading><Text color="secondary" size="sm">Removes {c.name}, their settings and every video and clip filed under them. This cannot be undone.</Text></VStack>
        <div><Button label="Delete creator" variant="destructive" icon={<Ic n="trash" />} onClick={async () => {
          const n = app.jobs.filter(j => j.creator === c.id).length;
          if (!await app.confirmTyped(`Delete ${c.name}?`, `This removes the creator, their settings${n ? `, and their ${n} video${n === 1 ? "" : "s"} with all the clips` : ""} for good. It cannot be undone.`, c.name, "Delete creator")) return;
          try { await api(`/api/creators/${encodeURIComponent(c.id)}`, {method: "DELETE"}); app.patchCreators(cs => cs.filter(x => x.id !== c.id)); app.patchJobs(js => js.filter(j => j.creator !== c.id)); app.go("overview"); app.say("Creator deleted", "ok"); app.tick(); }
          catch (e: any) { app.say(e.message, "bad"); }
        }} /></div></VStack></Card>
      {dirty && <div className="savebar"><Ic n="warn" /><span>You have unsaved changes</span><span className="grow" />
        <Button label="Discard" variant="ghost" onClick={() => { setF({...c, accounts: [...(c.accounts || [])]}); setDirty(false); app.say("Changes discarded"); }} />
        <Button label="Save changes" variant="primary" icon={<Ic n="check" />} clickAction={async () => { await save(f); }} /></div>}
    </VStack>
  );
}

export function CreatorPage() {
  const app = useApp();
  const c = app.creator, tab = app.route.tab || "clips";
  if (!c) return null;
  if (tab === "setup") return <SetupForm c={c} />;
  if (tab === "activity") return c.log?.length
    ? <Card padding={5}><VStack gap={0}>{c.log.map((l: any, i: number) => <div className="log-row" key={i}><Text color="secondary" size="sm">{when(l.t)}</Text><Text>{l.msg}</Text></div>)}</VStack></Card>
    : <EmptyState title="Nothing has happened yet" description="Recordings, clips and posts for this creator will be listed here." />;
  return <VStack gap={6}><StreamPanel /><Composer /><JobList /></VStack>;
}
