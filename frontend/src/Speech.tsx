/* Settings, Speech: which languages RONB Clips understands. English and Nepali are built in; any other language
   works with a speech model people add themselves. */
import {useEffect, useRef, useState} from "react";
import {Badge} from "@astryxdesign/core/Badge";
import {Banner} from "@astryxdesign/core/Banner";
import {Button} from "@astryxdesign/core/Button";
import {Card} from "@astryxdesign/core/Card";
import {Heading} from "@astryxdesign/core/Heading";
import {HStack} from "@astryxdesign/core/HStack";
import {ProgressBar} from "@astryxdesign/core/ProgressBar";
import {Selector} from "@astryxdesign/core/Selector";
import {Text} from "@astryxdesign/core/Text";
import {TextInput} from "@astryxdesign/core/TextInput";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp, send, api} from "./store";
import {Ic} from "./Ic";
import {Command} from "./Command";
import {GraphicsDownload} from "./GraphicsDownload";

export function SpeechTab() {
  const app = useApp();
  const [s, setS] = useState<any>(null), [lang, setLang] = useState("hi"), [source, setSource] = useState(""), [elKey, setElKey] = useState("");
  const was = useRef("");
  const take = (d: any) => {
    setS(d);
    const now = d.choices.map((c: any) => c.id + c.ready).join();       // a language was added, finished or removed:
    if (was.current && was.current !== now) app.refreshStatus();        // the "add a video" box should know
    was.current = now;
  };
  useEffect(() => { api("/api/speech").then(take).catch(e => app.say(e.message, "bad")); /* eslint-disable-next-line */ }, []);
  const busy = !!s && [s.builtin, ...s.models].some((m: any) => m.doing);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => api("/api/speech").then(take).catch(() => {}), 1500);
    return () => clearInterval(t);
    // eslint-disable-next-line
  }, [busy]);
  if (!s) return <Text color="secondary">Loading…</Text>;
  const tryIt = async (what: () => Promise<any>, good = "") => { try { const d = await what(); if (d?.choices) take(d); if (good) app.say(good, "ok"); return true; } catch (e: any) { app.say(e.message, "bad"); return false; } };
  const saveEl = async () => { if (await tryIt(() => send("/api/speech/elevenlabs", {key: elKey}, "PUT"), "ElevenLabs is ready. Pick it next to Add video file.")) setElKey(""); };
  const at = (m: any, what = "") => `/api/speech/models/${m.id}${what}`;
  const el = s.eleven || {};

  const row = (m: any, title: string, about: string, own: boolean) => (
    <VStack gap={2} key={m.id}>
      <HStack gap={3} align="center" justify="between" wrap="wrap">
        <VStack gap={0}><HStack gap={2} align="center"><Text weight="semibold">{title}</Text>{m.ready ? <Badge variant="success" label="Ready" /> : m.doing ? <Badge variant="info" label="Downloading" /> : <Badge variant="neutral" label="Not downloaded" />}</HStack><Text color="secondary" size="sm">{about}</Text></VStack>
        <HStack gap={2}>
          {m.doing ? <Button label="Stop" size="sm" clickAction={async () => { await tryIt(() => send(at(m, "/stop"))); }} />
            : !m.ready && m.gb > 0 && <Button label={m.error ? "Try again" : `Download (${m.gb} GB)`} size="sm" variant="primary" clickAction={async () => { await tryIt(() => send(at(m, "/download"))); }} />}
          {!m.doing && (own || m.ready) && <Button label={own ? "Remove" : "Delete download"} size="sm" variant="ghost" clickAction={async () => {
            if (await app.confirm(`Remove ${title}?`, m.gb ? "Its download is deleted from this computer. You can download it again later." : "Your folder stays where it is. RONB Clips only forgets it.", "Remove", true)) await tryIt(() => api(at(m), {method: "DELETE"}), "Removed");
          }} />}
        </HStack>
      </HStack>
      {m.doing && <VStack gap={1}><ProgressBar label={`Downloading ${title}`} isLabelHidden value={m.percent} /><Text color="secondary" size="sm">{m.percent}%. You can leave this page.</Text></VStack>}
      {m.error && !m.doing && <Banner status="error" title={m.error} />}
    </VStack>);

  return (
    <VStack gap={4}>
      <Card padding={5}><VStack gap={4}>
        <VStack gap={1}><Heading level={2}>Speech</Heading><Text color="secondary">RONB Clips writes down what is said in a video, on this computer: the sound never leaves it, unless you choose ElevenLabs below. English and Nepali are built in, including English words mixed into Nepali.</Text></VStack>
        <div className="fields"><Selector label="Your videos are usually in" description="You can change it for each video when you add it." value={s.default} options={s.choices.map((c: any) => ({value: c.id, label: c.label}))} onChange={v => { tryIt(() => send("/api/speech", {default: v}, "PUT"), "Saved").then(ok => ok && app.refreshStatus()); }} /></div>
        <GraphicsDownload onReady={() => { api("/api/speech").then(take).catch(() => {}); }} />
        <VStack gap={4}>
          {row(s.builtin, "Videos and uploads", s.card ? "English and Nepali, accurate. On your graphics card, a 10 minute video takes about 2 minutes in English and 3 in Nepali." : "English and Nepali, accurate. A 10 minute video takes about 7 minutes in English and 20 in Nepali.", false)}
          <VStack gap={0}><HStack gap={2} align="center"><Text weight="semibold">Live streams</Text><Badge variant="success" label="Built in" /></HStack><Text color="secondary" size="sm">A smaller model that is fast enough to keep up. English only.</Text></VStack>
        </VStack>
        <Text color="secondary" size="sm">Videos and uploads use the NepTrans v4 model by DontHash (Apache 2.0 licence).</Text>
      </VStack></Card>

      <Card padding={5}><VStack gap={4}>
        <VStack gap={1}>
          <HStack gap={2} align="center"><Heading level={2}>ElevenLabs</Heading>{el.ready ? <Badge variant="success" label="Ready" /> : <Badge variant="neutral" label="Not set up" />}</HStack>
          <Text color="secondary">Write videos in about 90 languages, with nothing to download. The sound of a video is sent to ElevenLabs, and your ElevenLabs account pays for it. It is only used for videos where you pick <b>Any language · ElevenLabs</b> next to Add video file.</Text>
        </VStack>
        {el.ready
          ? <HStack gap={3} align="center" wrap="wrap"><Text size="sm" color="secondary">{el.from_env ? "The key comes from the .env file." : `Key saved${el.hint ? `, ending ${el.hint}` : ""}.`}</Text>
              {!el.from_env && <Button label="Remove key" size="sm" variant="ghost" clickAction={async () => {
                if (await app.confirm("Remove the ElevenLabs key?", "It is deleted from this computer. Videos can no longer be written with ElevenLabs until you add a key again.", "Remove", true)) await tryIt(() => send("/api/speech/elevenlabs", {}, "DELETE"), "Key removed");
              }} />}</HStack>
          : <VStack gap={2}>
              <HStack gap={2} align="end" wrap="wrap">
                <TextInput label="ElevenLabs key" type="password" value={elKey} onChange={setElKey} placeholder="Paste your key" onEnter={saveEl} width={320} />
                <Button label="Save key" variant="primary" isDisabled={!elKey.trim()} clickAction={saveEl} />
              </HStack>
              <Text color="secondary" size="sm">Make a key at <a className="inline-link" href="https://elevenlabs.io/app/settings/api-keys" target="_blank" rel="noopener">elevenlabs.io</a> under Developers, API keys. It only needs the speech to text permission.</Text>
            </VStack>}
      </VStack></Card>

      <Card padding={5}><VStack gap={4}>
        <VStack gap={1}><Heading level={2}>Other languages</Heading><Text color="secondary">Add a speech model of your own. It is downloaded once, then its language shows up when you add a video.</Text></VStack>
        {s.models.map((m: any) => row(m, `${m.language} · ${m.name}`, m.source, true))}
        <div className="fields">
          <Selector label="Language" value={lang} options={s.languages.map((l: any) => ({value: l.id, label: l.label}))} onChange={v => setLang(v)} />
          <TextInput label="Model" description="Its name on Hugging Face, or the full path of a folder on this computer." placeholder="owner/model-name" value={source} onChange={setSource} />
        </div>
        <VStack gap={1}><Text size="sm" weight="medium">These work for every language in the list:</Text>
          <HStack gap={2} wrap="wrap">{s.suggested.map((x: any) => <Button key={x.repo} size="sm" variant={source === x.repo ? "primary" : "secondary"} label={`${x.label} · ${x.gb} GB`} tooltip={x.about} onClick={() => setSource(x.repo)} />)}</HStack></VStack>
        <div><Button label="Add" variant="primary" icon={<Ic n="plus" />} isDisabled={!source.trim()} clickAction={async () => { if (await tryIt(() => send("/api/speech/models", {lang, source}), "Added")) setSource(""); }} /></div>
        <details className="howto"><summary>How to choose a model</summary>
          <ol className="steps-list">
            <li>Choose the language spoken in your videos.</li>
            <li>Not sure which model? Press <b>Large turbo</b> if your computer has 8 GB of memory or more, and <b>Small</b> if it is slow.</li>
            <li>Want one made for your language? <a className="inline-link" href="https://huggingface.co/models?search=faster-whisper" target="_blank" rel="noopener">Search Hugging Face</a> for “faster-whisper” and the language, and copy the name at the top of its page, like <b>owner/model-name</b>.</li>
            <li>Paste the name and press <b>Add</b>. When the download is done, choose the language when you add a video.</li>
          </ol>
          <VStack gap={2}><Text color="secondary" size="sm">It has to be a Whisper model in the faster-whisper (CTranslate2) format. Any other Whisper model can be turned into one. Run these two lines in a terminal, then paste the path of the new folder above:</Text>
            <Command text="pip install ctranslate2 transformers[torch]" />
            <Command text="ct2-transformers-converter --model owner/model-name --output_dir my-model --quantization int8" /></VStack>
        </details>
        <Text color="secondary" size="sm">Hindi and Urdu captions are written in Roman letters. Captions in other languages are translated into English by your AI service.</Text>
      </VStack></Card>
    </VStack>
  );
}
