/* Talking to the server, plus the small helpers every page shares. */

export async function api(path: string, opt?: RequestInit) {
  let r: Response;
  try { r = await fetch(path, opt); }
  catch (e) {
    // The browser only says "Failed to fetch". Say what is going on, and keep it a TypeError: callers retry on that.
    if (e instanceof TypeError) throw new TypeError("Can't reach RONB Clips. Check that it is still running, then try again.");
    throw e;
  }
  if (r.status === 401) { location.href = "/"; throw new Error("Please open RONB Clips locally."); }
  if (!r.ok) {
    let d: any = r.statusText;
    try { d = (await r.json()).detail || d; } catch { /* keep the status text */ }
    const first = Array.isArray(d) ? d[0] : null;
    throw Object.assign(new Error(typeof d === "string" ? d : first ? `${(first.loc || []).slice(1).join(" ")} ${first.msg}`.trim() : "Something went wrong"), {status: r.status});
  }
  return r.json();
}
export const send = (path: string, body?: any, method = "POST") =>
  api(path, {method, headers: {"Content-Type": "application/json"}, body: JSON.stringify(body ?? {})});

/* A long call answers with a task id first. Wait for the task and give back its result (or its error). */
export async function taskResult(started: any) {
  const id = typeof started === "string" ? started : started?.id;
  if (!id) throw new Error("That job did not start. Try again.");
  const url = "/api/tasks/" + encodeURIComponent(id);
  for (let n = 0; n < 600; n++) {
    const t = await api(url);
    if (t.status === "done") return t.result;
    if (t.status === "error" || t.status === "missing") throw new Error(t.error || "That job is gone. Try again.");
    await new Promise(r => setTimeout(r, 500));
  }
  throw new Error("That job is taking a long time. Check back in a moment.");
}

export const fmt = (s: number) => {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s % 60).padStart(2, "0");
};
export const clock = (t: number) => new Date(t * 1000).toLocaleString([], {weekday: "short", hour: "2-digit", minute: "2-digit"});
export const when = (t: number) => new Date(t * 1000).toLocaleString([], {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"});
export const fmtK = (n: any) => (n = Number(n) || 0) >= 1e6 ? (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M" : n >= 1e3 ? (n / 1e3).toFixed(1).replace(/\.0$/, "") + "K" : String(n);
export const ago = (t: number) => {
  const s = Date.now() / 1000 - t;
  return s < 60 ? "just now" : s < 3600 ? Math.floor(s / 60) + " min ago" : s < 86400 ? Math.floor(s / 3600) + " h ago" : new Date(t * 1000).toLocaleDateString([], {day: "numeric", month: "short"});
};
export const avatarUrl = (c: any, k?: string) =>
  `/api/creators/${encodeURIComponent(c.id)}/avatar?${k ? "p=" + k + "&" : ""}v=${Math.round(((k ? c.profiles?.[k] : c.profile) || {}).at || 0)}`;
export const greeting = () => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };

export function zipDownload(ids: string[], say: (m: string, kind?: string) => void) {
  if (!ids.length) return say("None of those clips are ready to download yet.");
  if (ids.length > 150) return say("That is a lot at once. Download up to 150 clips at a time.", "bad");
  say(ids.length === 1 ? "Preparing your clip…" : `Preparing ${ids.length} clips as one download…`, "ok");
  const a = document.createElement("a");
  a.href = "/api/clips.zip?ids=" + encodeURIComponent(ids.join(","));
  a.download = ""; document.body.append(a); a.click(); a.remove();
}

/* ---- addresses: the same ones the old page used, so links and bookmarks keep working */
export const ROUTES: Record<string, string> = {overview: "", library: "videos", editor: "editor", settings: "settings", usage: "usage"};
export type Route = {view: string; tab: string | null};
export function pathFor(v: string, tab?: string | null) {
  if (v.startsWith("c:")) return `/creators/${encodeURIComponent(v.slice(2))}${tab && tab !== "clips" ? "/" + tab : ""}`;
  if (v === "settings") return "/settings" + (tab ? "/" + tab : "");
  if (v === "editor") return "/editor" + (tab && tab !== "clips" ? "/" + tab : "");
  return "/" + (ROUTES[v] ? ROUTES[v] : "");
}
export function fromPath(path: string): Route {
  const m = path.match(/^\/creators\/([^/]+)(?:\/(setup|activity|clips))?\/?$/);
  if (m) return {view: "c:" + decodeURIComponent(m[1]), tab: m[2] || "clips"};
  const ed = path.match(/^\/editor\/(p[0-9a-f]{16})\/?$/);
  if (ed) return {view: "editor", tab: ed[1]};
  const st = path.match(/^\/settings(?:\/(ai|assistants|speech|apps|storage))?\/?$/);
  if (st) return {view: "settings", tab: st[1] || "ai"};
  const k = Object.keys(ROUTES).find(x => ROUTES[x] && path.replace(/\/$/, "") === "/" + ROUTES[x]);
  return {view: k || "overview", tab: "clips"};
}

/* ---- the streaming sites */
export const PLAT: Record<string, {name: string; bg: string; fg: string; hint: string; svg: string}> = {
  youtube: {name: "YouTube", bg: "#FF0000", fg: "#fff", hint: "https://www.youtube.com/@name",
    svg: '<path fill="currentColor" d="M23.5 6.19a3.02 3.02 0 0 0-2.12-2.14C19.5 3.55 12 3.55 12 3.55s-7.5 0-9.38.5A3.02 3.02 0 0 0 .5 6.19C0 8.07 0 12 0 12s0 3.93.5 5.81a3.02 3.02 0 0 0 2.12 2.14c1.88.5 9.38.5 9.38.5s7.5 0 9.38-.5a3.02 3.02 0 0 0 2.12-2.14C24 15.93 24 12 24 12s0-3.93-.5-5.81zM9.55 15.57V8.43L15.82 12l-6.27 3.57z"/>'},
  twitch: {name: "Twitch", bg: "#9146FF", fg: "#fff", hint: "https://www.twitch.tv/name",
    svg: '<path fill="currentColor" d="M11.57 4.71h1.72v5.15h-1.72zm4.72 0H18v5.15h-1.71zM6 0 1.71 4.29v15.42h5.15V24l4.28-4.29h3.43L22.29 12V0zm14.57 11.14-3.43 3.43h-3.43l-3 3v-3H6.86V1.71h13.71z"/>'},
  kick: {name: "Kick", bg: "#0B0E0F", fg: "#53FC18", hint: "https://kick.com/name",
    svg: '<path fill="currentColor" d="M1.5 1.5h7v6h2.5V5h2.5V2.5H16v-1h6.5v7H20V11h-2.5v2H20v2.5h2.5v7H16v-1h-2.5V19H11v-2.5H8.5v6h-7z"/>'},
};
export const liveOn = (c: any): [string, any][] =>
  Object.entries(c.profiles || {}).filter(([k, p]: [string, any]) => p.live && c.channels?.[k] === p.channel)
    .sort(([, p]: any) => p.channel === c.channel ? -1 : 1) as [string, any][];
