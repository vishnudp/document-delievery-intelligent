import "./homeExtras.css";
import { useEffect, useState } from "react";

/**
 * Compact view (Home and the Plan page): explanations and secondary sections are hidden, every figure stays. One choice per browser,
 * shared by both pages; elements to hide carry the class `compact-hide`, or are listed in styles.css under `.is-compact`.
 */
const KEY = "docgen.compact";
const EVENT = "docgen-compact";

export function useCompact(): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(() => localStorage.getItem(KEY) === "1");
  useEffect(() => {
    const follow = () => setOn(localStorage.getItem(KEY) === "1");
    window.addEventListener(EVENT, follow);
    return () => window.removeEventListener(EVENT, follow);
  }, []);
  const set = (v: boolean) => { localStorage.setItem(KEY, v ? "1" : "0"); window.dispatchEvent(new Event(EVENT)); };
  return [on, set];
}

/** The switch: "Compact view" when details are shown, "Show details" when compact. */
export function CompactToggle({ on, set }: { on: boolean; set: (on: boolean) => void }) {
  return (
    <button type="button" className="btn small compact-toggle" aria-pressed={on} onClick={() => set(!on)}
      title={on ? "Show the explanations and all sections again" : "Hide explanations and secondary sections; the figures stay"}>
      {on ? "Show details" : "Compact view"}
    </button>
  );
}
