/* Videos and their clips: the list on Home's library, All videos and each creator's Clips tab. */
import {Badge} from "@astryxdesign/core/Badge";
import {Button} from "@astryxdesign/core/Button";
import {Card} from "@astryxdesign/core/Card";
import {CheckboxInput} from "@astryxdesign/core/CheckboxInput";
import {EmptyState} from "@astryxdesign/core/EmptyState";
import {Heading} from "@astryxdesign/core/Heading";
import {HStack} from "@astryxdesign/core/HStack";
import {ProgressBar} from "@astryxdesign/core/ProgressBar";
import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {Banner} from "@astryxdesign/core/Banner";
import {useApp} from "./store";
import {Ic} from "./Ic";
import {useActions} from "./actions";
import {LiveCard} from "./LiveCard";
import {clock, fmt} from "./api";

function PostPills({c}: {c: any}) {
  return <>{Object.values(c.posts || {}).filter((p: any) => p.status !== "cancelled").map((p: any, i) => {
    const v = p.status === "posted" ? "success" : p.status === "failed" ? "error" : "warning";
    const label = `${p.account_name} · ${p.status === "scheduled" ? clock(p.due_at) : p.status}`;
    return p.url ? <a key={i} href={p.url} target="_blank" rel="noopener"><Badge variant={v} label={label} /></a> : <span key={i} title={p.error || ""}><Badge variant={v} label={label} /></span>;
  })}</>;
}
export {PostPills};

function ClipCard({j, c}: {j: any; c: any}) {
  const app = useApp(), act = useActions();
  const key = `c:${j.id}:${c.id}`, picked = app.sel.has(key), busy = c.status === "queued" || c.status === "rendering";
  const m = `/media/${j.id}/`;
  const toggle = (on: boolean) => { const s = new Set(app.sel); if (on) s.add(key); else s.delete(key); app.setSel(s); };
  const score = c.score >= 80 ? "hi" : c.score >= 60 ? "mid" : "";
  return (
    <article className={`clip ${picked ? "picked" : ""}`}>
      <button type="button" className="shot" onClick={() => app.openClip(j.id, c.id)} aria-label={`Open clip: ${c.title || c.hook}`}>
        {c.status === "done" ? <><img src={`${m}${c.cover}?v=${c.version}`} alt="" loading="lazy" /><span className="veil"><span><Ic n="play" size={22} /></span></span></>
          : c.status === "error" ? <span className="making bad">Could not make this clip. Open it to try again.</span>
          : <>{c.cover && c.version > 0 && <img className="dim" src={`${m}${c.cover}?v=${c.version}`} alt="" loading="lazy" />}
            <span className="making"><i className="spin" aria-hidden />{c.status === "rendering" ? "Making this clip…" : "Waiting its turn…"}</span></>}
        <span className={`cbadge l ${score}`} title="How strong the AI thinks this moment is, out of 100">{c.score ? `Score ${c.score}` : "By hand"}</span><span className="cbadge r">{fmt(c.end - c.start)}</span>
      </button>
      <div className="clip-body">
        <b className="hook">{c.hook || "Untitled clip"}</b>
        <span className="ttl">{c.title}</span>
        {Object.keys(c.posts || {}).length > 0 && <HStack gap={1} wrap="wrap"><PostPills c={c} /></HStack>}
        <div className="clip-foot">
          {c.status === "done" && <div className="clip-main">
            <Button label="Download" size="sm" href={`${m}${c.file}?download=1`} />
            <Button label="Edit & post" size="sm" variant="primary" onClick={() => app.openClip(j.id, c.id)} />
          </div>}
          <HStack gap={1} align="center">
            <CheckboxInput label="Select" value={picked} onChange={toggle} />
            <span className="grow" />
            <Button label="Copy post text" isIconOnly variant="ghost" size="sm" icon={<Ic n="copy" />} onClick={() => act.copyPost(c)} />
            <Button label="Delete this clip" isIconOnly variant="ghost" size="sm" icon={<Ic n="trash" />} onClick={() => act.deleteClip(j.id, c.id, busy)} />
          </HStack>
        </div>
      </div>
    </article>
  );
}
export const ClipGrid = ({j, clips}: {j: any; clips: any[]}) => <div className="grid">{clips.map(c => <ClipCard key={c.id} j={j} c={c} />)}</div>;

function Job({j}: {j: any}) {
  const app = useApp(), act = useActions();
  const busy = j.status === "queued" || j.status === "running";
  const who = !app.creator && j.creator ? app.creators.find(c => c.id === j.creator)?.name : "";
  const meta = [who, j.uploader, j.duration ? fmt(j.duration) + " long" : "", j.clips.length ? j.clips.length + (j.clips.length === 1 ? " clip" : " clips") : "",
    j.took ? "made in " + fmt(j.took) : "", j.kind === "live" ? "recording, " + j.stage.toLowerCase() : ""].filter(Boolean).filter((x, i, a) => a.indexOf(x) === i).join(" · ");
  const sel = app.sel.has("j:" + j.id);
  const toggle = (on: boolean) => {
    const s = new Set(app.sel);
    if (on) { s.add("j:" + j.id); j.clips.forEach((c: any) => s.delete(`c:${j.id}:${c.id}`)); } else s.delete("j:" + j.id);   // the video covers its clips
    app.setSel(s);
  };
  return (
    <section className="job">
      <HStack gap={3} align="center" justify="between" wrap="wrap" className="job-head">
        <HStack gap={3} align="center" className="jt">
          <span className="jthumb">{j.thumb ? <img src={`/media/${j.id}/thumb.jpg`} alt="" loading="lazy" /> : <Ic n={j.source?.type === "file" ? "film" : "link"} size={22} />}{j.duration ? <b>{fmt(j.duration)}</b> : null}</span>
          <VStack gap={0.5}><Heading level={3} maxLines={2}>{j.title || j.source.name}</Heading><Text color="secondary" size="sm">{meta}</Text></VStack>
        </HStack>
        {j.status === "queued" && <Button label="Remove from the line" variant="ghost" size="sm" icon={<Ic n="x" />} onClick={() => act.deleteJob(j.id, "waiting")} />}
        {j.status === "running" && <Button label="Stop and delete" variant="ghost" size="sm" icon={<Ic n="trash" />} onClick={() => act.deleteJob(j.id, "making")} />}
        {!busy && <HStack gap={1} align="center" wrap="wrap">
          {j.clips.some((c: any) => c.status === "done") && <Button label="Download all" variant="secondary" size="sm" icon={<Ic n="down" />} onClick={() => act.download(j.clips.filter((c: any) => c.status === "done").map((c: any) => j.id + "." + c.id))} />}
          <Button label="Delete video" variant="ghost" size="sm" icon={<Ic n="trash" />} onClick={() => act.deleteJob(j.id)} />
          <CheckboxInput label="Select" value={sel} onChange={toggle} />
        </HStack>}
      </HStack>
      {busy && <VStack gap={1}><ProgressBar label="Progress" isLabelHidden value={Math.round(j.progress * 100)} /><Text color="secondary" size="sm">{j.stage} · {Math.round(j.progress * 100)}%</Text></VStack>}
      {j.status === "done" && !j.clips.length && <Text color="secondary" size="sm">{j.stage}</Text>}
      {j.error && <Banner status="error" title={j.error} endContent={<Button label="Report this" size="sm" onClick={() => { navigator.clipboard?.writeText("Video failed: " + (j.title || j.source.name || "") + " | " + j.error).catch(() => {}); app.say("The problem is copied. Paste it in a message to us.", "ok"); }} />} />}
      {j.ai?.note && <Text color="secondary" size="sm">{j.ai.note}</Text>}
      {j.clips.length > 0 && <ClipGrid j={j} clips={j.clips} />}
    </section>
  );
}

export function JobList() {
  const app = useApp();
  const list = (app.creator ? app.jobs.filter(j => j.creator === app.creator.id) : app.jobs).filter(j => j.status !== "live" || !app.creator);
  const live = app.creator ? app.jobs.find(j => j.creator === app.creator.id && j.status === "live") : null;
  const rest = app.creator ? list.filter(j => j.status !== "live") : list;
  return (
    <VStack gap={6}>
      {live && <LiveCard j={live} />}
      {!rest.length && !live
        ? <EmptyState title={app.creator ? "No clips for this creator yet" : "No videos yet"} description={app.creator ? "Start recording their stream, or paste a link to one of their videos above." : "Paste a link or add a video file above. RONB Clips finds the best moments and turns them into clips."} />
        : rest.map(j => j.status === "live" ? <LiveCard key={j.id} j={j} /> : <Job key={j.id} j={j} />)}
    </VStack>
  );
}
