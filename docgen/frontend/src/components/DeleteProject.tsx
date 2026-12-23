import { useState } from "react";
import { api } from "../api";
import type { Workspace } from "../types";
import { ConfirmDialog } from "./ConfirmDialog";

/** Deleting a project removes all of its work, so the name has to be typed first. */
export function DeleteProject({ project, onDeleted, onClose }: { project: Workspace; onDeleted: () => Promise<unknown>; onClose: () => void }) {
  const [typed, setTyped] = useState("");
  return (
    <ConfirmDialog title={`Delete ${project.name}?`} confirm="Delete project" blocked={typed.trim() !== project.name.trim()}
      onConfirm={async () => { await api.deleteProject(project.id); await onDeleted(); }} onClose={onClose}>
      <p>This deletes its features, runs, documents in every version, settings and master prompt. It cannot be undone.
        Pages that are already published stay where they are.</p>
      <p>To keep the work but hide the project, archive it in its settings instead.</p>
      <div className="field">
        <label htmlFor="delete-name">Type the project name to confirm</label>
        <input id="delete-name" type="text" autoComplete="off" placeholder={project.name} value={typed} onChange={(e) => setTyped(e.target.value)} />
      </div>
    </ConfirmDialog>
  );
}
