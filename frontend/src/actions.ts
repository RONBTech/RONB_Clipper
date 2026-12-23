/* Things people can do that several pages share: recording, deleting, selecting. */
import {useApp} from "./store";
import {api, send, zipDownload} from "./api";

export function useActions() {
  const app = useApp();
  const {say} = app;
  return {
    async goLive(cid: string, url?: string) {
      const c = app.creators.find(x => x.id === cid);
      if (!c?.channel) { app.go("c:" + cid, "setup"); say("Connect one of their channels first, then press Start recording.", "bad"); return false; }
      try {
        // The creator is fixed before asking: starting can take a few seconds and the person may open another creator.
        const j = await send(`/api/creators/${cid}/live`, url ? {channel: url} : {});
        if (j?.id) {
          app.patchCreators(cs => cs.map(x => x.id === cid ? {...x, live_job: j.id} : x));
          app.patchJobs(js => js.some(x => x.id === j.id) ? js : [j, ...js]);
        }
        say(`Recording started${app.route.view === "c:" + cid ? ". Clips appear below as they're made." : ` for ${c.name}.`}`, "ok");
        if (app.route.view === "c:" + cid) app.go("c:" + cid, "clips");
        app.tick();
        return true;
      } catch (e: any) { say(e.message, "bad"); return false; }
    },
    async stopLive(jid: string) {
      if (!await app.confirm("Stop recording?", "Clips already made are kept. The rest of the buffer is cleared.", "Stop recording", true)) return;
      app.patchJobs(js => js.map(j => j.id === jid ? {...j, status: "done", stage: "Stopped by you"} : j));
      app.patchCreators(cs => cs.map(c => c.live_job === jid ? {...c, live_job: null} : c));
      say("Recording stopped. Clips already made are kept.", "ok");
      api(`/api/live/${jid}/stop`, {method: "POST"}).catch(e => say(e.message, "bad")).finally(app.tick);
    },
    async deleteJob(jid: string, now: "" | "waiting" | "making" = "") {
      const waiting = now === "waiting";
      if (!await app.confirm(waiting ? "Remove this video from the line?" : now ? "Stop and delete this video?" : "Delete this video?",
        waiting ? "It has not started yet. It is taken off the line and nothing is kept." : `${now ? "The work on it stops. " : ""}The video and all of its clips are permanently deleted. This cannot be undone.`, waiting ? "Remove" : now ? "Stop and delete" : "Delete", true)) return;
      try { await api(`/api/jobs/${jid}`, {method: "DELETE"}); say(waiting ? "Removed from the line" : "Deleted"); app.tick(); } catch (e: any) { say(e.message, "bad"); }
    },
    async deleteClip(jid: string, cid: string, unfinished = false) {
      if (!await app.confirm("Delete this clip?", (unfinished ? "It is not finished yet, and the work on it stops. " : "") + "The clip is removed for good. The video and its other clips stay.", "Delete clip", true)) return;
      try {
        await api(`/api/jobs/${jid}/clips/${encodeURIComponent(cid)}`, {method: "DELETE"});
        app.patchJobs(js => js.map(j => j.id === jid ? {...j, clips: j.clips.filter((c: any) => c.id !== cid)} : j));
        say("Clip deleted", "ok"); app.tick();
      } catch (e: any) { say(e.message, "bad"); }
    },
    async copyPost(c: any) {
      await navigator.clipboard.writeText(`${c.title}\n\n${c.description}\n\n${(c.hashtags || []).map((h: string) => "#" + h).join(" ")}`);
      say("Post text copied", "ok");
    },
    download(ids: string[]) { zipDownload(ids, say); },
    async deleteSelected() {
      const jobsSel: string[] = [], clipsSel: string[][] = [];
      for (const k of app.sel) { const p = k.split(":"); if (p[0] === "j") jobsSel.push(p[1]); else clipsSel.push([p[1], p[2]]); }
      const what = [jobsSel.length ? (jobsSel.length === 1 ? "1 video with all its clips" : `${jobsSel.length} videos with all their clips`) : "", clipsSel.length ? `${clipsSel.length} clip${clipsSel.length === 1 ? "" : "s"}` : ""].filter(Boolean).join(" and ");
      if (!await app.confirm("Delete what you selected?", `This removes ${what} for good. It cannot be undone.`, "Delete", true)) return;
      try {
        const r = await send("/api/bulk/delete", {videos: jobsSel, clips: clipsSel});
        app.setSel(new Set()); await app.tick();
        say(`Deleted ${r.videos} video${r.videos === 1 ? "" : "s"} and ${r.clips} clip${r.clips === 1 ? "" : "s"}` + (r.skipped ? `. ${r.skipped} still being made were left alone.` : ""), "ok");
      } catch (e: any) { say(e.message, "bad"); }
    },
  };
}
