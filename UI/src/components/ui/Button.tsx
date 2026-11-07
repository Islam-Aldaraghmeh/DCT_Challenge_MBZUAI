import type { ReactNode } from "react";
import "./ui.css";

interface Props { children: ReactNode; onClick?: () => void; kind?: "primary" | "outline" | "ghost"; disabled?: boolean; small?: boolean }

export function Button({ children, onClick, kind = "primary", disabled, small }: Props) {
  return (
    <button className={`btn btn-${kind}${small ? " btn-small" : ""}`} onClick={onClick} disabled={disabled}>
      {children}
    </button>
  );
}
