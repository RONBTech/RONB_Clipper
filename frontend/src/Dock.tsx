import {useRef, useState} from "react";
import {Popover} from "@astryxdesign/core/Popover";
import {useApp} from "./store";
import {Ic} from "./Ic";
import {avatarUrl, liveOn} from "./api";
import {Bell} from "./Bell";

/* The menu: a dock floating at the bottom of the window, like the Mac's. Icons only. The name of the icon under the
   pointer shows above it, that icon and its neighbours swell, and a dot marks the page you are on. Phones and touch
   screens, and anyone who asked their computer for less motion, get icons that keep still. */
const SWELL = 0.62;   // how much bigger the icon right under the pointer gets
const REACH = 64;     // how far from the pointer (in pixels) the swell reaches

export function Dock() {
  const app = useApp();
  const nav = useRef<HTMLElement>(null), bubble = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState(false), [bell, setBell] = useState(false);
  const {route, creators, jobs, status} = app;
  const working = jobs.filter(j => ["queued", "running"].includes(j.status)).length;
  const ai = status.ai;
  const many = creators.length > 5;   // too many pictures for the dock: they move into one list

  const hide = () => {
    nav.current?.parentElement?.style.setProperty("--grow", "0px");
    nav.current?.querySelectorAll<HTMLElement>(".dk, .dk-sep").forEach(el => { el.style.transform = ""; });
    bubble.current?.classList.remove("show");
  };
  const say = (el: HTMLElement, cx: number, top: number) => {
    const t = bubble.current; if (!t) return;
    t.textContent = el.dataset.tip || "";
    t.style.left = `${cx}px`; t.style.top = `${top}px`;
    t.classList.add("show");
  };
  // Each icon grows by how near the pointer is, and the icons beside it move apart to make room.
  const swell = (e: React.PointerEvent) => {
    const n = nav.current;
    if (!n || e.pointerType !== "mouse" || innerWidth <= 900 || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const box = n.getBoundingClientRect();
    const rows = [...n.querySelectorAll<HTMLElement>(".dk, .dk-sep")].map(el => {
      const w = el.offsetWidth, h = el.offsetHeight;
      return {el, w, h, dk: el.classList.contains("dk"), cx: box.left + el.offsetLeft + w / 2, bottom: box.top + el.offsetTop + h};
    });
    const sz = rows.map(r => (r.dk ? 1 + SWELL * Math.exp(-(((e.clientX - r.cx) / REACH) ** 2)) : 1));
    const extra = rows.map((r, i) => (sz[i] - 1) * r.w);
    const total = extra.reduce((a, b) => a + b, 0);
    let before = 0, near = -1;
    rows.forEach((r, i) => {
      r.el.style.transform = `translateX(${before + extra[i] / 2 - total / 2}px) scale(${sz[i]})`;
      if (r.dk && Math.abs(e.clientX - r.cx) < r.w / 2 + 5 && (near < 0 || sz[i] > sz[near])) near = i;
      before += extra[i];
    });
    n.parentElement?.style.setProperty("--grow", `${total}px`);   // the dock widens, and the logo beside it steps aside
    if (near < 0) return bubble.current?.classList.remove("show");
    const r = rows[near];
    say(r.el, r.cx + (rows.slice(0, near).reduce((a, _, i) => a + extra[i], 0) + extra[near] / 2 - total / 2), r.bottom - r.h * sz[near] - 10);
  };
  const focused = (e: React.FocusEvent) => {
    const el = (e.target as HTMLElement).closest<HTMLElement>(".dk");
    if (!el || !nav.current || !el.matches(":focus-visible") || innerWidth <= 900) return;
    const box = nav.current.getBoundingClientRect();
    say(el, box.left + el.offsetLeft + el.offsetWidth / 2, box.top + el.offsetTop - 10);
  };

  const item = (key: string, tip: string, on: boolean, click: () => void, content: React.ReactNode, badge?: React.ReactNode, extra = "") => (
    <button key={key} type="button" className={`dk ${on ? "on" : ""} ${extra}`} data-tip={tip} aria-label={tip} aria-current={on ? "page" : undefined} onClick={click}>
      {content}{badge}
    </button>
  );
  const face = (c: any) => c.profile?.pic && c.profile.channel === c.channel
    ? <img className="dk-pic" src={avatarUrl(c)} alt="" />
    : <span className="dk-pic dk-ini">{c.name.trim().slice(0, 2).toUpperCase()}</span>;
  const mark = (c: any) => {
    const rec = !!c.live_job, live = liveOn(c).length > 0;
    return rec || live ? <span className={`dk-badge live ${rec ? "rec" : ""}`} title={rec ? "Recording now" : "Live"}><i /></span> : null;
  };
  const onCreator = route.view.startsWith("c:");
  const anyLive = creators.some(c => c.live_job || liveOn(c).length);

  return (
    <>
    <div className="dock-wrap">
      <div className="dock-logo"><img src="/brand/favicon.svg" alt="RONB Clips" /></div>
      <nav className="dock" aria-label="Main" ref={nav} onPointerMove={swell} onPointerLeave={hide} onFocus={focused} onBlur={hide}>
        {item("home", "Home", route.view === "overview", () => app.go("overview"), <Ic n={route.view === "overview" ? "home_f" : "home"} size={24} />)}
        {item("library", "All videos", route.view === "library", () => app.go("library"), <Ic n={route.view === "library" ? "film_f" : "film"} size={24} />,
          working ? <span className="dk-badge work" title={`${working} working now`}><i /></span> : jobs.length ? <span className="dk-badge">{jobs.length > 99 ? "99+" : jobs.length}</span> : null)}
        {item("editor", "Editor", route.view === "editor", () => app.go("editor"), <Ic n="scissors" size={24} />)}
        <span className="dk-sep" />
        {many
          ? <span className="dk-wrap"><Popover placement="above" alignment="center" width={300} padding={1} label="Creators" isOpen={more} onOpenChange={setMore}
              content={<div className="cl">
                {creators.map(c => <button key={c.id} type="button" className={`cl-row ${route.view === "c:" + c.id ? "on" : ""}`} onClick={() => { setMore(false); app.go("c:" + c.id); }}>
                  <span className="cl-pic">{face(c)}</span><span className="cl-name">{c.name}</span>
                  {c.live_job ? <span className="cl-tag live">Recording</span> : liveOn(c).length ? <span className="cl-tag live">Live</span> : null}
                </button>)}
              </div>}>
              <button type="button" className={`dk ${onCreator ? "on" : ""}`} data-tip="Creators" aria-label={`Creators, ${creators.length}`} aria-current={onCreator ? "page" : undefined}>
                <Ic n="users" size={24} /><span className="dk-badge">{creators.length}</span>{anyLive && <span className="dk-badge live corner"><i /></span>}
              </button>
            </Popover></span>
          : creators.map(c => item("c:" + c.id, c.name, route.view === "c:" + c.id, () => app.go("c:" + c.id), face(c), mark(c), "av"))}
        {item("new", "Add creator", false, app.openNewCreator, <Ic n="plusc" size={24} />)}
        <span className="dk-sep" />
        {ai && item("ai", "AI usage", route.view === "usage", () => app.go("usage"), <Ic n="bolt" size={24} />,
          ai.ready ? null : <span className="dk-badge warn" title="The AI is not set up yet">!</span>, "ai")}
        <span className="dk-wrap"><Popover placement="above" alignment="center" width={380} padding={0} label="Notifications" isOpen={bell} onOpenChange={setBell} content={<Bell shown={bell} onClose={() => setBell(false)} />}>
          <button type="button" className="dk" data-tip="Notifications" aria-label={`Notifications${status.unread ? `, ${status.unread} new` : ""}`}>
            <Ic n="bell" size={24} />{status.unread ? <span className="dk-badge">{status.unread > 9 ? "9+" : status.unread}</span> : null}
          </button>
        </Popover></span>
        {item("settings", "Settings", route.view === "settings", () => app.go("settings"), <Ic n="cog" size={24} />)}
      </nav>
    </div>
    <div className="dock-tip" ref={bubble} aria-hidden="true" />   {/* outside the dock: the dock is centred with a transform, which would move it */}
    </>
  );
}
