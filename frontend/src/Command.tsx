import {Button} from "@astryxdesign/core/Button";
import {useApp} from "./store";
import {Ic} from "./Ic";

/* Something to copy into a terminal or a file. `shown` is what is on screen when the real text holds a secret. */
export function Command({text, shown}: {text: string; shown?: string}) {
  const app = useApp();
  const copy = () => navigator.clipboard.writeText(text).then(() => app.say("Copied", "ok"), () => app.say("Couldn't copy. Select the text and copy it by hand.", "bad"));
  return <div className="cmd"><pre>{shown ?? text}</pre><Button label="Copy" size="sm" icon={<Ic n="copy" />} onClick={copy} /></div>;
}
