/** A question whose backend function is not built yet. No fake numbers. */
export function Placeholder({ title, onBack }: { title: string; onBack: () => void }) {
  return (
    <div className="page">
      <button className="back" onClick={onBack}>← All optimizations</button>
      <div className="q">{title}</div>
      <div className="placeholder">Not connected yet: this question needs the plan / levers functions of the backend. The screen keeps its place so the flow is visible.</div>
    </div>
  );
}
