import { useState } from "react";
import { useScenario } from "../../state/ScenarioContext";
import type { ChangeKind, Detail, HistoryEntry } from "../../state/history";
import { UndoRedo } from "./UndoRedo";

const KIND: Record<ChangeKind, string> = { start: "START", add: "ADD", edit: "EDIT", remove: "REMOVE", load: "LOAD" };

interface Item { entry: HistoryEntry; index: number }

/** The History tab: every change in order, newest on top, each with what it changed from and to. Changes in a row to
 *  the same route share one card with a dropdown. Click any change to bring the scenario back to how it was right
 *  after it; later changes stay listed (faded) for redo until the next run or a new change. */
export function HistoryList() {
  const { state } = useScenario();
  const { entries, at } = state.history;

  // consecutive changes to the same route form one group
  const groups: Item[][] = [];
  entries.forEach((entry, index) => {
    const last = groups[groups.length - 1];
    const sameRoute = last && entry.kind !== "load" && entry.kind !== "start" && last[0].entry.kind !== "load"
      && last[0].entry.kind !== "start" && last[0].entry.title === entry.title;
    if (sameRoute) last.push({ entry, index });
    else groups.push([{ entry, index }]);
  });

  return (
    <div className="history">
      <UndoRedo />
      <ol>
        {groups.reverse().map((group) => (
          <li key={group[0].entry.id}>
            {group.length === 1 ? <Change item={group[0]} at={at} /> : <Group items={group} at={at} />}
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Several changes to one route: one card, its changes in a dropdown (open while it holds the current point). */
function Group({ items, at }: { items: Item[]; at: number }) {
  const holdsCurrent = items.some((item) => item.index === at);
  const [toggled, setToggled] = useState<boolean | null>(null);
  const open = toggled ?? holdsCurrent;
  const kinds = [...new Set(items.map((item) => item.entry.kind))];
  const first = items[0].index, last = items[items.length - 1].index;
  const status = holdsCurrent ? " current" : first > at ? " undone" : "";
  return (
    <div className={`hist-group${status}`}>
      <button className="hist-group-head" onClick={() => setToggled(!open)} aria-expanded={open}>
        <span className="hist-n">{first}–{last}</span>
        <span className="hist-top">
          {kinds.map((kind) => <span key={kind} className={`hist-kind ${kind}`}>{KIND[kind]}</span>)}
          <b>{items[0].entry.title}</b>
        </span>
        <span className="hist-count">{items.length} changes <span className={`chev${open ? " open" : ""}`}>▾</span></span>
      </button>
      {open && (
        <div className="hist-group-body">
          {[...items].reverse().map((item) => <Change key={item.entry.id} item={item} at={at} inGroup />)}
        </div>
      )}
    </div>
  );
}

/** One change: its number, tag, route (not repeated inside a group), what changed; click to go back to it. */
function Change({ item, at, inGroup }: { item: Item; at: number; inGroup?: boolean }) {
  const { dispatch } = useScenario();
  const { entry, index } = item;
  const status = index === at ? " current" : index > at ? " undone" : "";
  return (
    <button className={`hist${status}${inGroup ? " inner" : ""}`} disabled={index === at} onClick={() => dispatch({ type: "restore", index })}
      title={index === at ? "The scenario as it is now" : `Bring the scenario back to how it was after change ${index}`}>
      <span className="hist-n">{index}</span>
      <span className="hist-body">
        <span className="hist-top">
          <span className={`hist-kind ${entry.kind}`}>{KIND[entry.kind]}</span>
          {!inGroup && <b>{entry.title}</b>}
        </span>
        {entry.details.map((detail) => <DetailLine key={detail.label} detail={detail} />)}
        <span className="hist-go">{index === at ? "● You are here" : index > at ? "Undone · click to redo up to here" : "Go back to here"}</span>
      </span>
    </button>
  );
}

/** "Seats per day: 420 → 200", the smaller value red and the bigger green when the change is a number going up or down. */
function DetailLine({ detail }: { detail: Detail }) {
  if (detail.from === undefined) return <span className="hist-detail">{detail.label}</span>;
  const fromClass = detail.trend === "up" ? "smaller" : detail.trend === "down" ? "bigger" : "";
  const toClass = detail.trend === "up" ? "bigger" : detail.trend === "down" ? "smaller" : "";
  return (
    <span className="hist-detail">
      {detail.label}: <span className={fromClass}>{detail.from}</span> → <span className={toClass}>{detail.to}{detail.trend === "up" ? " ▲" : detail.trend === "down" ? " ▼" : ""}</span>
    </span>
  );
}
