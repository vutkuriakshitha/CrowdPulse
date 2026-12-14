"use client";

import { ReactNode, useState } from "react";
import { ApiError, generateReport, IncidentReportResult } from "@/services/api";
import { Empty, Notice, RiskBadge } from "@/components/console/ui";

type Props = {
  venueName?: string;
};

/** Minimal, safe Markdown view (headings, bullets, bold) rendered as React text — no raw HTML. */
function MarkdownView({ md }: { md: string }) {
  const inline = (t: string, key: number): ReactNode => {
    const parts = t.split(/(\*\*[^*]+\*\*)/g);
    return (
      <span key={key}>
        {parts.map((p, i) => (p.startsWith("**") && p.endsWith("**") ? <strong key={i}>{p.slice(2, -2)}</strong> : p))}
      </span>
    );
  };
  const out: ReactNode[] = [];
  let list: ReactNode[] = [];
  const flush = () => {
    if (list.length) out.push(<ul key={`ul-${out.length}`} className="my-2 list-disc space-y-1 pl-5">{list}</ul>);
    list = [];
  };
  md.split("\n").forEach((raw, i) => {
    const line = raw.trimEnd();
    if (/^\s*[-*] /.test(line)) {
      list.push(<li key={i}>{inline(line.replace(/^\s*[-*] /, ""), i)}</li>);
      return;
    }
    flush();
    if (line.startsWith("### ")) out.push(<h4 key={i} className="mt-4 text-sm font-semibold text-ink">{line.slice(4)}</h4>);
    else if (line.startsWith("## ")) out.push(<h3 key={i} className="mt-5 text-base font-semibold text-ink">{line.slice(3)}</h3>);
    else if (line.startsWith("# ")) out.push(<h2 key={i} className="text-xl font-semibold text-ink">{line.slice(2)}</h2>);
    else if (line.trim()) out.push(<p key={i} className="my-1.5">{inline(line, i)}</p>);
  });
  flush();
  return <div className="text-sm leading-relaxed text-ink">{out}</div>;
}

export function ReportPanel({ venueName }: Props) {
  const [report, setReport] = useState<IncidentReportResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const onGenerate = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await generateReport({
        use_live_twin: true,
        venue_name: venueName,
        event_name: venueName ? `${venueName} — After-Action Report` : undefined,
      });
      setReport(data);
    } catch (e) {
      setReport(null);
      setError(e instanceof ApiError ? e.message : "Report service unavailable.");
    } finally {
      setLoading(false);
    }
  };

  const onDownload = () => {
    if (!report?.markdown) return;
    const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
    const blob = new Blob([report.markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `crowdpulse-incident-report-${stamp}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const onCopy = async () => {
    if (!report?.markdown) return;
    try {
      await navigator.clipboard.writeText(report.markdown);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard blocked */
    }
  };

  const md = report?.markdown || "";
  const ctx = report?.context;

  return (
    <section className="panel">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3.5">
        <div>
          <h2 className="font-display text-[16px] font-semibold text-ink"><span className="title-tick" aria-hidden />After-action incident report</h2>
          <p className="mt-0.5 text-xs text-mist">Built from the live map, alert timeline and the decisions operators took</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={onCopy} disabled={!md} className="btn-outline btn-sm">
            {copied ? "Copied" : "Copy"}
          </button>
          <button type="button" onClick={onDownload} disabled={!md} className="btn-outline btn-sm">
            Download .md
          </button>
          <button type="button" onClick={onGenerate} disabled={loading} className="btn-primary btn-sm">
            {loading ? (
              <>
                <span className="spinner spinner-on-accent" aria-hidden /> Writing…
              </>
            ) : report ? (
              "Regenerate"
            ) : (
              "Generate report"
            )}
          </button>
        </div>
      </div>

      <div className="p-5">
        {error && (
          <div className="mb-4">
            <Notice tone="error">{error}</Notice>
          </div>
        )}

        {report && (
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <span className="chip">
              Written by <b className="text-ink">{report.source === "ollama" ? "local LLM (Ollama)" : "template"}</b>
            </span>
            {typeof ctx?.peak_dcrs === "number" && (
              <span className="chip">
                Peak {ctx.peak_zone ? `Zone ${ctx.peak_zone}` : ""} <RiskBadge band={ctx.peak_band} score={ctx.peak_dcrs} size="sm" />
              </span>
            )}
            {report.persisted && <span className="chip !border-signal-green/40 !bg-tint-green !text-signal-green">Saved</span>}
          </div>
        )}

        {md ? (
          <article className="mx-auto max-w-3xl rounded-xl border border-line bg-panel px-6 py-5">
            <MarkdownView md={md} />
          </article>
        ) : (
          <Empty title="No report yet">
            Generate a report to summarise peak risk, the alert timeline, accepted and dismissed actions, and lessons learned.
          </Empty>
        )}
      </div>
    </section>
  );
}
