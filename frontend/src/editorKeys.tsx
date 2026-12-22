import {useEffect, useRef} from "react";

/* Every keyboard shortcut of the editor, in one list. */
const GROUPS: [string, [string, string][]][] = [
  ["Play", [["Space", "Play or pause"], ["← →", "Five seconds back or on"], ["Shift ← →", "One frame back or on"], ["↑ ↓", "Previous or next cut or keyframe"], ["Home  End", "Start or end"]]],
  ["Cut", [["S  or  Ctrl B", "Split at the playhead"], ["Q", "Trim off the left of the playhead"], ["W", "Trim off the right of the playhead"], ["Delete", "Delete, leaving a gap"], ["Shift Q  W", "Ripple trim: the gap closes"], ["Shift Delete", "Ripple delete: the gap closes"], ["R", "Stretch: dragging an end changes the speed"], ["Alt drag an end", "Speed instead of cutting, or the other way round"]]],
  ["Edit", [["Shift click", "Select a run of items"], ["Ctrl click", "Add or remove one from the selection"], ["Right drag", "Select everything in an area"], ["Ctrl C  X  V", "Copy, cut, paste"], ["Ctrl D", "Duplicate"], ["Ctrl Z", "Undo"], ["Ctrl Shift Z", "Redo"], [",  .", "Move the item earlier or later"], ["Alt arrows", "Nudge it on the picture"], ["K", "Add or remove a keyframe"], ["G", "Group or ungroup"], ["E", "Extract the audio"], ["[  ]", "Smaller or bigger"], ["M", "Mute or unmute"], ["T", "Add text"], ["Enter", "Select what is under the playhead, or edit its words"], ["Esc", "Let go, or close"]]],
  ["Timeline and files", [["Ctrl +  Ctrl −", "Zoom the timeline"], ["Shift Z", "Fit the whole video"], ["Ctrl I", "Import files"], ["Ctrl E", "Export"], ["?", "This list"]]],
];

export function Shortcuts() {
  return (
    <div className="cv-keys">
      <p className="cv-keys-note">On a Mac, use ⌘ where it says Ctrl.</p>
      {GROUPS.map(([name, rows]) => (
        <section key={name}>
          <h3>{name}</h3>
          {rows.map(([keys, what]) => <div key={keys}><span>{what}</span><kbd>{keys}</kbd></div>)}
        </section>
      ))}
    </div>
  );
}

/* Listen to the whole page, always with the newest version of the handler. */
export function useKeys(handler: (e: KeyboardEvent) => void) {
  const latest = useRef(handler);
  latest.current = handler;
  useEffect(() => {
    const key = (e: KeyboardEvent) => latest.current(e);
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);
}
