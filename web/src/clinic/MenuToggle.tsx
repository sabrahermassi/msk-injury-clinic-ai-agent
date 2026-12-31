// The arrow on the menu's edge: it puts the menu away, to give the page its room, and brings it back.
export default function MenuToggle({ hidden, onToggle }: { hidden: boolean; onToggle: () => void }) {
  const label = hidden ? "Show the menu" : "Hide the menu";
  return (
    <button type="button" className="secondary menu-toggle" aria-label={label} title={label} aria-expanded={!hidden} onClick={onToggle}>
      <span aria-hidden="true">{hidden ? "›" : "‹"}</span>
    </button>
  );
}
