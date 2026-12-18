/* The "add a video" box: paste a link or drop files, pick options, press Make clips. Nothing starts until then.
   Each page keeps its own draft (Home, All videos and every creator), so a link typed for one creator never shows up
   under another. */
import {useEffect, useReducer, useRef, useState} from "react";
import {Button} from "@astryxdesign/core/Button";
import {TextInput} from "@astryxdesign/core/TextInput";
import {NumberInput} from "@astryxdesign/core/NumberInput";
import {Selector} from "@astryxdesign/core/Selector";
import {Switch} from "@astryxdesign/core/Switch";
import {SegmentedControl, SegmentedControlItem} from "@astryxdesign/core/SegmentedControl";
import {Text} from "@astryxdesign/core/Text";
import {HStack} from "@astryxdesign/core/HStack";
import {VStack} from "@astryxdesign/core/VStack";
import {ProgressBar} from "@astryxdesign/core/ProgressBar";
import {Skeleton} from "@astryxdesign/core/Skeleton";
import {useApp} from "./store";
import {Ic} from "./Ic";
import {CaptionPreview} from "./CaptionPreview";
import {FrameEditor, FULL_FRAME, asLayout} from "./FrameEditor";
import {api, send, taskResult} from "./api";

type FileItem = {id: string; file: File; src: string; dur: number; state: string; pct: number; err: string};
type LinkItem = {id: string; url: string; state: string; info?: any; msg?: string; sending?: boolean};
type Draft = {files: FileItem[]; links: LinkItem[]; note: string | null; busy: boolean; queued: boolean};
const DRAFTS: Record<string, Draft> = {};
const VIDEO_EXT = /\.(mp4|mov|mkv|webm|m4v|ts|flv)$/i;
const fmtLen = (s: number) => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, "0"); return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`; };
const fmtSize = (b: number) => b >= 1e9 ? (b / 1e9).toFixed(1) + " GB" : Math.max(1, Math.round(b / 1e6)) + " MB";
const isChannel = (u: string) => /^(https?:\/\/)?(www\.)?(twitch\.tv|kick\.com)\/[A-Za-z0-9_]+\/?$/.test(u) || /youtube\.com\/(@[^/]+|channel\/[^/]+)\/?(live|videos|streams)?\/?$/.test(u);
const looksLink = (u: string) => /^https?:\/\/([\w-]+\.)*(youtube\.com|youtu\.be|twitch\.tv|kick\.com)\//i.test(u);
const fullLink = (u: string) => /[?&]v=[\w-]{11}\b|youtu\.be\/[\w-]{11}\b|\/(shorts|live|embed)\/[\w-]{11}\b|twitch\.tv\/videos\/\d{6,}|clips\.twitch\.tv\/\w|twitch\.tv\/\w+\/clip\/\w|kick\.com\/[\w-]+\/(videos?|clips?)\/[\w-]{6,}/i.test(u);
const newId = () => Math.random().toString(36).slice(2);
// "youtube.com/watch?v=..." pasted without the https:// part is still a link
const tidy = (v: string) => { const u = v.trim(); return /^(?:[\w-]+\.)*(?:youtube\.com|youtu\.be|twitch\.tv|kick\.com)\//i.test(u) ? "https://" + u : u; };

async function lookUp(u: string) {
  const start = () => api("/api/preview?url=" + encodeURIComponent(u)).then(taskResult);
  try { return await start(); }
  catch (e: any) {
    if (e instanceof TypeError) {           // the request itself dropped (network blip): try once more quietly
      await new Promise(r => setTimeout(r, 800));
      try { return await start(); } catch (e2: any) { throw new Error(e2 instanceof TypeError ? "Couldn't reach RONB Clips to check that link. Check your connection and paste it again." : e2.message); }
    }
    throw e;
  }
}

// A big file goes in pieces (anything standing in front of the app refuses one huge request), two at a time,
// and a piece that fails is simply sent again. The bar shows the whole file.
async function sendBig(f: FileItem, who: string, options: any, redraw: () => void) {
  const file = f.file;
  const s = await send("/api/upload/start", {name: file.name, size: file.size, options, creator: who});
  const sent: number[] = new Array(s.parts).fill(0);
  const show = () => { f.pct = Math.min(99, Math.round(sent.reduce((a, b) => a + b, 0) / file.size * 100)); redraw(); };
  const put = (i: number) => new Promise<void>((ok, fail) => {
    const x = new XMLHttpRequest();
    x.open("PUT", `/api/upload/${s.id}/${i}`);
    x.setRequestHeader("Content-Type", "application/octet-stream");
    x.upload.onprogress = e => { sent[i] = e.loaded; show(); };
    x.onload = () => {
      if (x.status === 401) { location.href = "/"; return; }
      if (x.status >= 200 && x.status < 300) { sent[i] = Math.min(s.part, file.size - i * s.part); show(); return ok(); }
      let d: any = "Upload failed"; try { d = JSON.parse(x.responseText).detail || d; } catch { /* keep the default */ }
      const err: any = new Error(typeof d === "string" ? d : "Upload failed"); err.final = x.status >= 400 && x.status < 500 && x.status !== 408 && x.status !== 429; fail(err);
    };
    x.onerror = x.ontimeout = () => fail(new Error("Upload failed. Check your connection."));
    x.send(file.slice(i * s.part, Math.min(file.size, (i + 1) * s.part)));
  });
  let next = 0;
  const worker = async () => {
    while (next < s.parts) {
      const i = next++;
      for (let tries = 0; ; tries++) {
        try { await put(i); break; }
        catch (e: any) { sent[i] = 0; if (e.final || tries >= 3) throw e; await new Promise(r => setTimeout(r, 1500 * (tries + 1))); }
      }
    }
  };
  try {
    await Promise.all([worker(), worker()]);
    await send(`/api/upload/${s.id}/finish`, {});
    f.pct = 100; redraw();
  } catch (e) {
    next = s.parts;                                   // stop the other sender
    api(`/api/upload/${s.id}`, {method: "DELETE"}).catch(() => {});
    throw e;
  }
}
function sendFile(f: FileItem, who: string, options: any, status: any, redraw: () => void) {
  if (status.upload_part_mb && f.file.size > status.upload_part_mb * 1048576) return sendBig(f, who, options, redraw);
  return new Promise<void>((ok, fail) => {
    const x = new XMLHttpRequest(), fd = new FormData();
    fd.append("file", f.file); fd.append("options", JSON.stringify(options)); fd.append("creator", who);
    x.open("POST", "/api/upload");
    x.upload.onprogress = e => { if (e.lengthComputable) { f.pct = Math.round(e.loaded / e.total * 100); redraw(); } };
    x.onload = () => {
      if (x.status === 401) { location.href = "/"; return; }
      if (x.status >= 200 && x.status < 300) return ok();
      let d: any = "Upload failed"; try { d = JSON.parse(x.responseText).detail || d; } catch { /* keep the default */ }
      fail(new Error(typeof d === "string" ? d : "Upload failed"));
    };
    x.onerror = () => fail(new Error("Upload failed. Check your connection."));
    x.send(fd);
  });
}

const LAYOUT_SHORT: Record<string, string> = {blur: "Blurred fill", zoom: "Zoom (9:16)", custom: "Custom crop", gameplay: "Gameplay + facecam", speaker: "Follow speaker"};

export function Composer({hero}: {hero?: boolean}) {
  const app = useApp();
  const {creator, status, creators, route} = app;
  const [, redraw] = useReducer((x: number) => x + 1, 0);
  const key = creator ? "c:" + creator.id : route.view;
  const A = (DRAFTS[key] ||= {files: [], links: [], note: null, busy: false, queued: false});
  const [url, setUrl] = useState("");
  const [open, setOpen] = useState(false);
  const [who, setWho] = useState("");
  const [o, setO] = useState<any>({});
  const fileRef = useRef<HTMLInputElement>(null);
  const timer = useRef<any>(0);
  const [over, setOver] = useState(false);

  useEffect(() => { if (app.linkDraft) { setUrl(app.linkDraft); app.setLinkDraft(""); onLink(app.linkDraft); } /* eslint-disable-next-line */ }, [app.linkDraft]);
  useEffect(() => { setUrl(""); setO({}); setWho(""); }, [key]);
  const opt = (k: string, d: any) => o[k] ?? d;
  const layout = asLayout(opt("layout", creator?.layout ?? "blur"));
  const frame = opt("frame", creator?.frame ?? FULL_FRAME);
  const maxBatch = status.max_batch || 5;
  const languages: any[] = status.languages || [], language = languages.some(l => l.id === o.language) ? o.language : status.language;
  const used = () => A.files.length + A.links.filter(l => l.state !== "bad").length;
  const canGo = () => !A.busy && (A.files.length > 0 || A.links.some(l => l.state === "ok"));
  const target = () => creator?.id || who || "";

  function attach(list: FileList | File[] | null) {
    const max = (status.max_upload_mb || 2048) * 1024 * 1024;
    let full = false;
    for (const f of Array.from(list || [])) {
      if (!(f.type.startsWith("video/") || VIDEO_EXT.test(f.name))) { app.say(`${f.name} is not a video file.`, "bad"); continue; }
      if (f.size > max) { app.say(`${f.name} is over the ${status.max_upload_mb} MB limit.`, "bad"); continue; }
      if (A.files.some(x => x.file.name === f.name && x.file.size === f.size)) continue;
      if (used() >= maxBatch) { full = true; continue; }
      A.files.push({id: newId(), file: f, src: URL.createObjectURL(f), dur: 0, state: "ready", pct: 0, err: ""});
    }
    if (full) app.say(`You can send up to ${maxBatch} videos at a time. Start these, then add more.`, "bad");
    redraw();
  }
  // drag a file anywhere on the page
  useEffect(() => {
    const files = (e: DragEvent) => !!e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
    const dv = (e: DragEvent) => { if (!files(e)) return; e.preventDefault(); setOver(true); };
    const dl = (e: DragEvent) => { if (!e.relatedTarget) setOver(false); };   // leaving the window, not just crossing from one element to the next
    const dr = (e: DragEvent) => { if (!files(e)) return; e.preventDefault(); setOver(false); attach(e.dataTransfer?.files || null); };
    document.addEventListener("dragover", dv); document.addEventListener("dragleave", dl); document.addEventListener("drop", dr);
    return () => { document.removeEventListener("dragover", dv); document.removeEventListener("dragleave", dl); document.removeEventListener("drop", dr); };
    // eslint-disable-next-line
  }, [key]);

  function takeLink(u: string) {
    if (A.links.some(l => l.url === u && l.state !== "bad")) { A.note = null; setUrl(""); return redraw(); }
    if (used() >= maxBatch) { A.note = `You can send up to ${maxBatch} videos at a time. Remove one first.`; return redraw(); }
    const l: LinkItem = {id: newId(), url: u, state: "wait"};
    A.links.push(l); A.note = null; setUrl(""); redraw();
    lookUp(u).then(info => { l.state = "ok"; l.info = info; }, e => { l.state = "bad"; l.msg = e.message; }).then(() => {
      redraw();
      if (A.queued && !A.links.some(x => x.state === "wait")) {
        A.queued = false;
        if (canGo()) makeClips(); else { redraw(); app.say("That link couldn't be used. The reason is shown on it.", "bad"); }
      }
    });
  }
  function onLink(v: string) {
    clearTimeout(timer.current);
    const u = tidy(v);
    if (!u) { A.note = null; return redraw(); }
    if (isChannel(u)) { A.note = "That's a channel, not a video. To clip their live streams, add them as a creator and press Start recording."; return redraw(); }
    if (!looksLink(u)) { A.note = u.length > 10 ? "Paste a full YouTube, Twitch or Kick video link." : null; return redraw(); }
    A.note = null; redraw();
    if (fullLink(u)) return takeLink(u);
    timer.current = setTimeout(() => takeLink(u), 900);   // other link shapes: take it once typing stops
  }
  const jobOptions = () => {
    const r: any = {max_clips: opt("max", creator?.max_clips ?? 6), min_len: opt("min", creator?.min_len ?? 15), max_len: opt("maxlen", creator?.max_len ?? 60),
      captions: opt("captions", creator?.captions !== false), style: opt("style", creator?.style ?? "bounce"), layout, quality: opt("quality", 720)};
    if (layout === "custom") r.frame = frame;
    if (language) r.language = language;
    if (o.from != null) r.range_start = o.from * 60;
    if (o.to != null) r.range_end = o.to * 60;
    return r;
  };
  async function makeClips() {
    if (A.busy) return;
    const typed = tidy(url);
    if (typed && looksLink(typed) && !isChannel(typed)) { clearTimeout(timer.current); takeLink(typed); }
    if (A.links.some(l => l.state === "wait") || (typed && looksLink(typed) && !isChannel(typed))) {   // still looking a link up: start as soon as it is found
      A.queued = true; redraw(); app.say("Finding the video first. Clipping starts as soon as it's found."); return;
    }
    if (!canGo()) { app.say(A.note || "Paste a YouTube, Twitch or Kick video link, or add a video file first.", "bad"); return; }
    A.busy = true; redraw();
    let started = 0, failed = 0;
    const w = target(), options = jobOptions();
    for (const l of A.links.filter(x => x.state === "ok")) {
      l.sending = true; redraw();
      try { await send("/api/jobs", {url: l.url, options, creator: w}); l.state = "done"; started++; } catch (e: any) { l.state = "bad"; l.msg = e.message; failed++; }
      l.sending = false; redraw();
    }
    for (const f of A.files) {
      f.state = "up"; f.pct = 0; redraw();
      try { await sendFile(f, w, options, status, redraw); f.state = "done"; started++; } catch (e: any) { f.state = "error"; f.err = e.message; failed++; }
      redraw();
    }
    A.links = A.links.filter(l => l.state !== "done");
    A.files = A.files.filter(f => { if (f.state === "done") { URL.revokeObjectURL(f.src); return false; } return true; });
    A.busy = false; redraw();
    if (started) {
      app.say(`${started === 1 ? "Your video is" : started + " videos are"} being clipped now.`, "ok");
      if (!failed && route.view === "overview") app.go(w ? "c:" + w : "library"); else app.tick();
    } else if (failed) app.say("Nothing was started. The reason is shown on the video.", "bad");
  }
  const ready = A.files.length + A.links.filter(l => l.state === "ok").length;
  const rm = (kind: string, id: string) => {
    if (A.busy) return;
    if (kind === "link") A.links = A.links.filter(l => l.id !== id);
    else { const i = A.files.findIndex(f => f.id === id); if (i >= 0) { URL.revokeObjectURL(A.files[i].src); A.files.splice(i, 1); } }
    if (!A.links.some(l => l.state === "wait")) A.queued = false;
    redraw();
  };
  const styles = Object.entries(status.styles || {}), layouts = Object.entries(status.layouts || {});
  const captions = opt("captions", creator?.captions !== false);

  const row = (id: string, kind: string, thumb: React.ReactNode, len: string, title: string, sub: React.ReactNode, side: React.ReactNode, pct?: number) => (
    <div className="att-row" key={id}>
      <span className="att-th">{thumb}{len ? <b>{len}</b> : null}</span>
      <span className="att-tx"><b title={title}>{title}</b><span>{sub}</span></span>
      {side}
      {!A.busy && <button type="button" className="att-x" aria-label={`Remove ${title}`} onClick={() => rm(kind, id)}><Ic n="x" size={14} /></button>}
      {pct != null && <i className="att-bar" style={{width: pct + "%"}} />}
    </div>);

  return (
    <form className={`composer ${hero ? "big" : ""} ${over ? "over" : ""}`} onSubmit={e => { e.preventDefault(); makeClips(); }}>
      <input ref={fileRef} type="file" accept="video/*" multiple hidden onChange={e => { attach(e.target.files); e.target.value = ""; }} />
      <TextInput label="Video link" isLabelHidden size="lg" startIcon={<Ic n="link" />} value={url} hasClear
        placeholder={A.links.length || A.files.length ? "Paste another link" : "Paste a YouTube, Twitch or Kick video link"}
        onChange={v => { setUrl(v); onLink(v); }} onEnter={() => { const u = tidy(url); if (u && looksLink(u)) { clearTimeout(timer.current); takeLink(u); } }} />
      {(A.note || A.links.length > 0 || A.files.length > 0) && (
        <VStack gap={2} className="att">
          {A.note && <div className="att-row bad"><Ic n="warn" /><span>{A.note}</span></div>}
          {A.links.map(l => l.state === "wait"
            ? <div className="att-row" key={l.id}><Skeleton width={96} height={54} /><VStack gap={1}><Skeleton width={180} height={14} /><Skeleton width={90} height={12} /></VStack><button type="button" className="att-x" aria-label="Remove link" onClick={() => rm("link", l.id)}><Ic n="x" size={14} /></button></div>
            : l.state === "bad"
            ? <div className="att-row bad" key={l.id}><Ic n="warn" /><span><b>{l.url}</b> {l.msg}</span>{!A.busy && <button type="button" className="att-x" aria-label="Remove link" onClick={() => rm("link", l.id)}><Ic n="x" size={14} /></button>}</div>
            : row(l.id, "link", l.info.thumb ? <img src={l.info.thumb} alt="" /> : null, l.info.duration && !l.info.is_live ? fmtLen(l.info.duration) : "", l.info.title, l.info.uploader || "Video link",
                <Text size="sm" color="secondary">{l.sending ? "Sending" : l.info.is_live ? "Live now" : "Ready"}</Text>))}
          {A.files.map(f => row(f.id, "file", <video src={f.src + "#t=1"} muted preload="metadata" playsInline onLoadedMetadata={e => { if (!f.dur) { f.dur = (e.target as HTMLVideoElement).duration; redraw(); } }} />, f.dur ? fmtLen(f.dur) : "", f.file.name,
            f.state === "error" ? f.err : fmtSize(f.file.size) + " · uploaded file", f.state === "up" ? <Text size="sm" color="secondary">{f.pct < 100 ? f.pct + "%" : "Starting"}</Text> : f.state === "error" ? null : <Text size="sm" color="secondary">Ready</Text>, f.state === "up" ? f.pct : undefined))}
          {used() > 0 && !A.busy && used() < maxBatch && <Button label={`Add another video · ${used()} of ${maxBatch}`} variant="ghost" size="sm" icon={<Ic n="plus" />} onClick={() => fileRef.current?.click()} />}
        </VStack>
      )}
      <HStack gap={2} align="center" wrap="wrap" className="composer-bar">
        <Button label="Add video file" icon={<Ic n="up" />} onClick={() => fileRef.current?.click()} />
        {!creator && creators.length > 0 && (
          <Selector label="Creator" isLabelHidden variant="secondary" value={who || "none"} startIcon={<Ic n="user" />}
            options={[{value: "none", label: "For: no creator"}, ...creators.map(c => ({value: c.id, label: "For: " + c.name}))]} onChange={v => setWho(!v || v === "none" ? "" : v)} width={170} />
        )}
        {languages.length > 0 && <Selector label="Language spoken in the video" isLabelHidden variant="secondary" value={language} startIcon={<Ic n="chat" />}
          options={languages.map(l => ({value: l.id, label: `Speech: ${l.label}`}))} onChange={v => setO({...o, language: v})} width={200} />}
        <Button label={open ? "Hide clip settings" : "Clip settings"} icon={<Ic n="sliders" />} variant={open ? "primary" : "secondary"} onClick={() => setOpen(!open)} />
        <span className="composer-go">
        <Text color="secondary" size="sm" className="hint">or drop a video file here</Text>
        <Button type="submit" label={A.busy ? "Sending…" : A.queued ? "Finding video…" : `Make clips${ready > 1 ? ` (${ready})` : ""}`} variant="primary" icon={<Ic n={A.busy ? "up" : A.queued ? "clock" : "scissors"} />} isLoading={A.busy || A.queued} />
        </span>
      </HStack>
      {languages.some(l => l.id === language && !l.ready) && <Text color="secondary" size="sm">This language needs a one-time download first. It starts with your video, or get it now in Settings, Speech.</Text>}
      {language === "eleven" && <Text color="secondary" size="sm">The sound of this video is sent to ElevenLabs to be written down, and your ElevenLabs account pays for it.</Text>}
      {open && (
        <VStack gap={4} padding={4} className="opts">
          <Text weight="semibold">How many, and how long</Text>
          <HStack gap={4} wrap="wrap">
            <NumberInput label="How many clips" value={opt("max", creator?.max_clips ?? 6)} min={1} max={20} step={1} onChange={v => setO({...o, max: v})} />
            <NumberInput label="Shortest (seconds)" value={opt("min", creator?.min_len ?? 15)} min={5} max={120} step={5} onChange={v => setO({...o, min: v})} />
            <NumberInput label="Longest (seconds)" value={opt("maxlen", creator?.max_len ?? 60)} min={10} max={180} step={5} onChange={v => setO({...o, maxlen: v})} />
          </HStack>
          <Text weight="semibold">How the clips look</Text>
          <div className="cap-row">
          <HStack gap={4} wrap="wrap" align="end">
            <Switch label="Add captions" value={captions} onChange={v => setO({...o, captions: v})} />
            <Selector label="Caption style" value={opt("style", creator?.style ?? "bounce")} isDisabled={!captions} options={styles.map(([k, v]) => ({value: k, label: String(v)}))} onChange={v => setO({...o, style: v})} width={200} />
            <Selector label="Picture layout" value={layout} options={layouts.map(([k, v]) => ({value: k, label: LAYOUT_SHORT[k] || String(v), description: String(v)}))} onChange={v => setO({...o, layout: v})} width={230} />
          </HStack>
            {layout === "custom"
              ? <FrameEditor value={frame} captions={captions} onChange={v => setO((x: any) => ({...x, frame: v}))} />
              : <CaptionPreview style={opt("style", creator?.style ?? "bounce")} on={captions} />}
          </div>
          <Text weight="semibold">Quality, and which part of the video</Text>
          <HStack gap={4} wrap="wrap" align="end">
            <VStack gap={1}><Text size="sm" weight="medium">Video quality</Text>
              <SegmentedControl label="Video quality" value={String(opt("quality", 720))} onChange={v => setO({...o, quality: Number(v)})}>
                <SegmentedControlItem value="720" label="720p · Fast" /><SegmentedControlItem value="1080" label="1080p · Sharper, about 2x slower" />
              </SegmentedControl></VStack>
            <NumberInput label="Start at minute" value={o.from ?? null} min={0} placeholder="the beginning" onChange={v => setO({...o, from: v})} />
            <NumberInput label="Stop at minute" value={o.to ?? null} min={0} placeholder="the end" onChange={v => setO({...o, to: v})} />
          </HStack>
        </VStack>
      )}
    </form>
  );
}
