import { api } from "../api";
import type { Portal } from "../types";
import { RoleSignIn } from "./PortalSignIn";
import { useLoad } from "./useLoad";

const fresh = (what: string, taken: string[]) => Array.from({ length: 12 }, (_, i) => (i ? `${what}${what === "portal" ? "-" : " "}${i + 1}` : what)).find((x) => !taken.some((t) => t.toLowerCase() === x.toLowerCase()))!;
export const newPortal = (portals: Portal[]): Portal => ({ id: fresh("portal", portals.map((p) => p.id)), name: "", url: "", roles: [{ name: "Visitor", sign_in: null }] });

/** What is sent: rows nobody filled in are left out, and a portal without a name is called like its address. */
export function cleanPortals(portals: Portal[]): Portal[] {
  return portals.filter((p) => p.name.trim() || p.url.trim()).map((p) => {
    const url = p.url.trim() && !/^[a-z]+:\/\//i.test(p.url.trim()) ? `https://${p.url.trim()}` : p.url.trim();
    return { ...p, url, name: p.name.trim() || url.replace(/^[a-z]+:\/\//i, "").split("/")[0], roles: p.roles.map((r) => ({ ...r, name: r.name.trim() })) };
  });
}

/** The portals that Playwright may open, and as whom. */
export function PortalSettings({ projectId, portals, onChange, saveFirst, reload }: { projectId: string; portals: Portal[]; onChange: (p: Portal[]) => void; saveFirst: () => Promise<boolean>; reload: () => Promise<unknown> }) {
  const { data, error, reload: again } = useLoad(() => api.signIns(projectId), [projectId, JSON.stringify(portals.map((p) => p.roles.map((r) => r.sign_in)))]);
  const rows = portals.length ? portals : [newPortal([])];
  const put = (i: number, p: Partial<Portal>) => onChange(rows.map((x, k) => (k === i ? { ...x, ...p } : x)));
  return (
    <>
      <h2 className="settings__h">Portals for Playwright</h2>
      <p className="small muted">Optional. Playwright opens these addresses to see the real screens, for the User Manual and GAP analysis with Playwright and the screen check. Which feature uses it is set on the page User Manual and Gap Analysis with Playwright of a run. Every other document is written without it.</p>
      {data?.not_installed && <p className="notice notice--warn small">{data.not_installed}</p>}
      {error && <p className="notice notice--error small" role="alert">{error}</p>}
      {rows.map((p, i) => (
        <fieldset key={p.id} className="gap-ask portal">
          <legend className="sr-only">{p.name || "New portal"}</legend>
          <div className="decide__row">
            <input aria-label="Name of the portal" placeholder="Name, for example Web portal" maxLength={80} value={p.name} onChange={(e) => put(i, { name: e.target.value })} />
            <input aria-label={`Address of ${p.name || "the portal"}`} inputMode="url" placeholder="https://…" maxLength={500} value={p.url} onChange={(e) => put(i, { url: e.target.value })} />
            {portals.length > 0 && <button type="button" className="link" onClick={() => onChange(portals.filter((_, k) => k !== i))}>Remove portal</button>}
          </div>
          <p className="small"><strong>Roles</strong> <span className="muted">Each role opens the portal as a visitor, or signed in.</span></p>
          {p.roles.map((r, k) => {
            const role = (x: Partial<typeof r>) => put(i, { roles: p.roles.map((y, n) => (n === k ? { ...y, ...x } : y)) });
            return (
              <div key={k} className="portal__role">
                <input aria-label={`Role ${k + 1} of ${p.name || "the portal"}`} maxLength={60} placeholder="Learner" value={r.name} onChange={(e) => role({ name: e.target.value })} />
                <RoleSignIn projectId={projectId} portal={p.id} portalName={p.name || "the portal"} role={r.name.trim()} canWindow={data?.window ?? false} disabled={!r.name.trim() || !p.url.trim() || !!data?.not_installed}
                  state={r.sign_in ? data?.roles.find((x) => x.portal === p.id && x.role === r.name.trim()) ?? { portal: p.id, portal_name: p.name, role: r.name, state: "missing", at: null } : undefined}
                  before={saveFirst} changed={async () => { await reload(); await again(); }} />
                {p.roles.length > 1 && <button type="button" className="link" aria-label={`Remove the role ${r.name}`} onClick={() => put(i, { roles: p.roles.filter((_, n) => n !== k) })}>Remove</button>}
              </div>
            );
          })}
          <button type="button" className="link" disabled={p.roles.length >= 8} onClick={() => put(i, { roles: [...p.roles, { name: fresh(p.roles.some((r) => r.name === "Learner") ? "Role" : "Learner", p.roles.map((r) => r.name)), sign_in: null }] })}>Add a role</button>
        </fieldset>
      ))}
      <button type="button" className="secondary" disabled={portals.length >= 10 || !portals.length} onClick={() => onChange([...portals, newPortal(portals)])}>Add another portal</button>
    </>
  );
}
