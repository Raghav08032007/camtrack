// Sign in and register. Every field has a visible label (placeholders are examples only), errors are announced,
// and the claims on the page are only things CamTrack does today.
import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Bell, Camera, ShieldCheck } from "lucide-react";
import { api, setTokens } from "../api.js";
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

const POINTS = [
  { icon: Camera, key: "auth.p1" },
  { icon: Bell, key: "auth.p2" },
  { icon: ShieldCheck, key: "auth.p3" },
];

export function LoginPage({ onAuth }) {
  const nav = useNavigate();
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
      setTokens(res.access_token, res.refresh_token);
      if (onAuth) onAuth(res.user);
      nav("/");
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
          {t("auth.newShop")} <Link to="/register" className="font-semibold text-brand hover:underline">{t("auth.register")}</Link>
          {" · "}
          <Link to="/pricing" className="font-semibold text-brand hover:underline">{t("auth.plans")}</Link>
        </p>
      </form>
    </div>
  );
}

export function RegisterPage({ onAuth }) {
  const nav = useNavigate();
  const { t } = useLang();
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
      const res = await api.register({ organization_name: orgName, name, email, password, business_type: businessType });
      setTokens(res.access_token, res.refresh_token);
      if (onAuth) onAuth(res.user);
      nav("/");
    } catch (e2) {
      setErr(e2.message);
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
          {t("auth.already")} <Link to="/login" className="font-semibold text-brand hover:underline">{t("auth.signIn")}</Link>
        </p>
      </form>
    </div>
  );
}
