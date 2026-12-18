import {useEffect} from "react";
import {Button} from "@astryxdesign/core/Button";
import {Text} from "@astryxdesign/core/Text";
import {useApp} from "./store";
import {Ic} from "./Ic";
import {useActions} from "./actions";

/* The bar that appears when videos or clips are ticked: download or delete them together. */
export function SelectionBar() {
  const app = useApp(), act = useActions();
  const {route, jobs, sel, creator} = app;
  useEffect(() => {
    if (!sel.size) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.querySelector("[role=dialog], [role=alertdialog]")) app.setSel(new Set()); };
    addEventListener("keydown", esc); return () => removeEventListener("keydown", esc);
  }, [sel.size, app]);
  const showing = route.view === "library" || !!creator || route.view === "overview";
  const ids = new Set<string>();
  for (const k of sel) {
    const p = k.split(":");
    if (p[0] === "j") app.jobOf(p[1])?.clips.forEach((c: any) => { if (c.status === "done") ids.add(p[1] + "." + c.id); });
    else if (app.jobOf(p[1])?.clips.find((c: any) => c.id === p[2])?.status === "done") ids.add(p[1] + "." + p[2]);
  }
  if (!sel.size || !showing) return null;
  const pool = creator ? jobs.filter(j => j.creator === creator.id) : jobs;
  const all = () => { const s = new Set<string>(); pool.forEach(j => { if (!["queued", "running", "live"].includes(j.status)) s.add("j:" + j.id); }); app.setSel(s); };
  return (
    <div className="selbar" role="toolbar" aria-label="Selected items">
      <Text weight="bold">{sel.size} selected</Text>
      <Button label="Select all" size="sm" onClick={all} />
      <Button label={ids.size ? `Download ${ids.size} clip${ids.size === 1 ? "" : "s"}` : "Download"} size="sm" variant="primary" isDisabled={!ids.size} icon={<Ic n="down" />} onClick={() => act.download([...ids])} />
      <Button label="Delete" size="sm" variant="destructive" icon={<Ic n="trash" />} onClick={act.deleteSelected} />
      <Button label="Cancel" size="sm" variant="ghost" onClick={() => app.setSel(new Set())} />
    </div>
  );
}
