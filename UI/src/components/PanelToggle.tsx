import "./PanelToggle.css";

interface Props {
  hidden: boolean;
  onToggle: () => void;
  controls: string;              // id of the panel it hides
  hideLabel: string;
  showLabel: string;
}

/** The small arrow on the edge of a side panel: points left to hide the panel, right to bring it back. */
export function PanelToggle({ hidden, onToggle, controls, hideLabel, showLabel }: Props) {
  const label = hidden ? showLabel : hideLabel;
  return (
    <button className={`panel-toggle${hidden ? " folded" : ""}`} onClick={onToggle} title={label} aria-label={label}
      aria-expanded={!hidden} aria-controls={controls}>
      <svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M7.5 2.5 4 6l3.5 3.5" /></svg>
    </button>
  );
}
