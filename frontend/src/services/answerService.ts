import { http } from "@/api/client";
import type { AnswerOut, AnswerResolutionOut } from "./types";

/** Mirrors backend/app/api/answers.py — the user's saved screening answers.
 *  Every value is the user's own text; nothing here ever produces one. */
export const answerService = {
  /** GET /api/answers — every standard question (answered or not), then
   *  custom questions answered once. */
  list: () => http.get<AnswerOut[]>(`/answers`),

  /** PUT /api/answers/{key} — a standard answer by key; with `question`,
   *  a custom question (its key is derived server-side from the text). */
  save: (key: string, value: string, question?: string) =>
    http.put<AnswerOut>(`/answers/${encodeURIComponent(key)}`, {
      value,
      ...(question ? { question } : {}),
    }),

  /** DELETE /api/answers/{key}. */
  remove: (key: string) => http.delete<void>(`/answers/${encodeURIComponent(key)}`),

  /** POST /api/answers/resolve — each form question → saved answer, or why
   *  it must be asked (missing | ambiguous | unknown). */
  resolve: (questions: string[]) =>
    http.post<AnswerResolutionOut[]>(`/answers/resolve`, { questions }),
};
