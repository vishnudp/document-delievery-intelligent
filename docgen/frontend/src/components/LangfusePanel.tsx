import { api } from "../api";
import { count, duration, money, number } from "../format";
import { useLoad } from "./useLoad";

/** What Langfuse measured, and the way to it. */
export function LangfusePanel({ days }: { days: string }) {
  const { data, error } = useLoad(() => api.langfuse(days), [days]);
  const ms = (v: number | null) => (v === null ? "–" : duration(v / 1000));
  const any = (v: number | null, f: (n: number) => string) => (v === null ? "–" : f(v));
  return <section className="usage__part" aria-labelledby="usage-langfuse">
    <h2 id="usage-langfuse">Langfuse</h2>
    <p className="muted usage__text">Langfuse keeps every model request on a timeline, with its duration, tokens, cost and rejected answers, and lets you build your own charts. It gets names, numbers and times. The text of prompts, sources and documents is not sent.</p>
    {error && <div className="notice notice--error" role="alert">{error}</div>}
    {data && !data.on && <div className="notice">
      <p><strong>Not connected.</strong> Everything above works without it. To connect it:</p>
      <ol>
        <li>Run <code>deploy/langfuse/start.sh</code>. It installs Langfuse on this computer and needs about 6 GB of memory, so do it while no local model is writing.</li>
        <li>While no step is running, add <code>LANGFUSE_HOST</code>, <code>LANGFUSE_PROJECT_ID</code> and <code>LANGFUSE_SECRET_KEY</code> to <code>backend/.env</code>, as the script says.</li>
      </ol>
      <p>Requests from before are sent as well.</p>
    </div>}
    {data?.on && <>
      {data.problem && <div className="notice notice--warn" role="alert">{data.problem} The steps are not affected. What is missing is sent as soon as it works.</div>}
      <p><a className="btn-link" href={data.url} target="_blank" rel="noreferrer">Open Langfuse</a>{!!data.waiting && <span className="small muted"> {number(data.waiting)} requests are waiting to be sent.</span>}</p>
      {data.models && (data.models.length ? <div className="table-wrap"><table>
        <thead><tr><th scope="col">Model</th><th scope="col" className="usage__num">Requests</th><th scope="col" className="usage__num">Half are faster than</th><th scope="col" className="usage__num">95% are faster than</th><th scope="col" className="usage__num">Tokens</th><th scope="col" className="usage__num">Written a second</th><th scope="col" className="usage__num">Cost</th></tr></thead>
        <tbody>{data.models.map((m) => <tr key={m.model}><td>{m.model}</td><td className="usage__num">{any(m.requests, number)}</td><td className="usage__num">{ms(m.p50)}</td><td className="usage__num">{ms(m.p95)}</td><td className="usage__num">{any(m.tokens, count)}</td>
          <td className="usage__num">{any(m.speed, (n) => n.toFixed(1))}</td><td className="usage__num">{any(m.cost, money)}</td></tr>)}</tbody>
      </table></div> : <p className="muted">Langfuse has no requests for this time yet. New ones appear there within a minute.</p>)}
      {!!data.levels?.WARNING && <p className="small muted">{number(data.levels.WARNING)} answers are marked as rejected there. They include answers from all projects.</p>}
    </>}
  </section>;
}
