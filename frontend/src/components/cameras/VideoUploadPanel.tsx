"use client";

import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  DetectionResult,
  fetchDetectorStatus,
  fetchVideos,
  getApiBase,
  processVideo,
  runPipeline,
  fetchPipelineProgress,
  type PipelineProgress,
  TwinSnapshot,
  uploadVideo,
  VideoAsset,
} from "@/services/api";
import { getToken } from "@/services/auth";
import clsx from "clsx";
import { Notice, RiskBadge } from "@/components/console/ui";

const MAX_UPLOAD_BYTES = 500 * 1024 * 1024;

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024)?.toFixed(1)} KB`;
  return `${(n / (1024 * 1024))?.toFixed(1)} MB`;
}

type Phase = "idle" | "upload" | "analyze" | "detect" | "pipeline";

export function VideoUploadPanel({
  onTwinInvalidate,
  onDetectionReady,
}: {
  onTwinInvalidate?: (hint?: TwinSnapshot | null) => void | Promise<void>;
  onDetectionReady?: (info: {
    videoId: string;
    annotatedUrl: string;
    previewUrl?: string | null;
    maxCount?: number | null;
    uniqueTracks?: number | null;
    filename?: string | null;
  }) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [videos, setVideos] = useState<VideoAsset[]>([]);
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [message, setMessage] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [engine, setEngine] = useState<string>("");
  const [detectorWarning, setDetectorWarning] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<DetectionResult | null>(null);
  const [progressPulse, setProgressPulse] = useState(0);
  const [visibleArea, setVisibleArea] = useState<string>("");
  const areaNum = Number(visibleArea);
  const visibleAreaM2 = Number.isFinite(areaNum) && areaNum > 0 ? areaNum : undefined;

  const refresh = useCallback(async () => {
    try {
      const [rows, det] = await Promise.all([fetchVideos(), fetchDetectorStatus()]);
      setVideos(rows);
      setEngine(`${det.backend}/${det.engine}`);
      setDetectorWarning(det.warning || null);
    } catch (e) {
      if (e instanceof ApiError) setError(e.message);
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 8000);
    return () => clearInterval(id);
  }, [refresh]);

  const [live, setLive] = useState<PipelineProgress | null>(null);
  useEffect(() => {
    if (!busy) {
      setProgressPulse(0);
      setLive(null);
      return;
    }
    const id = window.setInterval(() => setProgressPulse((p) => (p + 8) % 100), 280);
    let stop = false;
    const poll = async () => {
      try {
        const p = await fetchPipelineProgress();
        if (!stop) setLive(p.active ? p : null);
      } catch {
        /* progress is a nice-to-have; the analysis itself reports errors */
      }
    };
    poll();
    const pid = window.setInterval(poll, 1000);
    return () => {
      stop = true;
      window.clearInterval(id);
      window.clearInterval(pid);
    };
  }, [busy]);
  const livePercent = live?.percent ?? null;
  const fmtSecs = (s: number) => (s >= 60 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${Math.max(1, Math.round(s))} s`);

  const onAnalyzeCctv = async () => {
    if (!file) {
      setError("Choose a CCTV video file first");
      return;
    }
    if (file.size <= 0) {
      setError("Selected file is empty");
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setError(`File too large (max ${formatBytes(MAX_UPLOAD_BYTES)})`);
      return;
    }
    setBusy(true);
    setPhase("analyze");
    setError(null);
    setWarning(null);
    try {
      setMessage(`Uploading ${file.name}…`);
      const saved = await uploadVideo(file, "control-room CCTV ingest");
      setFile(null);
      await refresh();
      setPhase("pipeline");
      setMessage("Analyzing full clip: detect → track → zones → DCRS → recommendations…");
      const result = await runPipeline({
        video_id: saved.id,
        use_latest_upload: false,
        include_twin: true,
        visible_area_m2: visibleAreaM2,
      });
      setLastResult(result);
      if (result.annotated_url && result.video?.id) {
        onDetectionReady?.({
          videoId: result.video.id,
          annotatedUrl: result.annotated_url,
          previewUrl: result.preview_url,
          maxCount: result.summary?.max_count,
          uniqueTracks: result.summary?.unique_tracks,
          filename: result.video.original_filename,
        });
      }
      if (result.warning || result.empty_detections) {
        setWarning(result.warning || "No people detected in sampled frames.");
      }
      const stageNames = (result.stages || []).map((s) => String(s.name)).join(" → ");
      setMessage(
        `Ready in ${result.elapsed_ms}ms · peak ${result.peak_zone}:${result.peak_band} ` +
          `DCRS=${result.peak_dcrs?.toFixed?.(0) ?? result.peak_dcrs} · alerts=${result.alerts?.length ?? 0}` +
          (result.annotated_url ? " · annotated video ready" : "") +
          ` · ${stageNames}`,
      );
      await refresh();
      await onTwinInvalidate?.(result.twin || null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "CCTV analysis failed");
      setMessage(null);
    } finally {
      setBusy(false);
      setPhase("idle");
    }
  };

  const onProcess = async (id: string) => {
    setBusy(true);
    setPhase("detect");
    setError(null);
    setWarning(null);
    setMessage("Detecting people · tracking · zone analytics · DCRS…");
    try {
      const result = await processVideo(id);
      setLastResult(result);
      if (result.annotated_url && result.video?.id) {
        onDetectionReady?.({
          videoId: result.video.id,
          annotatedUrl: result.annotated_url,
          previewUrl: result.preview_url,
          maxCount: result.summary?.max_count,
          uniqueTracks: result.summary?.unique_tracks,
          filename: result.video.original_filename,
        });
      }
      if (result.warning || result.empty_detections) {
        setWarning(result.warning || "No people detected in sampled frames.");
      }
      const zones = result.zone_summary || result.summary.zone_summary || {};
      const zoneTxt = Object.entries(zones)
        .map(([code, z]) => `${code}:${z.latest_count}`)
        .join(" ");
      const peak =
        result.peak_zone && result.peak_band
          ? ` · peak ${result.peak_zone}:${result.peak_band} DCRS=${result.peak_dcrs?.toFixed?.(0) ?? result.peak_dcrs}`
          : "";
      setMessage(
        `Done (${result.backend}/${result.engine}` +
          `${result.tracker ? "+" + result.tracker : ""}) · tracks=${result.summary.unique_tracks ?? "-"} · max=${result.summary.max_count} · zones[${zoneTxt}]${peak}`,
      );
      await refresh();
      await onTwinInvalidate?.(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Detection failed");
      setMessage(null);
    } finally {
      setBusy(false);
      setPhase("idle");
    }
  };

  const onOneClickPipeline = async (sampleFilename?: string) => {
    setBusy(true);
    setPhase("pipeline");
    setError(null);
    setWarning(null);
    // If user picked a local file, upload it first so pipeline uses *that* clip
    let uploadedId: string | undefined;
    try {
      if (!sampleFilename && file) {
        setMessage(`Uploading ${file.name} then running detection pipeline…`);
        const saved = await uploadVideo(file);
        uploadedId = saved.id;
        setFile(null);
        await refresh();
      }
      setMessage(
        sampleFilename
          ? `Pipeline on sample ${sampleFilename}${sampleFilename.includes("pexels") ? " (the first click downloads it from Pexels, 12 to 29 MB)" : ""}…`
          : uploadedId
            ? "Detecting people (boxes + IDs) → analytics → DCRS → twin…"
            : "Pipeline: resolve → detect → analytics → DCRS → explain → recommend → twin…",
      );
      const result = await runPipeline(
        sampleFilename
          ? {
              sample_filename: sampleFilename,
              use_latest_upload: false,
              include_twin: true,
            }
          : uploadedId
            ? {
                video_id: uploadedId,
                use_latest_upload: false,
                include_twin: true,
                visible_area_m2: visibleAreaM2,
              }
            : {
                use_latest_upload: videos.length > 0,
                include_twin: true,
                visible_area_m2: visibleAreaM2,
              },
      );
      setLastResult(result);
      if (result.annotated_url && result.video?.id) {
        onDetectionReady?.({
          videoId: result.video.id,
          annotatedUrl: result.annotated_url,
          previewUrl: result.preview_url,
          maxCount: result.summary?.max_count,
          uniqueTracks: result.summary?.unique_tracks,
          filename: result.video.original_filename,
        });
      }
      if (result.warning || result.empty_detections) {
        setWarning(result.warning || "No people detected in sampled frames.");
      }
      const stageNames = (result.stages || []).map((s) => String(s.name)).join(" → ");
      setMessage(
        `Pipeline OK in ${result.elapsed_ms}ms · peak ${result.peak_zone}:${result.peak_band} ` +
          `DCRS=${result.peak_dcrs?.toFixed?.(0) ?? result.peak_dcrs} · alerts=${result.alerts?.length ?? 0}` +
          (result.annotated_url ? " · annotated video ready" : "") +
          ` · ${stageNames}`,
      );
      await refresh();
      await onTwinInvalidate?.(result.twin || null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Pipeline failed");
      setMessage(null);
    } finally {
      setBusy(false);
      setPhase("idle");
    }
  };

  const phaseLabel =
    phase === "upload"
      ? "Uploading"
      : phase === "analyze"
        ? "Uploading & analyzing CCTV"
        : phase === "detect"
          ? "Processing video"
          : phase === "pipeline"
            ? "Running detection pipeline"
            : "";

  const [dragOver, setDragOver] = useState(false);
  const pick = (f: File | null) => {
          setError(null);
          setWarning(null);
          if (!f) {
            setFile(null);
            return;
          }
          const name = f.name.toLowerCase();
          const okExt = /\.(mp4|avi|mov|mkv|webm|mpeg|mpg|m4v|ts)$/i.test(name);
          if (!okExt && !f.type.startsWith("video/")) {
            setFile(null);
            setError("Unsupported file. Use MP4, MOV, AVI, MKV, or WEBM.");
            return;
          }
          if (f.size <= 0) {
            setFile(null);
            setError("Selected file is empty");
            return;
          }
          if (f.size > MAX_UPLOAD_BYTES) {
            setFile(null);
            setError(`File too large (max ${formatBytes(MAX_UPLOAD_BYTES)})`);
            return;
          }
          setFile(f);
          setMessage(`Selected ${f.name} (${formatBytes(f.size)}) — click Analyze CCTV`);
  };

  const zoneEntries = lastResult ? Object.entries(lastResult.zone_summary || lastResult.summary.zone_summary || {}) : [];
  const isDensity = lastResult?.backend === "density-map";

  return (
    <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
      <section className="panel xl:col-start-1">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3.5">
          <div>
            <h2 className="text-[15px] font-semibold text-ink"><span className="title-tick" aria-hidden />Analyse CCTV footage</h2>
            <p className="mt-0.5 text-xs text-mist">Detect people, measure each zone, then score risk and recommend actions.</p>
          </div>
          <span className="chip" title="Person detector currently loaded on the backend">
            Detector: <b className="font-mono text-ink">{engine || "checking…"}</b>
          </span>
        </div>

        <div className="space-y-5 p-5">
          {detectorWarning && <Notice tone="warning">{detectorWarning}</Notice>}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              if (!busy) setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragOver(false);
              if (!busy) pick(e.dataTransfer.files?.[0] || null);
            }}
            className={clsx(
              "flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors",
              dragOver ? "border-accent bg-accent-soft" : "border-line bg-soft/40",
            )}
          >
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-accent-soft text-accent">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12" />
              </svg>
            </div>
            <p className="text-sm font-semibold text-ink">Drag a CCTV clip here</p>
            <p className="mt-1 text-xs text-mist">MP4, MOV, AVI, MKV or WEBM, up to {formatBytes(MAX_UPLOAD_BYTES)}</p>
            <label className="btn-outline btn-sm mt-4 cursor-pointer">
              Browse files
              <input
                type="file"
                accept="video/*,.mp4,.avi,.mov,.mkv,.webm,.mpeg,.mpg,.m4v,.ts"
                disabled={busy}
                className="sr-only"
                onClick={(e) => {
                  (e.target as HTMLInputElement).value = "";
                }}
                onChange={(e) => pick(e.target.files?.[0] || null)}
              />
            </label>
            {file && (
              <p className="mt-4 rounded-full border border-accent/30 bg-accent-soft px-3 py-1 text-sm text-accent">
                Ready: <b>{file.name}</b> · {formatBytes(file.size)}
              </p>
            )}
          </div>

          <div>
            <label className="field-label" htmlFor="vu-area">
              Ground area the camera covers (m²) <span className="font-normal text-mist">optional</span>
            </label>
            <input
              id="vu-area"
              type="number"
              min={1}
              step="any"
              value={visibleArea}
              onChange={(e) => setVisibleArea(e.target.value)}
              placeholder="e.g. 120 for a 12 m × 10 m street. Leave empty to use the venue zone areas"
              className="field"
            />
            <p className="field-hint">A close-up camera sees only part of a zone. Entering the real area keeps people/m² accurate.</p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={onAnalyzeCctv} disabled={busy || !file} className="btn-primary">
              {phase === "analyze" || (phase === "pipeline" && !!file) ? (
                <>
                  <span className="spinner spinner-on-accent" aria-hidden /> Analysing…
                </>
              ) : (
                "Analyse video"
              )}
            </button>
            <button type="button" onClick={() => onOneClickPipeline()} disabled={busy} className="btn-outline">
              Re-run latest upload
            </button>
          </div>

          <div>
            <div className="mb-2 text-xs text-mist">Or try a bundled real sample clip (20 s, known answer):</div>
            <div className="flex flex-wrap gap-2">
              {(
                [
                  ["real_world_crowd.mp4", "Street CCTV, 3 to 8 people"],
                  ["calm_corridor.mp4", "Quiet corridor, 0 to 2 people"],
                  ["crowded_square.mp4", "Crowded square, about 20 people"],
                ] as const
              ).map(([fname, label]) => (
                <button key={fname} type="button" disabled={busy} onClick={() => onOneClickPipeline(fname)} className="btn-ghost btn-sm border border-line">
                  {label}
                </button>
              ))}
            </div>
            <div className="mb-2 mt-3 text-xs text-mist">
              Venue test clips (railway and stadium have official head counts; a Pexels clip not yet on this computer is downloaded on first click):
            </div>
            <div className="flex flex-wrap gap-2">
              {(
                [
                  ["test_mall_pexels14393753_720p.mp4", "Mall escalators (Pexels, count by hand)"],
                  ["test_railway_mot20-02.mp4", "Railway station, 21 to 35 visible (official)"],
                  ["test_temple_pexels39477760_1080p.mp4", "Temple courtyard (Pexels, count by hand)"],
                  ["test_stadium_mot20-03.mp4", "Stadium at night, 71 to 97 visible (official)"],
                  ["test_kumbh_pexels33998875_1080p.mp4", "Kumbh Mela bridge (Pexels, count by hand)"],
                ] as const
              ).map(([fname, label]) => (
                <button key={fname} type="button" disabled={busy} onClick={() => onOneClickPipeline(fname)} className="btn-ghost btn-sm border border-line">
                  {label}
                </button>
              ))}
            </div>
          </div>

          {busy && (
            <div className="rounded-lg border border-accent/30 bg-accent-soft px-4 py-3" role="status">
              <div className="mb-2 flex items-center gap-2 text-sm font-medium text-accent">
                <span className="spinner" aria-hidden /> {phaseLabel}… please wait
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-panel">
                <div
                  className="h-full rounded-full bg-accent transition-all duration-300"
                  style={{ width: `${livePercent != null ? Math.max(3, livePercent) : 20 + progressPulse * 0.7}%` }}
                />
              </div>
              {live && (
                <p className="mt-2 text-xs text-ink">
                  {live.stage ? live.stage.charAt(0).toUpperCase() + live.stage.slice(1) : "Working"}
                  {live.total ? ` · frame ${live.done} of ${live.total}` : ""}
                  {live.eta_s != null ? ` · about ${fmtSecs(live.eta_s)} left` : ""}
                  {live.elapsed_s != null ? ` · ${fmtSecs(live.elapsed_s)} so far` : ""}
                </p>
              )}
            </div>
          )}
          {message && !busy && <Notice tone="success">{message}</Notice>}
          {message && busy && <p className="text-xs text-mist">{message}</p>}
          {warning && <Notice tone="warning">{warning}</Notice>}
          {error && <Notice tone="error">{error}</Notice>}
        </div>
      </section>

      {lastResult && (
        <section className="panel overflow-hidden xl:col-start-1">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3.5">
            <div>
              <h2 className="text-[15px] font-semibold text-ink"><span className="title-tick" aria-hidden />Result of this analysis</h2>
              <p className="mt-0.5 text-xs text-mist">
                {isDensity ? "Very dense crowd: counted with a density map (estimate)" : "Counted with person detection and tracking"}
              </p>
            </div>
            {lastResult.peak_band && (
              <div className="flex items-center gap-2 text-sm text-mist">
                Peak: Zone <b className="text-ink">{lastResult.peak_zone}</b>
                <RiskBadge band={String(lastResult.peak_band)} score={Number(lastResult.peak_dcrs)} />
              </div>
            )}
          </div>

          {(lastResult.annotated_url || lastResult.preview_url) && (
            <div className="media-frame border-b border-line">
              {lastResult.annotated_url ? (
                <video
                  key={lastResult.annotated_url}
                  className="mx-auto max-h-[420px] w-full object-contain"
                  controls
                  autoPlay
                  muted
                  playsInline
                  poster={
                    lastResult.preview_url
                      ? `${getApiBase()}${lastResult.preview_url}?token=${encodeURIComponent(getToken() || "")}`
                      : undefined
                  }
                  src={`${getApiBase()}${lastResult.annotated_url}?token=${encodeURIComponent(getToken() || "")}`}
                />
              ) : (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={`${getApiBase()}${lastResult.preview_url}?token=${encodeURIComponent(getToken() || "")}`}
                  alt="Annotated detection preview"
                  className="mx-auto max-h-[420px] w-full object-contain"
                />
              )}
            </div>
          )}

          <div className="space-y-5 p-5">
            <div className="flex flex-wrap gap-2">
              <span className="chip">
                Peak in frame <b className="font-mono text-ink">{lastResult.summary?.max_count ?? "—"}</b>
              </span>
              <span className="chip">
                {isDensity ? "Estimated people" : "Tracked IDs"} <b className="font-mono text-ink">{lastResult.summary?.unique_tracks ?? "—"}</b>
              </span>
              <span className="chip">
                Engine <b className="font-mono text-ink">{lastResult.backend}/{lastResult.engine}</b>
              </span>
              {lastResult.count_confidence && (
                <span
                  className={`chip ${lastResult.count_confidence.startsWith("high") ? "!border-signal-green/40 !bg-tint-green !text-signal-green" : lastResult.count_confidence.startsWith("low") ? "!border-signal-red/40 !bg-tint-red !text-signal-red" : "!border-signal-yellow/40 !bg-tint-yellow !text-signal-yellow"}`}
                  title={lastResult.count_mode_reason || undefined}
                >
                  Count confidence: <b className="ml-1">{lastResult.count_confidence.split(":")[0]}</b>
                </span>
              )}
            </div>
            {lastResult.count_confidence && (
              <p className="text-xs text-mist">
                {lastResult.count_confidence.split(":").slice(1).join(":").trim()}
                {lastResult.count_mode_reason ? ` · Mode chosen because: ${lastResult.count_mode_reason}` : ""}
              </p>
            )}
            {lastResult.analysis_note && <p className="text-xs text-mist">{lastResult.analysis_note}</p>}

            {zoneEntries.length > 0 && (
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                {zoneEntries.map(([code, z]) => {
                  const risk = lastResult.risk_by_zone?.[code];
                  return (
                    <div key={code} className="rounded-lg border border-line bg-panel p-3">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-ink">Zone {code}</span>
                        {risk ? <RiskBadge band={String(risk.band)} score={Number(risk.dcrs)} size="sm" /> : <RiskBadge band="none" size="sm" />}
                      </div>
                      <div className="mt-2 font-display text-3xl font-semibold text-ink">{z.latest_count}</div>
                      <div className="text-xs text-mist">people (latest frame)</div>
                      <div className="mt-2 text-xs text-mist">
                        {Number(z.density ?? 0).toFixed(2)} /m² · {Number(z.mean_speed ?? 0).toFixed(2)} m/s
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            <details className="rounded-lg border border-line">
              <summary className="cursor-pointer px-4 py-2.5 text-sm font-medium text-ink">Count timeline ({(lastResult.timeline || []).length} sampled frames)</summary>
              <div className="max-h-48 overflow-auto border-t border-line px-4 py-2 font-mono text-xs text-mist">
                {(lastResult.timeline || []).slice(0, 60).map((p) => (
                  <div key={p.frame_index}>
                    t={p.time_sec?.toFixed(1)}s · {isDensity ? "people" : "in frame"}={p.count}
                    {p.zone_counts
                      ? ` · ${Object.entries(p.zone_counts)
                          .map(([k, v]) => `${k}:${v}`)
                          .join(" ")}`
                      : ""}
                  </div>
                ))}
                {!lastResult.timeline?.length && <div className="text-signal-orange">No timeline frames (empty or unreadable video).</div>}
              </div>
            </details>
          </div>
        </section>
      )}

      <section className="panel xl:col-start-2 xl:row-span-2 xl:row-start-1">
        <div className="border-b border-line px-5 py-3.5">
          <h2 className="text-[15px] font-semibold text-ink"><span className="title-tick" aria-hidden />Recent uploads</h2>
        </div>
        {!videos.length ? (
          <p className="px-5 py-6 text-sm text-mist">No videos uploaded yet.</p>
        ) : (
          <ul className="divide-y divide-line">
            {videos.slice(0, 8).map((v) => (
              <li key={v.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium text-ink">{v.original_filename}</div>
                  <div className="text-xs text-mist">
                    {formatBytes(v.size_bytes)} · {v.source} · <span className="text-ink">{v.status}</span>
                  </div>
                </div>
                <button type="button" onClick={() => onProcess(v.id)} disabled={busy} className="btn-outline btn-sm">
                  {busy && phase === "detect" ? "Processing…" : v.status === "failed" ? "Try again" : "Analyse again"}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
