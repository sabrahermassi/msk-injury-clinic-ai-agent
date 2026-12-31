import type { PDFDocumentProxy } from "pdfjs-dist";

export type Box = { left: number; top: number; width: number; height: number }; // percent of the page

// Spaces and line breaks differ between our reader and this one, so they are left out of the comparison.
const plain = (text: string) => text.replace(/\s+/g, "").toLowerCase();

// How far along a line its n-th character that is not a space starts (or ends), 0 to 1, by the widths of a similar font.
function along(text: string, n: number, end: boolean, ruler: CanvasRenderingContext2D): number {
  let seen = 0;
  let index = 0;
  while (index < text.length && seen < n) if (!/\s/.test(text[index++])) seen += 1;
  if (!end) while (index < text.length && /\s/.test(text[index])) index += 1;
  return ruler.measureText(text.slice(0, index)).width / ruler.measureText(text).width;
}

// Where the quoted words are on a page. Empty: they were not found. Inside a line the edges are estimated.
export async function quoteBoxes(pdf: PDFDocumentProxy, page: number, quote: string): Promise<Box[]> {
  const { Util } = await import("pdfjs-dist/legacy/build/pdf.mjs");
  const found = await pdf.getPage(page);
  const viewport = found.getViewport({ scale: 1 });
  const items = (await found.getTextContent()).items.filter((item) => "str" in item);
  const lines = items.map((item) => plain(item.str));
  const start = lines.join("").indexOf(plain(quote));
  if (start < 0 || !plain(quote)) return [];
  const end = start + plain(quote).length;

  const ruler = document.createElement("canvas").getContext("2d")!;
  ruler.font = "100px Helvetica, Arial, sans-serif";
  const boxes: Box[] = [];
  let at = 0;
  let turned = false;
  items.forEach((item, i) => {
    const length = lines[i].length;
    const from = Math.max(start - at, 0);
    const to = Math.min(end - at, length);
    at += length;
    if (from >= to) return;
    const [, b, c, d, x, y] = Util.transform(viewport.transform, item.transform);
    if (Math.abs(b) > 0.01) turned = true; // the boxes are only right for level lines
    const height = Math.hypot(c, d);
    const begin = along(item.str, from, false, ruler);
    boxes.push({
      left: ((x + item.width * begin) / viewport.width) * 100,
      top: ((y - height) / viewport.height) * 100,
      width: ((item.width * (along(item.str, to, true, ruler) - begin)) / viewport.width) * 100,
      height: ((height * 1.2) / viewport.height) * 100,
    });
  });
  return turned ? [] : boxes;
}
