import type { ScenarioResponse } from "../../api/types";
import { Overlay } from "../../components/Overlay";
import { EvidenceSteps } from "./EvidenceSteps";
import "./report.css";

/** Evidence: the number on the stage rebuilt step by step, one affected market at a time (see EvidenceSteps). */
export function EvidenceOverlay({ onClose }: { result: ScenarioResponse; onClose: () => void }) {
  return (
    <Overlay title="Evidence" subtitle="Every step behind the number, with where each piece comes from" onClose={onClose}>
      <EvidenceSteps />
    </Overlay>
  );
}
