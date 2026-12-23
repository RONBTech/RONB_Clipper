/* The app's shared, live state: what the server says, where we are, and the few things every page can ask for. */
import {createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode} from "react";
import {AlertDialog} from "@astryxdesign/core/AlertDialog";
import {Dialog, DialogHeader} from "@astryxdesign/core/Dialog";
import {Button} from "@astryxdesign/core/Button";
import {TextInput} from "@astryxdesign/core/TextInput";
import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {HStack} from "@astryxdesign/core/HStack";
import {useToast} from "@astryxdesign/core/Toast";
import {api, send, taskResult, fromPath, pathFor, type Route} from "./api";

export type Kind = "" | "ok" | "bad";
type Confirm = {title: string; text: string; ok: string; danger?: boolean; typed?: string; resolve: (v: boolean) => void};

export type App = {
  status: any; jobs: any[]; creators: any[]; accounts: any[]; overview: any; usage: any;
  route: Route; creator: any | null; booting: string; problem: string;
  go: (view: string, tab?: string | null, fromHistory?: boolean) => void;
  tick: () => Promise<boolean>;
  refreshStatus: () => Promise<void>;
  loadOverview: () => Promise<void>;
  loadUsage: () => Promise<void>;
  say: (msg: string, kind?: Kind) => void;
  confirm: (title: string, text: string, ok?: string, danger?: boolean) => Promise<boolean>;
  confirmTyped: (title: string, text: string, typed: string, ok: string) => Promise<boolean>;
  sel: Set<string>; setSel: (s: Set<string>) => void;
  clipOpen: {jid: string; cid: string} | null; openClip: (jid: string, cid: string) => void; closeClip: () => void;
  patchJobs: (fn: (jobs: any[]) => any[]) => void;
  patchCreators: (fn: (c: any[]) => any[]) => void;
  jobOf: (id: string) => any;
  openNewCreator: () => void; newCreatorOpen: boolean; closeNewCreator: () => void;
  openUpdate: () => void; updateOpen: boolean; closeUpdate: () => void;
  linkDraft: string; setLinkDraft: (s: string) => void;
  setUnsaved: (on: boolean) => void;   // a page with edits not saved yet says so, so leaving it can ask first
};

const Ctx = createContext<App>(null as any);
export const useApp = () => useContext(Ctx);

const mergeJobs = (have: any[], changed: any[]) => {
  // The server only sends the videos that changed. Put those in place of the old copies and keep the rest.
  if (!changed.length) return have;
  const by = new Map(have.map(j => [j.id, j]));
  changed.forEach(j => by.set(j.id, j));
  return [...by.values()].sort((a, b) => b.created - a.created);
};

export function AppProvider({children}: {children: ReactNode}) {
  const toast = useToast();
  const [status, setStatus] = useState<any>({styles: {}, layouts: {}});
  const [jobs, setJobs] = useState<any[]>([]);
  const [creators, setCreators] = useState<any[]>([]);
  const [accounts, setAccounts] = useState<any[]>([]);
  const [overview, setOverview] = useState<any>(null);
  const [usage, setUsage] = useState<any>(null);
  const [route, setRoute] = useState<Route>(() => fromPath(location.pathname));
  const [booting, setBooting] = useState("Loading RONB Clips…");
  const [problem, setProblem] = useState("");
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [clipOpen, setClipOpen] = useState<{jid: string; cid: string} | null>(null);
  const [newCreatorOpen, setNewCreatorOpen] = useState(false);
  const [updateOpen, setUpdateOpen] = useState(false);
  const [linkDraft, setLinkDraft] = useState("");
  const [confirmState, setConfirmState] = useState<Confirm | null>(null);
  const [typedValue, setTypedValue] = useState("");
  const syncV = useRef("");
  const routeRef = useRef(route); routeRef.current = route;
  const unsaved = useRef(false), askRef = useRef<(t: string, x: string, ok: string) => Promise<boolean>>(async () => true);
  const statusRef = useRef(status); statusRef.current = status;

  const say = useCallback((msg: string, kind: Kind = "") => { if (msg) toast({body: msg, type: kind === "bad" ? "error" : "info"}); }, [toast]);

  const go: App["go"] = useCallback((view: string, tab?: string | null, fromHistory?: boolean) => {
    const v = view, t = tab || (view.startsWith("c:") ? "clips" : view === "settings" ? "ai" : "clips");
    if (unsaved.current && !fromHistory && (v !== routeRef.current.view || t !== routeRef.current.tab)) {
      askRef.current("Leave without saving?", "You changed something here and have not saved it yet. If you leave now, those changes are lost.", "Leave")
        .then(ok => { if (ok) { unsaved.current = false; go(v, t); } });
      return;
    }
    setRoute({view: v, tab: t});
    if (!fromHistory) { const url = pathFor(v, t); if (location.pathname !== url) history.pushState({v, t}, "", url); }
  }, []);
  // A new page starts at its top. This waits until the page has changed: the window's smooth scrolling would otherwise be cut short.
  useEffect(() => { document.getElementById("main")?.scrollTo({top: 0, behavior: "instant" as ScrollBehavior}); }, [route.view, route.tab]);
  useEffect(() => {
    const pop = () => go(fromPath(location.pathname).view, fromPath(location.pathname).tab, true);
    addEventListener("popstate", pop); return () => removeEventListener("popstate", pop);
  }, [go]);

  // closing or reloading the window with unsaved changes asks too
  useEffect(() => {
    const ask = (e: BeforeUnloadEvent) => { if (unsaved.current) e.preventDefault(); };
    addEventListener("beforeunload", ask); return () => removeEventListener("beforeunload", ask);
  }, []);
  // Any failed action that no page caught would otherwise do nothing at all. Tell the person what went wrong.
  useEffect(() => {
    const lost = (e: PromiseRejectionEvent) => {
      if (e.reason instanceof Error && e.reason.message) { e.preventDefault(); say(e.reason.message, "bad"); }
    };
    addEventListener("unhandledrejection", lost); return () => removeEventListener("unhandledrejection", lost);
  }, [say]);

  const refreshStatus = useCallback(async () => { setStatus(await api("/api/status")); }, []);

  const loadOverview = useCallback(async () => { setOverview(await api("/api/overview")); }, []);
  const loadUsage = useCallback(async () => {
    const u = await api("/api/usage"); setUsage(u);
    setStatus((s: any) => ({...s, ai: {...s.ai, ready: u.ready, provider: u.provider, model: u.model, today_calls: u.today_calls, today_tokens: u.today_tokens}}));
  }, []);

  const tick = useCallback(async () => {
    try {
      const got = await api("/api/sync?v=" + encodeURIComponent(syncV.current || ""));
      syncV.current = got.v;
      if (!got.jobs) { setProblem(""); return true; }          // nothing of ours changed on the server
      const cs = (got.creators as any[]).map(c => {
        if (c.channels) return c;
        const u = c.channel || "", k = /youtu/i.test(u) ? "youtube" : /twitch/i.test(u) ? "twitch" : /kick/i.test(u) ? "kick" : "";
        return {...c, channels: k ? {[k]: u} : {}};
      });
      setJobs(prev => got.jobs_full ? got.jobs : mergeJobs(prev, got.jobs));
      setCreators(cs); setAccounts(got.accounts);
      setStatus((s: any) => ({...s, ...(got.ai ? {ai: got.ai} : {}), ...(got.unread != null ? {unread: got.unread} : {})}));
      if (routeRef.current.view === "overview") loadOverview().catch(() => {});
      setProblem("");
      return true;
    } catch (e: any) { setProblem(`Could not refresh the app: ${e.message}`); return false; }
  }, [loadOverview]);

  // first load
  useEffect(() => {
    (async () => {
      try { await refreshStatus(); } catch (e: any) { setProblem(`Could not load app status: ${e.message}`); }
      const q = new URLSearchParams(location.search);
      if (q.get("task")) {
        const tid = q.get("task")!, pf = q.get("platform") || "Account";
        history.replaceState(null, "", location.pathname);
        setTimeout(async () => {
          try { const r = await taskResult(tid); say(`${r?.name || pf} is connected. Pick it in a creator's Setup to post there.`, "ok"); }
          catch (err: any) { say(err.message, "bad"); }
        }, 300);
      } else if (q.get("connect_error")) {
        const err = q.get("connect_error")!; history.replaceState(null, "", location.pathname);
        setTimeout(() => say(err, "bad"), 300);
      }
      await tick();
      setBooting("");
      try { const link = sessionStorage.getItem("ronbclips_link"); if (link) { sessionStorage.removeItem("ronbclips_link"); setLinkDraft(link); go("overview"); say("Your link is ready. Press Make clips.", "ok"); } } catch { /* no saved link */ }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // quick while something is being made, relaxed otherwise, slow when the tab is in the background
  useEffect(() => {
    let stop = false, timer: any;
    const loop = () => {
      const active = jobs.some(j => ["queued", "running", "live"].includes(j.status) || j.clips.some((c: any) => c.status === "queued" || c.status === "rendering"));
      const waiting = creators.some(c => (c.channels && Object.keys(c.channels).length && !c.profile?.pic) || (c.live_job && !jobs.some(j => j.id === c.live_job)));
      timer = setTimeout(async () => { await tick(); if (!stop) loop(); }, document.hidden ? 20000 : waiting ? 1000 : active ? 2000 : 4000);
    };
    loop(); return () => { stop = true; clearTimeout(timer); };
  }, [jobs, creators, tick]);
  useEffect(() => {
    const back = () => { if (!document.hidden) tick(); };
    document.addEventListener("visibilitychange", back); addEventListener("focus", back);
    return () => { document.removeEventListener("visibilitychange", back); removeEventListener("focus", back); };
  }, [tick]);
  useEffect(() => { const t = setInterval(() => { refreshStatus().catch(() => {}); }, 15000); return () => clearInterval(t); }, [refreshStatus]);
  useEffect(() => { if (route.view === "overview") loadOverview().catch(() => {}); if (route.view === "usage") loadUsage().catch(() => {}); }, [route.view, loadOverview, loadUsage]);
  useEffect(() => { if (route.view.startsWith("c:") && creators.length && !creators.some(c => "c:" + c.id === route.view)) go("overview"); }, [creators, route.view, go]);

  /* Opened a moment later on purpose: a button's clickAction holds back every change to the page until it is finished, and
     it is not finished until this box is answered. Opened straight away, the box would never show and the button would spin. */
  const confirm = useCallback((title: string, text: string, ok = "Confirm", danger = false) =>
    new Promise<boolean>(resolve => setTimeout(() => { setTypedValue(""); setConfirmState({title, text, ok, danger, resolve}); })), []);
  const confirmTyped = useCallback((title: string, text: string, typed: string, ok: string) =>
    new Promise<boolean>(resolve => setTimeout(() => { setTypedValue(""); setConfirmState({title, text, ok, danger: true, typed, resolve}); })), []);
  const settle = (v: boolean) => { confirmState?.resolve(v); setConfirmState(null); };
  askRef.current = (title, text, ok) => confirm(title, text, ok, true);

  const creator = useMemo(() => route.view.startsWith("c:") ? creators.find(c => "c:" + c.id === route.view) || null : null, [route.view, creators]);
  const app: App = {
    status, jobs, creators, accounts, overview, usage, route, creator, booting, problem, go, tick, refreshStatus, loadOverview, loadUsage, say, confirm, confirmTyped,
    sel, setSel, clipOpen, openClip: (jid, cid) => setClipOpen({jid, cid}), closeClip: () => setClipOpen(null),
    patchJobs: fn => setJobs(fn), patchCreators: fn => setCreators(fn), jobOf: id => jobs.find(j => j.id === id),
    openNewCreator: () => setNewCreatorOpen(true), newCreatorOpen, closeNewCreator: () => setNewCreatorOpen(false),
    openUpdate: () => setUpdateOpen(true), updateOpen, closeUpdate: () => setUpdateOpen(false), linkDraft, setLinkDraft,
    setUnsaved: on => { unsaved.current = on; },
  };
  const typedOk = !confirmState?.typed || typedValue.trim().toLowerCase() === confirmState.typed.toLowerCase();
  return (
    <Ctx.Provider value={app}>
      {children}
      {confirmState && !confirmState.typed && (
        <AlertDialog isOpen title={confirmState.title} description={confirmState.text} actionLabel={confirmState.ok}
          actionVariant={confirmState.danger ? "destructive" : "primary"} onAction={() => settle(true)} onOpenChange={o => { if (!o) settle(false); }} />
      )}
      {confirmState?.typed && (
        <Dialog isOpen purpose="form" width={440} onOpenChange={o => { if (!o) settle(false); }}>
          <DialogHeader title={confirmState.title} onOpenChange={o => { if (!o) settle(false); }} />
          <VStack gap={4} padding={4}>
            <Text color="secondary">{confirmState.text}</Text>
            <TextInput label={`Type "${confirmState.typed}" to confirm`} value={typedValue} onChange={setTypedValue} hasAutoFocus />
            <HStack gap={2} justify="end">
              <Button label="Cancel" variant="ghost" onClick={() => settle(false)} />
              <Button label={confirmState.ok} variant="destructive" isDisabled={!typedOk} onClick={() => settle(true)} />
            </HStack>
          </VStack>
        </Dialog>
      )}
    </Ctx.Provider>
  );
}
export {send, api, taskResult};
