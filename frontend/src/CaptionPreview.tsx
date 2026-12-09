import {useEffect, useState} from "react";
import {useApp} from "./store";

const SAMPLE = "this is what your captions will look like".split(" ");

/* A small sample of a caption style on a phone-shaped frame: the same font, colours, outline and number of words per
   line the real clip gets, with the spoken word lighting up one by one. */
export function CaptionPreview({style, on = true, hook}: {style: string; on?: boolean; hook?: string}) {
  const app = useApp();
  const look = app.status.style_looks?.[style];
  const [i, setI] = useState(0);
  useEffect(() => {
    if (!look || !on || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const t = setInterval(() => setI(x => (x + 1) % SAMPLE.length), 520);
    return () => clearInterval(t);
  }, [look, on]);
  if (!look) return null;
  const per = look.per, g = Math.floor(i / per), words = SAMPLE.slice(g * per, g * per + per);
  const px = Math.max(14, Math.round(look.size / 8.5));            // the real size is for a 1080 wide frame; this frame is ~170 wide
  const o = Math.max(1, Math.round(look.outline / 4));
  const shadow = `${-o}px ${-o}px 0 #000, ${o}px ${-o}px 0 #000, ${-o}px ${o}px 0 #000, ${o}px ${o}px 0 #000, 0 ${o}px 0 #000, 0 ${-o}px 0 #000`;
  return (
    <div className="cap-prev" role="img" aria-label={on ? `Caption style preview: ${style}` : "Captions are off"}>
      {hook ? <span className="cap-hook">{hook}</span> : null}
      {on
        ? <div className="cap-line" style={{fontFamily: `"${look.font}", sans-serif`, fontSize: px, textShadow: shadow}}>
            {words.map((w, k) => <span key={k} style={{color: g * per + k === i ? look.active : look.base}}>{look.upper ? w.toUpperCase() : w}</span>)}
          </div>
        : <div className="cap-off">Captions off</div>}
    </div>
  );
}
