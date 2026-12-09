import {I} from "./icons";

/* The app's own little icons (the same set as before), drawn inline. */
export function Ic({n, size = 18}: {n: string; size?: number}) {
  return <svg viewBox="0 0 256 256" width={size} height={size} fill="currentColor" aria-hidden="true" dangerouslySetInnerHTML={{__html: I[n] || ""}} />;
}
