import type { SavedDocument } from "../documents/api";

export const yearOf = (document: SavedDocument) => document.doc_date?.slice(0, 4) ?? "No date";
