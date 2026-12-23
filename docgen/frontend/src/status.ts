import type { DocMeta } from "./types";

export const STATUS_TEXT: Record<DocMeta["status"], string> = {
  draft: "Draft", approved: "Approved", changes_requested: "Changes requested", superseded: "Superseded", published: "Published",
};
