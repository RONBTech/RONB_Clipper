/* Small line icons for the editor. */
const P: Record<string, string> = {
  back: "M15 5l-7 7 7 7",
  undo: "M8 5L3 10l5 5 M3 10h11a5.5 5.5 0 010 11h-3",
  redo: "M16 5l5 5-5 5 M21 10H10a5.5 5.5 0 000 11h3",
  upload: "M12 16V4 M7 9l5-5 5 5 M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3",
  text: "M5 7V4h14v3 M12 4v16 M9 20h6",
  design: "M7 3h10a2 2 0 012 2v14a2 2 0 01-2 2H7a2 2 0 01-2-2V5a2 2 0 012-2z M5 16h14",
  spark: "M11 4l2 5 5 2-5 2-2 5-2-5-5-2 5-2z M19 16v5 M16.5 18.5h5",
  keys: "M4 6h16a1 1 0 011 1v10a1 1 0 01-1 1H4a1 1 0 01-1-1V7a1 1 0 011-1z M7 10h0 M10.5 10h0 M14 10h0 M17 10h0 M8 14h8",
  split: "M12 3v18 M8 7H4v10h4 M16 7h4v10h-4",
  trimLeft: "M12 3v18 M16 7h4v10h-4 M4 9l5 6 M9 9l-5 6",
  trimRight: "M12 3v18 M8 7H4v10h4 M15 9l5 6 M20 9l-5 6",
  rippleLeft: "M14 3v18 M18 7h3v10h-3 M3 12h7 M7 8l4 4-4 4",
  rippleRight: "M10 3v18 M6 7H3v10h3 M21 12h-7 M17 8l-4 4 4 4",
  rippleTrash: "M3 8h11 M6 8V5h5v3 M5 8l1 12h7l1-12 M22 8l-4 5 4 5",
  ease: "M3 20c9 0 9-16 18-16 M3 20h0 M21 4h0",
  diamond: "M12 3l9 9-9 9-9-9z",
  diamondOff: "M12 3l9 9-9 9-9-9z M9 9l6 6 M15 9l-6 6",
  copy: "M9 9h10a1 1 0 011 1v9a1 1 0 01-1 1h-9a1 1 0 01-1-1z M15 9V5a1 1 0 00-1-1H5a1 1 0 00-1 1v9a1 1 0 001 1h4",
  trash: "M4 7h16 M9 7V4h6v3 M6 7l1 13h10l1-13 M10 11v5 M14 11v5",
  volume: "M4 9v6h4l5 4V5L8 9z M16 9a4 4 0 010 6 M18.5 6.5a8 8 0 010 11",
  zoom: "M11 4a7 7 0 100 14 7 7 0 000-14z M16 16l5 5 M8 11h6 M11 8v6",
  size: "M4 14v6h6 M20 10V4h-6 M4 20l6-6 M20 4l-6 6",
  clock: "M12 3a9 9 0 100 18 9 9 0 000-18z M12 7v5l3 2",
  style: "M12 3a9 9 0 100 18c1.5 0 2-1 1.5-2s0-2 1.5-2h3a3 3 0 003-3c0-6-4-11-9-11z M7.5 11h0 M10 7.5h0 M15 7.5h0",
  frame: "M4 9V4h5 M15 4h5v5 M20 15v5h-5 M9 20H4v-5",
  check: "M5 12l5 5 9-11",
  plus: "M12 5v14 M5 12h14",
  minus: "M5 12h14",
  close: "M6 6l12 12 M18 6L6 18",
  play: "M7 4l13 8-13 8z",
  pause: "M8 5v14 M16 5v14",
  down: "M12 4v12 M7 11l5 5 5-5 M4 20h16",
  transition: "M3 6l8 6-8 6z M21 6l-8 6 8 6z",
  keep: "M6 4h12v16l-6-4.5L6 20z",
  shapes: "M8 3a5 5 0 100 10A5 5 0 008 3z M13 12h8v8h-8z",
  speed: "M4 18a9 9 0 1116 0 M12 16l4-6",
  stretch: "M3 5v14 M21 5v14 M7 12h10 M10 9l-3 3 3 3 M14 9l3 3-3 3",
  turn: "M20 12a8 8 0 11-3-6.2 M20 3v4h-4",
  see: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M12 9a3 3 0 100 6 3 3 0 000-6z",
  move: "M4 20C6 10 12 16 14 9 M12 4l8-1-3 8z",
  group: "M4 4h9v9H4z M11 11h9v9h-9z",
  pen: "M4 20l1-5L16 4l4 4L9 19z M14 6l4 4",
  music: "M9 18V5l11-2v13 M6 15a3 3 0 100 6 3 3 0 000-6z M17 13a3 3 0 100 6 3 3 0 000-6z",
};

export function E({n, size = 20}: {n: string; size?: number}) {
  return <svg viewBox="0 0 24 24" width={size} height={size} fill={n === "play" ? "currentColor" : "none"} stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={P[n] || ""} /></svg>;
}

/* An icon with its name under it: the buttons of the side rail, the toolbar and the phone's bottom bar. */
export function Tool({icon, label, hint, on, danger, disabled, onClick, className = ""}: {
  icon: string; label: string; hint?: string; on?: boolean; danger?: boolean; disabled?: boolean; onClick: () => void; className?: string;
}) {
  return (
    <button type="button" className={`cv-tool ${on ? "on" : ""} ${danger ? "danger" : ""} ${className}`} title={hint ? `${label} (${hint})` : label}
      aria-pressed={on} disabled={disabled} onClick={onClick}>
      <E n={icon} /><span>{label}</span>
    </button>
  );
}
