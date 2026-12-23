import {useEffect, useState} from "react";
import {Badge} from "@astryxdesign/core/Badge";
import {Banner} from "@astryxdesign/core/Banner";
import {Button} from "@astryxdesign/core/Button";
import {Card} from "@astryxdesign/core/Card";
import {Heading} from "@astryxdesign/core/Heading";
import {HStack} from "@astryxdesign/core/HStack";
import {Selector} from "@astryxdesign/core/Selector";
import {Switch} from "@astryxdesign/core/Switch";
import {Tab, TabList} from "@astryxdesign/core/TabList";
import {Text} from "@astryxdesign/core/Text";
import {TextInput} from "@astryxdesign/core/TextInput";
import {VStack} from "@astryxdesign/core/VStack";
import {ProgressBar} from "@astryxdesign/core/ProgressBar";
import {Code} from "@astryxdesign/core/Code";
import {useApp, send, api, taskResult} from "./store";
import {Ic} from "./Ic";
import {SpeechTab} from "./Speech";
import {AssistantsTab} from "./Assistants";
import {AiKeyForm, SavedKeys} from "./AiKeys";

const gb = (n: number) => `${Number(n).toLocaleString(undefined, {maximumFractionDigits: 1})} GB`;

function AiTab() {
  const app = useApp();
  const [k, setK] = useState<any>(null);
  const [form, setForm] = useState<any>(null);          // null closed, {} a new key, or the saved one being changed
  const load = () => api("/api/ai").then(d => { setK(d); setForm(d.saved.length || d.ready || d.programs.length ? null : {}); }).catch(e => app.say(e.message, "bad"));
  useEffect(() => { load(); /* eslint-disable-next-line */ }, []);
  if (!k) return <Text color="secondary">Loading…</Text>;
  const test = async () => { try { await taskResult(await send("/api/ai/test")); app.say("The AI answered. All good.", "ok"); } catch (e: any) { app.say(`The AI did not answer: ${e.message}`, "bad"); } app.refreshStatus(); };
  return (
    <Card padding={5}><VStack gap={4}>
      <VStack gap={1}><Heading level={2}>AI</Heading><Text color="secondary">The AI picks the moments worth clipping and writes titles and captions. Use Claude Code or Codex if you have them on this computer (no key needed), or add a key from another service. What is said in your videos is sent to the one you choose.</Text></VStack>
      <HStack gap={2} align="center">{k.ready ? <Badge variant="success" label="Ready" /> : <Badge variant="warning" label="Not set up" />}<Text color="secondary" size="sm">{k.ready ? `${k.label} · ${k.programs.find((p: any) => p.id === k.active)?.models.find((m: any) => m.id === k.models[0])?.name || k.models[0] || ""}` : k.programs.length ? "Press Use this, or add a key." : "Choose a service, paste your key and press Save and test."}</Text></HStack>
      {(k.saved.length > 0 || k.programs.length > 0) && <SavedKeys info={k} onChange={setK} onEdit={setForm} />}
      {form ? <AiKeyForm key={form.id || "new"} info={k} entry={form.id ? form : undefined} onDone={load} onCancel={k.saved.length || k.programs.length ? () => setForm(null) : undefined} />
        : <HStack gap={2}><Button label={k.saved.length ? "Add another key" : "Add an AI key"} onClick={() => setForm({})} />{k.ready && <Button label="Test again" clickAction={test} />}</HStack>}
    </VStack></Card>
  );
}

function StorageTab() {
  const app = useApp();
  const [s, setS] = useState<any>(null), [open, setOpen] = useState(false), [path, setPath] = useState(""), [move, setMove] = useState(true);
  const load = () => api("/api/storage").then(setS).catch(e => app.say(e.message, "bad"));
  useEffect(() => { load(); /* eslint-disable-next-line */ }, []);
  if (!s) return <Text color="secondary">Loading…</Text>;
  const used = s.total_gb ? Math.min(100, Math.max(1, 100 * (s.total_gb - s.free_gb) / s.total_gb)) : 0;
  return (
    <Card padding={5}><VStack gap={4}>
      <VStack gap={1}><Heading level={2}>Storage</Heading><Text color="secondary">Everything RONB Clips keeps is in one folder: your videos, clips, recordings, creators and settings. You can open it, back it up, or move it to a drive with more room.</Text></VStack>
      {s.full && <Banner status="error" title="This drive is almost full, so RONB Clips can't take new videos." description={`${gb(s.free_gb)} free on ${s.drive}; it needs at least ${gb(s.min_free_gb)}. Free up space, or move the folder.`} />}
      {s.pending && <Banner status="info" title={`The folder changes to ${s.pending} the next time RONB Clips starts.`} description="Close RONB Clips and start it again." endContent={<Button label="Undo" size="sm" clickAction={async () => { await send("/api/storage", {cancel: true}, "PUT"); app.say("Kept the current folder", "ok"); load(); }} />} />}
      <HStack gap={2} align="center" wrap="wrap"><Code>{s.path}</Code>{s.local && <Button label="Open folder" icon={<Ic n="folder" />} clickAction={async () => { await send("/api/storage/open"); }} />}</HStack>
      <VStack gap={1}><ProgressBar label="Disk used" isLabelHidden value={Math.round(used)} /><HStack justify="between" wrap="wrap"><Text size="sm">RONB Clips uses <b>{gb(s.used_gb)}</b></Text><Text size="sm" color="secondary">{gb(s.free_gb)} free of {gb(s.total_gb)} on {s.drive}</Text></HStack></VStack>
      {s.fixed ? <Text color="secondary" size="sm">This folder is set with RONBCLIPS_DATA in the .env file. Change it there, or remove that line to choose it here.</Text>
        : open ? <VStack gap={3}>
          <HStack gap={2} align="end"><TextInput label="New folder" placeholder="For example D:\RONB Clips" value={path} onChange={setPath} width="100%" />
            {s.can_pick && <Button label="Choose…" clickAction={async () => { const r = await send("/api/storage/pick"); if (r.path) setPath(r.path); }} />}</HStack>
          <Switch label="Move everything that is in the current folder there too" value={move} onChange={setMove} />
          <Text color="secondary" size="sm">The change happens the next time RONB Clips starts, so nothing is moved while a video is being made.</Text>
          <HStack gap={2}><Button label="Use this folder" variant="primary" clickAction={async () => { try { await send("/api/storage", {path, move}, "PUT"); setOpen(false); app.say("Saved. Restart RONB Clips to switch.", "ok"); load(); } catch (e: any) { app.say(e.message, "bad"); } }} /><Button label="Cancel" variant="ghost" onClick={() => setOpen(false)} /></HStack></VStack>
        : <div><Button label="Change folder" onClick={() => setOpen(true)} /></div>}
    </VStack></Card>
  );
}

const GUIDE: Record<string, [string, string, string[], string]> = {
  youtube: ["https://console.cloud.google.com/apis/credentials", "Google Cloud", ["Create a project and turn on YouTube Data API v3.", "Create an OAuth client ID of type Web application.", "Add the address below under Authorised redirect URIs.", "Paste its Client ID and Client secret here."], "Until Google verifies your app, people see a warning when they connect, and uploads stay private."],
  instagram: ["https://developers.facebook.com/apps", "Meta for Developers", ["Create a Business app and add Instagram (API setup with Instagram login).", "Under Business login settings, add the address below as a redirect URL.", "Paste the Instagram app ID and Instagram app secret here."], "Works with Creator and Business Instagram accounts. Until Meta reviews your app, only accounts you add as testers can connect."],
  tiktok: ["https://developers.tiktok.com/apps", "TikTok for Developers", ["Create an app and add Login Kit and Content Posting API with Direct Post turned on.", "Add the address below as a redirect URI, with the scopes user.info.basic and video.publish.", "Paste the Client key and Client secret here."], "Until TikTok reviews your app, clips are posted as private: only the account owner sees them."],
};
const APPS: [string, string, string][] = [["youtube", "YouTube", "Post clips to your channel as Shorts."], ["instagram", "Instagram", "Post clips as Reels. Needs a Creator or Business account."], ["tiktok", "TikTok", "Post clips straight to your TikTok."]];

function AppsTab() {
  const app = useApp();
  const [setup, setSetup] = useState<any>(null), [open, setOpen] = useState(""), [id, setId] = useState(""), [secret, setSecret] = useState("");
  const load = () => api("/api/apps").then(setSetup).catch(() => setSetup({}));
  useEffect(() => { load(); }, []);
  const ok = app.status.connect || {};
  return (
    <VStack gap={4}>
      <Card padding={5}><VStack gap={1}><Heading level={2}>Connected apps</Heading><Text color="secondary">Connect the accounts RONB Clips posts clips to: press Connect, sign in on the platform's own page, and you're back here. RONB Clips never sees your passwords. Then pick which accounts each creator posts to in their Setup.</Text></VStack></Card>
      {APPS.map(([pf, name, desc]) => {
        const accs = app.accounts.filter(a => (a.platform || a.label || "").toLowerCase().includes(pf)), st = setup?.[pf], g = GUIDE[pf];
        return (
          <Card padding={5} key={pf}><VStack gap={3}>
            <HStack gap={3} align="center" justify="between" wrap="wrap">
              <HStack gap={3} align="center"><span className="applogo"><img src={`/brand/logo-${pf}.png`} alt="" width={44} height={44} /></span><VStack gap={0}><Text weight="semibold">{name}</Text><Text color="secondary" size="sm">{desc}</Text></VStack></HStack>
              <HStack gap={2}>{ok[pf] ? <Button label={accs.length ? "Add another" : "Connect"} variant="primary" icon={<Ic n="plus" />} href={`/oauth/${pf}/start`} /> : <Button label="Set up" variant="primary" icon={<Ic n="cog" />} onClick={() => setOpen(open === pf ? "" : pf)} />}
                {ok[pf] && <Button label={`Change the ${name} app details`} isIconOnly variant="ghost" icon={<Ic n="cog" />} onClick={() => setOpen(open === pf ? "" : pf)} />}</HStack>
            </HStack>
            {accs.map(a => <HStack key={a.id} gap={2} align="center"><Badge variant="success" label="Connected" /><Text weight="semibold">{a.name}</Text><Text color="secondary" size="sm">{a.detail || ""}</Text><span className="grow" />
              <Button label="Disconnect" size="sm" variant="ghost" clickAction={async () => { if (!await app.confirm(`Disconnect ${a.name}?`, "Clips already posted stay where they are. Scheduled posts to this account are cancelled.", "Disconnect", true)) return; await api(`/api/accounts/${encodeURIComponent(a.id)}`, {method: "DELETE"}); app.say("Disconnected", "ok"); app.tick(); }} /></HStack>)}
            {open === pf && st && <VStack gap={3} className="appsetup">
              <Text color="secondary" size="sm">Before you can connect {name}, make your own free app once at <a className="inline-link" href={g[0]} target="_blank" rel="noopener">{g[1]}</a>. It takes about five minutes.</Text>
              <ol className="steps-list">{g[2].map((x, i) => <li key={i}>{x}</li>)}</ol>
              <HStack gap={2} align="center"><Code>{st.redirect}</Code><Button label="Copy" size="sm" icon={<Ic n="copy" />} onClick={() => { navigator.clipboard.writeText(st.redirect); app.say("Copied", "ok"); }} /></HStack>
              {!st.https && pf !== "youtube" && <Banner status="warning" title={`${name} can't be connected from this computer yet.`} description={`${name} only accepts https web addresses, and RONB Clips on your computer does not have one. YouTube works.`} />}
              <div className="fields"><TextInput label={st.id_label} value={id} onChange={setId} placeholder={st.ready ? `Saved: ${st.id_hint}. Paste a new one to replace it` : ""} /><TextInput label={st.secret_label} type="password" value={secret} onChange={setSecret} placeholder={st.ready ? "Saved. Paste a new one to replace it" : ""} /></div>
              <Text color="secondary" size="sm">{g[3]}</Text>
              <HStack gap={2}><Button label="Save" variant="primary" clickAction={async () => { try { await send("/api/apps", {platform: pf, client_id: id, client_secret: secret}, "PUT"); setId(""); setSecret(""); setOpen(""); app.say(`${name} saved. You can connect now.`, "ok"); await app.refreshStatus(); load(); } catch (e: any) { app.say(e.message, "bad"); } }} /><Button label="Close" variant="ghost" onClick={() => setOpen("")} /></HStack>
            </VStack>}
          </VStack></Card>
        );
      })}
    </VStack>
  );
}

export function SettingsPage() {
  const app = useApp();
  const tab = ["ai", "assistants", "speech", "apps", "storage"].includes(app.route.tab || "") ? app.route.tab! : "ai";
  const links = app.status.links || {}, follow = links.socials?.instagram || links.follow;
  return (
    <VStack gap={5} className="settings">
      <TabList value={tab} onChange={t => app.go("settings", t)}>
        <Tab value="ai" label="AI" icon={<Ic n="bolt" />} /><Tab value="assistants" label="Codex & Claude Code" icon={<Ic n="plug" />} /><Tab value="speech" label="Speech" icon={<Ic n="chat" />} /><Tab value="apps" label="Connected apps" icon={<Ic n="link" />} /><Tab value="storage" label="Storage" icon={<Ic n="folder" />} />
      </TabList>
      {tab === "ai" && <AiTab />}{tab === "assistants" && <AssistantsTab />}{tab === "speech" && <SpeechTab />}{tab === "apps" && <AppsTab />}{tab === "storage" && <StorageTab />}
      {(links.repo || follow) && <HStack gap={4} className="about">
        <Text color="secondary" size="sm">RONB Clips is free and open source.</Text>
        {links.repo && <a href={links.repo} target="_blank" rel="noopener"><Ic n="github" size={14} />GitHub</a>}
        {follow && <a href={follow} target="_blank" rel="noopener"><Ic n="instagram" size={14} />Follow us</a>}
      </HStack>}
    </VStack>
  );
}
