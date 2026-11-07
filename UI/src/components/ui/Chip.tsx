import type { ReactNode } from "react";
import "./ui.css";

export function Chip({ children, on, onClick }: { children: ReactNode; on?: boolean; onClick?: () => void }) {
  return <button className={`chip${on ? " on" : ""}`} onClick={onClick}>{children}</button>;
}
