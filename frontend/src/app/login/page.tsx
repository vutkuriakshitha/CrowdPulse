"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { getToken, login } from "@/services/auth";
import { BAND_META, BandShape } from "@/components/console/ui";
import styles from "./login.module.css";

const stroke = { fill: "none", stroke: "currentColor", strokeWidth: 1.7, strokeLinecap: "round", strokeLinejoin: "round" } as const;

function Logo() {
  return (
    <span className={styles.logo} aria-hidden>
      <svg width="22" height="16" viewBox="0 0 48 34" fill="none">
        <path d="M2 19H9l4-11 6 22 6-27 6 28 5-19 3 7h7" stroke="currentColor" strokeWidth="3.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </span>
  );
}

function EyeIcon({ off }: { off: boolean }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden {...stroke}>
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
      <circle cx="12" cy="12" r="3" />
      {off && <path d="M4 4l16 16" />}
    </svg>
  );
}

/** Small preview of the product: a venue plan with the four labelled risk bands. */
function VenuePreview() {
  const zones = [
    { code: "A", name: "North concourse", band: "green" as const, score: 24, x: 0, y: 0, w: 56, h: 44 },
    { code: "B", name: "East stand", band: "yellow" as const, score: 47, x: 58, y: 0, w: 42, h: 44 },
    { code: "C", name: "South gate", band: "orange" as const, score: 68, x: 0, y: 46, w: 40, h: 54 },
    { code: "D", name: "West exit", band: "red" as const, score: 84, x: 42, y: 46, w: 58, h: 54 },
  ];
  return (
    <div className={styles.preview} aria-hidden>
      <div className={styles.previewHead}>
        <span>Live venue map</span>
        <span className={styles.previewLive}>
          <i /> Live
        </span>
      </div>
      <div className={styles.plan}>
        {zones.map((z) => {
          const m = BAND_META[z.band];
          return (
            <div
              key={z.code}
              className={styles.zone}
              style={{ left: `${z.x}%`, top: `${z.y}%`, width: `${z.w}%`, height: `${z.h}%`, background: m.tintHex, borderColor: m.hex }}
            >
              <div className={styles.zoneCard}>
                <div className={styles.zoneTop}>
                  <b>Zone {z.code}</b>
                  <span style={{ color: m.textHex }}>{z.score}</span>
                </div>
                <div className={styles.zoneBand} style={{ color: m.textHex }}>
                  <BandShape band={z.band} size={9} /> {m.label}
                </div>
              </div>
            </div>
          );
        })}
      </div>
      <p className={styles.previewNote}>Illustration only. Sign in to see your venue.</p>
    </div>
  );
}

export default function LoginPage() {
  const router = useRouter();
  const userRef = useRef<HTMLInputElement>(null);
  const passRef = useRef<HTMLInputElement>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);

  useEffect(() => {
    if (getToken()) router.replace("/");
  }, [router]);

  const userErr = submitted && !username.trim() ? "Enter your username" : null;
  const passErr = submitted && !password ? "Enter your password" : null;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setApiError(null);
    if (!username.trim()) return userRef.current?.focus();
    if (!password) return passRef.current?.focus();
    setLoading(true);
    try {
      await login(username.trim(), password);
      router.replace("/");
    } catch (err) {
      setApiError(err instanceof Error ? err.message : "Sign-in failed. Please try again.");
      setLoading(false);
    }
  };

  return (
    <main className={styles.page}>
      <section className={styles.formSide} aria-labelledby="login-title">
        <div className={styles.brand}>
          <Logo />
          <div>
            <div className={styles.brandName}>
              Crowd<span className="text-gradient">Pulse</span>
            </div>
            <div className={styles.brandSub}>Crowd safety control room</div>
          </div>
        </div>

        <div className={styles.formWrap}>
          <div className={`eyebrow ${styles.kicker}`}>Control room access</div>
          <h1 id="login-title" className={styles.title}>
            Welcome back
          </h1>
          <p className={styles.lead}>Use your control-room account to monitor crowd density and respond to risk alerts.</p>

          <form onSubmit={onSubmit} noValidate className={styles.form}>
            <div>
              <label htmlFor="cp-username" className="field-label">
                Username
              </label>
              <input
                ref={userRef}
                id="cp-username"
                name="username"
                type="text"
                autoComplete="username"
                autoFocus
                className={`field ${userErr ? styles.invalid : ""}`}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="e.g. tsp.operator"
                aria-invalid={!!userErr}
                aria-describedby={userErr ? "cp-username-err" : undefined}
                disabled={loading}
              />
              {userErr && (
                <p id="cp-username-err" className={styles.fieldErr}>
                  {userErr}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="cp-password" className="field-label">
                Password
              </label>
              <div className={styles.passWrap}>
                <input
                  ref={passRef}
                  id="cp-password"
                  name="password"
                  type={show ? "text" : "password"}
                  autoComplete="current-password"
                  className={`field ${styles.passInput} ${passErr ? styles.invalid : ""}`}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Your password"
                  aria-invalid={!!passErr}
                  aria-describedby={passErr ? "cp-password-err" : undefined}
                  disabled={loading}
                />
                <button
                  type="button"
                  className={styles.eye}
                  onClick={() => setShow((s) => !s)}
                  aria-label={show ? "Hide password" : "Show password"}
                  aria-pressed={show}
                >
                  <EyeIcon off={!show} />
                </button>
              </div>
              {passErr && (
                <p id="cp-password-err" className={styles.fieldErr}>
                  {passErr}
                </p>
              )}
            </div>

            <div aria-live="polite">{apiError && <p className={styles.apiErr}>{apiError}</p>}</div>

            <button type="submit" className={`btn-primary ${styles.submit}`} disabled={loading}>
              {loading ? (
                <>
                  <span className="spinner spinner-on-accent" aria-hidden /> Signing in…
                </>
              ) : (
                "Sign in"
              )}
            </button>
          </form>

          <p className={styles.note}>Access is role-based: operators review alerts, administrators also manage video ingest.</p>
        </div>

        <footer className={styles.footer}>CrowdPulse · AI crowd density and stampede-risk early warning</footer>
      </section>

      <section className={styles.showcase} aria-label="About CrowdPulse">
        <span className={`${styles.blob} ${styles.blobA} float-slow`} aria-hidden />
        <span className={`${styles.blob} ${styles.blobB} float-slow`} aria-hidden />
        <div className={styles.showcaseInner}>
          <div className={styles.pills}>
            <span>People counting</span>
            <span>Explainable risk</span>
            <span>What-if planning</span>
          </div>
          <h2 className={styles.showTitle}>
            See crowd risk building up, <span className="text-gradient">zone by zone.</span>
          </h2>
          <p className={styles.showLead}>
            CrowdPulse counts people in CCTV footage, measures density and movement in each zone, and explains every
            alert before you act on it.
          </p>
          <VenuePreview />
          <ul className={styles.bands}>
            {(["green", "yellow", "orange", "red"] as const).map((b) => (
              <li key={b} style={{ color: BAND_META[b].textHex }}>
                <BandShape band={b} size={10} />
                <span>
                  <b>{BAND_META[b].label}</b> {BAND_META[b].range}
                </span>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </main>
  );
}
