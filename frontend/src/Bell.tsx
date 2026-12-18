import {useEffect, useState} from "react";
import {Button} from "@astryxdesign/core/Button";
import {Text} from "@astryxdesign/core/Text";
import {Heading} from "@astryxdesign/core/Heading";
import {HStack} from "@astryxdesign/core/HStack";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp} from "./store";
import {Ic} from "./Ic";
import {api, send, ago, fromPath} from "./api";

export const NT_ICON: Record<string, string> = {live: "radio", clips: "scissors", post: "warn", fail: "warn", account: "user", feedback: "chat"};

/* What the bell opens: the latest notifications, newest first. */
export function Bell({shown, onClose}: {shown: boolean; onClose?: () => void}) {
  const app = useApp();
  const [data, setData] = useState<any>(null);
  const [err, setErr] = useState("");
  // The popover keeps its content once it has been opened, so look again every time it opens.
  useEffect(() => {
    if (!shown) return;
    let t: any;
    api("/api/notifications").then(d => { setData(d); setErr(""); if (d.unread) t = setTimeout(markRead, 1500); }).catch(e => setErr(e.message));
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown]);
  async function markRead() { try { await send("/api/notifications/read"); app.refreshStatus(); setData((d: any) => d && {...d, unread: 0, items: d.items.map((n: any) => ({...n, read: true}))}); } catch { /* try again next time */ } }
  const open = (link: string) => {
    onClose?.();
    if (/^\/(creators|videos|settings|usage)/.test(link)) { const r = fromPath(link); app.go(r.view, r.tab); }
    else if (link.startsWith("/")) location.href = link;
  };
  return (
    <VStack gap={1} padding={2}>
      <HStack justify="between" align="center" paddingInline={2} paddingBlock={1}>
        <Heading level={3}>Notifications</Heading>
        {data?.unread ? <Button label="Mark all as read" variant="ghost" size="sm" onClick={markRead} /> : null}
      </HStack>
      {err && <Text color="secondary">{err}</Text>}
      {!err && !data && <Text color="secondary">Loading…</Text>}
      {data && !data.items.length && <VStack align="center" gap={2} padding={6}><Ic n="bell" size={28} /><Text color="secondary" justify="center">Nothing yet. Recordings, finished clips and posts that need a look show up here.</Text></VStack>}
      {data?.items.map((n: any) => (
        <button key={n.id} type="button" className={`nt k-${n.kind} ${n.read ? "" : "new"}`} onClick={() => open(n.link || "")}>
          <i><Ic n={NT_ICON[n.kind] || "bell"} size={16} /></i>
          <span><b>{n.title}</b>{n.body ? <em>{n.body}</em> : null}<small>{ago(n.t)}</small></span>
        </button>
      ))}
    </VStack>
  );
}
