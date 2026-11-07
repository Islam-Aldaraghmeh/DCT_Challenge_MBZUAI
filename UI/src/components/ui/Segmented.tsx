import "./ui.css";

interface Props<T extends string> { options: T[]; value: T; onChange: (value: T) => void }

/** A row of options with one chosen (the mock's .sw3). */
export function Segmented<T extends string>({ options, value, onChange }: Props<T>) {
  return (
    <span className="segmented">
      {options.map((option) => (
        <button key={option} className={option === value ? "on" : ""} onClick={() => onChange(option)}>{option}</button>
      ))}
    </span>
  );
}
