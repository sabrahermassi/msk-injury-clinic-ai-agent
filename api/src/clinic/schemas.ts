import { z } from "zod";

// A patient's id goes into the path of a call to Python, so nothing else is let through.
export const PatientId = z.string().regex(/^pat_\w{1,64}$/);

export const Patient = z.object({ id: PatientId, name: z.string(), born: z.string().nullable() });
export type Patient = z.infer<typeof Patient>;

export const PatientList = z.object({ patients: z.array(Patient) });
