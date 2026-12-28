import { useEffect, useState, type FormEvent } from "react";
import { pingHealth } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Button, Field, Input } from "../components/ui";

const DEMO_LOGINS = [
  { role: "Analyst", email: "analyst@returnguard.dev", password: "analyst-demo-pass" },
  { role: "Admin", email: "admin@returnguard.dev", password: "admin-demo-pass" },
] as const;

// How long the health check may take before we say the server is waking up.
const WAKE_NOTICE_AFTER_MS = 2500;

/** Free hosting stops the API when nobody uses it; the first request wakes it (~1 min). */
function useServerWaking(): boolean {
  const [waking, setWaking] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    let done = false;
    const timer = window.setTimeout(() => {
      if (!done) setWaking(true);
    }, WAKE_NOTICE_AFTER_MS);
    async function poll() {
      while (!controller.signal.aborted) {
        if (await pingHealth(controller.signal)) break;
        await new Promise((resolve) => window.setTimeout(resolve, 3000));
      }
      done = true;
      window.clearTimeout(timer);
      if (!controller.signal.aborted) setWaking(false);
    }
    void poll();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, []);
  return waking;
}

export function LoginPage() {
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const waking = useServerWaking();

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1fr_minmax(420px,40%)]">
      <aside className="hidden flex-col justify-between border-r border-line bg-surface p-10 lg:flex">
        <span className="flex items-center gap-2 font-semibold">
          <img src="/favicon.svg" alt="" width={20} height={20} />
          ReturnGuard
        </span>
        <div className="max-w-md">
          <p className="text-[22px] leading-snug font-semibold tracking-[-0.01em]">
            Every return request is scored from 0 to 100 before the refund goes out.
          </p>
          <p className="mt-3 text-muted">
            Scores above 70 are held here for an analyst. Your fraud and legit decisions become training labels
            for the next model.
          </p>
        </div>
        <dl className="grid max-w-md grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-[13px]">
          <dt className="num text-muted">0 to 40</dt>
          <dd>Low: instant refund</dd>
          <dt className="num text-muted">41 to 70</dt>
          <dd>Medium: refund after warehouse inspection</dd>
          <dt className="num text-muted">71 to 100</dt>
          <dd>High: held for review</dd>
        </dl>
      </aside>

      <div className="flex items-center justify-center p-6">
        <form
          onSubmit={onSubmit}
          className="w-full max-w-[390px] rounded-ui border border-line bg-surface p-6 shadow-lying"
          noValidate
        >
          <h1 className="text-[22px] font-semibold tracking-[-0.01em]">Log in</h1>
          <p className="mt-1 mb-6 text-[13px] text-muted">Analyst and admin accounts only.</p>
          {waking && (
            <p role="status" className="mb-4 rounded-ui border border-line bg-surface px-3 py-2 text-[13px] text-muted">
              Starting the server. The demo runs on free hosting that sleeps when idle, so the first visit can take
              up to a minute.
            </p>
          )}
          <div className="flex flex-col gap-4">
            <Field label="Email" htmlFor="email">
              <Input
                id="email"
                type="email"
                autoComplete="username"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </Field>
            <Field label="Password" htmlFor="password">
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
            {error && (
              <p role="alert" className="rounded-ui border border-high/30 bg-high-soft px-3 py-2 text-[13px] text-high">
                {error}
              </p>
            )}
            <Button type="submit" variant="primary" disabled={busy || !email || !password} className="h-9">
              {busy ? "Checking..." : "Log in"}
            </Button>
          </div>
          <div className="mt-6 text-xs leading-relaxed text-muted">
            <p>Demo accounts (synthetic data):</p>
            <ul className="mt-1 flex flex-col gap-1">
              {DEMO_LOGINS.map((demo) => (
                <li key={demo.email} className="flex items-center justify-between gap-2">
                  <span>
                    <span className="num">{demo.email}</span> / <span className="num">{demo.password}</span>
                  </span>
                  <button
                    type="button"
                    className="shrink-0 text-accent underline-offset-2 hover:underline"
                    onClick={() => {
                      setEmail(demo.email);
                      setPassword(demo.password);
                    }}
                  >
                    Use {demo.role.toLowerCase()}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </form>
      </div>
    </div>
  );
}
