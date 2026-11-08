import { useEffect, type ReactNode } from "react";
import "./Overlay.css";

/** A large pop-up over the page: title, a close button, scrolling content. Escape or a click outside closes it. */
export function Overlay({ title, subtitle, onClose, children }: { title: string; subtitle?: ReactNode; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={onClose}>
      <div className="overlay-box" onMouseDown={(event) => event.stopPropagation()} role="dialog" aria-label={title}>
        <div className="overlay-head">
          <div><h2>{title}</h2>{subtitle && <p className="muted">{subtitle}</p>}</div>
          <button className="x" onClick={onClose}>✕ Close</button>
        </div>
        <div className="overlay-body">{children}</div>
      </div>
    </div>
  );
}
