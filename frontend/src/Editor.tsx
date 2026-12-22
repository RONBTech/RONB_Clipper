import {useCallback, useEffect, useRef, useState} from "react";
import {Banner} from "@astryxdesign/core/Banner";
import {Button} from "@astryxdesign/core/Button";
import {Card} from "@astryxdesign/core/Card";
import {Heading} from "@astryxdesign/core/Heading";
import {HStack} from "@astryxdesign/core/HStack";
import {Slider} from "@astryxdesign/core/Slider";
import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp, api, send} from "./store";
import {Stage} from "./EditorStage";
import {AiChat} from "./AiChat";
import {makeAnimation} from "./anim";
import {GUTTER, Tracks} from "./EditorTimeline";
import {Design, ShapesPanel, TextPanel, Uploads, Use} from "./EditorPanels";
import {ContextBar, ManyBar, Pace, ToolCard, ToolName} from "./EditorTools";
import {Shortcuts, useKeys} from "./editorKeys";
import {E, Tool} from "./editorIcons";
import {Ic} from "./Ic";
import {PotentialClips} from "./PotentialClips";
import {ClipMode} from "./EditorClips";
import {ExportDialog, Formats, What} from "./EditorExport";
import {Asset, Built, Clip, Drawn, Moving, Picked, SHAPES, Sel, Timeline, addOverlay, addShape, addSound, addText, addToMain, clamp, copyAll, cutAway, cuts, duplicateAll, eraseAll, extractAudio, find, length, moveMany, noKeys, pasteAll, patch, place, round, shift, splitAll, stamp, startOf, tidy, tie, tied, together, toggleKey, uid, under, valueAt} from "./editorModel";

/* The manual editor: clipping by hand. With no project open, the list of projects; with one, the editor, which takes
   the whole window: the files on the left, the picture in the middle, the timeline underneath. */
export const editingId = (route: {view: string; tab?: string | null}) => route.view === "editor" && /^p[0-9a-f]{16}$/.test(route.tab || "") ? route.tab! : "";

export function EditorPage() {
  const app = useApp();
  const pid = editingId(app.route);
  return pid ? <Editor key={pid} pid={pid} /> : <Projects />;
}

function Projects() {
  const app = useApp();
  const [list, setList] = useState<any[] | null>(null);
  const load = () => api("/api/editor").then(r => setList(r.projects)).catch(e => app.say(e.message, "bad"));
  useEffect(() => { load(); /* eslint-disable-next-line */ }, []);
  return (
    <VStack gap={4}>
      <Card padding={5}><VStack gap={3}>
        <VStack gap={1}><Heading level={2}>Edit a video yourself</Heading><Text color="secondary">Add your videos, pictures and music, cut them, then export. No AI is needed, except for Show Potential Clips.</Text></VStack>
        <div><Button label="New edit" variant="primary" icon={<Ic n="plus" />} clickAction={async () => {
          try { const p = await send("/api/editor", {name: "New edit"}); app.go("editor", p.id); } catch (e: any) { app.say(e.message, "bad"); }
        }} /></div>
      </VStack></Card>
      {list?.map(p => (
        <Card padding={4} key={p.id}><HStack gap={3} align="center" wrap="wrap">
          <VStack gap={0}><Text weight="semibold">{p.name}</Text><Text size="sm" color="secondary">{p.assets} file{p.assets === 1 ? "" : "s"} · {p.clips} clip{p.clips === 1 ? "" : "s"}</Text></VStack>
          <span className="grow" />
          <Button label="Open" variant="primary" size="sm" onClick={() => app.go("editor", p.id)} />
          <Button label="Delete" variant="ghost" size="sm" clickAction={async () => {
            if (!await app.confirm(`Delete “${p.name}”?`, "The project, the files brought into it and its export are deleted. Videos elsewhere in RONB Clips stay.", "Delete", true)) return;
            try { await send(`/api/editor/${p.id}`, {}, "DELETE"); load(); } catch (e: any) { app.say(e.message, "bad"); }
          }} />
        </HStack></Card>
      ))}
    </VStack>
  );
}

const FRAME = 1 / 30;
const PPS: [number, number] = [0.1, 160];            // timeline zoom: pixels for one second
const phone = () => matchMedia("(max-width:760px)").matches;

function Editor({pid}: {pid: string}) {
  const app = useApp();
  const [project, setProject] = useState<any>(null);
  const [t, setT] = useState<Timeline | null>(null);
  const [chosen, setChosen] = useState<Picked[]>([]);          // the last one chosen is the one the toolbar works on
  /* What is tied in a group is chosen together. `alone`: just this one of it. */
  const setSel = useCallback((s: Sel, alone = false) => setChosen(s ? alone || !now.current ? [s] : together(now.current, s) : []), []);
  const [stretch, setStretch] = useState(false);               // dragging an end changes the speed of anything
  const [pen, setPen] = useState(false);                       // the next drag across the picture draws a line
  const [time, setTime] = useState(0);
  const clock = useRef<(() => number | null) | null>(null);   // the picture on screen, lending the timeline its time while playing
  const [playing, setPlaying] = useState(false);
  const [pps, setPps] = useState(20);
  const [adding, setAdding] = useState("");
  const [panel, setPanel] = useState<"" | "uploads" | "text" | "shapes" | "design" | "clips" | "keys">(() => phone() ? "" : "uploads");
  const [tool, setTool] = useState<ToolName>("");
  const [mode, setMode] = useState<"edit" | "clip">("edit");   // clipping mode: windows slid over a video, instead of the timeline
  const [sending, setSending] = useState(false);                 // the export box
  const [chat, setChat] = useState(() => { try { return localStorage.getItem("ai-open") === "1"; } catch { return false; } });
  const showChat = (on: boolean) => { setChat(on); try { localStorage.setItem("ai-open", on ? "1" : "0"); } catch { /* storage is off */ } };
  const [drawing, setDrawing] = useState("");                     // what is said while an animation is being made
  const tried = useRef(new Set<string>());
  const formats = useRef<Formats>({video: [], audio: []});
  const [, setSteps] = useState(0);                              // redraws the undo buttons
  const past = useRef<Timeline[]>([]), future = useRef<Timeline[]>([]), before = useRef<Timeline | null>(null);
  const now = useRef<Timeline | null>(null); now.current = t;
  const outside = useRef(0);                                     // how many changes by assistants this page has taken in
  const saver = useRef<any>(0), unsaved = useRef(false), namer = useRef<any>(0);
  const file = useRef<HTMLInputElement>(null), tracks = useRef<HTMLDivElement>(null);
  const clip = useRef<Clip[]>([]), fitted = useRef(false), was = useRef<any>({});
  const assets: Asset[] = project?.assets || [];
  const picks = t ? chosen.filter(s => find(t, s)) : [];        // undo can take away something that was chosen
  const sel: Sel = picks[picks.length - 1] || null, many = picks.length > 1;

  useEffect(() => {
    api(`/api/editor/${pid}`).then(p => { formats.current = p.formats; outside.current = p.outside || 0; setProject(p); setT(p.timeline); }).catch(e => { app.say(e.message, "bad"); app.go("editor"); });
    /* eslint-disable-next-line */
  }, [pid]);

  /* The server's news (files, progress) is taken in; the timeline on screen is the newer one and stays. */
  const news = useCallback((p: any) => setProject(p), []);
  const busy = project && (project.export?.state === "working" || project.windows_export?.state === "working" || project.link?.state === "working" || Object.values<any>(project.analysis || {}).some(a => a.state === "working") || assets.some(a => a.preview?.state === "working"));
  useEffect(() => {
    if (!busy) return;
    const timer = setInterval(() => api(`/api/editor/${pid}`).then(news).catch(() => {}), 1500);
    return () => clearInterval(timer);
  }, [busy, pid, news]);
  useEffect(() => {
    if (!project) return;
    if (was.current.export === "working" && project.export?.state === "done") app.say("Your file is ready. Press Download.", "ok");
    if (was.current.link === "working" && project.link?.state === "done") app.say("The video is in Uploads.", "ok");
    was.current = {export: project.export?.state, link: project.link?.state};
    /* eslint-disable-next-line */
  }, [project]);

  /* A new animation is drawn here, picture by picture, one at a time, so that it can be exported. */
  useEffect(() => {
    const next = assets.find(a => a.kind === "anim" && !a.ready && !tried.current.has(a.id));
    if (!next || drawing) return;
    tried.current.add(next.id);
    setDrawing("Drawing the animation… 0%");
    makeAnimation(pid, next, part => setDrawing(`Drawing the animation… ${Math.round(part * 100)}%`))
      .then(p => setProject(p))
      .catch(e => app.say(`The animation "${next.name}" could not be drawn: ${e.message}`, "bad"))
      .finally(() => setDrawing(""));
    /* eslint-disable-next-line */
  }, [project, drawing]);

  const flush = useCallback(async () => {
    clearTimeout(saver.current);
    if (!unsaved.current || !now.current) return;
    unsaved.current = false;
    try { await send(`/api/editor/${pid}`, {timeline: now.current, outside: outside.current}, "PUT"); }
    catch (e: any) {
      if (e.status === 409) { takeIn.current(); return; }
      unsaved.current = true; app.say(`Not saved: ${e.message}`, "bad");
    }
  }, [pid, app]);
  /* Codex, Claude Code or a program changed this edit (through MCP or the API): show it, as one step that can be undone. */
  const takeIn = useRef<() => void>(() => {});
  takeIn.current = async () => {
    try {
      const p = await api(`/api/editor/${pid}`);
      if ((p.outside || 0) <= outside.current) return;
      outside.current = p.outside; unsaved.current = false; clearTimeout(saver.current);
      if (now.current) { past.current = [...past.current.slice(-99), before.current || now.current]; future.current = []; before.current = null; }
      now.current = p.timeline; setProject(p); setT(p.timeline); setSteps(n => n + 1);
      app.say("An assistant changed this edit. Undo takes it back.", "ok");
    } catch { /* tried again in a moment */ }
  };
  useEffect(() => {
    const timer = setInterval(async () => {
      if (document.hidden || before.current) return;               // not in the middle of a drag
      try { if ((await api(`/api/editor/${pid}/outside`)).outside > outside.current) takeIn.current(); } catch { /* the app is restarting */ }
    }, 3000);
    return () => clearInterval(timer);
  }, [pid]);
  const later = useCallback(() => { unsaved.current = true; clearTimeout(saver.current); saver.current = setTimeout(flush, 700); }, [flush]);
  useEffect(() => () => { flush(); }, [flush]);

  /* A change while dragging is "live"; letting go makes it one step that can be undone. */
  const live = useCallback((next: Timeline) => { before.current ||= now.current; now.current = next; setT(next); }, []);
  const done = useCallback(() => {
    if (before.current && now.current) { now.current = tidy(now.current); setT(now.current); }
    if (before.current) { past.current = [...past.current.slice(-99), before.current]; future.current = []; before.current = null; setSteps(n => n + 1); }
    later();
  }, [later]);
  const change = useCallback((next: Timeline) => { if (next !== now.current) { live(next); done(); } }, [live, done]);
  const undo = () => {
    const prev = past.current.pop();
    if (!prev || !now.current) return;
    future.current.push(now.current); now.current = prev; setT(prev); setSteps(n => n + 1); later();
  };
  const redo = () => {
    const next = future.current.pop();
    if (!next || !now.current) return;
    past.current.push(now.current); now.current = next; setT(next); setSteps(n => n + 1); later();
  };

  const end = t ? length(t) : 0;
  useEffect(() => {
    if (!playing) return;
    // The clock keeps exact time, but the screen is only redrawn about 30 times a second: a Mac with a 120 Hz screen
    // would otherwise redraw the whole editor 120 times a second, which is what made playback stutter.
    let frame = 0, last = performance.now(), shown = last, owed = 0;
    const tick = (stampNow: number) => {
      owed += (stampNow - last) / 1000;
      last = stampNow;
      if (stampNow - shown >= 28) {
        const passed = owed, followed = clock.current?.() ?? null;   // the video's own time, when there is one to follow
        owed = 0; shown = stampNow;
        setTime(x => { const next = followed ?? x + passed; if (next >= end) { setPlaying(false); return end; } return next; });
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, end]);

  const fit = useCallback((least = 0) => {
    const el = tracks.current, long = now.current ? length(now.current) : 0;
    // on a phone the first look stays big enough to tap; the Fit button still shows everything
    if (el && long) { setPps(clamp(Math.max((el.clientWidth - GUTTER - 64) / long, least), ...PPS)); el.scrollLeft = 0; }
  }, []);
  useEffect(() => { if (end && !fitted.current) { fitted.current = true; fit(phone() ? 14 : 0); } }, [end, fit]);
  const zoomBy = (factor: number) => setPps(x => clamp(x * factor, ...PPS));
  useEffect(() => { setTool(""); }, [sel?.id]);

  const at = Math.min(time, end);
  const seek = (to: number) => { setPlaying(false); setTime(clamp(to, 0, end)); };
  const toggle = () => { if (!end) return; if (time >= end - 0.05) setTime(0); setPlaying(p => !p); };
  const cut = () => { if (now.current) change(splitAll(now.current, picks, at, assets)); };
  /* A plain delete leaves empty time; a ripple delete closes it up. Deleting empty time always closes it. */
  const drop = (ripple = false) => { if (now.current && sel) { change(eraseAll(now.current, picks, ripple)); setSel(null); } };
  const dup = () => { if (now.current && sel) { const out = duplicateAll(now.current, picks); change(out.t); setChosen(out.picks); } };
  const copy = () => { if (now.current && sel) clip.current = copyAll(now.current, picks); };
  const pasteClip = () => { if (now.current && clip.current.length) { const out = pasteAll(now.current, clip.current, at); change(out.t); setChosen(out.picks); } };
  const away = (side: "left" | "right", ripple = false) => { if (now.current) { const out = cutAway(now.current, sel, at, side, ripple, assets); change(out.t); seek(out.at); } };
  /* How far into the selected item the playhead is. */
  const within = () => {
    const item: any = now.current && find(now.current, sel);
    if (!item) return {item: null, start: 0, local: 0, on: false};
    const start = startOf(now.current!, sel!.kind, (now.current![sel!.kind] as any[]).indexOf(item));
    return {item, start, local: clamp(at - start, 0, item.len), on: at >= start - 0.05 && at <= start + item.len + 0.05};
  };
  const keyframe = () => {
    const w = within();
    if (!w.item || w.item.gap || sel!.kind === "sounds") return;
    if (!w.on) { app.say("Move the playhead onto it first.", "bad"); return; }
    change(patch(now.current!, sel!.kind, w.item.id, toggleKey(sel!.kind as Moving, w.item, w.local)));
  };
  const still = () => { const w = within(); if (w.item?.keys) change(patch(now.current!, sel!.kind, w.item.id, noKeys(sel!.kind as Moving, w.item, w.local))); };
  const extract = () => {
    if (!now.current) return;
    const item: any = find(now.current, sel);
    const source = item && assets.find(a => a.id === item.asset);
    if (!source || source.kind !== "video" || !source.has_audio) return;
    const out = extractAudio(now.current, sel); change(out.t); setSel(out.sel);
  };

  const open = (name: typeof panel) => setPanel(p => p === name ? "" : name);
  const closeSheet = () => { if (phone()) setPanel(""); };
  const write = (size: number, words: string) => {
    if (!now.current) return;
    const next = addText(now.current, at, size, words);
    change(next); setSel({kind: "texts", id: next.texts[next.texts.length - 1].id}); closeSheet();
  };
  const put = (look: Partial<Drawn>) => {
    if (!now.current) return;
    const next = addShape(now.current, at, look);
    change(next); setSel({kind: "shapes", id: next.shapes[next.shapes.length - 1].id}); closeSheet();
  };
  const [W, H] = SHAPES[t?.shape || "9:16"];
  /* A line drawn by hand covers the whole frame, so its points stay where they were drawn. */
  const drawn = (d: string) => { setPen(false); put({shape: "drawing", name: "Line", paths: [{d}], w: 1, ratio: round(H / W), fill: "", stroke: "#ffffff", line: 10}); };
  const plane = () => {
    if (!now.current) return;
    const group = uid(), line = uid(), still = {x: 0.5, y: 0.5};
    let next = addShape(now.current, at, {id: line, shape: "drawing", name: "Trail", paths: [{d: "M5 92C30 80 32 45 55 45S78 20 95 8"}], w: 1, ratio: round(H / W), fill: "", stroke: "#ffffff", dash: "dotted", group,
      keys: [{t: 0, ...still, s: 1, d: 0, e: "inout"}, {t: 2.6, ...still, s: 1, d: 1}]});
    next = addShape(next, at, {shape: "plane", name: "Paper plane", ratio: 0.8, w: 0.2, shadow: true, along: line, turn: true, group, keys: [{t: 0, ...still, s: 0.2, p: 0, e: "inout"}, {t: 2.6, ...still, s: 0.2, p: 1}]});
    change(next); setSel({kind: "shapes", id: next.shapes[next.shapes.length - 1].id}); closeSheet();
  };
  /* The person's own Shapes list: read when the panel is opened, and again when something was added to it. */
  const [elements, setElements] = useState<Built[] | null>(null);
  const [job, setJob] = useState<{text: string; drawn: string} | null>(null);   // an element to design, handed to the AI chat
  const reread = useCallback(() => { api("/api/elements").then(r => setElements(r.elements)).catch(() => {}); }, []);
  useEffect(() => { if (panel === "shapes") reread(); }, [panel, reread]);
  const takeElement = async (e: Built) => {
    try {
      const got = await send(`/api/editor/${pid}/elements/${e.id}`, {frame: now.current!.shape, at});
      if (got.assets) setProject((p: any) => ({...p, assets: got.assets}));
      const next = {...now.current!}, tracks = ["shapes", "texts", "overlays"] as const;
      for (const k of tracks) (next as any)[k] = [...next[k], ...got[k]];
      change(next); closeSheet();
      const kind = tracks.find(k => got[k].length)!;
      setTimeout(() => setSel({kind, id: got[kind][got[kind].length - 1].id}), 0);
    } catch (error: any) { app.say(error.message, "bad"); }
  };
  const design = (what: string, how: string) => { setJob({text: `Design an element: ${what}`, drawn: how}); showChat(true); closeSheet(); };
  const drawnPicks = t && picks.length > 0 && picks.every(p => p.kind === "shapes" || p.kind === "texts") && picks.some(p => p.kind === "shapes");
  const keepIt = async () => {
    const own = (kind: "shapes" | "texts") => now.current![kind].filter(x => picks.some(p => p.kind === kind && p.id === x.id));
    const shapes = own("shapes") as Drawn[];
    try {
      const made = await send("/api/elements", {name: shapes.find(x => !x.shape.match(/^(line|drawing)$/))?.name || shapes[0].name || "My shape", frame: now.current!.shape, shapes, texts: own("texts")});
      reread(); app.say(`${made.name} is in your Shapes list.`, "ok");
    } catch (error: any) { app.say(error.message, "bad"); }
  };
  const bind = () => {
    if (!now.current || !many) return;
    const off = tied(now.current, picks);
    change(tie(now.current, picks, off ? undefined : uid()));
    app.say(off ? "No longer a group." : "Tied together. Press one again to choose just that one.", "ok");
  };
  const editWords = (which: Sel) => { if (which?.kind !== "texts") return; setSel(which); setTimeout(() => setTool("words"), 0); };
  const use = (a: Asset, where: Use) => {
    if (!now.current) return;
    const next = where === "main" ? addToMain(now.current, a) : where === "overlays" ? addOverlay(now.current, a, at) : addSound(now.current, a, at);
    change(next); setSel({kind: where, id: next[where][next[where].length - 1].id}); closeSheet();
  };
  const exporting = project?.export?.state === "working";
  const fromClip = !!project?.clip;                         // an edit that came from a clip: it is saved back onto that clip
  const askExport = () => {
    if (!now.current || !length(now.current)) { app.say("Put something on the timeline first.", "bad"); return; }
    if (fromClip) { saveClip(); return; }
    if (!exporting) setSending(true);
  };
  const saveClip = async () => {
    try {
      unsaved.current = true; await flush();
      await send(`/api/editor/${pid}/save-clip`, {});
      app.say("Saved. The clip is being made in the background.", "ok");
      await app.tick(); app.go("library");
    } catch (e: any) { app.say(e.message, "bad"); }
  };
  const doExport = async (what: What, format: string) => {
    setSending(false);
    await flush();
    try { news(await send(`/api/editor/${pid}/export`, {what, format})); } catch (e: any) { app.say(e.message, "bad"); }
  };

  useKeys(e => {
    if (!now.current || sending || mode === "clip") return;
    const el = e.target as HTMLElement, cmd = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
    // while typing, the keys are for the words; Esc hands them back to the editor
    if (el.closest?.("input:not([type=range]),textarea,[contenteditable=true]")) { if (k === "escape") { el.blur(); setTool(""); } return; }
    if (e.defaultPrevented || el.closest?.("dialog,[role=dialog],[role=listbox],[role=menu]")) return;
    if (el.closest?.("[role=slider],input[type=range],[role=combobox]") && /^(arrow|home|end|enter| )/.test(k)) return;
    const stop = () => e.preventDefault();

    if (cmd) {
      const run: Record<string, () => void> = {
        z: () => e.shiftKey ? redo() : undo(), y: redo, b: cut, d: dup, e: askExport, i: () => file.current?.click(),
        s: () => { unsaved.current = true; flush().then(() => app.say("Saved", "ok")); },
        "=": () => zoomBy(1.25), "+": () => zoomBy(1.25), "-": () => zoomBy(0.8),
      };
      if (sel) { run.c = copy; run.x = () => { copy(); drop(); }; }
      if (clip.current.length) run.v = pasteClip;
      if (run[k]) { stop(); run[k](); }
      return;
    }
    const item: any = find(now.current, sel), big = e.shiftKey;
    if (e.altKey) {
      const move: Record<string, [number, number]> = {arrowleft: [-1, 0], arrowright: [1, 0], arrowup: [0, -1], arrowdown: [0, 1]};
      if (move[k] && item && !many && !item.gap && sel!.kind !== "sounds") {
        stop();
        const step = big ? 0.05 : 0.01, {local} = within(), v = valueAt(sel!.kind as Moving, item, local);
        change(patch(now.current, sel!.kind, item.id, place(sel!.kind as Moving, item, local, {x: round(clamp(v.x + move[k][0] * step, 0, 1)), y: round(clamp(v.y + move[k][1] * step, 0, 1))})));
      }
      return;
    }
    if (k === " ") {
      if (el.matches("button,a,[role=switch]") && el.matches(":focus-visible")) return;     // chosen with Tab: press it
      stop(); el.blur?.(); if (!e.repeat) toggle();
      return;
    }
    if (k === "enter") {
      if (el.matches("button,a")) return;
      stop();
      if (sel?.kind === "texts") editWords(sel);
      else { const here = under(now.current, at); if (here.length) setSel(here[(here.findIndex(x => x.id === sel?.id) + 1) % here.length]); }
      return;
    }
    const grow = (by: number) => {
      if (!item || item.gap || sel!.kind === "sounds") return;
      const kind = sel!.kind as Moving, {local} = within(), s = valueAt(kind, item, local).s;
      const next = kind === "texts" ? clamp(s + by * 6, 30, 220) : kind === "overlays" ? clamp(s + by * 0.05, 0.05, 2) : clamp(s + by * 0.1, 1, 4);
      change(patch(now.current!, kind, item.id, {...place(kind, item, local, {s: round(next)}), ...(kind === "main" ? {fit: "fill"} : {})}));
    };
    const nudge = (by: number) => change(many
      ? moveMany(now.current!, "sounds", "", new Set(picks.map(s => s.id)), by)        // chosen clips keep their place
      : shift(now.current!, sel, by));
    const mute = () => {
      if (!item || item.gap || !("volume" in item)) return;
      const volume = item.volume > 0 ? 0 : 1;
      change(picks.reduce((next, s) => "volume" in (find(next, s) as any) && !(find(next, s) as any).gap ? patch(next, s.kind, s.id, {volume}) : next, now.current!));
    };
    const step = big ? FRAME : 5;                              // arrows jump 5 seconds; Shift takes one frame for fine work
    const run: Record<string, () => void> = {
      s: cut, q: () => away("left", big), w: () => away("right", big), delete: () => drop(big), backspace: () => drop(big),
      k: () => { if (!many) keyframe(); }, g: bind, r: () => setStretch(v => !v), e: () => { if (!many) extract(); }, t: () => write(80, "Your text"),
      arrowleft: () => seek(at - step), arrowright: () => seek(at + step),
      arrowup: () => seek([...cuts(now.current!)].reverse().find(m => m < at - 0.02) ?? 0),
      arrowdown: () => seek(cuts(now.current!).find(m => m > at + 0.02) ?? end),
      home: () => seek(0), end: () => seek(end),
      ",": () => nudge(-FRAME), ".": () => nudge(FRAME), "<": () => nudge(-1), ">": () => nudge(1),
      "[": () => { if (!many) grow(-1); }, "]": () => { if (!many) grow(1); },
      m: mute,
      z: () => { if (big) fit(); }, "?": () => setPanel("keys"), "/": () => { if (big) setPanel("keys"); },
      escape: () => { if (pen) setPen(false); else if (tool) setTool(""); else if (sel) setSel(null); else setPanel(""); },
    };
    if (run[k]) { stop(); run[k](); }
  });

  async function bring(files: FileList | File[] | null) {
    const list = Array.from(files || []);
    if (list.length) setPanel("uploads");
    for (let n = 0; n < list.length; n++) {
      setAdding(`Adding ${list[n].name}${list.length > 1 ? ` (${n + 1} of ${list.length})` : ""}…`);
      const form = new FormData();
      form.append("file", list[n]);
      try { await api(`/api/editor/${pid}/assets`, {method: "POST", body: form}); news(await api(`/api/editor/${pid}`)); }
      catch (e: any) { app.say(`${list[n].name}: ${e.message}`, "bad"); }
    }
    setAdding("");
  }
  async function addLink(url: string) {
    try { news(await send(`/api/editor/${pid}/from-link`, {url})); return true; }
    catch (e: any) { app.say(e.message, "bad"); return false; }
  }
  async function fromVideo(id: string) {
    setAdding("Bringing the video in…");
    try { await send(`/api/editor/${pid}/from-video`, {job: id}); news(await api(`/api/editor/${pid}`)); } catch (e: any) { app.say(e.message, "bad"); }
    setAdding("");
  }
  async function removeFile(a: Asset) {
    if (!await app.confirm(`Remove ${a.name}?`, "It is taken off the timeline too.", "Remove", true)) return;
    try {
      await flush();
      const p = await send(`/api/editor/${pid}/assets/${a.id}`, {}, "DELETE");
      news(p); setT(p.timeline); past.current = []; future.current = []; setSel(null);
    } catch (e: any) { app.say(e.message, "bad"); }
  }

  if (!project || !t) return <main id="main" className="cv loading"><Text color="secondary">Loading…</Text></main>;
  const item: any = find(t, sel);
  const asset = item?.asset ? assets.find(a => a.id === item.asset) : undefined;
  const set = (values: any) => sel && change(patch(t, sel.kind, sel.id, values));
  const videos = app.jobs.filter(j => j.kind !== "live" && j.title);
  const percentDone = Math.round((project.export?.progress || 0) * 100);
  const here = within();
  const titles = {uploads: "Uploads", text: "Text", shapes: "Shapes", design: "Shape of the video", clips: "AI clips", keys: "Keyboard shortcuts"};
  /* A button of the timeline bar: its picture, its name under it, and what it does when pointed at. */
  const barButton = (icon: string, name: string, tip: string, disabled: boolean, click: () => void, label = name) => (
    <button type="button" className="cv-ib cv-named" title={tip} aria-label={label} disabled={disabled} onClick={click}><E n={icon} /><span>{name}</span></button>
  );

  return (
    <main id="main" className={`cv ${panel ? "open" : ""} ${item ? "picked" : ""} ${chat && mode === "edit" ? "chatting" : ""}`} onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); bring(e.dataTransfer.files); }}>
      <header className="cv-top">
        <button type="button" className="cv-ib" title="All edits" aria-label="All edits" onClick={async () => { await flush(); app.go("editor"); }}><E n="back" /></button>
        <input className="cv-name" aria-label="Name of this edit" value={project.name} onChange={e => { const v = e.target.value; setProject({...project, name: v}); clearTimeout(namer.current); namer.current = setTimeout(() => { send(`/api/editor/${pid}`, {name: v}, "PUT").catch(x => app.say(x.message, "bad")); }, 700); }} />
        <button type="button" className="cv-ib" title="Undo (Ctrl Z)" aria-label="Undo" disabled={!past.current.length} onClick={undo}><E n="undo" /></button>
        <button type="button" className="cv-ib" title="Redo (Ctrl Shift Z)" aria-label="Redo" disabled={!future.current.length} onClick={redo}><E n="redo" /></button>
        <span className="grow" />
        {!fromClip && <button type="button" className={`cv-pill${mode === "clip" ? " on" : ""}`} aria-pressed={mode === "clip"} title="Clipping mode: slide windows over a video and make clips from them" onClick={() => setMode(mode === "clip" ? "edit" : "clip")}><E n="split" size={18} /><span>Clipping mode</span></button>}
        <button type="button" className={`cv-pill${chat ? " on" : ""}`} aria-pressed={chat} title="AI chat: tell an AI what to do with this video" onClick={() => showChat(!chat)}><E n="spark" size={18} /><span>AI chat</span></button>
        <button type="button" className="cv-pill" title="Show Potential Clips" onClick={() => setPanel("clips")}><E n="spark" size={18} /><span>Show Potential Clips</span></button>
        {project.export?.state === "done" && <a className="cv-pill" title="Download the exported file" href={`/media/editor/${pid}/${project.export.file || "export.mp4"}?download=1&v=${project.export.at}`} download><E n="down" size={18} /><span>Download</span></a>}
        {mode === "edit" && <button type="button" className="cv-pill solid" title={fromClip ? "Save: make the clip again with these changes (Ctrl E)" : "Export (Ctrl E)"} disabled={exporting || !end} onClick={askExport}>{exporting ? `Exporting ${percentDone}%` : fromClip ? "Save" : "Export"}</button>}
        {exporting && <i className="cv-progress" style={{width: `${percentDone}%`}} />}
      </header>

      <nav className="cv-rail" aria-label="Add to the video">
        <Tool icon="design" label={t.shape} hint="The shape of the video" on={panel === "design"} onClick={() => open("design")} />
        <Tool icon="upload" label="Uploads" on={panel === "uploads"} onClick={() => open("uploads")} />
        <Tool icon="text" label="Text" on={panel === "text"} onClick={() => open("text")} />
        <Tool icon="shapes" label="Shapes" on={panel === "shapes"} onClick={() => open("shapes")} />
        <Tool icon="spark" label="AI clips" hint="Let the AI find the best moments" on={panel === "clips"} onClick={() => open("clips")} />
        <Tool icon="keys" label="Keys" hint="?" on={panel === "keys"} className="desk end" onClick={() => open("keys")} />
      </nav>

      {panel && <aside className="cv-panel" aria-label={titles[panel]}>
        <header><b>{titles[panel]}</b><button type="button" className="cv-ib" onClick={() => setPanel("")} aria-label="Close panel"><E n="close" size={16} /></button></header>
        {panel === "uploads" && <Uploads pid={pid} project={project} assets={assets} videos={videos} adding={adding} onBrowse={() => file.current?.click()}
          onLink={addLink} onFromVideo={fromVideo} onUse={use} onRemove={removeFile} />}
        {panel === "text" && <TextPanel onAdd={write} />}
        {panel === "shapes" && <ShapesPanel pen={pen} elements={elements} onUse={takeElement} onDesign={design} onElements={reread} onPen={() => { setPen(p => !p); closeSheet(); }} onAdd={(name, look) => put({...look, name})} onPlane={plane} />}
        {panel === "design" && <Design timeline={t} styles={app.status.styles || {}} onChange={change} />}
        {panel === "clips" && <PotentialClips pid={pid} assets={assets} analysis={project.analysis || {}} onProject={news}
          onAdd={(a, start, len) => change(addToMain(now.current!, a, start, len))} />}
        {panel === "keys" && <Shortcuts />}
      </aside>}

      {mode === "clip" && <ClipMode pid={pid} project={project} assets={assets} shape={t.shape} onProject={news} onUploads={() => open("uploads")} />}
      {mode === "edit" && <section className="cv-stage" aria-label="Preview">
        {(many || item) && <div className="cv-context">
          {many ? <ManyBar count={picks.length} tied={tied(t, picks)} tool={tool} onKeep={drawnPicks ? keepIt : undefined} onTool={setTool} onTie={bind} onCopy={dup} onDelete={() => drop()} onRipple={() => drop(true)} onDone={() => setSel(null)} />
            : item ? <ContextBar sel={sel!} item={item} asset={asset} first={sel!.kind === "main" && t.main[0]?.id === item.id} tool={tool} local={here.local} onTool={setTool} onChange={set} onSplit={cut} onCopy={dup}
            onDelete={() => drop()} onRipple={() => drop(true)} onKey={keyframe} onStill={still} onExtract={extract} onKeep={drawnPicks ? keepIt : undefined} onDone={() => setSel(null)} />
            : null}
        </div>}
        {item && !many && !item.gap && tool && <ToolCard key={item.id} sel={sel!} item={item} asset={asset} assets={assets} onTimeline={change} tool={tool} local={here.local} timeline={t} onClose={() => setTool("")} onLive={live} onDone={done} onChange={set} />}
        {many && tool === "speed" && <div className="cv-card" role="group" aria-label="Speed">
          <header><b>Speed</b><button type="button" className="cv-ib" onClick={() => setTool("")} aria-label="Close"><E n="close" size={16} /></button></header>
          <VStack gap={2}><Pace timeline={t} picks={picks} assets={assets} onChange={change} /></VStack>
        </div>}
        <div className="cv-canvas" onPointerDown={e => { if (e.target === e.currentTarget || (e.target as HTMLElement).classList.contains("ed-stage-wrap")) setSel(null); }}>
          <Stage pid={pid} timeline={t} assets={assets} time={time} playing={playing} picks={picks} clock={clock} pen={pen} onPen={drawn} onSelect={setSel} onLive={live} onDone={done} onEdit={editWords} />
        </div>
        {drawing && <div className="cv-note"><Banner status="info" title={drawing} /></div>}
        {project.export?.state === "error" && <div className="cv-note"><Banner status="error" title={project.export.error} /></div>}
      </section>}

      {mode === "edit" && <section className="cv-time" aria-label="Timeline">
        <div className="cv-bar">
          <button type="button" className="cv-play" disabled={!end} onClick={toggle} aria-label={playing ? "Pause" : "Play"} title={`${playing ? "Pause" : "Play"} (Space)`}><E n={playing ? "pause" : "play"} size={16} /></button>
          <span className="cv-clock">{stamp(at)} / {stamp(end)}</span>
          <div className="cv-edit">
          {barButton("split", "Split", "Cut in two at the playhead (S)", !end, cut)}
          {barButton("trimLeft", "Trim left", "Remove what is left of the playhead, leaving a gap (Q)", !end, () => away("left"))}
          {barButton("trimRight", "Trim right", "Remove what is right of the playhead, leaving a gap (W)", !end, () => away("right"))}
          {barButton("trash", "Delete", "Delete what is selected, leaving a gap (Delete)", !item, () => drop(), "Delete selected")}
          <button type="button" className={`cv-ib cv-named${stretch ? " on" : ""}`} aria-pressed={stretch} title="Stretch: dragging an end changes the speed instead of cutting (R). Without it, hold Alt to swap the two" onClick={() => setStretch(!stretch)}><E n="stretch" /><span>Stretch</span></button>
          <span className="cv-sep" />
          <span className="cv-ripple" title="Ripple: what comes after moves back, so no gap is left">Close gap</span>
          {barButton("rippleLeft", "Left", "Ripple trim left: remove it and close the gap (Shift Q)", !end, () => away("left", true), "Ripple trim left")}
          {barButton("rippleRight", "Right", "Ripple trim right: remove it and close the gap (Shift W)", !end, () => away("right", true), "Ripple trim right")}
          {barButton("rippleTrash", "Delete", "Ripple delete: take it out and close the gap (Shift Delete)", !item, () => drop(true), "Ripple delete")}
          </div>
          <span className="grow" />
          <button type="button" className="cv-ib" title="Zoom out (Ctrl −)" aria-label="Zoom out" onClick={() => zoomBy(0.8)}><E n="minus" size={16} /></button>
          <div className="cv-zoom"><Slider label="Timeline zoom" isLabelHidden min={Math.log(PPS[0])} max={Math.log(PPS[1])} step={0.05} value={Math.log(pps)} onChange={v => setPps(Math.exp(v))} valueDisplay="none" /></div>
          <button type="button" className="cv-ib" title="Zoom in (Ctrl +)" aria-label="Zoom in" onClick={() => zoomBy(1.25)}><E n="plus" size={16} /></button>
          <button type="button" className="cv-ib" title="Fit the whole video (Shift Z)" aria-label="Fit the whole video" onClick={() => fit()}><E n="frame" size={18} /></button>
        </div>
        <Tracks pid={pid} timeline={t} assets={assets} time={at} pps={pps} picks={picks} box={tracks} stretch={stretch} onTransition={id => {
            const n = t.main.findIndex(x => x.id === id), long = t.main[n].transition?.len || 0.5;
            setSel({kind: "main", id}, true); seek(startOf(t, "main", n) + long / 2); setTimeout(() => setTool("transition"), 0);
          }} onSelect={setSel} onPick={setChosen} onSeek={seek} onLive={live} onDone={done}
          onZoom={zoomBy} onAdd={() => setPanel("uploads")} onEdit={editWords} />
      </section>}

      {chat && mode === "edit" && <AiChat pid={pid} time={at} job={job} onJob={() => setJob(null)} onSaved={reread} timeline={() => now.current!} onClose={() => showChat(false)}
        onResult={(next, assets) => { setProject((p: any) => ({...p, assets})); if (next) { setSel(null); change(next); } }} />}
      <input ref={file} type="file" hidden multiple accept="video/*,audio/*,image/png,image/jpeg,image/webp,.mkv" onChange={e => { bring(e.target.files); e.target.value = ""; }} />
      <ExportDialog open={sending} onClose={() => setSending(false)} formats={formats.current} shape={t.shape} onExport={doExport} />
    </main>
  );
}
