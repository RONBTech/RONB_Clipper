import {useEffect, useRef, useState} from "react";
import {Dialog, DialogHeader} from "@astryxdesign/core/Dialog";
import {Button} from "@astryxdesign/core/Button";
import {TextInput} from "@astryxdesign/core/TextInput";
import {Text} from "@astryxdesign/core/Text";
import {Avatar} from "@astryxdesign/core/Avatar";
import {HStack} from "@astryxdesign/core/HStack";
import {VStack} from "@astryxdesign/core/VStack";
import {Skeleton} from "@astryxdesign/core/Skeleton";
import {useApp, send, api, taskResult} from "./store";

/* Add a creator: paste a channel link, check the preview, create the workspace. */
export function NewCreatorDialog() {
  const app = useApp();
  const [chan, setChan] = useState(""), [name, setName] = useState("");
  const [prev, setPrev] = useState<any>(null), [state, setState] = useState<"" | "load" | "bad">(""), [bad, setBad] = useState("");
  const [busy, setBusy] = useState(false);
  const seq = useRef(0), auto = useRef("");
  useEffect(() => { if (app.newCreatorOpen) { setChan(""); setName(""); setPrev(null); setState(""); auto.current = ""; } }, [app.newCreatorOpen]);
  useEffect(() => {
    const u = chan.trim(), me = ++seq.current;
    if (!u) { setPrev(null); setState(""); return; }
    setState("load");
    const t = setTimeout(async () => {
      try {
        const p = await taskResult(await api("/api/channel-preview?url=" + encodeURIComponent(u)));
        if (me !== seq.current) return;
        setPrev(p); setState("");
        setName(n => (!n.trim() || n === auto.current) ? (auto.current = p.name) : n);
      } catch (e: any) { if (me === seq.current) { setState("bad"); setBad(e.message); } }
    }, 400);
    return () => clearTimeout(t);
  }, [chan]);
  if (!app.newCreatorOpen) return null;
  const create = async () => {
    if (!name.trim()) return app.say("Give the creator a name.", "bad");
    setBusy(true);
    try {
      const c = await send("/api/creators", {name, channel: chan});
      await app.tick(); app.closeNewCreator(); app.go("c:" + c.id, c.channel ? "clips" : "setup"); app.say("Creator added", "ok");
    } catch (e: any) { app.say(e.message, "bad"); } finally { setBusy(false); }
  };
  return (
    <Dialog isOpen purpose="form" width={460} onOpenChange={o => { if (!o) app.closeNewCreator(); }}>
      <DialogHeader title="Add a creator" subtitle="For a streamer you clip often. Their channels, clips and settings are kept together." onOpenChange={o => { if (!o) app.closeNewCreator(); }} />
      <VStack gap={4} padding={4}>
        <TextInput label="Channel link" value={chan} onChange={setChan} placeholder="youtube.com/@name, twitch.tv/name or kick.com/name" hasAutoFocus />
        {state === "load" && <HStack gap={3} align="center"><Skeleton width={44} height={44} /><VStack gap={1}><Skeleton width={120} height={14} /><Skeleton width={80} height={12} /></VStack></HStack>}
        {state === "bad" && <Text color="secondary">{bad}</Text>}
        {prev && state === "" && <HStack gap={3} align="center"><Avatar name={prev.name} src={prev.pic || undefined} size={40} tooltip={false} />
          <VStack gap={0}><Text weight="semibold">{prev.name}</Text><Text color="secondary" size="sm">{[prev.platform, prev.followers].filter(Boolean).join(" · ")}</Text></VStack></HStack>}
        <TextInput label="Name" value={name} onChange={setName} placeholder="Filled in from the channel, or type one" onEnter={create} />
        <HStack gap={2} justify="end"><Button label="Cancel" variant="ghost" onClick={app.closeNewCreator} /><Button label="Add creator" variant="primary" isLoading={busy} onClick={create} /></HStack>
      </VStack>
    </Dialog>
  );
}
