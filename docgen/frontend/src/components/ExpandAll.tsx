/** "Expand all" and "Collapse all" for a list of features. */
export function ExpandAll({ ids, isOpen, setAll }: { ids: string[]; isOpen: (id: string) => boolean; setAll: (open: boolean) => void }) {
  const open = ids.filter(isOpen).length;
  return (
    <div className="expand-all" role="group" aria-label="Show or hide feature details">
      <button type="button" className="link" disabled={open === ids.length} onClick={() => setAll(true)}>Expand all</button>
      <button type="button" className="link" disabled={open === 0} onClick={() => setAll(false)}>Collapse all</button>
    </div>
  );
}
