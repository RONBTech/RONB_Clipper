import {useEffect, useState} from "react";
import {Dialog, DialogHeader} from "@astryxdesign/core/Dialog";
import {Button} from "@astryxdesign/core/Button";
import {CheckboxInput} from "@astryxdesign/core/CheckboxInput";
import {Heading} from "@astryxdesign/core/Heading";
import {HStack} from "@astryxdesign/core/HStack";
import {NumberInput} from "@astryxdesign/core/NumberInput";
import {Selector} from "@astryxdesign/core/Selector";
import {Switch} from "@astryxdesign/core/Switch";
import {Text} from "@astryxdesign/core/Text";
import {TextInput} from "@astryxdesign/core/TextInput";
import {TextArea} from "@astryxdesign/core/TextArea";
import {VStack} from "@astryxdesign/core/VStack";
import {Badge} from "@astryxdesign/core/Badge";
import {useApp, send, taskResult} from "./store";
import {Ic} from "./Ic";
import {CaptionPreview} from "./CaptionPreview";
import {useActions} from "./actions";
import {PostPills} from "./Jobs";

const opts = (m: Record<string, string>) => Object.entries(m || {}).map(([value, label]) => ({value, label: String(label)}));

/* The clip editor: watch the clip, change what is on it, edit the post text, and send it out. */
export function ClipDialog() {
  const app = useApp(), act = useActions();
  const open = app.clipOpen;
  const j = open ? app.jobOf(open.jid) : null, c = j?.clips.find((x: any) => x.id === open?.cid);
  const [f, setF] = useState<any>(null), [accs, setAccs] = useState<string[]>([]);
  const key = open ? open.jid + open.cid : "";
  useEffect(() => { if (c) { setF({hook: c.hook, captions: c.captions !== false, style: c.style, layout: c.layout, start: c.start, end: c.end, title: c.title, description: c.description, hashtags: (c.hashtags || []).join(" ")}); setAccs([]); } /* eslint-disable-next-line */ }, [key]);
  useEffect(() => { if (open && !c) app.closeClip(); }, [open, c, app]);
  if (!open || !c || !j || !f) return null;
  const m = `/media/${j.id}/`, set = (k: string, v: any) => setF({...f, [k]: v});
  const base = `/api/jobs/${j.id}/clips/${encodeURIComponent(c.id)}`;
  const nums = ["start", "end"];
  const guard = (fn: () => Promise<any>) => async () => { try { await fn(); } catch (e: any) { app.say(e.message, "bad"); } };
  return (
    <Dialog isOpen purpose="form" width={980} onOpenChange={o => { if (!o) app.closeClip(); }}>
      <DialogHeader title="Edit clip" onOpenChange={o => { if (!o) app.closeClip(); }} />
      <div className="editor">
        <div className="stage">
          {c.status === "done" ? <video src={`${m}${c.file}?v=${c.version}`} poster={`${m}${c.cover}?v=${c.version}`} controls autoPlay playsInline />
            : c.status === "error" ? <Text color="secondary">{c.error || "Could not make this clip."}</Text>
            : <Text color="secondary">{c.status === "rendering" ? "Making this clip…" : "Waiting its turn…"}</Text>}
        </div>
        <VStack gap={4} className="panel">
          <VStack gap={1}><HStack gap={2}><Badge variant={c.score >= 80 ? "success" : c.score >= 60 ? "warning" : "neutral"} label={c.judges ? `Words ${c.judges.words}${c.judges.reaction ? ` · Reaction ${c.judges.reaction}` : ""}` : c.score ? `Score ${c.score}` : "Clipped by hand"} /></HStack>{c.reason && <Text color="secondary" size="sm">{c.reason}</Text>}</VStack>
          <Heading level={3}>On the video</Heading>
          <TextInput label="Big text" value={f.hook} onChange={v => set("hook", v)} />
          <Switch label="Generate captions" value={f.captions} onChange={v => set("captions", v)} />
          <div className="cap-row"><div className="fields">
            <Selector label="Caption style" value={f.style} isDisabled={!f.captions} options={opts(app.status.styles)} onChange={v => set("style", v)} />
            <Selector label="Layout" value={f.layout} options={opts(app.status.layouts)} onChange={v => set("layout", v)} />
            {nums.map(k => <NumberInput key={k} label={k === "start" ? "Start (seconds)" : "End (seconds)"} value={f[k]} step={0.5} onChange={v => set(k, v)} />)}
          </div><CaptionPreview style={f.style} on={f.captions} hook={f.hook} /></div>
          <Heading level={3}>Post text</Heading>
          <TextInput label="Title" value={f.title} onChange={v => set("title", v)} />
          <TextArea label="Description" rows={2} value={f.description} onChange={v => set("description", v)} />
          <TextInput label="Hashtags" placeholder="funny gaming clutch" value={f.hashtags} onChange={v => set("hashtags", v)} />
          <HStack gap={2} wrap="wrap">
            <Button label="Write again with AI" icon={<Ic n="bolt" />} clickAction={guard(async () => {
              const t = await taskResult(await send(`${base}/write`));
              setF((x: any) => ({...x, ...(t.title !== undefined ? {title: t.title} : {}), ...(t.description !== undefined ? {description: t.description} : {}), ...(t.hashtags !== undefined ? {hashtags: t.hashtags.join(" ")} : {})}));
              app.say("Fresh post text is ready. Review it before saving.", "ok");
            })} />
            <Button label="Save post text" clickAction={guard(async () => { await send(`${base}/text`, {title: f.title, description: f.description, hashtags: f.hashtags}, "PUT"); app.say("Post text saved", "ok"); await app.tick(); })} />
          </HStack>
          <div><Button label="Save and re-make clip" icon={<Ic n="scissors" />} clickAction={guard(async () => { await send(`${base}/render`, {...f, start: Number(f.start), end: Number(f.end)}); app.say("Re-making the clip…", "ok"); await app.tick(); })} /></div>
          <Heading level={3}>Post it</Heading>
          {Object.keys(c.posts || {}).length > 0 && <HStack gap={1} wrap="wrap"><PostPills c={c} /></HStack>}
          {app.accounts.length ? <>
            <HStack gap={4} wrap="wrap">{app.accounts.map(a => <CheckboxInput key={a.id} label={`${a.label} · ${a.name}`} value={accs.includes(a.id)} onChange={v => setAccs(v ? [...accs, a.id] : accs.filter(x => x !== a.id))} />)}</HStack>
            <HStack gap={2}>
              <Button label="Post now" variant="primary" icon={<Ic n="send" />} clickAction={guard(async () => {
                if (!accs.length) return app.say("Tick the accounts to post to first.", "bad");
                if (!await app.confirm("Post now?", `This clip goes to ${accs.length} account${accs.length > 1 ? "s" : ""} straight away.`, "Post now")) return;
                await send("/api/posts", {job: j.id, clip: c.id, accounts: accs, now: true}); app.say("Posting now", "ok"); await app.tick();
              })} />
              <Button label="Add to queue" clickAction={guard(async () => {
                if (!accs.length) return app.say("Tick the accounts to post to first.", "bad");
                await send("/api/posts", {job: j.id, clip: c.id, accounts: accs, now: false}); app.say("Added to the queue", "ok"); await app.tick();
              })} />
            </HStack></>
            : <Text color="secondary" size="sm">No accounts connected yet. Connect one in Settings.</Text>}
          <HStack gap={2} className="panel-foot">
            {c.status === "done" && <Button label="Download" icon={<Ic n="down" />} href={`${m}${c.file}?download=1`} />}
            <Button label="Copy post text" icon={<Ic n="copy" />} clickAction={() => act.copyPost(c)} />
          </HStack>
        </VStack>
      </div>
    </Dialog>
  );
}
