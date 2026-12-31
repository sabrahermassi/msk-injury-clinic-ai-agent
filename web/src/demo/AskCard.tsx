// The cards on the demo's first screen: a short name and an icon for each ready-made question.
const ICONS = {
  drop: "M12 3c3 4 6 7 6 11a6 6 0 0 1-12 0c0-4 3-7 6-11z",
  scan: "M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M7 12h10",
  pulse: "M3 12h4l3-7 4 14 3-7h4",
  history: "M4 12a8 8 0 1 0 2.5-5.8M4 4v4h4M12 8v4l3 2",
  pill: "M10.5 4.5a4.5 4.5 0 0 1 6.4 6.4l-6 6a4.5 4.5 0 0 1-6.4-6.4zM8 8l6 6",
};

const CARDS: Record<string, [string, keyof typeof ICONS] | undefined> = {
  "What colour was the kinesiology tape?": ["Kinesiology tape", "history"],
  "At which handle position was grip strength tested?": ["Grip test", "pulse"],
  "What treatment was given at the session on 10 April 2018?": ["One session", "history"],
  "What was the plan after the session on 12 November 2019?": ["Session plan", "history"],
  "What did the left elbow scan show?": ["Elbow scan", "scan"],
  "Which colour of tape was applied to the right elbow?": ["Right elbow", "drop"],
  "Which cortisone injection made no difference?": ["Cortisone", "pill"],
  "What was done at the operation?": ["The operations", "history"],
  "Which of the 2025 procedures were done under local anaesthetic with sedation?": ["2025 procedures", "pill"],
  "What was Sara's HbA1c?": ["HbA1c result", "drop"],
  "What did the lumbar MRI conclude?": ["Lumbar MRI", "scan"],
  "Was sciatic nerve irritation confirmed?": ["Sciatic nerve", "pulse"],
  "When did the pain come back, and how?": ["Return of pain", "history"],
  "What was prescribed in June 2022, and why?": ["June 2022 prescription", "pill"],
  "Was the nerve cut?": ["The nerve", "pulse"],
  "Did function return in full?": ["Recovery", "history"],
  "Why was a second operation needed?": ["Second operation", "history"],
  "How did David Berg hurt the shoulder?": ["The injury", "pulse"],
  "What does the latest scan of the right shoulder show?": ["Latest scan", "scan"],
  "When did Maya have a hip replacement?": ["Hip replacement", "history"],
  "Why did the first hip arthroscopy not last?": ["Hip arthroscopy", "scan"],
  "How did the left hip socket angle change over the years?": ["Hip socket angle", "scan"],
  "What changed about wound dressings after the first hip arthroscopy, and why?": ["Wound dressings", "history"],
  "Which treatment injections, not scan contrast, have gone into the left hip joint?": ["Hip injections", "pill"],
};

// The documents hold no answer to these: they are there to show that the agent does not guess.
const TRAPS = new Set([
  "What was Sara's HbA1c?",
  "When did Maya have a hip replacement?",
  "Which colour of tape was applied to the right elbow?",
]);

function Face({ icon, title, text, note }: { icon: keyof typeof ICONS; title: string; text: string; note?: string }) {
  return (
    <>
      <i aria-hidden="true">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
          <path d={ICONS[icon]} />
        </svg>
      </i>
      <span>
        <b>{title}</b>
        <small>{text}</small>
        {note && <em>{note}</em>}
      </span>
    </>
  );
}

export function QuestionCard({ question }: { question: string }) {
  const [title, icon] = CARDS[question] ?? ["Question", "pulse"];
  return <Face icon={icon} title={title} text={question} note={TRAPS.has(question) ? "Not in the records: will it guess?" : undefined} />;
}

export function AgentTag() {
  return (
    <span className="agent-tag">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M10 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2zM18.5 14l1 2.8 2.8 1-2.8 1-1 2.8-1-2.8-2.8-1 2.8-1z" />
      </svg>
      AI agent
    </span>
  );
}
