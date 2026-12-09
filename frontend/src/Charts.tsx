import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {fmtK} from "./api";

const lab = (day: string) => new Date(day + "T12:00").toLocaleDateString([], {day: "numeric", month: "short"});

export function BarChart({daily}: {daily: any[]}) {
  const W = 720, H = 230, pl = 30, pb = 28, pt = 12, n = daily.length, ch = H - pt - pb;
  const peak = Math.max(1, ...daily.map(d => Math.max(d.clips, d.posted)));
  const step = Math.max(1, Math.ceil(peak / 4)), top = step * 4, cw = (W - pl) / n, bw = Math.min(14, (cw - 10) / 2);
  const y = (v: number) => pt + ch * (1 - v / top);
  const none = daily.every(d => !d.clips && !d.posted);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Clips made and posted per day, last 14 days">
      {[0, 1, 2, 3, 4].map(i => <g key={i}><line className="gl" x1={pl} x2={W} y1={y(i * step)} y2={y(i * step)} /><text x={pl - 8} y={y(i * step) + 4} textAnchor="end">{i * step}</text></g>)}
      {daily.map((d, i) => {
        const cx = pl + i * cw + cw / 2;
        return (
          <g key={d.day}>
            <title>{`${lab(d.day)}: ${d.clips} clips made, ${d.posted} posted${d.views ? ", " + d.views.toLocaleString() + " views" : ""}`}</title>
            <rect className="b1" x={cx - bw - 1} y={y(d.clips)} width={bw} height={Math.max(0, ch * d.clips / top)} rx={3} />
            <rect className="b2" x={cx + 1} y={y(d.posted)} width={bw} height={Math.max(0, ch * d.posted / top)} rx={3} />
            {i % 2 === (n - 1) % 2 && <text x={cx} y={H - 8} textAnchor="middle">{i === n - 1 ? "Today" : lab(d.day)}</text>}
          </g>);
      })}
      {none && <text className="none" x={(W + pl) / 2} y={pt + ch / 2} textAnchor="middle">No clips in the last 14 days yet</text>}
    </svg>
  );
}
export function TokenChart({daily}: {daily: any[]}) {
  const W = 1000, H = 220, pl = 64, pb = 26, pt = 10, n = daily.length, ch = H - pt - pb;
  const peak = Math.max(...daily.map(d => d.tokens), 1), top = peak * 1.15, cw = (W - pl) / n, bw = Math.min(14, cw - 6);
  const y = (v: number) => pt + ch * (1 - v / top);
  const none = daily.every(d => !d.tokens);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="AI tokens used per day, last 30 days">
      {[0, 1, 2, 3].map(i => { const v = top * i / 3; return <g key={i}><line className="gl" x1={pl} x2={W} y1={y(v)} y2={y(v)} /><text x={pl - 8} y={y(v) + 4} textAnchor="end">{fmtK(Math.round(v))}</text></g>; })}
      {daily.map((d, i) => {
        const cx = pl + i * cw + cw / 2;
        return (
          <g key={d.day}>
            <title>{`${lab(d.day)}: ${d.tokens.toLocaleString()} tokens in ${d.calls} call${d.calls === 1 ? "" : "s"}`}</title>
            <rect className="b1" x={cx - bw / 2} y={y(d.tokens)} width={bw} height={Math.max(0, ch * d.tokens / top)} rx={3} />
            {(n - 1 - i) % 5 === 0 && <text x={cx} y={H - 6} textAnchor="middle">{i === n - 1 ? "Today" : lab(d.day)}</text>}
          </g>);
      })}
      {none && <text className="none" x={(W + pl) / 2} y={pt + ch / 2} textAnchor="middle">No AI used in the last 30 days</text>}
    </svg>
  );
}
export function HBars({rows}: {rows: [string, number, number][]}) {
  const total = rows.reduce((a, r) => a + r[1], 0) || 1;
  if (!rows.length) return <Text color="secondary">Nothing yet.</Text>;
  return (
    <VStack gap={3}>{rows.map((r, i) => (
      <VStack gap={1} key={i}>
        <div className="hb-top"><Text size="sm">{r[0]}</Text><Text size="sm" color="secondary">{fmtK(r[1])} tokens · {r[2]} call{r[2] === 1 ? "" : "s"}</Text></div>
        <div className="hb-track"><i style={{width: `${Math.max(2, r[1] / total * 100)}%`}} /></div>
      </VStack>))}
    </VStack>
  );
}
