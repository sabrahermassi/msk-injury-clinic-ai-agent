// The demo's ready-made questions, taken from the eval question files. By name and birth date: two patients are Jonas Berg.
// Each list starts with questions that are answered quickly; one the documents can't answer comes last.
export const DEMO_QUESTIONS: Record<string, string[] | undefined> = {
  "Sara Sample|1994-08-12": [
    "What did the lumbar MRI conclude?",
    "Was sciatic nerve irritation confirmed?",
    "When did the pain come back, and how?",
    "What was prescribed in June 2022, and why?",
    "What was Sara's HbA1c?",
  ],
  "David Berg|1983-04-18": [
    "Was the nerve cut?",
    "Did function return in full?",
    "Why was a second operation needed?",
    "How did David Berg hurt the shoulder?",
    "What does the latest scan of the right shoulder show?",
  ],
  "Jonas Berg|1979-05-27": [
    "What was the straight leg raise on 10 August 2022?",
    "What made the pain flare in December 2022?",
    "Did the sports massage on 25 May 2022 help?",
    "What was the pain score on 2 March 2022?",
    "What graft was used in Jonas Berg's knee reconstruction?",
  ],
  "Maya Thornfield|1994-04-09": [
    "Why did the first hip arthroscopy not last?",
    "Which treatment injections, not scan contrast, have gone into the left hip joint?",
    "How did the left hip socket angle change over the years?",
    "What changed about wound dressings after the first hip arthroscopy, and why?",
    "When did Maya have a hip replacement?",
  ],
};
