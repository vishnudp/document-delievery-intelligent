/** Says whether Rovo writes the documents by itself, and what is missing when it does not. */
export function RovoNote({ blocked, writer, keys = [], projectId }: { /** undefined: not set up in this installation. */ blocked: string | null | undefined; /** The model that writes when nothing else is picked. */ writer: string | null; keys?: string[]; projectId: string }) {
  if (blocked === undefined) return null;
  const what = keys.length ? ` It gets the Jira key${keys.length > 1 ? "s" : ""} ${keys.slice(0, 3).join(", ")}${keys.length > 3 ? " and more" : ""}.` : "";
  const settings = <a href={`#ws-${projectId}/settings/models`}>project settings</a>;
  if (blocked === null && writer !== "rovo") return <p className="small muted">This project writes its documents with {writer ?? "another model"}. To use Rovo, choose it in the {settings}.</p>;
  if (blocked === null) return <p className="small muted">Rovo writes the documents.{what}</p>;
  if (/not installed/.test(blocked)) return <p className="small muted">Rovo can write all documents by itself when its command line tool is installed on the computer that runs the backend.
    The README says how, under "Writing with Rovo". Until then your own model writes them. Rovo Chat needs no installation.</p>;
  if (/project does not allow|must stay local/.test(blocked)) return <p className="small muted">Rovo is installed, but this project keeps its texts on your own models.
    To use Rovo, choose it in the {settings}. Jira texts and parts of the code are then sent to Atlassian.</p>;
  return <p className="small muted">Rovo is not used: {blocked}.</p>;
}
