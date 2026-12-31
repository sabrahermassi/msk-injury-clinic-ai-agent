import { flushSync } from "react-dom";

// A change of layout that glides: the browser morphs the old screen into the new one (timing in index.css).
export function slide(change: () => void): void {
  if (!document.startViewTransition || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return change();
  // ready rejects when a newer glide or a resized window skips this one: the change is made either way.
  document.startViewTransition(() => flushSync(change)).ready.catch(() => {});
}
