import clsx from "clsx";
import { Icon } from "@/components/console/icons";

export type Step = { title: string; note: string; state: "done" | "current" | "waiting" };

/** Where the latest footage is on its way from upload to operator decision. */
export function PipelineSteps({ steps }: { steps: Step[] }) {
  return (
    <ol className="grid gap-4 sm:grid-cols-4 sm:gap-0">
      {steps.map((s, i) => (
        <li key={s.title} className="relative flex items-center gap-3 sm:flex-col sm:gap-2 sm:text-center">
          {i > 0 && (
            <span className={clsx("absolute right-1/2 top-[17px] hidden h-0.5 w-full sm:block", s.state === "waiting" ? "bg-line" : "bg-spark")} aria-hidden />
          )}
          <span
            className={clsx(
              "relative z-[1] flex h-9 w-9 shrink-0 items-center justify-center rounded-full border-2 font-display text-sm font-semibold transition-transform",
              s.state === "done" && "bg-brand border-transparent text-on-accent shadow-glow",
              s.state === "current" && "ring-pulse border-accent bg-panel text-accent",
              s.state === "waiting" && "border-line bg-panel text-mist",
            )}
          >
            {s.state === "done" ? <Icon name="check" size={16} /> : i + 1}
          </span>
          <span className="min-w-0">
            <span className="block text-sm font-semibold text-ink">{s.title}</span>
            <span className="block text-xs text-mist">{s.note}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}
