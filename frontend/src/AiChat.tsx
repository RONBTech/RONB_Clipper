/* The editor's AI chat: say what you want done, choose who does it. */
import {useEffect, useRef, useState} from "react";
import {Button} from "@astryxdesign/core/Button";
import {Selector} from "@astryxdesign/core/Selector";
import {api, send, taskResult} from "./api";
import {E} from "./editorIcons";
import type {Asset, Timeline} from "./editorModel";

type Line = {who: "you" | "ai" | "problem"; text: string; options?: string[]};
type Provider = {id: string; name: string; typed?: boolean; models: {id: string; name: string}[]};

const read = (key: string, fallback: any) => { try { return JSON.parse(localStorage.getItem(key) || "") ?? fallback; } catch { return fallback; } };
const keep = (key: string, value: any) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage is full or off */ } };
const OWN = "__own";
const TRY = [
  "A paper aeroplane flying from bottom left to upper right, leaving a dotted trail",
  "Stack my three videos in one column, then cut to my facecam",
  "Add a quick wipe transition at every cut",
];

export function AiChat({pid, time, job, timeline, onJob, onSaved, onResult, onClose}: {pid: string; time: number; job: {text: string; drawn: string} | null; onJob: () => void; onSaved: () => void; timeline: () => Timeline; onResult: (timeline: Timeline | null, assets: Asset[]) => void; onClose: () => void}) {
  const [providers, setProviders] = useState<Provider[] | null>(null);
  const [who, setWho] = useState<string>(() => read("ai-who", ""));
  const [model, setModel] = useState<string>(() => read("ai-model", ""));
  const [own, setOwn] = useState<boolean>(() => read("ai-own", false));
  const [lines, setLines] = useState<Line[]>(() => read(`ai-chat-${pid}`, []));
  const [drawn, setDrawn] = useState<string>(() => read("ai-drawn", "ask"));
  const [words, setWords] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null), alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  useEffect(() => { alive.current = true; api("/api/editor-ai").then(r => setProviders(r.providers)).catch(() => setProviders([])); }, []);
  useEffect(() => { keep(`ai-chat-${pid}`, lines.slice(-30)); end.current?.scrollIntoView({block: "end"}); }, [lines, pid]);

  const chosen = providers?.find(p => p.id === who) || providers?.[0];
  const listed = !!chosen?.models.some(m => m.id === model);
  const typing = !!chosen?.typed && own;
  const useModel = typing ? model.trim() : listed ? model : chosen?.models[0]?.id || "";

  const ask = async (text: string, how = drawn) => {
    if (!text.trim() || busy || !chosen) return;
    const history = lines.filter(l => l.who !== "problem");
    setLines(l => [...l, {who: "you", text}]);
    setWords("");
    setBusy(true);
    try {
      const r = await taskResult(await send(`/api/editor/${pid}/chat`, {provider: chosen.id, model: useModel, message: text, history, timeline: timeline(), at: time, drawn: how}));
      if (!alive.current) return;
      onResult(r.timeline, r.assets);
      const said = r.ask && r.reply !== r.ask.question ? `${r.reply}\n${r.ask.question}` : r.reply;
      const kept = r.saved?.length ? `\nAdded to your Shapes list: ${r.saved.join(", ")}.` : "";
      if (kept) onSaved();
      setLines(l => [...l, {who: "ai", text: said + kept, ...(r.ask ? {options: r.ask.options} : {})}]);
    } catch (e: any) {
      if (alive.current) setLines(l => [...l, {who: "problem", text: e.message}]);
    }
    if (alive.current) setBusy(false);
  };

  /* "Design an element" in the Shapes panel asks through this chat, as soon as it is free. */
  useEffect(() => {
    if (!job || busy || !chosen) return;
    onJob(); ask(job.text, job.drawn);
    /* eslint-disable-next-line */
  }, [job, busy, chosen]);

  return (
    <aside className="cv-chat" aria-label="AI chat">
      <header><b>AI chat</b>
        {lines.length > 0 && <button type="button" className="cv-chat-clear" disabled={busy} onClick={() => setLines([])}>Clear</button>}
        <button type="button" className="cv-ib" onClick={onClose} aria-label="Close AI chat"><E n="close" size={16} /></button>
      </header>
      {providers && !providers.length && <p className="cv-chat-hint">Nobody to ask yet. Install Claude Code or Codex on this computer, or add an AI key in Settings.</p>}
      {chosen && <div className="cv-chat-who">
        <Selector label="Which AI" value={chosen.id} options={providers!.map(p => ({value: p.id, label: p.name}))} onChange={v => { setWho(v); keep("ai-who", v); setModel(""); setOwn(false); keep("ai-model", ""); keep("ai-own", false); }} />
        <Selector label="Model" value={typing ? OWN : useModel}
          options={[...chosen.models.map(m => ({value: m.id, label: m.name})), ...(chosen.typed ? [{value: OWN, label: "Another model…"}] : [])]}
          onChange={v => { const mine = v === OWN; setOwn(mine); keep("ai-own", mine); setModel(mine ? "" : v); keep("ai-model", mine ? "" : v); }} />
        <Selector label="Drawn things are" value={drawn} options={[{value: "ask", label: "Ask me each time"}, {value: "layers", label: "Layers I can edit"}, {value: "video", label: "One video"}]} onChange={v => { setDrawn(v); keep("ai-drawn", v); }} />
        {typing && <input className="cv-chat-model" aria-label="Model name" placeholder="Type the model's name" value={model} onChange={e => { setModel(e.target.value); keep("ai-model", e.target.value); }} />}
      </div>}
      <div className="cv-chat-lines" aria-live="polite">
        {!lines.length && <div className="cv-chat-hint">
          <p>Tell it what to do with your video. It can add shapes that move, transitions and text, change the speed and arrange videos. Undo takes back anything it does.</p>
          {TRY.map(t => <button key={t} type="button" className="cv-chat-try" onClick={() => setWords(t)}>{t}</button>)}
          <p>What it gets: your request, the timeline and your files' names. Not the videos.</p>
        </div>}
        {lines.map((l, i) => <p key={i} className={`cv-chat-line ${l.who}`}>{l.text}</p>)}
        {!busy && lines[lines.length - 1]?.options && <div className="cv-chat-options">{lines[lines.length - 1].options!.map(o => <button key={o} type="button" onClick={() => ask(o)}>{o}</button>)}</div>}
        {busy && <p className="cv-chat-line ai waiting">Working on it… this can take a minute or two.</p>}
        <div ref={end} />
      </div>
      <form className="cv-chat-form" onSubmit={e => { e.preventDefault(); ask(words); }}>
        <textarea aria-label="What should the AI do?" placeholder="What should it do?" rows={3} maxLength={4000} value={words} onChange={e => setWords(e.target.value)}
          onKeyDown={e => { e.stopPropagation(); if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); ask(words); } }} />
        <Button label="Send" variant="primary" type="submit" isDisabled={!words.trim() || busy || !chosen} isLoading={busy} />
      </form>
    </aside>
  );
}
