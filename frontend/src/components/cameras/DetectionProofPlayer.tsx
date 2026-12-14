"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { getApiBase } from "@/services/api";
import { getToken } from "@/services/auth";
import { Empty } from "@/components/console/ui";

type Props = {
  videoId?: string | null;
  annotatedUrl?: string | null;
  previewUrl?: string | null;
  maxCount?: number | null;
  uniqueTracks?: number | null;
  filename?: string | null;
  tall?: boolean;
};

/** Annotated CCTV evidence: numbered person boxes, or a density heatmap for very dense crowds. */
export function DetectionProofPlayer({ annotatedUrl, previewUrl, maxCount, uniqueTracks, filename, tall = false }: Props) {
  const token = typeof window !== "undefined" ? getToken() : null;
  const [failed, setFailed] = useState(false);

  const withAuth = (url: string | null | undefined) => {
    if (!url || !token) return null;
    const base = url.startsWith("http") ? url : `${getApiBase()}${url}`;
    const join = base.includes("?") ? "&" : "?";
    return `${base}${join}token=${encodeURIComponent(token)}&v=h264`;
  };

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const annSrc = useMemo(() => withAuth(annotatedUrl || null), [annotatedUrl, token]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const posterSrc = useMemo(() => withAuth(previewUrl || null), [previewUrl, token]);

  useEffect(() => setFailed(false), [annSrc]);

  if (!annSrc && !posterSrc) {
    return (
      <section className="panel">
        <div className="border-b border-line px-5 py-3.5">
          <h2 className="font-display text-[16px] font-semibold text-ink"><span className="title-tick" aria-hidden />Detection evidence</h2>
        </div>
        <Empty title="No analysed footage yet" action={<Link href="/upload" className="btn-primary">Upload a video</Link>}>
          After a clip is analysed, the annotated video (a numbered box on each person, or a density heatmap for very
          dense crowds) appears here.
        </Empty>
      </section>
    );
  }

  const playable = !!annSrc && !failed;
  const mediaCls = `mx-auto w-full object-contain ${tall ? "max-h-[72vh]" : "max-h-[460px]"}`;

  return (
    <section className="panel overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3.5">
        <div className="min-w-0">
          <h2 className="font-display text-[16px] font-semibold text-ink"><span className="title-tick" aria-hidden />Detection evidence</h2>
          <p className="mt-0.5 truncate text-xs text-mist">{filename || "CCTV clip"}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="chip">
            Peak <b className="font-mono text-ink">{maxCount != null ? maxCount.toLocaleString() : "—"}</b> people in frame
          </span>
          {uniqueTracks != null && (
            <span className="chip">
              <b className="font-mono text-ink">{uniqueTracks.toLocaleString()}</b> tracked IDs
            </span>
          )}
        </div>
      </div>

      <div className="media-frame">
        {playable ? (
          <video
            key={annSrc}
            className={mediaCls}
            controls
            autoPlay
            muted
            loop
            playsInline
            preload="auto"
            poster={posterSrc || undefined}
            src={annSrc}
            onError={() => setFailed(true)}
          >
            <source src={annSrc} type="video/mp4" />
          </video>
        ) : (
          posterSrc && (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={posterSrc} alt="Annotated frame from the analysed clip" className={mediaCls} />
          )
        )}
      </div>

      {failed && (
        <p className="border-t border-line bg-tint-orange px-5 py-2 text-xs text-signal-orange">
          This browser could not play the clip, so the saved still frame is shown instead.
        </p>
      )}
    </section>
  );
}
