// Over a limit (429), the database or a model down (503), or a call out of time (504):
// the TS API says what to do, and pages show it. Any other failure keeps the page's own text.

export class Unavailable extends Error {}

// For an api.ts: the error to throw for a failed answer.
export async function failure(response: Response, fallback: string): Promise<Error> {
  if (response.status === 429 || response.status === 503 || response.status === 504) {
    const body: { error?: unknown } | null = await response.json().catch(() => null);
    if (typeof body?.error === "string") return new Unavailable(body.error);
  }
  return new Error(fallback);
}

// For a component with its own text: the server's message if there is one.
export function messageFor(error: unknown, fallback: string): string {
  return error instanceof Unavailable ? error.message : fallback;
}

// The API refused new field values and says why (a value that is too long, for example): the text is for the user.
export class FixRefused extends Error {}

// For an api.ts that saves fields: a 400 keeps the server's reason, any other failure is as above.
export async function fixFailure(response: Response): Promise<Error> {
  const fallback = "Saving the fixes failed";
  if (response.status !== 400) return failure(response, fallback);
  const body: { error?: unknown } | null = await response.json().catch(() => null);
  return typeof body?.error === "string" ? new FixRefused(body.error) : new Error(fallback);
}
