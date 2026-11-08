import { useEffect, useRef, useState, type MouseEvent, type PointerEvent } from "react";
import "./ui.css";

interface Props { value: number; step: number; min?: number; max?: number; onChange: (value: number) => void; suffix?: string; label?: string }

/** Holding a button repeats its step: once at once, again after 400 ms, then faster and faster (down to every 40 ms). */
function useRepeat(action: () => void) {
  const latest = useRef(action);
  latest.current = action;                                  // each repeat uses the newest value
  const timer = useRef<number | null>(null);
  const stop = () => { if (timer.current !== null) window.clearTimeout(timer.current); timer.current = null; };
  const start = () => {
    stop();
    latest.current();
    let delay = 400, count = 0;
    const tick = () => { latest.current(); count += 1; delay = Math.max(40, 120 - count * 8); timer.current = window.setTimeout(tick, delay); };
    timer.current = window.setTimeout(tick, delay);
  };
  useEffect(() => stop, []);
  return {
    onPointerDown: (event: PointerEvent) => { if (event.button === 0) start(); },
    onPointerUp: stop, onPointerLeave: stop, onPointerCancel: stop,
    onClick: (event: MouseEvent) => { if (event.detail === 0) latest.current(); },   // keyboard / screen-reader clicks (a pointer press already counted)
  };
}

/** The − value + control. Hold − or + to keep counting. The value can also be typed: digits only (and a leading minus where the value may go below
 *  zero); ↑ / ↓ step it; a number outside the limits is pulled back to the nearest limit when the field is left. */
export function Stepper({ value, step, min = 0, max = Infinity, onChange, suffix, label }: Props) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(String(value)), [value]);          // the − / + buttons and undo update the field
  const clamp = (number: number) => Math.min(max, Math.max(min, number));
  const less = useRepeat(() => onChange(clamp(value - step)));
  const more = useRepeat(() => onChange(clamp(value + step)));

  const type = (text: string) => {
    const allowed = min < 0 ? /^-?\d*$/ : /^\d*$/;
    if (!allowed.test(text)) return;                          // anything but a number is ignored
    setDraft(text);
    const number = Number(text);
    if (text !== "" && text !== "-" && number >= min && number <= max) onChange(number);
  };
  const leave = () => {
    const number = Number(draft);
    const next = draft === "" || draft === "-" || Number.isNaN(number) ? value : clamp(number);
    if (next !== value) onChange(next);
    setDraft(String(next));
  };

  return (
    <span className="stepper">
      <button {...less} aria-label="Less (hold to keep counting)">−</button>
      <u>
        <input className="stepper-input" inputMode="numeric" value={draft} aria-label={label}
          onChange={(e) => type(e.target.value)} onBlur={leave}
          onKeyDown={(e) => {
            if (e.key === "Enter") (e.target as HTMLInputElement).blur();
            if (e.key === "ArrowUp") { e.preventDefault(); onChange(clamp(value + step)); }
            if (e.key === "ArrowDown") { e.preventDefault(); onChange(clamp(value - step)); }
          }} />
        {suffix && <small>{suffix}</small>}
      </u>
      <button {...more} aria-label="More (hold to keep counting)">+</button>
    </span>
  );
}
