/** Any page can open the one assistant: a link in the public bar, a card on the dashboard. */
export const OPEN_ASSISTANT = "assistant:open";
export function openAssistant() { window.dispatchEvent(new Event(OPEN_ASSISTANT)); }
