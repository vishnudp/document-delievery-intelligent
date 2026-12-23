/**
 * Every action button gets an icon and a colour from its wording ("Start", "Change scope", "Delete", …), so the whole app
 * looks the same without each screen choosing them. It only sets data-icon and data-tone; theme.css draws them.
 * Buttons that draw their own content (tabs, the step rail, the assistant, the docs site menu) are left alone.
 */
type Tone = "go" | "good" | "bad" | "warn";
const RULES: [RegExp, string, Tone?][] = [
  [/^(passed?|pass)$/i, "check", "good"],
  [/^(failed?|fail)$/i, "x", "bad"],
  [/^blocked$/i, "lock", "warn"],
  [/^(approve|accept|sign off|confirm|mark .*done)\b/i, "check", "good"],
  [/^(reject|decline)\b/i, "x", "bad"],
  [/^(delete|remove|discard|forget)\b/i, "trash", "bad"],
  [/^(ask the local model|suggest|add a summary|summary in words again|phrase)/i, "spark"],
  [/^(propose|send|submit|publish|write back|commit)\b/i, "send", "go"],
  [/^(start|run|begin|continue|go on|generate|create documents)\b/i, "play", "go"],
  [/^(save|apply|use it|use \d|keep)\b/i, "check", "go"],
  [/^(add|new|create|record|\+)\b/i, "plus", "go"],
  [/^change scope/i, "swap"],
  [/^(edit|change|rename|correct|map|change the)\b/i, "pencil"],
  [/^(upload|import|choose a file)/i, "upload"],
  [/^(download|export|html|markdown|pdf|zip|csv|json)\b/i, "download"],
  [/^docs site\b/i, "eye"],
  [/^(pull|refresh|reload|sync|try .*again|retry|check again|regenerate|write again|make a new version)/i, "refresh"],
  [/^(features from|from jira|choose features)/i, "list", "go"],
  [/^(test|check|validate|preview)\b/i, "pulse"],
  [/^(search|filter|find)\b/i, "search"],
  [/^(compare|simulate|forecast|what if|calculate)/i, "chart"],
  [/^(open|view|show|see)\b/i, "eye"],
  [/^(archive)\b/i, "archive"],
  [/^(restore|undo|put it back|revert)\b/i, "undo"],
  [/^(copy|duplicate)\b/i, "copy"],
  [/^(defer|later|snooze|history)\b/i, "clock"],
  [/^(dismiss|close|cancel|stop|clear)\b/i, "x"],
  [/^(list|all)\b/i, "list"],
  [/^(lock|unlock)\b/i, "lock"],
  [/^(move|↑|↓)/i, "move"],
];
const SKIP = /(^|\s)(as-|ref-|home-link|pager|listing|connection__more|folds|fold__|site__|step|rail|where|chip|fold|toggle|tab|link-like|run-switch|project__name|topbar__help|topnav__help|log-out|profile|theme-choice|theme-fab|topnav)/;

function decorate(b: HTMLElement) {
  const cls = b.getAttribute("class") ?? "";
  const text = (b.textContent ?? "").trim();
  const inTable = !!b.closest("td");
  const isLink = /\blink\b/.test(cls);
  const skip = SKIP.test(cls) || b.getAttribute("role") === "tab" || b.querySelector("svg, img") !== null || (isLink && !inTable) || !text || text.length > 48;
  const rule = skip ? undefined : RULES.find(([re]) => re.test(text));
  const icon = rule?.[1], tone = rule?.[2];
  // a button with no style of its own, or only helper classes, gets the common button style
  const plain = b.tagName === "BUTTON" && !skip && cls.split(/\s+/).every((c) => c === "" || c === "small" || c === "nowrap");
  if (plain !== (b.dataset.btn !== undefined)) { if (plain) b.dataset.btn = ""; else delete b.dataset.btn; }
  if ((b.dataset.icon ?? "") !== (icon ?? "")) { if (icon) b.dataset.icon = icon; else delete b.dataset.icon; }
  if ((b.dataset.tone ?? "") !== (tone ?? "")) { if (tone) b.dataset.tone = tone; else delete b.dataset.tone; }
}

let queued = false;
function scan() {
  queued = false;
  document.querySelectorAll<HTMLElement>("button, a.btn, td a").forEach(decorate);
}

export function iconButtons() {
  scan();
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(scan);
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
}
