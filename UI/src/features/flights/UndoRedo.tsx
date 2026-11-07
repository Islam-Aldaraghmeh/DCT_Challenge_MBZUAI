import { useEffect } from "react";
import { useScenario } from "../../state/ScenarioContext";

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);
const UNDO_KEY = isMac ? "⌘Z" : "Ctrl+Z", REDO_KEY = isMac ? "⇧⌘Z" : "Ctrl+Y";

function useHistoryMoves() {
  const { state, dispatch } = useScenario();
  const { entries, at } = state.history;
  const canUndo = at > 0, canRedo = at < entries.length - 1;
  return {
    entries, at, canUndo, canRedo,
    undo: () => canUndo && dispatch({ type: "restore", index: at - 1 }),
    redo: () => canRedo && dispatch({ type: "restore", index: at + 1 }),
  };
}

/** ⌘Z / ⇧⌘Z (Ctrl+Z / Ctrl+Y) undo and redo scenario changes from anywhere on the page; typing in a field keeps the
 *  field's own undo. */
export function useUndoKeys() {
  const { undo, redo } = useHistoryMoves();
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey)) return;
      const target = event.target;
      if (target instanceof Element && target.closest("input, textarea, select, [contenteditable]")) return;
      const key = event.key.toLowerCase();
      if (key === "z" && !event.shiftKey) { event.preventDefault(); undo(); }
      else if ((key === "z" && event.shiftKey) || key === "y") { event.preventDefault(); redo(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
}

/** The undo and redo arrows at the top of the History tab. */
export function UndoRedo() {
  const { entries, at, canUndo, canRedo, undo, redo } = useHistoryMoves();
  const undoText = canUndo ? `Undo: ${entries[at].kind} ${entries[at].title} (${UNDO_KEY})` : "Nothing to undo";
  const redoText = canRedo ? `Redo: ${entries[at + 1].kind} ${entries[at + 1].title} (${REDO_KEY})` : "Nothing to redo";
  return (
    <span className="undo-redo">
      <button onClick={undo} disabled={!canUndo} title={undoText} aria-label={undoText}><span>↶</span> Undo</button>
      <button onClick={redo} disabled={!canRedo} title={redoText} aria-label={redoText}><span>↷</span> Redo</button>
    </span>
  );
}
