import "./ui.css";

interface Props { value: number; step: number; min?: number; onChange: (value: number) => void; suffix?: string }

/** The − value + control of the route rows. */
export function Stepper({ value, step, min = 0, onChange, suffix }: Props) {
  return (
    <span className="stepper">
      <button onClick={() => onChange(Math.max(min, value - step))}>−</button>
      <u>{value}{suffix && <small>{suffix}</small>}</u>
      <button onClick={() => onChange(value + step)}>+</button>
    </span>
  );
}
