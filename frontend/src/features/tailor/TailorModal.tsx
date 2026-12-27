import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Loader2, Sparkles } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { useStartTailoring } from "@/api/queries";
import { systemService } from "@/services";

/**
 * Collects the job description, then starts a tailoring session.
 *
 * Tailoring edits in place, so the session normally comes back pointing at
 * the same resume. onStarted still receives the id off the session rather
 * than the one passed in, because `fork: true` would make them differ —
 * trusting the response is what keeps both modes correct.
 */
export function TailorModal({
  open,
  onOpenChange,
  resumeId,
  resumeTitle,
  onStarted,
  initialTitle = "",
  initialContent = "",
  fork = false,
  resumeOptions,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  resumeId: string | null;
  resumeTitle: string;
  onStarted: (childResumeId: string, sessionId: string) => void;
  /** Pre-fill from a job posting ("Tailor for this job"). Seeded on mount:
   *  callers remount per job with a `key`. */
  initialTitle?: string;
  initialContent?: string;
  /** Tailor a NEW copy instead of editing the resume in place. */
  fork?: boolean;
  /** Let the user pick which resume to start from (Jobs screen paste). */
  resumeOptions?: { id: string; title: string }[];
}) {
  const [jdTitle, setJdTitle] = useState(initialTitle);
  const [jdContent, setJdContent] = useState(initialContent);
  const [pickedId, setPickedId] = useState(resumeId);
  const sourceId = resumeOptions ? pickedId : resumeId;
  const sourceTitle = resumeOptions
    ? (resumeOptions.find((r) => r.id === pickedId)?.title ?? "")
    : resumeTitle;

  const start = useStartTailoring({
    onSuccess: (session) => {
      setJdTitle("");
      setJdContent("");
      onOpenChange(false);
      onStarted(session.resume_id, session.id);
    },
  });

  // Loaded lazily: only fetched when the user asks for the sample.
  const [wantSample, setWantSample] = useState(false);
  const sample = useQuery({
    queryKey: ["sample-jd"],
    queryFn: systemService.sampleJd,
    enabled: wantSample,
    staleTime: Infinity,
  });
  if (wantSample && sample.data && !jdContent) {
    setWantSample(false);
    setJdTitle(sample.data.title);
    setJdContent(sample.data.content);
  }

  const ready = jdContent.trim().length > 0 && Boolean(sourceId);

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !start.isPending && onOpenChange(next)}
    >
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{initialContent ? "Tailor for this job" : "Tailor to a job"}</DialogTitle>
          <DialogDescription>
            {fork ? (
              <>
                Creates a <strong>new</strong> tailored copy for this job — “{sourceTitle}”
                stays unchanged.
              </>
            ) : (
              <>
                Tailors “{sourceTitle}” itself. Every change arrives as a suggestion you
                accept or reject, and version history can undo it.
              </>
            )}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          {resumeOptions && (
            <div>
              <label
                htmlFor="jd-resume"
                className="mb-1 block text-xs font-medium text-content-muted"
              >
                Start from
              </label>
              <select
                id="jd-resume"
                value={pickedId ?? ""}
                onChange={(e) => setPickedId(e.target.value)}
                className="w-full rounded-lg border border-line-soft bg-surface-1 px-3 py-2 text-sm outline-none focus:border-brand-text"
              >
                {resumeOptions.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.title}
                  </option>
                ))}
              </select>
            </div>
          )}
          <div>
            <label
              htmlFor="jd-title"
              className="mb-1 block text-xs font-medium text-content-muted"
            >
              Role and company
            </label>
            <input
              id="jd-title"
              value={jdTitle}
              onChange={(e) => setJdTitle(e.target.value)}
              placeholder="Senior Software Engineer at Cognizant"
              className="w-full rounded-lg border border-line-soft bg-surface-1 px-3 py-2 text-sm outline-none placeholder:text-content-muted focus:border-brand-text"
            />
            <p className="mt-1 text-[11px] text-content-muted">
              Used as the card subtitle in My Resumes.
            </p>
          </div>

          <div>
            <div className="mb-1 flex items-center justify-between">
              <label htmlFor="jd-body" className="text-xs font-medium text-content-muted">
                Job description
              </label>
              <button
                onClick={() => setWantSample(true)}
                className="text-[11px] font-medium text-brand-text hover:underline"
                type="button"
              >
                {sample.isFetching ? "Loading…" : "Use sample JD"}
              </button>
            </div>
            <textarea
              id="jd-body"
              value={jdContent}
              onChange={(e) => setJdContent(e.target.value)}
              rows={10}
              placeholder="Paste the full job description here…"
              className="w-full resize-y rounded-lg border border-line-soft bg-surface-1 px-3 py-2 text-sm leading-relaxed outline-none placeholder:text-content-muted focus:border-brand-text"
            />
          </div>

          {start.isError && (
            <p role="alert" className="text-sm text-reject-text">
              {(start.error as Error)?.message ?? "Could not start tailoring."}
            </p>
          )}

          {start.isPending && (
            <p className="flex items-center gap-2 rounded-lg border border-line-soft bg-surface-2 px-3 py-2 text-sm text-content-muted">
              <Loader2 className="size-4 shrink-0 animate-spin" aria-hidden />
              Running the JD analyst, writer and critic agents. On the free tier
              this can take a minute.
            </p>
          )}
        </div>

        <DialogFooter>
          <Button
            variant="outline"
            onClick={() => onOpenChange(false)}
            disabled={start.isPending}
          >
            Cancel
          </Button>
          <Button
            disabled={!ready || start.isPending}
            onClick={() =>
              start.mutate({
                resumeId: sourceId!,
                jd: { jd_title: jdTitle, jd_content: jdContent, fork },
              })
            }
          >
            {start.isPending ? (
              <Loader2 className="size-4 animate-spin" aria-hidden />
            ) : (
              <Sparkles className="size-4" aria-hidden />
            )}
            {fork ? "Create tailored copy" : "Tailor resume"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
