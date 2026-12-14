"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { getToken, login } from "@/services/auth";
import { BACKDROPS, BackdropKind, LoginBackdrop } from "@/components/login/Backdrops";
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

  // Background animation; ?anim=crowd|aurora|radar|waves previews the others.
  const [anim, setAnim] = useState<BackdropKind>("crowd");
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("anim") as BackdropKind | null;
    if (q && BACKDROPS.includes(q)) setAnim(q);
  }, []);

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
      <LoginBackdrop key={anim} kind={anim} className={styles.field} />
      <div className={styles.wash} aria-hidden />

      <header className={styles.top}>
        <div className={styles.brand}>
          <Logo />
          <div className={styles.brandName}>
            Crowd<span className="text-gradient">Pulse</span>
          </div>
        </div>
        <span className={styles.topNote}>Crowd safety control room</span>
      </header>

      <section className={styles.hero} aria-label="About CrowdPulse">
        <p className={styles.kickerBig}>
          <span className={styles.kickerDot} aria-hidden /> AI crowd safety · built for huge gatherings
        </p>
        <h2 className={styles.giant}>
          <span className={styles.line1}>Every crowd</span>
          <span className={styles.line2}>
            has a <span className={styles.pulseWord}>pulse.</span>
          </span>
        </h2>
        <svg className={styles.ekg} viewBox="0 0 1200 120" preserveAspectRatio="none" aria-hidden>
          <defs>
            <linearGradient id="ekg-g" x1="0" x2="1">
              <stop offset="0" style={{ stopColor: "rgb(var(--c-accent-3))", stopOpacity: 0 }} />
              <stop offset="0.25" style={{ stopColor: "rgb(var(--c-accent))" }} />
              <stop offset="0.7" style={{ stopColor: "rgb(var(--c-accent-2))" }} />
              <stop offset="1" style={{ stopColor: "rgb(var(--c-accent-4))", stopOpacity: 0 }} />
            </linearGradient>
          </defs>
          <path
            className={styles.ekgPath}
            d="M0 70 H360 l22 -40 30 84 36 -110 34 112 24 -66 18 20 H760 l14 -22 20 44 22 -50 18 28 H1200"
          />
        </svg>
        <p className={styles.heroLead}>
          Watch it, read it, act on it. CrowdPulse counts people in CCTV footage, explains every rise in risk zone by zone,
          and tells your team what to do next.
        </p>
      </section>

      <section className={styles.cardWrap} aria-labelledby="login-title">
        <div className={styles.card}>
          <div className={`eyebrow ${styles.kicker}`}>Control room access</div>
          <h1 id="login-title" className={styles.title}>
            Welcome back
          </h1>
          <p className={styles.lead}>Sign in to monitor crowd density and respond to risk alerts.</p>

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

          <p className={styles.note}>Operators review alerts. Administrators also manage video ingest.</p>
        </div>
      </section>

      <div className={styles.ticker} aria-hidden>
        <div className={styles.tickerTrack}>
          {[0, 1].map((k) => (
            <span key={k}>
              People counting <i>✦</i> Explainable risk <i>✦</i> Live venue map <i>✦</i> Decision queue <i>✦</i> What-if
              simulation <i>✦</i> Incident reports <i>✦</i>{" "}
            </span>
          ))}
        </div>
      </div>
    </main>
  );
}
