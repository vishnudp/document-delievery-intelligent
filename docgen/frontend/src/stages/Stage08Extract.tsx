import { useEffect, useState } from "react";
import { api } from "../api";
import { ExpandAll } from "../components/ExpandAll";
import { OcrNote } from "../components/OcrNote";
import { StageShell, type StepProps } from "../components/StageShell";
import type { ExtractedDoc } from "../types";

const STATUS_TEXT: Record<string, string> = { extracted: "Read", needs_review: "Check it", unsupported: "Reference only", failed: "Failed" };

function counts(docs: ExtractedDoc[]) {
  const of = (s: string) => docs.filter((d) => d.status === s).length;
  return [`${docs.length} source${docs.length === 1 ? "" : "s"}`, ...[["extracted", "read"], ["needs_review", "to check"], ["unsupported", "reference only"], ["failed", "failed"]]
    .filter(([s]) => of(s)).map(([s, t]) => `${of(s)} ${t}`)].join(", ");
}

type Section = ExtractedDoc["sections"][number];

/** The text of one source. Text from a scan has its page beside it, so that a person can compare both. */
function SourceText({ runId, doc, onClose }: { runId: string; doc: ExtractedDoc; onClose: () => void }) {
  const [page, setPage] = useState<number | null | undefined>(undefined);      // undefined: no picture is open
  const [failed, setFailed] = useState(false);
  const scanned = doc.sections.some((s) => s.ocr != null);
  const firstOf = (s: Section) => s.ocr != null && doc.sections.find((x) => x.page === s.page && x.ocr != null) === s;
  const show = (p: number | null) => { setFailed(false); setPage(page === p ? undefined : p); };
  return (
    <aside className={`peek peek--wide ${page !== undefined ? "peek--compare" : ""}`} aria-label={`Text of ${doc.title}`}>
      <div className="peek__head"><strong>{doc.title}</strong><button type="button" className="link" onClick={onClose}>Close</button></div>
      <div className="compare">
        <div className="compare__text">
          {scanned && page === undefined && <p className="small muted">Read from a scan. Open a page to compare numbers, dates and names.</p>}
          {doc.sections.map((s) => (
            <div key={s.id} className="section-text">
              <p className="muted small"><code>{s.id}</code> {s.heading}{s.page ? `, page ${s.page}` : ""}
                {firstOf(s) && <> <button type="button" className="link" aria-expanded={page === s.page} onClick={() => show(s.page)}>{page === s.page ? "Hide the page" : "Compare with the page"}</button>
                  {s.ocr! < 0.88 && <span className="warn-text"> Hard to read</span>}</>}</p>
              <p className="peek__text">{s.text}</p>
            </div>
          ))}
        </div>
        {page !== undefined && (failed ? <p className="field__error">This page cannot be shown. The file may have been moved or changed.</p>
          : <img key={String(page)} className="compare__page" src={api.scannedPage(runId, doc.id, page)} alt={page ? `Page ${page} as it was scanned` : "The image as it was added"} onError={() => setFailed(true)} />)}
      </div>
    </aside>
  );
}

export function Stage08Extract(props: StepProps) {
  const [data, setData] = useState<{ feature: { id: string; label: string }; documents: ExtractedDoc[] }[]>([]);
  const [open, setOpen] = useState<ExtractedDoc | null>(null);
  const [shown, setShown] = useState<Set<string>>(new Set());     // features start collapsed
  const show = (id: string, on: boolean) => setShown((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n; });
  useEffect(() => {
    if (props.stage?.status === "completed" || props.stage?.status === "failed")
      api.extracted(props.runId, true).then((r) => setData(r.features)).catch(() => setData([]));
  }, [props.runId, props.stage?.status, props.stage?.attempt]);

  return (
    <StageShell {...props} nextTitle="Requirement consolidation">
      <OcrNote runId={props.runId} here />
      {data.length > 1 && <ExpandAll ids={data.map((f) => f.feature.id)} isOpen={(id) => shown.has(id)}
        setAll={(v) => setShown(new Set(v ? data.map((f) => f.feature.id) : []))} />}
      {data.map((f) => (
        <details key={f.feature.id} className="accordion" open={shown.has(f.feature.id)} onToggle={(e) => show(f.feature.id, e.currentTarget.open)}>
          <summary><span className="accordion__title">{f.feature.label}</span> <span className="muted small">{counts(f.documents)}</span></summary>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Cite as</th><th>Source</th><th>Read with</th><th>Sections</th><th>Result</th></tr></thead>
              <tbody>
                {f.documents.map((d) => (
                  <tr key={d.id}>
                    <td><code>{d.code}</code></td>
                    <td>
                      {d.sections.length ? <button type="button" className="link" onClick={() => setOpen(d)}>{d.title}</button> : d.title}
                      {d.mock && <span className="muted small"> mock</span>}
                      {d.warnings.map((w, i) => <p key={i} className="entry__note">{w}</p>)}
                    </td>
                    <td className="small">{d.extractor.replace("rapidocr", "OCR")}</td>
                    <td>{d.sections.length}</td>
                    <td><span className={`status status--x-${d.status}`}>{STATUS_TEXT[d.status] ?? d.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ))}
      {open && <SourceText key={open.id} runId={props.runId} doc={open} onClose={() => setOpen(null)} />}
    </StageShell>
  );
}
