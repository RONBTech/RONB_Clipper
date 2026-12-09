import {useRef, useState} from "react";
import {Popover} from "@astryxdesign/core/Popover";
import {useApp} from "./store";
import {Ic} from "./Ic";
import {avatarUrl, liveOn} from "./api";
import {Bell} from "./Bell";

/* The dock at the bottom of the screen. Icons only; the name shows above an icon on hover, and the icon under the
   pointer swells a little, like the Mac dock. Phones and touch screens keep them still. */
export function Dock() {
  const app = useApp();
  const ref = useRef<HTMLElement>(null);
  const [big, setBig] = useState<EventTarget | null>(null);
  const {route, creators, jobs, status} = app;
  const working = jobs.filter(j => ["queued", "running"].includes(j.status)).length;
  const ai = status.ai;
  const onMove = (e: React.PointerEvent) => {
    if (e.pointerType !== "mouse" || innerWidth <= 900) return setBig(null);
    setBig((e.target as HTMLElement).closest(".dk") || null);
  };
  const item = (key: string, tip: string, on: boolean, click: () => void, content: React.ReactNode, badge?: React.ReactNode, extra = "") => (
    <button key={key} type="button" className={`dk ${on ? "on" : ""} ${extra}`} data-tip={tip} aria-label={tip} onClick={click}
      ref={el => { if (el) el.style.setProperty("--sz", big === el ? "78px" : ""); }}>
      {content}{badge}
    </button>
  );
  return (
    <div className="dock-wrap">
      <div className="dock-logo"><img src="/brand/favicon.svg" alt="RONB Clips" /></div>
      <nav className="dock" aria-label="Main" ref={ref} onPointerMove={onMove} onPointerLeave={() => setBig(null)}>
        {item("home", "Home", route.view === "overview", () => app.go("overview"), <Ic n={route.view === "overview" ? "home_f" : "home"} size={24} />)}
        {item("library", "All videos", route.view === "library", () => app.go("library"), <Ic n={route.view === "library" ? "film_f" : "film"} size={24} />,
          working ? <span className="dk-badge work" title={`${working} working now`}><i /></span> : jobs.length ? <span className="dk-badge">{jobs.length > 99 ? "99+" : jobs.length}</span> : null)}
        <span className="dk-sep" />
        {creators.map(c => {
          const rec = !!c.live_job, live = liveOn(c).length > 0;
          const pic = c.profile?.pic && c.profile.channel === c.channel;
          return item("c:" + c.id, c.name, route.view === "c:" + c.id, () => app.go("c:" + c.id),
            pic ? <img className="dk-pic" src={avatarUrl(c)} alt="" /> : <span className="dk-pic dk-ini">{c.name.trim().slice(0, 2).toUpperCase()}</span>,
            rec || live ? <span className={`dk-badge live ${rec ? "rec" : ""}`} title={rec ? "Recording now" : "Live"}><i /></span> : null, "av");
        })}
        {item("new", "New creator", false, app.openNewCreator, <Ic n="plusc" size={24} />)}
        <span className="dk-sep" />
        {ai && item("ai", ai.ready ? `AI: ${ai.provider || "ready"}, ${ai.today_calls || 0} calls today` : "The AI is not set up", route.view === "usage", () => app.go("usage"), <Ic n="bolt" size={24} />,
          ai.ready ? null : <span className="dk-badge warn">!</span>, "ai")}
        {item("settings", "Settings", route.view === "settings", () => app.go("settings"), <Ic n="cog" size={24} />)}
        <span className="dk-wrap"><Popover placement="above" alignment="center" width={380} padding={0} label="Notifications" content={<Bell />}
          isOpen={undefined as any}>
          <button type="button" className="dk" data-tip="Notifications" aria-label={`Notifications${status.unread ? `, ${status.unread} new` : ""}`}>
            <Ic n="bell" size={24} />{status.unread ? <span className="dk-badge">{status.unread > 9 ? "9+" : status.unread}</span> : null}
          </button>
        </Popover></span>
      </nav>
    </div>
  );
}
