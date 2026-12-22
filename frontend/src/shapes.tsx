/* Shapes in the preview: drawn objects with keyframes. The export draws the same ones in studio/shapes.py, with the
   same sums: change them together. The ready-made outlines are one file for both. */
import READY_FILE from "../../studio/shapes.json";
import {E} from "./editorIcons";
import {Built, Drawn, Outline, SHAPES, Values, clamp, valueAt} from "./editorModel";

type Point = [number, number];
type Line = {points: Point[]; closed: boolean};
export const READY = READY_FILE as unknown as Record<string, {name: string; ratio: number; line?: boolean; paths: Outline[]}>;

const NEEDS: Record<string, number> = {M: 2, L: 2, H: 1, V: 1, C: 6, S: 4, Q: 4, T: 2, A: 7, Z: 0};
const known = new Map<string, Line[]>();

function bend(p: Point[], count: number): Point[] {
  return Array.from({length: count}, (_, i) => {
    const t = (i + 1) / count, u = 1 - t;
    const k = p.length === 3 ? [u * u, 2 * u * t, t * t] : [u ** 3, 3 * u * u * t, 3 * u * t * t, t ** 3];
    return [p.reduce((s, q, n) => s + q[0] * k[n], 0), p.reduce((s, q, n) => s + q[1] * k[n], 0)] as Point;
  });
}
function arc(x1: number, y1: number, rx: number, ry: number, turn: number, large: number, sweep: number, x2: number, y2: number): Point[] {
  rx = Math.abs(rx); ry = Math.abs(ry);
  if (!rx || !ry || (x1 === x2 && y1 === y2)) return [[x2, y2]];
  const a = turn * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), dx = (x1 - x2) / 2, dy = (y1 - y2) / 2;
  const px = c * dx + s * dy, py = -s * dx + c * dy, grow = Math.max(1, Math.sqrt(px * px / (rx * rx) + py * py / (ry * ry)));
  rx *= grow; ry *= grow;
  const below = rx * rx * py * py + ry * ry * px * px, k = Math.sqrt(Math.max(0, (rx * rx * ry * ry - below) / below)) * (!!large === !!sweep ? -1 : 1);
  const qx = k * rx * py / ry, qy = -k * ry * px / rx, cx = c * qx - s * qy + (x1 + x2) / 2, cy = s * qx + c * qy + (y1 + y2) / 2;
  const start = Math.atan2((py - qy) / ry, (px - qx) / rx);
  let swept = Math.atan2((-py - qy) / ry, (-px - qx) / rx) - start;
  if (sweep && swept < 0) swept += 2 * Math.PI;
  if (!sweep && swept > 0) swept -= 2 * Math.PI;
  return Array.from({length: 32}, (_, i) => {
    const b = start + swept * (i + 1) / 32;
    return [cx + c * rx * Math.cos(b) - s * ry * Math.sin(b), cy + s * rx * Math.cos(b) + c * ry * Math.sin(b)] as Point;
  });
}

/* An SVG outline as straight pieces, like flat() in shapes.py. The server has already refused ones it can't read. */
function flat(d: string): Line[] {
  const had = known.get(d);
  if (had) return had;
  const out: Line[] = [];
  let line: Point[] = [], x = 0, y = 0, sx = 0, sy = 0, handle: [number, number, string] | null = null;
  for (const [, letter, rest] of d.matchAll(/([MLHVCSQTAZ])([^MLHVCSQTAZ]*)/gi)) {
    const kind = letter.toUpperCase(), near = letter !== kind;
    const numbers = (rest.match(/[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?/gi) || []).map(Number);
    if (kind === "Z") {
      if (line.length > 1) out.push({points: line, closed: true});
      x = sx; y = sy; line = [[sx, sy]]; handle = null;
      continue;
    }
    const need = NEEDS[kind];
    for (let i = 0; i + need <= numbers.length; i += need) {
      let n = numbers.slice(i, i + need);
      if (near) n = kind === "H" ? [n[0] + x] : kind === "V" ? [n[0] + y] : kind === "A" ? [...n.slice(0, 5), n[5] + x, n[6] + y] : n.map((v, j) => v + (j % 2 ? y : x));
      if (kind === "M" && i === 0) {
        if (line.length > 1) out.push({points: line, closed: false});
        [sx, sy] = n; line = [[sx, sy]]; handle = null;
      } else if (kind === "M" || kind === "L") { line.push([n[0], n[1]]); handle = null; }
      else if (kind === "H") { line.push([n[0], y]); handle = null; }
      else if (kind === "V") { line.push([x, n[0]]); handle = null; }
      else if (kind === "C" || kind === "S") {
        if (kind === "S") n = [...(handle?.[2] === "C" ? [2 * x - handle[0], 2 * y - handle[1]] : [x, y]), ...n];
        line.push(...bend([[x, y], [n[0], n[1]], [n[2], n[3]], [n[4], n[5]]], 24)); handle = [n[2], n[3], "C"];
      } else if (kind === "Q" || kind === "T") {
        if (kind === "T") n = [...(handle?.[2] === "Q" ? [2 * x - handle[0], 2 * y - handle[1]] : [x, y]), ...n];
        line.push(...bend([[x, y], [n[0], n[1]], [n[2], n[3]]], 16)); handle = [n[0], n[1], "Q"];
      } else { line.push(...arc(x, y, n[0], n[1], n[2], n[3], n[4], n[5], n[6])); handle = null; }
      [x, y] = line[line.length - 1];
    }
  }
  if (line.length > 1) out.push({points: line, closed: false});
  if (known.size > 600) known.clear();
  known.set(d, out);
  return out;
}

function rectPath(radius: number, ratio: number): string {
  if (radius <= 0) return "M0 0L100 0L100 100L0 100Z";
  const r = Math.min(0.5, radius) * Math.min(1, ratio), a = 100 * r, b = 100 * r / ratio, m = a * 0.4477, n = b * 0.4477;
  return `M${a} 0L${100 - a} 0C${100 - m} 0 100 ${n} 100 ${b}L100 ${100 - b}C100 ${100 - n} ${100 - m} 100 ${100 - a} 100L${a} 100C${m} 100 0 ${100 - n} 0 ${100 - b}L0 ${b}C0 ${n} ${m} 0 ${a} 0Z`;
}
export const outlines = (x: Drawn): Outline[] => x.shape === "drawing" ? x.paths || [] : x.shape === "rect" ? [{d: rectPath(x.radius || 0, x.ratio)}] : READY[x.shape]?.paths || [];

const onto = (points: Point[], now: Values, ratio: number, W: number, H: number): Point[] => {
  const w = now.s * W, a = now.r * Math.PI / 180, c = Math.cos(a), s = Math.sin(a);
  return points.map(([px, py]) => {
    const x = (px / 100 - 0.5) * w, y = (py / 100 - 0.5) * w * ratio;
    return [x * c - y * s + now.x * W, x * s + y * c + now.y * H];
  });
};
const ring = (l: Point[], closed: boolean) => closed ? [...l, l[0]] : l;
const measure = (l: Point[]) => { let at = 0; return l.map((p, i) => at += i ? Math.hypot(p[0] - l[i - 1][0], p[1] - l[i - 1][1]) : 0); };
function pointAt(l: Point[], far: number[], v: number): Point {
  let n = far.findIndex(f => f >= v);
  if (n < 0) n = l.length - 1;
  if (!n) return l[0];
  const part = (v - far[n - 1]) / Math.max(1e-6, far[n] - far[n - 1]);
  return [l[n - 1][0] + (l[n][0] - l[n - 1][0]) * part, l[n - 1][1] + (l[n][1] - l[n - 1][1]) * part];
}
const upTo = (l: Point[], far: number[], v: number): Point[] => v >= far[far.length - 1] ? l : [...l.filter((_, i) => far[i] < v), pointAt(l, far, v)];

/* A shape's values at `at`, moved onto the line it follows. The same as place() in shapes.py. */
export function placed(x: Drawn, at: number, all: Drawn[], W: number, H: number): Values {
  const now = valueAt("shapes", x, at - x.start), lead = x.along ? all.find(o => o.id === x.along) : undefined;
  if (lead && lead.id !== x.id) {
    const first = flat(outlines(lead)[0]?.d || "M0 0L1 1")[0];
    const line = onto(ring(first.points, first.closed), valueAt("shapes", lead, clamp(at - lead.start, 0, lead.len)), lead.ratio, W, H);
    const far = measure(line), end = far[far.length - 1], spot = clamp(now.p, 0, 1) * end, here = pointAt(line, far, spot);
    now.x = here[0] / W; now.y = here[1] / H;
    if (x.turn) {
      const reach = Math.max(2, end * 0.01), a = pointAt(line, far, Math.max(0, spot - reach)), b = pointAt(line, far, Math.min(end, spot + reach));
      now.r += Math.atan2(b[1] - a[1], b[0] - a[0]) * 180 / Math.PI;
    }
  }
  const fade = Math.min(x.fade || 0, x.len / 2);
  if (fade) now.o *= clamp(Math.min(at - x.start, x.start + x.len - at) / fade, 0, 1);
  return now;
}

const text = (l: Point[]) => l.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
const shaded = (colour: string, dark = 0) => "#" + [1, 3, 5].map(i => Math.round(parseInt(colour.slice(i, i + 2), 16) * (1 - dark)).toString(16).padStart(2, "0")).join("");

/* One shape at one moment, in the frame's own pixels. */
export function ShapeAt({item, at, all, W, H, hand, on}: {item: Drawn; at: number; all: Drawn[]; W: number; H: number; hand?: React.SVGProps<SVGGElement>; on?: boolean}) {
  const now = placed(item, at, all, W, H), k = Math.min(W, H) / 1080, drawn = clamp(now.d, 0, 1);
  if (now.s <= 0) return null;
  return (
    <g {...hand} style={{cursor: hand ? "move" : undefined, pointerEvents: hand ? "auto" : "none", touchAction: "none"}}>
      <g opacity={clamp(now.o, 0, 1)} style={item.shadow ? {filter: `drop-shadow(0 ${8 * k}px ${10 * k}px rgba(0,0,0,.35))`} : undefined}>
        {outlines(item).map((one, n) => {
          const fill = one.fill ?? item.fill, stroke = one.stroke ?? item.stroke, thick = (one.line ?? item.line) * k * now.s / item.w;
          const lines = flat(one.d).map(l => ({points: onto(l.points, now, item.ratio, W, H), closed: l.closed}));
          return (
            <g key={n}>
              {fill && <path d={lines.filter(l => l.points.length > 2).map(l => `M${text(l.points)}Z`).join("")} fill={shaded(fill, one.shade)} fillRule="evenodd" opacity={drawn} />}
              {stroke && thick > 0 && drawn > 0 && lines.map((l, i) => {
                const line = ring(l.points, l.closed), far = measure(line);
                return <polyline key={i} points={text(upTo(line, far, far[far.length - 1] * drawn))} fill="none" stroke={stroke} strokeWidth={thick} strokeLinecap="round" strokeLinejoin="round"
                  strokeDasharray={item.dash === "dotted" ? `0.01 ${thick * 2.4}` : item.dash === "dashed" ? `${thick * 2.5} ${thick * 2.5}` : undefined} />;
              })}
            </g>
          );
        })}
      </g>
      {/* thin lines are hard to hit: a wide unseen one takes the press */}
      {hand && outlines(item).flatMap((one, n) => flat(one.d).map((l, i) => <polyline key={`${n} ${i}`} points={text(onto(ring(l.points, l.closed), now, item.ratio, W, H))} fill="none" stroke="transparent" strokeWidth={44 * k} pointerEvents="stroke" />))}
      {on && <polygon points={text(onto([[0, 0], [100, 0], [100, 100], [0, 100]], now, item.ratio, W, H))} fill="none" stroke="var(--accent)" strokeWidth={5 * k} pointerEvents="none" />}
    </g>
  );
}

/* A small picture of a shape, for the buttons. */
export function ShapeIcon({look}: {look: Partial<Drawn>}) {
  const ratio = look.ratio || 1;
  const x: Drawn = {id: "i", shape: "rect", name: "", start: 0, len: 1, fill: "", stroke: "", dash: "solid", ...look, x: 0.5, y: 0.5, w: ratio > 1 ? 0.8 / ratio : 0.8, ratio, line: look.stroke ? 90 : 0, keys: undefined, along: undefined};
  return <svg viewBox="0 0 100 100" width={34} height={34} aria-hidden="true"><ShapeAt item={x} at={0} all={[]} W={100} H={100} /></svg>;
}

/* A small picture of an element someone made: everything in it, near the middle of its time, cut out of its frame. */
export function ElementIcon({element: e}: {element: Built}) {
  const all = e.shapes || [], [W, H] = SHAPES[e.frame || "9:16"], at = e.len * 0.55;
  const boxes: [number, number, number, number][] = [];
  const seen = all.filter(x => at >= x.start && at < x.start + x.len);
  for (const x of seen) { const v = placed(x, at, all, W, H), a = Math.abs(v.r % 180) * Math.PI / 180, w = v.s * W, h = w * x.ratio, bw = w * Math.abs(Math.cos(a)) + h * Math.sin(a), bh = w * Math.sin(a) + h * Math.abs(Math.cos(a)); boxes.push([v.x * W - bw / 2, v.y * H - bh / 2, v.x * W + bw / 2, v.y * H + bh / 2]); }
  const words = (e.texts || []).filter(x => at >= x.start && at < x.start + x.len).map(x => {
    const v = valueAt("texts", x, at - x.start), size = v.s * W / 1080, w = x.text.length * size * 0.62;
    boxes.push([v.x * W - w / 2, v.y * H - size * 0.8, v.x * W + w / 2, v.y * H + size * 0.8]);
    return {x, X: v.x * W, Y: v.y * H, size, w};
  });
  if (!boxes.length) return <E n="shapes" size={34} />;
  const [l, t, r, b] = [Math.min(...boxes.map(x => x[0])), Math.min(...boxes.map(x => x[1])), Math.max(...boxes.map(x => x[2])), Math.max(...boxes.map(x => x[3]))], room = Math.max(r - l, b - t) * 0.06;
  return (
    <svg viewBox={`${l - room} ${t - room} ${r - l + 2 * room} ${b - t + 2 * room}`} width={56} height={34} aria-hidden="true">
      {seen.map(x => <ShapeAt key={x.id} item={x} at={at} all={all} W={W} H={H} />)}
      {words.map(({x, X, Y, size, w}) => (
        <g key={x.id}>
          {x.style === "box" && <rect x={X - w / 2 - size * 0.25} y={Y - size} width={w + size * 0.5} height={size * 2} rx={size * 0.25} fill="#fff" />}
          <text x={X} y={Y} fontSize={size} fontWeight={800} textAnchor="middle" dominantBaseline="central" fill={x.style === "box" ? "#0e1014" : "#fff"}>{x.text}</text>
        </g>
      ))}
    </svg>
  );
}

/* A line drawn by hand as a smooth outline over the whole frame. Points are shares of the frame (0 to 1). */
export function smooth(points: Point[]): string {
  const keep: Point[] = [points[0]];
  for (const p of points) if (Math.hypot(p[0] - keep[keep.length - 1][0], p[1] - keep[keep.length - 1][1]) > 0.035) keep.push(p);
  const last = points[points.length - 1];
  if (keep.length > 1) keep[keep.length - 1] = last; else keep.push(last);
  const f = (v: number) => (v * 100).toFixed(2), P = (i: number) => keep[clamp(i, 0, keep.length - 1)];
  let d = `M${f(keep[0][0])} ${f(keep[0][1])}`;
  for (let i = 0; i < keep.length - 1; i++) {           // a curve through every point, its handles from the points beside it
    const [a, b, c, e] = [P(i - 1), P(i), P(i + 1), P(i + 2)];
    d += `C${f(b[0] + (c[0] - a[0]) / 6)} ${f(b[1] + (c[1] - a[1]) / 6)} ${f(c[0] - (e[0] - b[0]) / 6)} ${f(c[1] - (e[1] - b[1]) / 6)} ${f(c[0])} ${f(c[1])}`;
  }
  return d;
}
