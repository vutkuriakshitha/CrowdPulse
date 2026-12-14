"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { getToken, login } from "@/services/auth";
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
const FEATURES = [
  { n: "01", title: "Count people", text: "Detects and tracks every person in your CCTV clip, zone by zone." },
  { n: "02", title: "Explain the risk", text: "Scores each zone from 0 to 100 and shows which factors raised it." },
  { n: "03", title: "Decide what to do", text: "Recommends actions, logs every decision and lets you test what-if scenarios." },
];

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
          <h2 className={styles.showTitle}>
            See crowd risk building up, <span className="text-gradient">zone by zone.</span>
          </h2>
          <p className={styles.showLead}>
            CrowdPulse counts people in CCTV footage, measures density and movement in each zone, and explains every
            alert before you act on it.
          </p>
          <ol className={styles.features}>
            {FEATURES.map((f) => (
              <li key={f.n} className={styles.feature}>
                <span className={styles.featureNum}>{f.n}</span>
                <span>
                  <b>{f.title}</b>
                  <span>{f.text}</span>
                </span>
              </li>
            ))}
          </ol>
        </div>
      </section>
    </main>
  );
}
