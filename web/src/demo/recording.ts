// What `python -m app.clinic.record_demo` saved, served as the API would serve it.
import { answerFromRecording, callApi } from "../call-api";
import type { SavedDocument } from "../documents/api";

type Recorded = { at: number; event: object };
export type DemoPatient = { id: string; name: string; born: string; documents: SavedDocument[]; answers: Record<string, Recorded[]> };

function replay(events: Recorded[], signal: AbortSignal | null | undefined): Response {
  let timer = 0;
  const body = new ReadableStream<Uint8Array>({
    start(stream) {
      const send = (index: number) => {
        stream.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(events[index].event)}\n\n`));
        if (index + 1 === events.length) return stream.close();
        const wait = events[index + 1].at - events[index].at;
        timer = window.setTimeout(send, wait * 1000, index + 1);
      };
      signal?.addEventListener("abort", () => {
        window.clearTimeout(timer);
        stream.error(new DOMException("Stopped", "AbortError"));
      });
      timer = window.setTimeout(send, events[0].at * 1000, 0);
    },
    cancel: () => window.clearTimeout(timer),
  });
  return new Response(body, { headers: { "Content-Type": "text/event-stream" } });
}

export async function loadRecording(): Promise<DemoPatient[]> {
  const response = await callApi("/demo/recording.json");
  if (!response.ok) throw new Error("not loaded");
  const { patients }: { patients: DemoPatient[] } = await response.json();
  answerFromRecording((path, init) => {
    const [, id, rest] = path.match(/^\/api\/clinic\/patients\/([^/]+)\/(.+)$/) ?? [];
    const patient = patients.find((found) => found.id === id);
    if (!patient) return null;
    if (rest === "documents") return Response.json({ documents: patient.documents });
    if (rest !== "agent/stream") return null;
    const { question }: { question: string } = JSON.parse(String(init?.body));
    const events = patient.answers[question];
    return events ? replay(events, init?.signal) : new Response(null, { status: 404 });
  });
  return patients;
}
