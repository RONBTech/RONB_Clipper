import {useState} from "react";
import {Badge} from "@astryxdesign/core/Badge";
import {Button} from "@astryxdesign/core/Button";
import {HStack} from "@astryxdesign/core/HStack";
import {Selector} from "@astryxdesign/core/Selector";
import {Text} from "@astryxdesign/core/Text";
import {TextInput} from "@astryxdesign/core/TextInput";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp, send, taskResult} from "./store";
import {Command} from "./Command";

/* One AI key: add a new one, or change one saved before. Used under Settings, and by the editor when
   Show Potential Clips needs a key. `info` is the answer of /api/ai. */
export function AiKeyForm({info, entry, onDone, onCancel}: {info: any; entry?: any; onDone: () => void; onCancel?: () => void}) {
  const app = useApp();
  const [prov, setProv] = useState<string>(entry?.provider || "gemini");
  const [name, setName] = useState<string>(entry?.name && entry.name !== entry.label ? entry.name : "");
  const [key, setKey] = useState("");
  const [base, setBase] = useState<string>(entry?.base_url || "");
  const [model, setModel] = useState<string>(entry ? (entry.models || []).join(", ") : info.providers.find((p: any) => p.id === "gemini")?.example || "");
  const [found, setFound] = useState<string[]>([]);
  const pv = info.providers.find((x: any) => x.id === prov);
  const id = entry?.id || "new";

  const save = async () => {
    try {
      await send("/api/ai", {provider: prov, models: model, base_url: base, key: prov === "ollama" ? "" : key, name, id}, "PUT");
    } catch (e: any) { return app.say(e.message, "bad"); }
    try { await taskResult(await send("/api/ai/test")); app.say("Saved, and the AI answered. All good.", "ok"); }
    catch (e: any) { app.say(`Saved, but the AI did not answer: ${e.message}`, "bad"); }
    app.refreshStatus();
    onDone();
  };

  return (
    <VStack gap={3}>
      {prov === "ollama" && <VStack gap={2}><Text weight="semibold">A model on your own computer, free and private</Text>
        <ol className="steps-list"><li>Install Ollama from <a className="inline-link" href="https://ollama.com/download" target="_blank" rel="noopener">ollama.com</a>.</li><li>Run the line below in a terminal. It downloads a model (about 3 GB) that also reads Nepali.</li><li>Press <b>Find models</b>, choose it, then <b>Save and test</b>.</li></ol>
        <Command text="ollama pull gemma3:4b" />
        <Text color="secondary" size="sm">It needs about 8 GB of memory and is slower than an online service. A bigger model chooses better clips.</Text></VStack>}
      {prov === "custom" && <VStack gap={2}><Text weight="semibold">Any service that speaks like OpenAI</Text>
        <ol className="steps-list"><li>Find your service's address (its “base URL”). LM Studio on this computer: http://127.0.0.1:1234/v1</li><li>Paste the address, and its key if it has one.</li><li>Press <b>Find models</b>, choose one, then <b>Save and test</b>.</li></ol></VStack>}
      {pv?.key_url && prov !== "ollama" && <Text color="secondary" size="sm">Get a key at <a className="inline-link" href={pv.key_url} target="_blank" rel="noopener">{pv.key_url.replace("https://", "")}</a></Text>}
      <div className="fields">
        <Selector label="AI service" value={prov} options={info.providers.map((x: any) => ({value: x.id, label: x.label}))}
          onChange={v => { setProv(v); setFound([]); const same = v === entry?.provider; setBase(same ? entry.base_url || "" : ""); setModel(same ? (entry.models || []).join(", ") : info.providers.find((p: any) => p.id === v)?.example || ""); }} />
        {prov !== "ollama" && <TextInput label="Key" description={prov === "custom" ? "Leave it empty if your service doesn't need one." : undefined} type="password" value={key} onChange={setKey} placeholder={entry?.has_key && entry.provider === prov ? "Saved. Paste a new one to replace it" : ""} autoComplete="off" />}
        {(prov === "custom" || prov === "ollama" || base) && <TextInput label="Address" description={prov === "custom" ? "Where the service answers. It usually ends in /v1." : "Leave it empty for the usual one."} placeholder={prov === "custom" ? "http://127.0.0.1:1234/v1" : pv?.address} value={base} onChange={setBase} />}
        <VStack gap={1}><TextInput label="Model" description="A fast, inexpensive model is the right choice. Add a second one after a comma to fall back on." value={model} onChange={setModel} />
          <div><Button label="Find models" size="sm" clickAction={async () => { try { const r = await taskResult(await send("/api/ai/models", {provider: prov, base_url: base, key, id})); setFound(r.models || []); app.say(`Found ${(r.models || []).length} models`, "ok"); } catch (e: any) { app.say(e.message, "bad"); } }} /></div>
          {found.length > 0 && <HStack gap={1} wrap="wrap">{found.slice(0, 24).map(m => <Button key={m} label={m} size="sm" variant="ghost" onClick={() => setModel(m)} />)}</HStack>}
        </VStack>
        <TextInput label="Name (optional)" description="To tell your keys apart, for example “Work Gemini”." value={name} onChange={setName} />
      </div>
      <HStack gap={2}><Button label="Save and test" variant="primary" clickAction={save} />{onCancel && <Button label="Cancel" variant="ghost" onClick={onCancel} />}</HStack>
    </VStack>
  );
}

/* Everyone who can be the AI: Claude Code and Codex on this computer (no key, their own plan), then every saved key,
   with one click to switch to another. */
export function SavedKeys({info, onChange, onEdit}: {info: any; onChange: (next: any) => void; onEdit?: (entry: any) => void}) {
  const app = useApp();
  const act = async (run: () => Promise<any>) => {
    try { onChange(await run()); app.refreshStatus(); } catch (e: any) { app.say(e.message, "bad"); }
  };
  return (
    <VStack gap={2}>
      {(info.programs || []).map((p: any) => (
        <div key={p.id} className={`key-row ${p.id === info.active ? "on" : ""}`}>
          <VStack gap={0}><Text weight="semibold">{p.name}</Text><Text size="sm" color="secondary">No key needed: it uses the plan you are signed in to</Text></VStack>
          <span className="grow" />
          {p.models.length > 1 && <Selector label={`${p.name} model`} isLabelHidden size="sm" value={p.model} options={p.models.map((m: any) => ({value: m.id, label: m.name}))} changeAction={(v: string) => act(() => send("/api/ai/use", {id: p.id, model: v}))} />}
          {p.id === info.active ? <Badge variant="success" label="In use" />
            : <Button label="Use this" size="sm" clickAction={() => act(() => send("/api/ai/use", {id: p.id, model: p.model}))} />}
          {onEdit && p.id === info.active && !info.saved.length && <Button label="Stop using" size="sm" variant="ghost" clickAction={async () => {
            if (!await app.confirm(`Stop using ${p.name}?`, "Without an AI, clips are picked by loudness and get no titles.", "Stop using", true)) return;
            await act(() => send(`/api/ai/${p.id}`, {}, "DELETE"));
          }} />}
        </div>
      ))}
      {info.saved.map((e: any) => (
        <div key={e.id} className={`key-row ${e.id === info.active ? "on" : ""}`}>
          <VStack gap={0}><Text weight="semibold">{e.name}</Text><Text size="sm" color="secondary">{e.label} · {e.models[0]}{e.key_hint ? ` · key ending ${e.key_hint}` : ""}</Text></VStack>
          <span className="grow" />
          {e.id === info.active ? <Badge variant="success" label="In use" />
            : <Button label="Use this" size="sm" clickAction={() => act(() => send("/api/ai/use", {id: e.id}))} />}
          {onEdit && <Button label="Edit" size="sm" variant="ghost" onClick={() => onEdit(e)} />}
          {onEdit && <Button label="Remove" size="sm" variant="ghost" clickAction={async () => {
            if (!await app.confirm(`Remove ${e.name}?`, "Its key is deleted from this computer.", "Remove", true)) return;
            await act(() => send(`/api/ai/${encodeURIComponent(e.id)}`, {}, "DELETE"));
          }} />}
        </div>
      ))}
    </VStack>
  );
}
