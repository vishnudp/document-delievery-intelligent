import { useEffect, useState } from "react";
import { api } from "../api";
import type { OcrState } from "../types";

let asked: Promise<OcrState> | null = null;      // the same for every feature and run, so it is asked once for a page view

/** Whether scanned pages can be read on this server, and in which languages. */
export function OcrNote({ runId, here }: { runId: string; /** Shown in step 8 itself. */ here?: boolean }) {
  const [s, setS] = useState<OcrState | null>(null);
  useEffect(() => {
    let on = true;
    asked ??= api.ocr(runId);
    asked.then((x) => on && setS(x)).catch(() => { asked = null; });
    return () => { on = false; };
  }, [runId]);
  if (!s) return null;
  if (!s.ready) return <p className="small muted">Scanned PDFs and photos of pages cannot be read here{s.on ? " yet" : ": OCR is switched off"}. Add the text as a Word or text file{s.on ? ", or ask an administrator to install OCR (Deployment guide)" : ""}.</p>;
  return (
    <p className="small muted">
      Scanned PDFs and photos of pages are read too, on this server ({s.names.join(", ")}). {here ? "Open such a source below to compare its text with the page." : "Compare the result with the page in step 8."}
      {s.missing.length > 0 && <> Not set up yet: {s.missing.join(", ")}.</>}
    </p>
  );
}
