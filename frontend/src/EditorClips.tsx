import {useEffect, useMemo, useRef, useState} from "react";
import {Button} from "@astryxdesign/core/Button";
import {Selector} from "@astryxdesign/core/Selector";
import {Slider} from "@astryxdesign/core/Slider";
import {Switch} from "@astryxdesign/core/Switch";
import {Text} from "@astryxdesign/core/Text";
import {useApp, send} from "./store";
import {mediaUrl, thumbUrl} from "./EditorStage";
import {GUTTER} from "./EditorTimeline";
import {E} from "./editorIcons";
import {Asset, SHAPES, clamp, stamp, uid} from "./editorModel";

/* Clipping mode: one video on a timeline with sliding windows laid over it. Each window is a piece to keep. Pieces are
   made into one file each, or put back to back into a single video, like a trailer. */

type Win = {id: string; asset: string; in: number; len: number; name?: string};
const SHORTEST = 0.5;
const tenth = (n: number) => Math.round(n * 10) / 10;

export function ClipMode({pid, project, assets, shape, onProject, onUploads}: {
  pid: string; project: any; assets: Asset[]; shape: string; onProject: (p: any) => void; onUploads: () => void;
}) {
  const app = useApp();
  const videos = assets.filter(a => a.kind === "video");
  const [aid, setAid] = useState(videos[0]?.id || "");
  const asset = videos.find(a => a.id === aid) || videos[0];
  const [wins, setWins] = useState<Win[]>(project.windows || []);
  const [sel, setSel] = useState(""), [picked, setPicked] = useState<string[]>(() => (project.windows || []).map((w: Win) => w.id));
  const [now, setNow] = useState(0), [pps, setPps] = useState(0), [playing, setPlaying] = useState(false);
  const [how, setHow] = useState({shape, fit: "fill", captions: !!project.timeline?.captions?.on});
  const vid = useRef<HTMLVideoElement>(null), box = useRef<HTMLDivElement>(null), stopAt = useRef(0);
  const drag = useRef<{id: string; mode: string; x: number; from: Win} | null>(null);
  const latest = useRef(wins), timer = useRef<any>(0), sent = useRef(true);
  const dur = asset?.duration || 0;
  const out = project.windows_export || {}, working = out.state === "working";

  const flush = async () => {
    clearTimeout(timer.current);
    if (sent.current) return;
    sent.current = true;
    try { onProject(await send(`/api/editor/${pid}/windows`, {windows: latest.current}, "PUT")); }
    catch (e: any) { sent.current = false; app.say(`Not saved: ${e.message}`, "bad"); }
  };
  const change = (next: Win[], now = false) => {
    latest.current = next; sent.current = false; setWins(next);
    clearTimeout(timer.current);
    if (now) flush(); else timer.current = setTimeout(flush, 600);
  };
  useEffect(() => () => { flush(); /* eslint-disable-next-line */ }, []);
  // the whole video fits the width at first
  useEffect(() => { if (dur && box.current && !pps) setPps(Math.max(0.02, (box.current.clientWidth - GUTTER - 24) / dur)); }, [dur, pps]);

  // Space plays and pauses, as in the editor, even when a button was the last thing pressed. Boxes for typing, switches,
  // menus and sliders keep their own Space.
  useEffect(() => {
    let mine = false;
    const own = (e: KeyboardEvent) => e.key === " " && !e.defaultPrevented && !e.ctrlKey && !e.metaKey && !e.altKey &&
      !(e.target as HTMLElement).closest?.("input,textarea,select,[contenteditable=true],[role=combobox],[role=switch],[role=checkbox],[role=slider],dialog,[role=dialog],[role=listbox],[role=menu]");
    const down = (e: KeyboardEvent) => { mine = own(e); if (mine) { e.preventDefault(); toggle(); } };
    // ← and → jump 5 seconds (Shift: one frame). A window that has the keys itself uses them to move, so they are left alone there.
    const jump = (e: KeyboardEvent) => {
      if ((e.key !== "ArrowLeft" && e.key !== "ArrowRight") || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
      if ((e.target as HTMLElement).closest?.("input,textarea,select,[contenteditable=true],[role=combobox],[role=slider],[role=group],dialog,[role=dialog],[role=listbox],[role=menu]")) return;
      e.preventDefault(); seek((vid.current?.currentTime ?? 0) + (e.key === "ArrowLeft" ? -1 : 1) * (e.shiftKey ? 1 / 30 : 5));
    };
    const up = (e: KeyboardEvent) => { if (mine && e.key === " ") { e.preventDefault(); mine = false; } };   // so a button is not pressed by it
    document.addEventListener("keydown", down, true);
    document.addEventListener("keyup", up, true);
    document.addEventListener("keydown", jump);
    return () => { document.removeEventListener("keydown", jump); document.removeEventListener("keydown", down, true); document.removeEventListener("keyup", up, true); };
  });
  const mine = useMemo(() => wins.filter(w => w.asset === asset?.id), [wins, asset]);
  const lanes = useMemo(() => {
    const ends: number[] = [], at: Record<string, number> = {};
    for (const w of mine) {
      let l = ends.findIndex(e => e <= w.in + 1e-6);
      if (l < 0) { l = ends.length; ends.push(0); }
      ends[l] = w.in + w.len; at[w.id] = l;
    }
    return {at, n: Math.max(1, ends.length)};
  }, [mine]);

  const seek = (t: number) => { if (vid.current) vid.current.currentTime = clamp(t, 0, dur); };
  const add = (at: number) => {
    if (!asset || dur < SHORTEST) return;
    const start = tenth(clamp(at, 0, Math.max(0, dur - SHORTEST))), w: Win = {id: uid(), asset: asset.id, in: start, len: tenth(Math.max(SHORTEST, Math.min(15, dur - start)))};
    change([...wins, w].sort((a, b) => a.in - b.in), true);
    setSel(w.id); setPicked(p => [...p, w.id]);
  };
  const edit = (id: string, values: Partial<Win>, now = false) => change(wins.map(w => w.id === id ? {...w, ...values} : w), now);
  const toggle = () => { const v = vid.current; if (!v) return; if (v.paused) { stopAt.current = 0; v.play(); } else v.pause(); };
  const play = (w: Win) => { seek(w.in); stopAt.current = w.in + w.len; vid.current?.play(); };
  const render = async (ids: string[], mode: string) => {
    if (!ids.length) return app.say("Choose a window first.", "bad");
    try { await flush(); onProject(await send(`/api/editor/${pid}/windows/render`, {ids, how: mode, ...how})); }
    catch (e: any) { app.say(e.message, "bad"); }
  };

  const grab = (w: Win, mode: string) => ({
    onPointerDown: (e: React.PointerEvent) => { e.preventDefault(); e.stopPropagation(); e.currentTarget.setPointerCapture(e.pointerId); drag.current = {id: w.id, mode, x: e.clientX, from: w}; setSel(w.id); },
    onPointerMove: (e: React.PointerEvent) => {
      const d = drag.current; if (!d || d.id !== w.id || d.mode !== mode) return;
      const dx = (e.clientX - d.x) / pps, f = d.from, end = f.in + f.len;
      if (mode === "move") edit(w.id, {in: tenth(clamp(f.in + dx, 0, dur - f.len))});
      else if (mode === "left") { const at = tenth(clamp(f.in + dx, 0, end - SHORTEST)); edit(w.id, {in: at, len: tenth(end - at)}); }
      else edit(w.id, {len: tenth(clamp(f.len + dx, SHORTEST, Math.min(600, dur - f.in)))});
    },
    onPointerUp: () => { if (drag.current) { drag.current = null; change(latest.current.slice().sort((a, b) => a.in - b.in), true); } },
  });
  const keys = (w: Win) => (e: React.KeyboardEvent) => {
    const step = e.key === "ArrowLeft" ? -0.5 : e.key === "ArrowRight" ? 0.5 : 0;
    if (!step) return;
    e.preventDefault();
    if (e.shiftKey) edit(w.id, {len: tenth(clamp(w.len + step, SHORTEST, Math.min(600, dur - w.in)))}); else edit(w.id, {in: tenth(clamp(w.in + step, 0, dur - w.len))});
  };

  if (!asset) return (
    <section className="cv-clipmode cm-empty" aria-label="Clipping mode">
      <Text color="secondary">Clipping mode needs a video. Add one from your uploads, then slide windows over it to choose the clips.</Text>
      <div><Button label="Add a video" variant="primary" onClick={onUploads} /></div>
    </section>
  );
  const chosen = wins.filter(w => picked.includes(w.id));
  const gap = [0.5, 1, 2, 5, 10, 30, 60, 300, 600, 1800].find(g => g * pps >= 60) || 3600;   // seconds between the marks on the ruler
  const ticks = pps ? Array.from({length: Math.floor(dur / gap) + 1}, (_, i) => i * gap) : [];
  return (
    <section className="cv-clipmode" aria-label="Clipping mode">
      <div className="cm-main">
        <video ref={vid} className="cm-video" src={mediaUrl(pid, asset)} playsInline onClick={toggle} onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)}
          onTimeUpdate={e => { const t = e.currentTarget.currentTime; setNow(t); if (stopAt.current && t >= stopAt.current) { e.currentTarget.pause(); stopAt.current = 0; } }} />
        <section className="cv-time cm-time" aria-label="Timeline">
          <div className="cv-bar">
            <button type="button" className="cv-play" onClick={toggle} aria-label={playing ? "Pause" : "Play"} title={`${playing ? "Pause" : "Play"} (Space)`}><E n={playing ? "pause" : "play"} size={16} /></button>
            <span className="cv-clock">{stamp(now)} / {stamp(dur)}</span>
            {videos.length > 1 && <Selector label="Video" isLabelHidden value={asset.id} options={videos.map(a => ({value: a.id, label: a.name}))} onChange={v => { setAid(v); setPps(0); }} />}
            <button type="button" className="cv-pill solid" onClick={() => add(now)} title="Put a new window at the playhead (double-click the timeline does the same)">Add window</button>
            <span className="grow" />
            <button type="button" className="cv-ib" title="Zoom out" aria-label="Zoom out" onClick={() => setPps(pps * 0.8)}><E n="minus" size={16} /></button>
            <div className="cv-zoom"><Slider label="Timeline zoom" isLabelHidden min={Math.log(0.02)} max={Math.log(160)} step={0.05} value={Math.log(pps || 1)} onChange={v => setPps(Math.exp(v))} valueDisplay="none" /></div>
            <button type="button" className="cv-ib" title="Zoom in" aria-label="Zoom in" onClick={() => setPps(pps * 1.25)}><E n="plus" size={16} /></button>
            <button type="button" className="cv-ib" title="Fit the whole video" aria-label="Fit the whole video" onClick={() => setPps(0)}><E n="frame" size={18} /></button>
          </div>
          <div className="tl" ref={box}>
            <div className="tl-inner" style={{width: GUTTER + Math.max(1, dur * pps)}}>
              <div className="tl-row top">
                <span className="tl-name" />
                <div className="tl-ruler" onPointerDown={e => seek((e.clientX - e.currentTarget.getBoundingClientRect().left) / pps)}>
                  {ticks.map(t => <span key={t} style={{left: t * pps}}>{`${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`}</span>)}
                </div>
              </div>
              <div className="tl-row">
                <span className="tl-name">Clips</span>
                <div className="tl-track k-main" style={{height: lanes.n * 54}}
                  onPointerDown={e => { if (e.target === e.currentTarget) { setSel(""); seek((e.clientX - e.currentTarget.getBoundingClientRect().left) / pps); } }}
                  onDoubleClick={e => { if (e.target === e.currentTarget) add((e.clientX - e.currentTarget.getBoundingClientRect().left) / pps); }}>
                  {mine.map(w => (
                    <div key={w.id} className={`tl-item k-main${sel === w.id ? " on only" : ""}${picked.includes(w.id) ? "" : " off"}`} tabIndex={0} role="group" title={w.name || `Clip ${wins.indexOf(w) + 1}`}
                      aria-label={`Window ${wins.indexOf(w) + 1}, ${stamp(w.in)} for ${w.len.toFixed(1)} seconds. Arrow keys move it; with Shift they change its length.`}
                      style={{left: w.in * pps + 3, width: Math.max(10, w.len * pps - 6), top: (lanes.at[w.id] || 0) * 54 + 2, height: 50, backgroundImage: `url("${thumbUrl(pid, asset, w.in)}")`}}
                      onKeyDown={keys(w)} onFocus={() => setSel(w.id)} {...grab(w, "move")}>
                      <span>{w.name || `${wins.indexOf(w) + 1}`} · {w.len < 60 ? `${w.len.toFixed(1)}s` : `${Math.floor(w.len / 60)}:${String(Math.floor(w.len % 60)).padStart(2, "0")}`}</span>
                      <i className="tl-h left" aria-hidden {...grab(w, "left")} />
                      <i className="tl-h right" aria-hidden {...grab(w, "right")} />
                    </div>
                  ))}
                </div>
              </div>
              <div className="tl-head" style={{left: GUTTER + now * pps}} />
            </div>
          </div>
        </section>
      </div>
      <aside className="cm-side" aria-label="Windows">
        <div className="cm-list">
          {!wins.length && <Text color="secondary" size="sm">No windows yet. Press “Add window”, or double-click the timeline, then drag it and its edges.</Text>}
          {wins.map((w, i) => (
            <div key={w.id} className={`cm-row${sel === w.id ? " on" : ""}`}>
              <input type="checkbox" aria-label={`Include window ${i + 1}`} checked={picked.includes(w.id)} onChange={e => setPicked(p => e.target.checked ? [...p, w.id] : p.filter(x => x !== w.id))} />
              <input className="cm-name" aria-label={`Name of window ${i + 1}`} placeholder={`Clip ${i + 1}`} value={w.name || ""} maxLength={60} onFocus={() => { setSel(w.id); setAid(w.asset); }} onChange={e => edit(w.id, {name: e.target.value})} />
              <span className="cm-len">{stamp(w.in)} · {w.len.toFixed(1)}s</span>
              <div className="cm-acts">
                <button type="button" onClick={() => { setAid(w.asset); play(w); }}>Play</button>
                <button type="button" disabled={working} onClick={() => render([w.id], "separate")}>Make this one</button>
                <button type="button" aria-label={`Delete window ${i + 1}`} onClick={() => { change(wins.filter(x => x.id !== w.id), true); setPicked(p => p.filter(x => x !== w.id)); }}>Delete</button>
              </div>
            </div>
          ))}
        </div>
        <div className="cm-make">
          <div className="fields">
            <Selector label="Shape" value={how.shape} options={Object.keys(SHAPES).map(s => ({value: s, label: s}))} onChange={v => setHow({...how, shape: v})} />
            <Selector label="Picture" value={how.fit} options={[{value: "fill", label: "Fill the screen"}, {value: "fit", label: "Show all of it"}]} onChange={v => setHow({...how, fit: v})} />
          </div>
          <Switch label="Add captions" value={how.captions} onChange={v => setHow({...how, captions: v})} />
          <Text size="sm" color="secondary">{chosen.length} chosen · {chosen.reduce((s, w) => s + w.len, 0).toFixed(1)} seconds</Text>
          <Button label="Make each as its own file" variant="primary" isDisabled={working || !chosen.length} onClick={() => render(chosen.map(w => w.id), "separate")} />
          <Button label="Make one video, back to back" isDisabled={working || !chosen.length} onClick={() => render(chosen.map(w => w.id), "single")} />
          {working && <Text size="sm">{out.stage} · {Math.round((out.progress || 0) * 100)}%</Text>}
          {out.state === "error" && <Text size="sm" color="secondary" className="cm-bad">{out.error}</Text>}
          {(out.files || []).map((f: any) => (
            <div className="cm-file" key={f.name}><span>{f.label} · {f.duration.toFixed(1)}s</span>
              <a href={`/media/editor/${pid}/${f.name}`} target="_blank" rel="noreferrer">Play</a>
              <a href={`/media/editor/${pid}/${f.name}?download=1&label=${encodeURIComponent(f.label)}`} download>Download</a></div>
          ))}
        </div>
      </aside>
    </section>
  );
}
