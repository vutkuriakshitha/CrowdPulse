/** Plain-language names for the risk-score factors (keys match backend/app/ai/xai/attributor.py). */
export const FEATURE_LABELS: Record<string, string> = {
  density_norm: "Crowd density vs safe capacity",
  speed_drop: "Walking speed drop",
  opposing_flow: "Mixed / opposing movement",
  group_cohesion: "Dense group formation",
  abnormal_motion: "Abnormal motion",
  exit_pressure: "Exit queue pressure",
  weather_factor: "Weather impact",
  time_prior: "Event-phase prior",
  historical_hotspot: "Historical hotspot",
  emergency_flag: "Active emergency",
  forecast_surge: "Predicted surge (next 10 min)",
};

export function featureLabel(key: string, fallback?: string): string {
  return fallback || FEATURE_LABELS[key] || key.replace(/_/g, " ");
}
