// The app's mark: a filled heart with a pulse line.
export default function Heart({ size = 30 }: { size?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
      <path fill="currentColor" d="M12 21C7 17.500 2.500 13.600 2.500 8.800A4.800 4.800 0 0 1 12 7a4.800 4.800 0 0 1 9.500 1.800C21.500 13.600 17 17.500 12 21Z" />
      <path fill="none" stroke="var(--card)" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" d="M5 12h4l1.5-3 2.5 6 1.5-3h4.5" />
    </svg>
  );
}
