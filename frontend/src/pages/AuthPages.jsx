// Sign in, register, confirm the email address and choose a new password. Every field has a visible label (placeholders are examples only), errors are announced,
// and the claims on the page are only things CamTrack does today.
import React, { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Bell, Camera, ShieldCheck } from "lucide-react";
import { api, clearTokens, setTokens } from "../api.js";
import { useLang } from "../i18n/index.jsx";

function Field({ id, label, hint, ...props }) {
  return (
    <div>
      <label htmlFor={id} className="field-label">{label}</label>
      <input id={id} className="input" {...props} />
      {hint && <p className="mt-1 text-sm text-ink-muted">{hint}</p>}
    </div>
  );
}

function FormError({ children }) {
  if (!children) return null;
  return <p role="alert" className="rounded-control bg-danger-soft px-3 py-2 text-sm font-medium text-danger">{children}</p>;
}

function Notice({ children }) {
  return <p role="status" className="rounded-control bg-brand-soft px-3 py-2 text-sm font-medium text-ink">{children}</p>;
}

const link = "font-semibold text-brand hover:underline";

// The server's reasons in the person's language; its own English text for anything not listed
const REASONS = ["CODE_EXPIRED", "CODE_WRONG", "CODE_TOO_MANY", "WAIT", "EMAIL_NOT_SENT", "EMAIL_INVALID", "EMAIL_TAKEN", "PASSWORD_INVALID"];
const reason = (t, e) => (REASONS.includes(e.reasonCode) ? t(`auth.err.${e.reasonCode}`) : e.message);

// After signing in: nothing of an earlier login may stay on screen, and the first page already knows who this is.
function useSignedIn() {
  const queryClient = useQueryClient();
  const nav = useNavigate();
  return ({ access_token, refresh_token, ...me }) => {
    setTokens(access_token, refresh_token);
    queryClient.clear();
    queryClient.setQueryData(["me"], me);
    nav("/");
  };
}

const POINTS = [
  { icon: Camera, key: "auth.p1" },
  { icon: Bell, key: "auth.p2" },
  { icon: ShieldCheck, key: "auth.p3" },
];

export function LoginPage() {
  const signedIn = useSignedIn();
  const ended = useLocation().state?.ended;
  const { t } = useLang();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);
  const [mfaToken, setMfaToken] = useState(""); // Phase 12: password accepted, waiting for the authenticator code
  const [code, setCode] = useState("");

  async function handleSubmit(e) {
    e.preventDefault();
    setErr("");
    setLoading(true);
    try {
      const res = mfaToken
        ? await api.mfaVerify({ mfa_token: mfaToken, otp_code: code.trim() })
        : await api.login({ email, password });
      if (res.mfa_required) {
        setMfaToken(res.mfa_token);
        setPassword("");
        return;
      }
      signedIn(res);
    } catch (e2) {
      setErr(e2.message);
      if (["MFA_TOO_MANY", "MFA_TOKEN_INVALID"].includes(e2.reasonCode)) { setMfaToken(""); setCode(""); }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="grid items-start gap-8 lg:grid-cols-2 lg:gap-12">
      <div className="order-2 space-y-5 lg:order-1 lg:pt-6">
        <h1 className="text-3xl font-bold leading-tight sm:text-4xl">{t("auth.headline")}</h1>
        <p className="max-w-xl text-ink-soft">{t("auth.lede")}</p>
        <ul className="space-y-3">
          {POINTS.map((p) => (
            <li key={p.key} className="flex gap-3">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-control bg-brand-soft text-brand">
                <p.icon aria-hidden="true" size={18} />
              </span>
              <span className="text-ink-soft">{t(p.key)}</span>
            </li>
          ))}
        </ul>
      </div>

      <form onSubmit={handleSubmit} className="card card-pad order-1 space-y-4 lg:order-2" aria-labelledby="login-h">
        <div>
          <h2 id="login-h" className="text-2xl font-bold">{t("auth.signIn")}</h2>
          <p className="mt-1 text-sm text-ink-muted">{t("auth.signInHelp")}</p>
        </div>
        {ended && !err && !mfaToken && <Notice>{t("auth.ended")}</Notice>}
        {mfaToken ? (
          <Field id="login-otp" name="otp" label={t("auth.mfaCode")} hint={t("auth.mfaHelp")} inputMode="numeric"
            autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={code} autoFocus
            onChange={(e) => setCode(e.target.value.replace(/[^0-9]/g, ""))} required />
        ) : (
          <>
            <Field id="login-email" name="email" spellCheck={false} label={t("auth.email")} type="email" autoComplete="email" value={email}
              onChange={(e) => setEmail(e.target.value)} required />
            <Field id="login-password" name="password" label={t("auth.password")} type="password" autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} required />
            <p className="text-sm"><Link to="/forgot-password" className={link}>{t("auth.forgot")}</Link></p>
          </>
        )}
        {import.meta.env.DEV && (
          <p className="rounded-control bg-canvas px-3 py-2 text-sm text-ink-soft">
            Local development only: run <code className="font-semibold">python -m backend.seed</code> to create a demo login.
          </p>
        )}
        <FormError>{err}</FormError>
        <button type="submit" disabled={loading} className="btn btn-primary w-full">
          {loading ? t("auth.signingIn") : mfaToken ? t("auth.mfaVerify") : t("auth.signIn")}
        </button>
        {mfaToken && (
          <button type="button" className="btn btn-ghost w-full" onClick={() => { setMfaToken(""); setCode(""); setErr(""); }}>
            {t("auth.mfaBack")}
          </button>
        )}
        <p className="text-center text-sm text-ink-muted">
          {t("auth.newShop")} <Link to="/register" className={link}>{t("auth.register")}</Link>
          {" · "}
          <Link to="/pricing" className={link}>{t("auth.plans")}</Link>
        </p>
      </form>
    </div>
  );
}

export function RegisterPage() {
  const signedIn = useSignedIn();
  const { t, lang } = useLang();
  const [orgName, setOrgName] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [businessType, setBusinessType] = useState("retail");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setErr("");
    setLoading(true);
    try {
      const res = await api.register({ organization_name: orgName, name, email, password, business_type: businessType, lang });
      signedIn(res);
    } catch (e2) {
      setErr(reason(t, e2));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <form onSubmit={handleSubmit} className="card card-pad space-y-4" aria-labelledby="reg-h">
        <div>
          <h1 id="reg-h" className="text-2xl font-bold">{t("auth.registerTitle")}</h1>
          <p className="mt-1 text-sm text-ink-muted">{t("auth.registerHelp")}</p>
        </div>
        <Field id="reg-org" name="organization" label={t("auth.shopName")} placeholder="Business / Organization Name" autoComplete="organization"
          value={orgName} onChange={(e) => setOrgName(e.target.value)} required />
        <div>
          <label htmlFor="reg-type" className="field-label">{t("auth.businessType")}</label>
          <select id="reg-type" value={businessType} onChange={(e) => setBusinessType(e.target.value)} className="input">
            <option value="retail">Retail / Pharmacy / Jewellery</option>
            <option value="restaurant">Restaurant / Cafe / Kitchen</option>
            <option value="factory">Factory / Workshop</option>
            <option value="warehouse">Warehouse / Godown</option>
            <option value="clinic">Clinic / Hospital</option>
          </select>
        </div>
        <Field id="reg-name" name="name" label={t("auth.yourName")} placeholder="Your Full Name (Owner)" autoComplete="name"
          value={name} onChange={(e) => setName(e.target.value)} required />
        <Field id="reg-email" name="email" spellCheck={false} label={t("auth.email")} type="email" placeholder="Email" autoComplete="email"
          value={email} onChange={(e) => setEmail(e.target.value)} required />
        <Field id="reg-password" name="password" label={t("auth.password")} type="password" placeholder="Password (min 6 chars)" autoComplete="new-password"
          hint={t("auth.passwordHint")} value={password} onChange={(e) => setPassword(e.target.value)} required minLength={6} />
        <FormError>{err}</FormError>
        <button type="submit" disabled={loading} className="btn btn-primary w-full">
          {loading ? t("auth.creating") : t("auth.create")}
        </button>
        <p className="text-center text-sm text-ink-muted">
          {t("auth.already")} <Link to="/login" className={link}>{t("auth.signIn")}</Link>
        </p>
      </form>
    </div>
  );
}

// Shown in place of every page until a new owner types the code from the email (RequireAuth in App.jsx).
export function ConfirmEmailPage({ email, sent }) {
  const { t, lang } = useLang();
  const queryClient = useQueryClient();
  const [failed, setFailed] = useState(sent === false); // the email at sign-up did not go out
  const [code, setCode] = useState("");
  const [address, setAddress] = useState(null); // text while the person corrects the address
  const [err, setErr] = useState("");
  const [resent, setResent] = useState(false);
  const [busy, setBusy] = useState("");
  const [wait, setWait] = useState(0);

  useEffect(() => {
    if (wait <= 0) return undefined;
    const timer = setTimeout(() => setWait(wait - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["me"] });

  async function confirm(e) {
    e.preventDefault();
    setErr("");
    setResent(false);
    setBusy("confirm");
    try {
      await api.confirmEmail(code);
      await refresh();
    } catch (e2) {
      setErr(reason(t, e2));
      setCode("");
    } finally {
      setBusy("");
    }
  }

  async function send(e) {
    e.preventDefault();
    setErr("");
    setResent(false);
    setBusy("send");
    try {
      const res = await api.sendConfirmEmail({ lang, ...(address === null ? {} : { email: address }) });
      if (!res.confirmed) {
        setFailed(false);
        setResent(true);
        setWait(60);
        setCode("");
      }
      setAddress(null);
    } catch (e2) {
      setErr(reason(t, e2));
      if (e2.reasonCode === "WAIT") setWait(e2.waitSeconds);
      if (e2.reasonCode === "EMAIL_NOT_SENT") { setFailed(true); setAddress(null); }
    } finally {
      await refresh(); // the address may have changed, or it was confirmed on another device
      setBusy("");
    }
  }

  const sendLabel = busy === "send" ? t("auth.sending") : wait > 0 ? t("auth.resendWait", { n: wait }) : null;
  return (
    <div className="card card-pad mx-auto max-w-md space-y-4">
      <h1 className="text-2xl font-bold">{t("auth.confirmTitle")}</h1>
      {resent ? <Notice>{t("auth.resent", { email })}</Notice>
        : <p className="break-words text-ink-soft">{t(failed ? "auth.confirmNotSent" : "auth.confirmSent", { email })}</p>}
      {address === null ? (
        <>
          <form onSubmit={confirm} className="space-y-4">
            <Field id="confirm-code" name="code" label={t("auth.confirmCode")} hint={t("auth.confirmSpam")} inputMode="numeric"
              autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={code}
              onChange={(e) => setCode(e.target.value.replace(/[^0-9]/g, ""))} required />
            <FormError>{err}</FormError>
            <button type="submit" disabled={Boolean(busy)} className="btn btn-primary w-full">
              {busy === "confirm" ? t("auth.confirming") : t("auth.confirm")}
            </button>
          </form>
          <button type="button" className="btn btn-secondary w-full" disabled={Boolean(busy) || wait > 0} onClick={send}>
            {sendLabel || t("auth.resend")}
          </button>
          <button type="button" className="btn btn-ghost w-full" onClick={() => { setErr(""); setResent(false); setAddress(email); }}>
            {t("auth.wrongAddress")}
          </button>
        </>
      ) : (
        <form onSubmit={send} className="space-y-4">
          <Field id="confirm-address" name="email" label={t("auth.newAddress")} type="email" autoComplete="email" spellCheck={false}
            value={address} onChange={(e) => setAddress(e.target.value)} autoFocus required />
          <FormError>{err}</FormError>
          <button type="submit" disabled={Boolean(busy) || wait > 0} className="btn btn-primary w-full">{sendLabel || t("auth.sendThere")}</button>
          <button type="button" className="btn btn-ghost w-full" onClick={() => { setErr(""); setAddress(null); }}>{t("auth.cancel")}</button>
        </form>
      )}
    </div>
  );
}

export function ForgotPasswordPage() {
  const { t, lang } = useLang();
  const { data } = useQuery({ queryKey: ["auth-options"], queryFn: api.authOptions });
  const [email, setEmail] = useState("");
  const [sentTo, setSentTo] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      await api.forgotPassword({ email, lang });
      setSentTo(email);
    } catch (e2) {
      setErr(reason(t, e2));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card card-pad mx-auto max-w-md space-y-4">
      <h1 className="text-2xl font-bold">{t("auth.forgotTitle")}</h1>
      {data?.email === false ? <Notice>{t("auth.forgotNoEmail")}</Notice>
        : sentTo ? <Notice>{t("auth.forgotSent", { email: sentTo })}</Notice> : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <p className="text-ink-soft">{t("auth.forgotHelp")}</p>
            <Field id="forgot-email" name="email" label={t("auth.email")} type="email" autoComplete="email" spellCheck={false}
              value={email} onChange={(e) => setEmail(e.target.value)} required />
            <FormError>{err}</FormError>
            <button type="submit" disabled={busy} className="btn btn-primary w-full">{busy ? t("auth.sending") : t("auth.sendLink")}</button>
          </form>
        )}
      <p className="text-center text-sm"><Link to="/login" className={link}>{t("auth.backToSignIn")}</Link></p>
    </div>
  );
}

export function ResetPasswordPage() {
  const { t, lang } = useLang();
  const nav = useNavigate();
  const { hash } = useLocation();
  const [token, setToken] = useState(() => hash.slice(1));
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [state, setState] = useState("ask"); // ask | done | gone

  // Keep the secret out of the address bar and the browser history
  useEffect(() => {
    if (!hash) return;
    setToken(hash.slice(1));
    setState("ask");
    nav("/reset-password", { replace: true });
  }, [hash, nav]);

  async function handleSubmit(e) {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      await api.resetPassword({ token, password, lang });
      clearTokens(); // this browser's own sign-in ended too
      setState("done");
    } catch (e2) {
      if (e2.reasonCode === "LINK_EXPIRED") setState("gone");
      else setErr(reason(t, e2));
    } finally {
      setPassword("");
      setBusy(false);
    }
  }

  return (
    <div className="card card-pad mx-auto max-w-md space-y-4">
      <h1 className="text-2xl font-bold">{t("auth.forgotTitle")}</h1>
      {state === "done" ? (
        <>
          <Notice>{t("auth.resetDone")}</Notice>
          <Link to="/login" className="btn btn-primary w-full">{t("auth.signIn")}</Link>
        </>
      ) : state === "gone" || !token ? (
        <>
          <FormError>{t("auth.linkGone")}</FormError>
          <Link to="/forgot-password" className="btn btn-primary w-full">{t("auth.askNewLink")}</Link>
        </>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          <p className="text-ink-soft">{t("auth.resetHelp")}</p>
          <Field id="reset-password" name="password" label={t("auth.newPassword")} hint={t("auth.passwordHint")} type={show ? "text" : "password"}
            autoComplete="new-password" minLength={6} maxLength={200} value={password} onChange={(e) => setPassword(e.target.value)} required />
          <label className="flex min-h-touch items-center gap-2 text-sm text-ink-soft">
            <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} /> {t("auth.showPassword")}
          </label>
          <FormError>{err}</FormError>
          <button type="submit" disabled={busy} className="btn btn-primary w-full">{busy ? t("auth.saving") : t("auth.savePassword")}</button>
        </form>
      )}
    </div>
  );
}
