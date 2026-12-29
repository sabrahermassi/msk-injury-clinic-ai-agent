import type { ComponentProps } from "react";
import AgentPage from "./AgentPage";

// Your journal's chat stays while you ask about a patient. The key starts an empty chat for each patient,
// and leaving one stops its running question.
export default function AskPage(page: ComponentProps<typeof AgentPage>) {
  const { patient, visible } = page;
  return (
    <>
      <div hidden={!!patient}>
        <AgentPage {...page} visible={visible && !patient} patient={null} />
      </div>
      {patient && <AgentPage key={patient.id} {...page} askFor={null} patient={patient} />}
    </>
  );
}
