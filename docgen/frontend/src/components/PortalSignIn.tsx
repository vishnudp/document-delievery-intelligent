import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { api, ApiError } from "../api";
import type { SignInAct, SignInState, SignInView } from "../types";

const KEYS = ["Enter", "Tab", "Backspace", "Delete", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End"];

/** A role of a portal: how it is opened, and the buttons to change that. `before` saves the form that names the role first. */
export function RoleSignIn({ projectId, portal, portalName, role, state, canWindow, disabled, before, changed }: {
  projectId: string; portal: string; portalName: string; role: string; state: SignInState | undefined; canWindow?: boolean; disabled?: boolean; before?: () => Promise<boolean>; changed: () => Promise<unknown>;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const s = state?.state ?? "visitor";
  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try { if (!before || await before()) await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <div className="role-state">
      <span className={`small ${s === "saved" ? "ok" : s === "missing" ? "warn-text" : "muted"}`}>
        {s === "saved" ? `Signed in, saved ${new Date(state!.at!).toLocaleString()}` : s === "missing" ? "Not signed in yet" : "Opened as a visitor, without signing in"}
      </span>
      <button type="button" className="secondary" disabled={disabled || busy} aria-label={`${s === "saved" ? "Sign in again" : "Sign in"} as ${role}`} onClick={() => act(async () => setOpen(true))}>{s === "saved" ? "Sign in again" : "Sign in"}</button>
      {s !== "visitor" && <button type="button" className="secondary" disabled={disabled || busy} onClick={() => act(async () => { await api.asVisitor(projectId, portal, role); await changed(); })}>{s === "saved" ? "Sign out, open as visitor" : "Open as visitor"}</button>}
      {error && <p className="field__error" role="alert">{error}</p>}
      {open && <SignInDialog projectId={projectId} portal={portal} portalName={portalName} role={role} canWindow={canWindow ?? true} onClose={() => setOpen(false)} onSaved={async () => { setOpen(false); await changed(); }} />}
    </div>
  );
}

/** The portal's own sign-in page, used from here. What is typed goes to the portal and is not kept. */
function SignInDialog({ projectId, portal, portalName, role, canWindow, onClose, onSaved }: {
  projectId: string; portal: string; portalName: string; role: string; canWindow: boolean; onClose: () => void; onSaved: () => Promise<void>;
}) {
  const id = useId();
  const ref = useRef<HTMLDialogElement>(null);
  const [inWindow, setInWindow] = useState(false);
  const [view, setView] = useState<SignInView | null>(null);
  const [image, setImage] = useState<string | null>(null);
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [ended, setEnded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [anyway, setAnyway] = useState(false);
  const [round, setRound] = useState(0);
  const sid = useRef<string | null>(null);
  const seen = useRef("");
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const waiting = useRef(0);
  const typed = useRef("");
  const timer = useRef(0);

  const show = useCallback((v: SignInView) => {
    seen.current = v.seen;
    setView(v);
    if (v.image) setImage(v.image);
  }, []);
  const failed = useCallback((e: unknown) => {
    setError((e as Error).message);
    if (e instanceof ApiError && e.status === 410) { sid.current = null; setEnded(true); }
  }, []);

  useEffect(() => { ref.current?.showModal(); }, []);
  // one browser for each time it is opened; it is closed with the dialog
  useEffect(() => {
    let gone = false, mine: string | null = null;
    sid.current = null; seen.current = "";
    setView(null); setImage(null); setError(null); setEnded(false); setAnyway(false);
    const id = window.setTimeout(() => {      // not at once: in development the effect runs twice
      api.startSignIn(projectId, portal, role, inWindow).then((v) => {
        mine = v.id;
        if (gone) { void api.closeSignIn(projectId, v.id).catch(() => undefined); return; }
        sid.current = v.id;
        show(v);
      }).catch((e) => { if (!gone) { failed(e); setEnded(true); } });
    }, 0);
    return () => { gone = true; window.clearTimeout(id); sid.current = null; if (mine) void api.closeSignIn(projectId, mine).catch(() => undefined); };
  }, [projectId, portal, role, inWindow, round, show, failed]);

  const ready = !!view && !ended;
  useEffect(() => {
    if (!ready) return;
    let stop = false, next = 0;
    const look = async () => {
      if (sid.current && !waiting.current) {
        const now = sid.current;
        try { const v = await api.lookSignIn(projectId, now, seen.current); if (!stop && sid.current === now && !waiting.current) show(v); }
        catch (e) { if (!stop && sid.current === now && e instanceof ApiError && (e.status === 410 || inWindow)) failed(e); }
      }
      if (!stop) next = window.setTimeout(look, 1200);
    };
    next = window.setTimeout(look, 1200);
    return () => { stop = true; window.clearTimeout(next); };
  }, [ready, inWindow, projectId, show, failed]);

  /** One after another, in the order in which they were done. */
  const act = useCallback((a: SignInAct) => {
    waiting.current += 1;
    const run = queue.current.then(async () => {
      if (!sid.current) return null;
      try { const v = await api.actSignIn(projectId, sid.current, a); setError(null); setAnyway(false); show(v); return v; } catch (e) { failed(e); return null; } finally { waiting.current -= 1; }
    });
    queue.current = run;
    return run;
  }, [projectId, show, failed]);
  const flush = useCallback(() => {
    window.clearTimeout(timer.current);
    const text = typed.current;
    typed.current = "";
    if (text) void act({ do: "text", text });
  }, [act]);

  function onKey(e: KeyboardEvent) {
    if (e.ctrlKey || e.metaKey || e.altKey) {
      if (e.key.toLowerCase() === "a" && !e.altKey) { e.preventDefault(); flush(); void act({ do: "key", text: "Control+A" }); }
      return;
    }
    if (e.key.length === 1) {
      e.preventDefault();
      typed.current += e.key;
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(flush, 250);
    } else if (KEYS.includes(e.key)) {
      e.preventDefault();
      e.stopPropagation();
      flush();
      void act({ do: "key", text: e.key === "Tab" && e.shiftKey ? "Shift+Tab" : e.key });
    }
  }
  async function fill() {
    setBusy(true);
    const v = await act({ do: "fill", user, password });
    setBusy(false);
    if (!v) return;
    if (!v.filled?.user && !v.filled?.password) setError("This page has no field for a user name or a password. Press its log in button in the picture first.");
    else if (v.filled.password) setPassword("");
  }
  async function save() {
    if (!sid.current) return;
    setBusy(true);
    setError(null);
    try { await queue.current; await api.saveSignIn(projectId, sid.current, anyway); sid.current = null; await onSaved(); }
    catch (e) { failed(e); if (e instanceof ApiError && e.status === 409) setAnyway(true); setBusy(false); }
  }
  const inside = ready && !view!.asks;
  return createPortal(      // outside of the settings form
    <dialog ref={ref} className="confirm sign-in-live" aria-labelledby={`${id}-t`} onSubmit={(e) => e.stopPropagation()} onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <h2 id={`${id}-t`}>Sign in to {portalName} as {role}</h2>
      <p className="small muted">Use a test account: pictures in the documents show what this account sees. What you type goes to the portal only. The app keeps the session the portal gives, not your password.</p>
      {ended ? (
        <div className="notice notice--error small" role="alert"><p>{error}</p><button type="button" className="secondary" onClick={() => setRound((n) => n + 1)}>Open it again</button></div>
      ) : !view ? (
        <p aria-live="polite"><span className="spinner" aria-hidden="true" /> Opening {portalName}. This takes about 10 seconds.</p>
      ) : (
        <>
          {inWindow ? (
            <p className="notice small">A Chrome window is open on the computer where this app runs. Sign in there. <strong>Leave the window open</strong> and press <strong>Save the sign-in</strong> here.</p>
          ) : (
            <form className="sign-in-live__fill" autoComplete="off" onSubmit={(e) => { e.preventDefault(); void fill(); }}>
              <label>1. User name, email or mobile number<input type="text" autoComplete="off" spellCheck={false} value={user} onChange={(e) => setUser(e.target.value)} /></label>
              <label>Password<input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
              <button type="submit" className="secondary" disabled={busy || (!user && !password)}>Fill in</button>
            </form>
          )}
          {!inWindow && <p className="small">2. In the picture, tick “I'm not a robot” if it is there and press the log in button. The picture works like the page: click in it, then type, for example a one-time code.</p>}
          <div className="sign-in-live__bar small muted"><span>{view.host}</span>
            {!inWindow && <><button type="button" className="link" onClick={() => void act({ do: "back" })}>Back</button><button type="button" className="link" onClick={() => void act({ do: "reload" })}>Load again</button></>}</div>
          {image && (
            <div className="sign-in-live__page" role="application" tabIndex={inWindow ? -1 : 0} aria-label={`The page ${view.title} of the portal. Click in it and type.`} onKeyDown={inWindow ? undefined : onKey}
              onPaste={(e) => { if (inWindow) return; e.preventDefault(); const t = e.clipboardData.getData("text").slice(0, 500); if (t) void act({ do: "text", text: t }); }}>
              <img alt={`The page ${view.title}`} draggable={false} src={`data:image/jpeg;base64,${image}`}
                onClick={inWindow ? undefined : (e) => {
                  const r = e.currentTarget.getBoundingClientRect(), k = e.currentTarget.naturalWidth / r.width;
                  flush();
                  void act({ do: "click", x: (e.clientX - r.left) * k, y: (e.clientY - r.top) * k });
                }}
                onWheel={inWindow ? undefined : (e) => {
                  if (waiting.current) return;
                  const r = e.currentTarget.getBoundingClientRect(), k = e.currentTarget.naturalWidth / r.width;
                  void act({ do: "scroll", x: (e.clientX - r.left) * k, y: (e.clientY - r.top) * k, by: Math.max(-800, Math.min(800, e.deltaY * 3)) });
                }} />
            </div>
          )}
          {inside && <p className="ok" role="status">This page no longer asks for a sign-in. Save it now.</p>}
          {error && <p className="field__error" role="alert">{error}</p>}
        </>
      )}
      <div className="actions actions--wrap">
        <button type="button" className={inside || anyway ? "primary" : "secondary"} disabled={!ready || busy} onClick={() => void save()}>{anyway ? "Save it anyway" : inWindow ? "Save the sign-in" : "3. Save the sign-in"}</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        {canWindow && <button type="button" className="link" disabled={!view && !ended} onClick={() => setInWindow((w) => !w)}>{inWindow ? "Sign in here in the app instead" : "Trouble with the robot check? Use a window on this computer"}</button>}
      </div>
    </dialog>,
    document.body,
  );
}
