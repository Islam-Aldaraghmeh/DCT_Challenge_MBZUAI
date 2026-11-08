import { useEffect, useState } from "react";
import "./ui.css";

interface Props { value: number; min: number; max: number; onChange: (percent: number) => void; label: string }

/** A percentage typed next to a slider: digits only; a number outside min–max is pulled back to the nearest limit when
 *  the field is left; Enter confirms. `value` is a fraction (0.79), shown and typed as a percent (79). */
export function PercentInput({ value, min, max, onChange, label }: Props) {
  const shown = String(Math.round(value * 100));
  const [draft, setDraft] = useState(shown);
  useEffect(() => setDraft(shown), [shown]);              // the slider moves the field too

  const type = (text: string) => {
    if (!/^\d{0,3}$/.test(text)) return;                   // anything but a number is ignored
    setDraft(text);
    const number = Number(text);
    if (text !== "" && number >= min && number <= max) onChange(number);
  };
  const leave = () => {
    const number = draft === "" ? Number(shown) : Math.min(max, Math.max(min, Number(draft)));
    if (String(number) !== shown) onChange(number);
    setDraft(String(number));
  };
  return (
    <span className="pct-input">
      <input inputMode="numeric" value={draft} aria-label={label} onChange={(e) => type(e.target.value)} onBlur={leave}
        onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />%
    </span>
  );
}
