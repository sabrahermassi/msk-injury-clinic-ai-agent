import { createContext } from "react";

// How a row of Patient files opens its PDF beside the table.
export const ViewDocument = createContext<(documentId: number, opener: HTMLElement) => void>(() => {});
