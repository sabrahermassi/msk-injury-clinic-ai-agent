import Heart from "./Heart";

export default function Brand() {
  return (
    <div className="brand">
      <span className="logo">
        <Heart />
      </span>
      <span>
        <span className="brand-name">MSK Query AI</span>
        <small>Answers from your patients' documents, with the page</small>
      </span>
    </div>
  );
}
