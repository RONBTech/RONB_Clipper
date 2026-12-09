import {useState} from "react";
import {Badge} from "@astryxdesign/core/Badge";
import {Button} from "@astryxdesign/core/Button";
import {Heading} from "@astryxdesign/core/Heading";
import {HStack} from "@astryxdesign/core/HStack";
import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp} from "./store";
import {Ic} from "./Ic";
import {useActions} from "./actions";
import {PLAT, fmtK, liveOn} from "./api";

export const PlatLogo = ({k, size = 28}: {k: string; size?: number}) => (
  <span className="plogo" style={{background: PLAT[k].bg, color: PLAT[k].fg, width: size, height: size}}><svg viewBox="0 0 24 24" aria-hidden="true" width={size * .58} height={size * .58} dangerouslySetInnerHTML={{__html: PLAT[k].svg}} /></span>
);
const playerSrc = (k: string, e: string) => {
  if (!e) return "";
  if (k === "twitch") return `https://player.twitch.tv/?channel=${encodeURIComponent(e)}&parent=${location.hostname}&muted=true&autoplay=true`;
  if (k === "youtube") return `https://www.youtube-nocookie.com/embed/${encodeURIComponent(e)}?autoplay=1&mute=1&playsinline=1`;
  if (k === "kick") return `https://player.kick.com/${encodeURIComponent(e)}?muted=true&autoplay=true`;
  return "";
};
const since = (ts: number) => { const m = Math.max(0, Math.round((Date.now() / 1000 - ts) / 60)); return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m`; };

/* The live player shown above a creator's clips while they are streaming. */
export function StreamPanel() {
  const app = useApp(), act = useActions();
  const c = app.creator;
  const [pick, setPick] = useState<Record<string, string>>({});
  if (!c) return null;
  const on = liveOn(c);
  if (!on.length) return null;
  const [k, p] = on.find(([x]) => x === pick[c.id]) || on[0];
  const src = playerSrc(k, p.embed);
  const ipHost = /^[\d.]+$|^\[/.test(location.hostname);
  const stats = [p.viewers != null ? [fmtK(p.viewers), "watching"] : null, p.started ? [since(p.started), "live for"] : null,
    p.followers ? [p.followers.split(" ")[0], p.followers.split(" ").slice(1).join(" ")] : null].filter(Boolean) as string[][];
  const rec = c.live_job;
  return (
    <section className="stream">
      <div className="player">
        {k === "twitch" && ipHost
          ? <div className="noembed"><PlatLogo k={k} size={40} /><b>Twitch only plays inside sites with a web address</b><span>It will play here once RONB Clips is on its domain, or open RONB Clips at localhost instead of {location.hostname}.</span><Button label="Watch on Twitch" size="sm" href={p.channel} target="_blank" rel="noopener" /></div>
          : src ? <iframe src={src} allow="autoplay; fullscreen; picture-in-picture" allowFullScreen title={`${PLAT[k].name} live stream`} /> : null}
      </div>
      <VStack gap={3} className="sinfo">
        <HStack gap={2} align="center" wrap="wrap"><PlatLogo k={k} /><Badge variant="error" label={`Live on ${PLAT[k].name}`} />
          {on.length > 1 && <HStack gap={1} className="splat">{on.map(([x]) => <button key={x} type="button" className={x === k ? "on" : ""} title={`Watch on ${PLAT[x].name}`} onClick={() => setPick({...pick, [c.id]: x})}><svg viewBox="0 0 24 24" width={15} height={15} dangerouslySetInnerHTML={{__html: PLAT[x].svg}} /></button>)}</HStack>}</HStack>
        <Heading level={3} maxLines={3}>{p.title || "Live now"}</Heading>
        <Text color="secondary" size="sm">{p.name || c.name}</Text>
        {stats.length > 0 && <div className="sstats">{stats.map(([v, l], i) => <div key={i}><b>{v}</b><span>{l}</span></div>)}</div>}
        <div className="cta">{rec
          ? <><Button label="Stop recording" variant="destructive" width="100%" icon={<Ic n="stop" />} onClick={() => act.stopLive(rec)} /><Text color="secondary" size="sm" justify="center">Recording now. Clips appear below as they're made.</Text></>
          : <><span className="go" style={{display:"flex"}}><Button label="Record this stream" variant="primary" width="100%" icon={<Ic n="radio" />} clickAction={async () => { await act.goLive(c.id, p.channel); }} /></span><Text color="secondary" size="sm" justify="center">RONB Clips watches it and clips the best moments as they happen.</Text></>}</div>
      </VStack>
    </section>
  );
}
