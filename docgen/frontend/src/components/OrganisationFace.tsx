import { useEffect, useRef, useState } from "react";
import { api } from "../api";

/** What others see of an organisation: its name, its logo, and its part of public addresses. */
export interface Face { name: string; address: string; /** A new logo; "none" takes the present one away; null: as it is. */ logo: File | "none" | null }
type Present = { name: string; address: string | null; logo: string | null; public_base: string; several: boolean };
export const faceOf = (o: Pick<Present, "name" | "address">): Face => ({ name: o.name, address: o.address ?? "", logo: null });
export const faceChanged = (f: Face, o: Pick<Present, "name" | "address">) => f.logo !== null || f.name !== o.name || f.address !== (o.address ?? "");
export const sendLogo = async (logo: Face["logo"], platformId?: string) => { if (logo === "none") await api.removeLogo(platformId); else if (logo) await api.saveLogo(logo, platformId); };

export function FaceFields({ face, onChange, now, base }: { face: Face; onChange: (f: Face) => void; /** null: it is new. */ now: Present | null; /** Before the address. */ base: string }) {
  const file = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<string | null>(null);
  useEffect(() => {
    if (!(face.logo instanceof File)) return setPreview(null);
    const url = URL.createObjectURL(face.logo);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [face.logo]);
  const shown = face.logo === "none" ? null : preview ?? now?.logo ?? null;
  return (
    <>
      <label><span>Name</span><input value={face.name} maxLength={120} onChange={(e) => onChange({ ...face, name: e.target.value })} /></label>
      <div className="logo-field">
        <span className="logo-field__label">Logo</span>
        <div className="logo-field__row">
          {shown ? <img src={shown} alt="Logo" /> : <span className="logo-field__none small muted">No logo</span>}
          <span className="row-actions">
            <button type="button" className="secondary" onClick={() => file.current?.click()}>{shown ? "Choose another" : "Choose a picture"}</button>
            {shown && <button type="button" className="link bad" onClick={() => onChange({ ...face, logo: now?.logo ? "none" : null })}>Remove</button>}
          </span>
        </div>
        <input ref={file} type="file" className="sr-only" tabIndex={-1} aria-label="Logo file" accept="image/png,image/jpeg,image/webp" onChange={(e) => { const f = e.target.files?.[0]; if (f) onChange({ ...face, logo: f }); e.target.value = ""; }} />
        <small className="muted">PNG, JPG or WebP, up to 3 MB. It is shown at the top of the app, of the docs site, and of the public site after its next update.</small>
      </div>
      <label><span>Address in public links</span><input value={face.address} maxLength={60} spellCheck={false} autoCapitalize="none" placeholder={now ? undefined : "Made from the name"}
        onChange={(e) => onChange({ ...face, address: e.target.value.toLowerCase().replace(/[\s_]+/g, "-") })} />
        <small className="muted">{now && !now.several ? `Used as soon as there is a second organisation. Until then a project is at ${base}project/.` : `A project is at ${base}${face.address || "organisation"}/project/.`}{now && face.address !== now.address && now.several && " Links to the present address lead to the new one."}</small></label>
    </>
  );
}
