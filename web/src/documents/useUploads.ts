import { useEffect, useRef, useState } from "react";
import { fetchJobs, MY_DOCUMENTS, uploadDocument, UploadFailed, type Job } from "./api";

// "sending": not yet on the server. "waiting", "retrying" and "reading": a job the worker has not finished.
export type Status = "sending" | "waiting" | "retrying" | "reading" | "saved" | "already" | "refused" | "unsure";
export type Upload = { key: number; name: string; status: Status; message: string; jobId?: number };

const POLL_MS = 2000;

// What to tell the user about a PDF that was read. A page with no text (a scan) is saved but can't be searched.
function blankPagesNote(pages: number[]): string {
  if (pages.length === 0) return "";
  return ` ${pages.length === 1 ? `Page ${pages[0]} has` : `Pages ${pages.join(", ")} have`} no text, so ${pages.length === 1 ? "it is" : "they are"} not searchable.`;
}

// Staff are told what they can do now; your own page keeps the count.
const savedNote = (chunks: number | null, base: string) => (base === MY_DOCUMENTS ? `${chunks} sections made searchable.` : "Ready to ask about.");

function fromJob(job: Job, base: string): Pick<Upload, "status" | "message"> {
  if (job.state === "waiting" && job.tries > 0) return { status: "retrying", message: "" };
  if (job.state === "uploading" || job.state === "waiting") return { status: "waiting", message: "" };
  if (job.state === "running") return { status: "reading", message: "" };
  if (job.state === "done") return { status: "saved", message: savedNote(job.chunks, base) + blankPagesNote(job.blank_pages) };
  return { status: "refused", message: job.message ?? "Upload it again." };
}

const unfinished = (upload: Upload) => upload.jobId !== undefined && (upload.status === "waiting" || upload.status === "retrying" || upload.status === "reading");

// Kept above the pages: an upload goes on while another page is shown. `finished` goes up as each file ends.
export function useUploads(opened: boolean, base = MY_DOCUMENTS) {
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [finished, setFinished] = useState(0);
  const [listed, setListed] = useState(false); // the jobs from before this page load are shown
  const [unreachable, setUnreachable] = useState(false);
  const [poll, setPoll] = useState(0);
  const busy = uploads.some((upload) => upload.status === "sending");
  const watched = uploads.filter(unfinished).map((upload) => upload.jobId!);
  const watching = watched.join(",");
  const nextKey = useRef(0);
  const savedJobs = useRef(new Set<number>()); // counted in `finished` already

  // Leaving the app must stop the waiting files: they would be sent with the next person's session.
  const leftApp = useRef(false);
  useEffect(() => {
    leftApp.current = false;
    return () => {
      leftApp.current = true;
    };
  }, []);

  // Asks for the jobs once `opened`, then every 2 seconds while one is unfinished.
  useEffect(() => {
    if (!opened || (listed && !watching)) return;
    let current = true;
    // Only the jobs known before this ask can be missing from its answer.
    const asked = new Set(watching.split(",").filter(Boolean).map(Number));
    const timer = setTimeout(
      () => {
        fetchJobs(base)
          .then((jobs) => {
            if (!current) return;
            setUnreachable(false);
            setListed(true);
            setUploads((all) => merge(all, jobs, asked, base, () => nextKey.current++));
            const saved = jobs.filter((job) => job.state === "done" && !savedJobs.current.has(job.id));
            for (const job of saved) savedJobs.current.add(job.id);
            const gone = [...asked].some((id) => !jobs.some((job) => job.id === id)); // it may have been saved
            if (saved.length > 0 || gone) setFinished((n) => n + 1);
          })
          .catch(() => {
            if (current) setUnreachable(true); // said on the page, and asked again
          })
          .finally(() => {
            if (current) setPoll((n) => n + 1);
          });
      },
      listed || unreachable ? POLL_MS : 0,
    );
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [opened, base, listed, unreachable, watching, poll]);

  function change(key: number, change: Partial<Upload>) {
    setUploads((all) => all.map((upload) => (upload.key === key ? { ...upload, ...change } : upload)));
  }

  // One file at a time: each can be large.
  async function uploadAll(files: File[]) {
    const added = files.map((file) => ({ key: nextKey.current++, file }));
    setUploads((all) => [...added.map(({ key, file }) => ({ key, name: file.name, status: "sending" as Status, message: "" })), ...all]);
    for (const { key, file } of added) {
      if (leftApp.current) return;
      try {
        const result = await uploadDocument(file, base);
        if ("job_id" in result) {
          // The same file chosen again is the same job: one row for it.
          setUploads((all) =>
            all
              .filter((upload) => upload.key === key || upload.jobId !== result.job_id)
              .map((upload) => (upload.key === key ? { ...upload, status: "waiting", jobId: result.job_id } : upload)),
          );
          continue;
        }
        const first = result.created ? savedNote(result.chunks, base) : "This file was saved before.";
        change(key, { status: result.created ? "saved" : "already", message: first + blankPagesNote(result.blank_pages) });
      } catch (failure) {
        const unsure = failure instanceof UploadFailed && failure.uncertain;
        change(key, { status: unsure ? "unsure" : "refused", message: failure instanceof UploadFailed ? failure.message : "Uploading failed. Try again in a moment." });
      }
      setFinished((n) => n + 1);
    }
  }

  return { uploads, busy, finished, unreachable: unreachable && (!listed || watched.length > 0), uploadAll };
}

// The jobs the server lists, put into the rows. A watched job no longer listed may be saved: a done job is listed for a day.
function merge(uploads: Upload[], jobs: Job[], asked: Set<number>, base: string, newKey: () => number): Upload[] {
  const byId = new Map(jobs.map((job) => [job.id, job]));
  const shown = new Set(uploads.map((upload) => upload.jobId));
  const rows = uploads.map((upload): Upload => {
    if (upload.jobId === undefined) return upload;
    const job = byId.get(upload.jobId);
    if (job) return { ...upload, ...fromJob(job, base) };
    return asked.has(upload.jobId) ? { ...upload, status: "unsure", message: "Look in the saved documents before uploading it again." } : upload;
  });
  const others = jobs.filter((job) => !shown.has(job.id));
  return [...rows, ...others.map((job) => ({ key: newKey(), name: job.title, jobId: job.id, ...fromJob(job, base) }))];
}
