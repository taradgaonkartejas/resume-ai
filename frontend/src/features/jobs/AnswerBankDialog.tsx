import { useState } from "react";
import { Eye, EyeOff, Trash2 } from "lucide-react";
import { useAnswers, useDeleteAnswer, useSaveAnswer } from "@/api/queries";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useAppState } from "@/lib/AppState";
import type { AnswerOut } from "@/services";

/**
 * Saved answers (task A1): the screening answers an application reuses —
 * notice period, CTC, work authorization… Filled in once here or the first
 * time an application asks; every later application reuses them. These are
 * statements made to employers in the user's name, so nothing here is ever
 * pre-filled by the app — only what the user typed.
 */
export function AnswerBankDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { activeUserId } = useAppState();
  const { data: rows = [], isLoading } = useAnswers(open ? activeUserId : null);
  const standard = rows.filter((r) => !r.custom);
  const custom = rows.filter((r) => r.custom);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[85dvh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Saved answers</DialogTitle>
          <DialogDescription>
            Applications fill screening questions only from these — never from a guess.
            Anything not answered here is asked when an application needs it.
          </DialogDescription>
        </DialogHeader>
        {isLoading ? (
          <p className="py-6 text-center text-xs text-content-muted">Loading…</p>
        ) : (
          <div className="space-y-4">
            <ul className="space-y-2">
              {standard.map((row) => (
                <AnswerRow key={row.key} row={row} />
              ))}
            </ul>
            {custom.length > 0 && (
              <section>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-content-muted">
                  Answered for specific applications
                </h3>
                <ul className="space-y-2">
                  {custom.map((row) => (
                    <AnswerRow key={row.key} row={row} />
                  ))}
                </ul>
              </section>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function AnswerRow({ row }: { row: AnswerOut }) {
  const save = useSaveAnswer();
  const remove = useDeleteAnswer();
  const [draft, setDraft] = useState(row.value);
  const [revealed, setRevealed] = useState(!row.sensitive);
  const dirty = draft.trim() !== row.value && draft.trim() !== "";

  function commit() {
    if (!dirty) return;
    save.mutate({
      key: row.key,
      value: draft.trim(),
      ...(row.custom ? { question: row.label } : {}),
    });
  }

  return (
    <li className="rounded-lg border border-line-soft bg-surface-1 p-2.5">
      <label htmlFor={`ans-${row.key}`} className="mb-1 block text-xs font-medium text-content">
        {row.label}
      </label>
      <div className="flex items-center gap-1.5">
        {row.kind === "yes_no" ? (
          <select
            id={`ans-${row.key}`}
            value={draft}
            onChange={(e) => {
              setDraft(e.target.value);
              if (e.target.value)
                save.mutate({ key: row.key, value: e.target.value });
            }}
            className="w-full rounded-md border border-line-soft bg-surface-2 px-2 py-1.5 text-sm"
          >
            <option value="">Not answered</option>
            <option value="Yes">Yes</option>
            <option value="No">No</option>
          </select>
        ) : (
          <input
            id={`ans-${row.key}`}
            type={revealed ? "text" : "password"}
            value={draft}
            placeholder={row.hint || "Not answered"}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={commit}
            onKeyDown={(e) => e.key === "Enter" && commit()}
            className="w-full rounded-md border border-line-soft bg-surface-2 px-2 py-1.5 text-sm outline-none placeholder:text-content-muted focus:border-brand-text"
          />
        )}
        {row.sensitive && (
          <Button
            variant="ghost"
            size="icon"
            aria-label={revealed ? "Hide value" : "Show value"}
            onClick={() => setRevealed((v) => !v)}
          >
            {revealed ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
          </Button>
        )}
        {row.has_value && (
          <Button
            variant="ghost"
            size="icon"
            aria-label={`Delete answer to ${row.label}`}
            disabled={remove.isPending}
            onClick={() => {
              remove.mutate(row.key);
              setDraft("");
            }}
          >
            <Trash2 className="size-4" />
          </Button>
        )}
      </div>
      <p className="mt-1 text-[11px] text-content-muted" aria-live="polite">
        {save.isPending
          ? "Saving…"
          : save.isError
            ? `Couldn't save: ${save.error.message}`
            : row.sensitive
              ? "Private: masked here and never sent to an AI model."
              : dirty
                ? "Press Enter or click away to save."
                : row.has_value
                  ? "Saved"
                  : ""}
      </p>
    </li>
  );
}
