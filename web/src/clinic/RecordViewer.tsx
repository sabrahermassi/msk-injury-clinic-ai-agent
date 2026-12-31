import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import { callApi } from "../call-api";
import ClinicIcon, { type ClinicIconName } from "./ClinicIcon";
import { documentFileUrl, readableName, shortDate, type SavedDocument } from "../documents/api";
import { patientDocuments } from "./api";
import { quoteBoxes, type Box } from "./quoteBoxes";
import "./RecordViewer.css";
import { slide } from "../slide";

// The page to jump to, with the words to mark there. A new `key` jumps again.
export type Target = { documentId: number; page: number; quote?: string; key: string };

// Newest first, so the view opens on the latest record; a PDF with no date goes last.
const byDate = (a: SavedDocument, b: SavedDocument) => (b.doc_date ?? "").localeCompare(a.doc_date ?? "") || b.id - a.id;

const ZOOMS = [0.5, 0.75, 1, 1.25, 1.5, 2]; // 1 is the width of the view
const THUMBNAIL_WIDTH = 96;
const pageId = (documentId: number, page: number) => `record-${documentId}-${page}`;

// Loaded on first use, so the rest of the app does not carry the PDF reader.
async function openPdf(url: string): Promise<PDFDocumentProxy> {
  // The legacy build: the other one needs newer JavaScript than some browsers in use have, and shows no page there.
  const [pdfjs, worker] = await Promise.all([import("pdfjs-dist/legacy/build/pdf.mjs"), import("pdfjs-dist/legacy/build/pdf.worker.min.mjs?url")]);
  pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
  const response = await callApi(url);
  if (!response.ok) throw new Error("not loaded");
  // Scans and some fonts need these files (vite.config.ts serves them); without them a page draws blank.
  const assets = new URL("/pdfjs/", window.location.href).href;
  return pdfjs.getDocument({ data: await response.arrayBuffer(), wasmUrl: `${assets}wasm/`, cMapUrl: `${assets}cmaps/` }).promise;
}

// All of a patient's PDFs as one scroll. A page is drawn only while it is near the screen.
export default function RecordViewer({ patientId, documents, target, looking, onClose }: {
  patientId: string;
  documents: SavedDocument[];
  target: Target | null;
  looking: boolean; // the agent is working
  onClose?: () => void; // only where the window was opened by a press
}) {
  const sorted = useMemo(() => [...documents].sort(byDate), [documents]);
  const pages = useMemo(() => sorted.flatMap((document) => Array.from({ length: document.page_count }, (_, i) => ({ document, page: i + 1 }))), [sorted]);
  const [current, setCurrent] = useState(0); // the page at the top of the view
  const [zoom, setZoom] = useState(1);
  const [width, setWidth] = useState(0);
  const [thumbnails, setThumbnails] = useState(false);
  const [big, setBig] = useState(false); // the records take the whole width, over the chat
  const scroller = useRef<HTMLDivElement>(null);
  const menu = useRef<HTMLDetailsElement>(null);
  const files = useRef(new Map<number, Promise<PDFDocumentProxy>>());
  const quoteAt = useRef<{ key: string; down: number } | null>(null); // how far down its page the marked quote is, 0 to 1
  const applied = useRef(""); // the key of the last jump made
  const place = useRef<{ id: string; down: number } | null>(null); // the page at the top and how far into it, 0 to 1
  const base = patientDocuments(patientId);

  function load(documentId: number) {
    let file = files.current.get(documentId);
    if (!file) {
      file = openPdf(documentFileUrl(documentId, undefined, base));
      files.current.set(documentId, file);
      file.catch(() => files.current.delete(documentId)); // asked for again the next time a page needs it
    }
    return file;
  }

  useEffect(() => {
    const opened = files.current;
    return () => opened.forEach((file) => void file.then((pdf) => pdf.loadingTask.destroy(), () => {}));
  }, []);

  useEffect(() => {
    const away = (event: PointerEvent) => {
      if (menu.current && !menu.current.contains(event.target as Node)) menu.current.open = false;
    };
    window.document.addEventListener("pointerdown", away);
    return () => window.document.removeEventListener("pointerdown", away);
  }, []);

  useEffect(() => {
    const box = scroller.current;
    if (!box) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(box);
    return () => observer.disconnect();
  }, []);

  // `down` puts that point of the page a third of the way into the view; without it the page starts at the top.
  function show(documentId: number, page: number, down?: number) {
    const box = scroller.current;
    // Searched in this viewer only: two viewers share these ids.
    const sheet = box?.querySelector<HTMLElement>(`#${pageId(documentId, page)}`);
    if (!box || !sheet) return false;
    const top = sheet.offsetTop - box.offsetTop;
    box.scrollTop = down === undefined ? top : Math.max(top, top + down * sheet.offsetHeight - box.clientHeight / 3);
    return true;
  }

  // Once for each jump: scrolling away from the quote must not be undone when its page is drawn again.
  function marked(down: number) {
    if (!target || quoteAt.current?.key === target.key) return;
    quoteAt.current = { key: target.key, down };
    show(target.documentId, target.page, down);
  }

  // By page, not by pixels: a hidden view loses its scroll, pages change height, and an older PDF is listed above.
  function keepPlace() {
    const box = scroller.current;
    const kept = place.current;
    const sheet = kept && box?.querySelector<HTMLElement>(`#${kept.id}`);
    if (box && sheet) box.scrollTop = sheet.offsetTop - box.offsetTop + kept.down * sheet.offsetHeight;
  }

  const jump = target?.key;
  useLayoutEffect(() => {
    if (!width || !scroller.current) return;
    if (!target || applied.current === target.key) keepPlace();
    else if (show(target.documentId, target.page, quoteAt.current?.key === target.key ? quoteAt.current.down : undefined))
      applied.current = target.key; // a page that is not listed yet is tried again when the list changes
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a new key jumps; scrolling away must not be undone
  }, [jump, width * zoom, pages.length]);

  function onScroll() {
    const box = scroller.current;
    if (!box) return;
    const sheets = [...box.children] as HTMLElement[];
    const pageAt = (line: number) => {
      const below = sheets.findIndex((sheet) => sheet.offsetTop - box.offsetTop > line);
      return Math.max(0, (below < 0 ? sheets.length : below) - 1);
    };
    const top = sheets[pageAt(box.scrollTop)];
    if (top?.offsetHeight) place.current = { id: top.id, down: (box.scrollTop - (top.offsetTop - box.offsetTop)) / top.offsetHeight };
    setCurrent(pageAt(box.scrollTop + box.clientHeight / 3));
  }

  const index = Math.min(current, pages.length - 1); // the list may have become shorter
  const at = pages[index];
  const zoomStep = ZOOMS.indexOf(zoom);

  const file = documentFileUrl(at.document.id, undefined, base);
  // Counted within the open PDF, as an answer's sources are.
  const toPageOfFile = (page: number) => show(at.document.id, Math.min(Math.max(1, Math.round(page) || 1), at.document.page_count));
  const toPage = (index: number) => {
    const found = pages[index];
    if (found) show(found.document.id, found.page);
  };

  return (
    <div className={big ? "records big" : "records"} onKeyDown={(event) => event.key === "Escape" && big && slide(() => setBig(false))}>
      <div className="pane-head">
        <h2>Patient records</h2>
        {onClose && (
          <button type="button" className="secondary pane-close" aria-label="Close the document" title="Close the document" onClick={onClose}>
            ×
          </button>
        )}
      </div>

      <div className="record-top">
        <span className="drop record-file">
          <select aria-label="Document" value={at.document.id} onChange={(event) => show(Number(event.target.value), 1)}>
            {sorted.map((document) => (
              <option key={document.id} value={document.id}>
                {readableName(document.title)} · {document.doc_date ? shortDate(document.doc_date) : "No date"}
              </option>
            ))}
          </select>
        </span>
        <Tool
          label={big ? "Make the records smaller" : "Make the records bigger"}
          icon={big ? "arrows-in" : "arrows-out"}
          onClick={() => slide(() => setBig(!big))}
        />
        <details
          className="record-more"
          ref={menu}
          onKeyDown={(event) => {
            if (event.key !== "Escape" || !event.currentTarget.open) return;
            event.stopPropagation(); // the menu alone, not the window around it
            event.currentTarget.open = false;
            event.currentTarget.querySelector("summary")?.focus();
          }}
        >
          <summary aria-label="More">
            <ClinicIcon name="dots-three-vertical" />
          </summary>
          <div className="record-menu" onClick={() => menu.current && (menu.current.open = false)}>
            <a href={file} download={at.document.title}>
              <ClinicIcon name="download-simple" /> Download
            </a>
            <a href={documentFileUrl(at.document.id, at.page, base)} target="_blank" rel="noopener noreferrer">
              Open PDF
            </a>
          </div>
        </details>
      </div>

      {looking && <p className="record-looking">The agent is looking for the answer…</p>}

      <div className="record-body">
        {thumbnails && (
          <div className="record-side">
            {pages.map(({ document, page }, i) => (
              <button type="button" className="record-thumb" key={`${document.id}-${page}`} aria-label={`Go to ${readableName(document.title)}, page ${page}`} aria-current={i === index} onClick={() => toPage(i)}>
                <Sheet id={`thumb-${document.id}-${page}`} label="" load={() => load(document.id)} page={page} width={THUMBNAIL_WIDTH} quote={undefined} />
                <small>{page}</small>
              </button>
            ))}
          </div>
        )}
        <div className="record-scroll" ref={scroller} onScroll={onScroll} tabIndex={0} role="region" aria-label="Pages of the records">
          {pages.map(({ document, page }) => (
            <Sheet
              key={`${document.id}-${page}`}
              id={pageId(document.id, page)}
              label={`${document.title}, page ${page}`}
              load={() => load(document.id)}
              page={page}
              width={width * zoom}
              quote={target?.documentId === document.id && target.page === page ? target.quote : undefined}
              jump={jump}
              onMarked={marked}
            />
          ))}
        </div>

        {/* Over the pages, so they start right under the file bar. */}
        <div className="record-float">
          <span className="record-group">
            <Tool label="Previous page" icon="caret-up" disabled={index === 0} onClick={() => toPage(index - 1)} />
            <input
              key={index}
              aria-label="Page number"
              inputMode="numeric"
              defaultValue={at.page}
              onKeyDown={(event) => event.key === "Enter" && toPageOfFile(Number(event.currentTarget.value))}
            />
            <span>of {at.document.page_count}</span>
            <Tool label="Next page" icon="caret-down" disabled={index === pages.length - 1} onClick={() => toPage(index + 1)} />
          </span>
          <span className="record-group">
            <Tool label="Zoom out" icon="magnifying-glass-minus" disabled={zoomStep === 0} onClick={() => slide(() => setZoom(ZOOMS[zoomStep - 1]))} />
            <span className="drop">
              <select aria-label="Zoom" value={zoom} onChange={(event) => {
                  const picked = Number(event.target.value); // read now: by the time the glide runs, the list shows the old one
                  slide(() => setZoom(picked));
                }}>
                {ZOOMS.map((step) => (
                  <option key={step} value={step}>
                    {step * 100}%
                  </option>
                ))}
              </select>
            </span>
            <Tool label="Zoom in" icon="magnifying-glass-plus" disabled={zoomStep === ZOOMS.length - 1} onClick={() => slide(() => setZoom(ZOOMS[zoomStep + 1]))} />
            <Tool label="Small pages" icon="squares-four" pressed={thumbnails} onClick={() => slide(() => setThumbnails(!thumbnails))} />
          </span>
        </div>
      </div>
    </div>
  );
}

function Tool({ label, icon, disabled, pressed, onClick }: { label: string; icon: ClinicIconName; disabled?: boolean; pressed?: boolean; onClick: () => void }) {
  return (
    <button type="button" className="record-tool" aria-label={label} title={label} aria-pressed={pressed} disabled={disabled} onClick={onClick}>
      <ClinicIcon name={icon} />
    </button>
  );
}

function Sheet({ id, label, load, page, width, quote, jump, onMarked }: {
  id: string;
  label: string;
  load: () => Promise<PDFDocumentProxy>;
  page: number;
  width: number;
  quote: string | undefined;
  jump?: string; // the key of the latest jump
  onMarked?: (down: number) => void; // the quote was found this far down the page
}) {
  const sheet = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [near, setNear] = useState(false);
  const [ratio, setRatio] = useState(297 / 210); // A4 until the page says otherwise, so the scroll bar is about right
  const [failed, setFailed] = useState(false);
  const [found, setFound] = useState<{ quote: string; boxes: Box[] } | null>(null);
  const boxes = found && found.quote === quote ? found.boxes : null; // null: nothing to mark, or not looked yet

  useEffect(() => {
    // The margin only widens its `root`: left as the window, a page inside a scroller is not drawn until it is on screen.
    const root = sheet.current!.closest(".record-scroll, .record-side");
    const observer = new IntersectionObserver(([entry]) => setNear(entry.isIntersecting), { root, rootMargin: "800px 0px" });
    observer.observe(sheet.current!);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!near || !width) return;
    let stopped = false;
    let drawing: { cancel: () => void } | undefined;
    void (async () => {
      try {
        const found = await (await load()).getPage(page);
        const area = canvas.current;
        if (stopped || !area) return;
        const natural = found.getViewport({ scale: 1 });
        const viewport = found.getViewport({ scale: (width / natural.width) * window.devicePixelRatio });
        setRatio(natural.height / natural.width);
        area.width = viewport.width;
        area.height = viewport.height;
        const task = found.render({ canvas: area, viewport });
        drawing = task;
        await task.promise;
        setFailed(false);
      } catch {
        if (!stopped) setFailed(true); // a cancelled drawing lands here too, after `stopped`
      }
    })();
    return () => {
      stopped = true;
      drawing?.cancel();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `load` is new on each render; the page it loads is not
  }, [near, width, page]);

  useEffect(() => {
    if (!near || !quote) return;
    let current = true;
    load()
      .then((pdf) => quoteBoxes(pdf, page, quote))
      .then((boxes) => current && setFound({ quote, boxes }), () => current && setFound({ quote, boxes: [] }));
    return () => {
      current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- as above
  }, [near, quote, page]);

  useEffect(() => {
    if (quote && boxes?.length) onMarked?.(boxes[0].top / 100);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `onMarked` is new on each render
  }, [boxes, jump]);

  return (
    <div className="record-page" id={id} ref={sheet} style={{ width: width || undefined, aspectRatio: `1 / ${ratio}` }}>
      {near && <canvas ref={canvas} role={label ? "img" : undefined} aria-label={label || undefined} />}
      {failed && <p className="error" role="alert">This page could not be shown. Use Open PDF, or try again later.</p>}
      {/* The words could not be found on the page: they are shown above it instead. */}
      {quote && boxes?.length === 0 && (
        <p className="record-quote">
          <mark>{quote}</mark>
        </p>
      )}
      {quote &&
        boxes?.map((box, i) => (
          <span key={i} className="record-mark" style={{ left: `${box.left}%`, top: `${box.top}%`, width: `${box.width}%`, height: `${box.height}%` }} />
        ))}
    </div>
  );
}
