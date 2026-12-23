import { useEffect, useState } from "react";
import { api } from "../api";
import type { Snippet } from "../types";

/** Shows the exact source text behind a citation, with the quoted evidence marked. */
export function SnippetPeek({ runId, id, quote, onClose }: { runId: string; id: string; quote?: string; onClose: () => void }) {
  const [s, setS] = useState<Snippet | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setS(null);
    api.snippet(runId, id).then(setS).catch((e) => setError((e as Error).message));
  }, [runId, id]);

  let body: React.ReactNode = s?.text;
  if (s && quote) {
    const i = s.text.toLowerCase().indexOf(quote.toLowerCase());
    if (i >= 0) body = <>{s.text.slice(0, i)}<mark>{s.text.slice(i, i + quote.length)}</mark>{s.text.slice(i + quote.length)}</>;
  }
  return (
    <aside className="peek" aria-label={`Source ${id}`}>
      <div className="peek__head">
        <strong>{id}</strong>
        <button type="button" className="link" onClick={onClose}>Close</button>
      </div>
      {error && <p className="bad">{error}</p>}
      {s && (
        <>
          <p className="muted small">{s.document}{s.heading ? `, ${s.heading}` : ""}{s.page ? `, page ${s.page}` : ""}
            {s.ocr != null || s.extractor === "tesseract-ocr" ? ". Read from a scan; may contain errors." : ""}{s.mock ? ". Mock data." : ""}</p>
          <p className="peek__text">{body}</p>
        </>
      )}
    </aside>
  );
}
