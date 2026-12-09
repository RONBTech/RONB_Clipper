import {useEffect, useRef} from "react";
import {useToast} from "@astryxdesign/core/Toast";
import {api} from "./api";
import {useApp} from "./store";

/* New notifications pop up as a small toast with a soft chime. The first check only remembers what is already there. */
export function useNoticeToasts() {
  const app = useApp();
  const toast = useToast();
  const last = useRef(Number(localStorage.getItem("lastNotice") || 0));
  const first = useRef(true);
  const unread = app.status.unread || 0;
  useEffect(() => {
    if (!first.current && !unread) return;
    const isFirst = first.current; first.current = false;
    api("/api/notifications").then(d => {
      const top = d.items.reduce((m: number, n: any) => Math.max(m, n.id), 0);
      if (isFirst && !last.current) { last.current = top; localStorage.setItem("lastNotice", String(top)); return; }   // don't replay old ones
      const fresh = d.items.filter((n: any) => n.id > last.current && !n.read).reverse().slice(-3);
      fresh.forEach((n: any) => toast({body: n.body ? `${n.title}: ${n.body}` : n.title}));
      if (fresh.length) chime();
      last.current = Math.max(last.current, top); localStorage.setItem("lastNotice", String(last.current));
    }).catch(() => { /* try again next time */ });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [unread]);
}

let ctx: AudioContext | null = null;
function chime() {
  try {
    ctx = ctx || new (window.AudioContext || (window as any).webkitAudioContext)();
    const now = ctx.currentTime;
    [[880, 0], [1318.5, .11]].forEach(([f, d]) => {         // two soft notes, A5 then E6
      const o = ctx!.createOscillator(), g = ctx!.createGain();
      o.type = "sine"; o.frequency.value = f;
      g.gain.setValueAtTime(0, now + d); g.gain.linearRampToValueAtTime(.08, now + d + .015);
      g.gain.exponentialRampToValueAtTime(.0001, now + d + .5);
      o.connect(g).connect(ctx!.destination); o.start(now + d); o.stop(now + d + .55);
    });
  } catch { /* no sound is fine */ }
}
