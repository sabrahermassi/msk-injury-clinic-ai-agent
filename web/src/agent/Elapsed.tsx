import { useEffect, useState } from "react";

// The seconds a step has been running: some answers take over a minute, and a still screen looks stuck.
export default function Elapsed() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const timer = window.setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 500);
    return () => window.clearInterval(timer);
  }, []);
  return seconds > 0 ? <span className="time">{seconds} s</span> : null;
}
