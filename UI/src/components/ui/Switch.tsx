import "./ui.css";

export function Switch({ on, onChange }: { on: boolean; onChange: (on: boolean) => void }) {
  return <span className={`switch${on ? " on" : ""}`} role="switch" aria-checked={on} onClick={() => onChange(!on)} />;
}
