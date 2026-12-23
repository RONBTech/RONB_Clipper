import {Button} from "@astryxdesign/core/Button";
import {Card} from "@astryxdesign/core/Card";
import {Heading} from "@astryxdesign/core/Heading";
import {Table} from "@astryxdesign/core/Table";
import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp} from "./store";
import {TokenChart, HBars} from "./Charts";
import {fmtK, when} from "./api";

export function UsagePage() {
  const app = useApp(), u = app.usage;
  if (!u) return <Text color="secondary">Loading…</Text>;
  const tile = (v: React.ReactNode, l: string) => <Card padding={4}><VStack gap={1}><Text size="3xl" weight="bold" hasTabularNumbers>{v}</Text><Text color="secondary" size="sm">{l}</Text></VStack></Card>;
  return (
    <VStack gap={5}>
      {!u.ready && <Card padding={5}><VStack gap={2}><Heading level={3}>The AI isn't set up yet</Heading><Text color="secondary">Choose one to let it pick clips and write titles. Claude Code or Codex work with no key. Until then, clips are picked by loudness.</Text><div><Button label="Choose AI" variant="primary" onClick={() => app.go("settings", "ai")} /></div></VStack></Card>}
      <div className="tiles">
        {tile(u.today_calls.toLocaleString(), "AI calls today")}{tile(fmtK(u.today_tokens), "Tokens today")}
        {tile(u.calls_total.toLocaleString(), "AI calls, all time")}{tile(fmtK(u.tokens_total), "Tokens, all time")}
      </div>
      <Card padding={5}><VStack gap={3}><Heading level={3}>Tokens per day</Heading><TokenChart daily={u.daily || []} /></VStack></Card>
      <div className="two-col">
        <Card padding={5}><VStack gap={3}><Heading level={3}>By purpose</Heading><HBars rows={u.by_purpose || []} /></VStack></Card>
        <Card padding={5}><VStack gap={3}><Heading level={3}>By creator</Heading><HBars rows={u.by_creator || []} /></VStack></Card>
      </div>
      <Card padding={5}><VStack gap={3}><Heading level={3}>Recent calls</Heading>
        {(u.recent || []).length ? <Table data={u.recent.map((r: any, i: number) => ({...r, _id: i}))} idKey="_id" columns={[
          {key: "t", header: "When", renderCell: (r: any) => when(r.t)}, {key: "purpose", header: "What"},
          {key: "creator_name", header: "Creator", renderCell: (r: any) => r.creator_name || "None"}, {key: "where", header: "Video"},
          {key: "tokens", header: "Tokens", align: "end", renderCell: (r: any) => (r.tokens || 0).toLocaleString()},
        ] as any} /> : <Text color="secondary">No AI calls yet.</Text>}
      </VStack></Card>
    </VStack>
  );
}
