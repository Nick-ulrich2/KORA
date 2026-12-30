"use client";

import React, { useState } from "react";
import Link from "next/link";
import { ArrowLeft, ArrowRight, Eye, EyeOff, Lock, Mail, Moon, ShieldCheck, Sun } from "lucide-react";
import { koraInfoModal } from "@/lib/alerts";
import { apiFetch } from "@/lib/api";
import { tr } from "@/lib/i18n";
import type { Lang, Theme, UserOut } from "@/lib/types";
import { ActionButton, MorphIcon } from "@/lib/ux";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function LoginView({
  lang,
  theme,
  onToggleLang,
  onToggleTheme,
  onBackHome,
  onAuthenticated,
}: {
  lang: Lang;
  theme: Theme;
  onToggleLang: () => void;
  onToggleTheme: () => void;
  onBackHome?: () => void;
  onAuthenticated: (user: UserOut) => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [emailTouched, setEmailTouched] = useState(false);
  const [pwTouched, setPwTouched] = useState(false);
  const [honeypot, setHoneypot] = useState("");
  const [rememberMe, setRememberMe] = useState(true);
  const [showPw, setShowPw] = useState(false);
  const [submitStatus, setSubmitStatus] = useState<"idle" | "loading" | "done">("idle");
  const [error, setError] = useState("");

  const trimmedEmail = email.trim();
  const isEmailValid = EMAIL_RE.test(trimmedEmail);
  const showEmailErr = emailTouched && trimmedEmail.length > 0 && !isEmailValid;
  const showEmailOk = emailTouched && isEmailValid;
  const showPwErr = pwTouched && password.length === 0;

  const handleSubmit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setEmailTouched(true);
    setPwTouched(true);
    setError("");
    if (honeypot.trim() !== "") {
      return;
    }
    if (!isEmailValid || password.length === 0) {
      return;
    }
    setSubmitStatus("loading");
    try {
      const res = await apiFetch<{ user: UserOut }>("/api/v1/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: trimmedEmail,
          password,
          remember_me: rememberMe,
        }),
      });
      setSubmitStatus("done");
      window.setTimeout(() => onAuthenticated(res.user), 260);
    } catch (err) {
      setSubmitStatus("idle");
      setError(err instanceof Error ? err.message : tr(lang, "login_failed"));
    }
  };

  return (
    <div id="view-auth" className="auth-split">
      <aside className="auth-hero">
        <div className="auth-hero-center">
          <h2>{tr(lang, "hero_headline")}</h2>
          <p>{tr(lang, "hero_desc")}</p>
        </div>

        <div className="auth-hero-meta">
          <div>
            <span className="meta-k">{tr(lang, "hero_meta_sql_k")}</span>
            <strong className="meta-v">{tr(lang, "hero_meta_sql_v")}</strong>
          </div>
          <div>
            <span className="meta-k">{tr(lang, "hero_meta_arch_k")}</span>
            <strong className="meta-v">{tr(lang, "hero_meta_arch_v")}</strong>
          </div>
        </div>
      </aside>

      <section className="auth-panel">
        <div className="auth-topbar">
          <div className="auth-mobile-brand">
            <div className="kora-logo-wrap sm">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className="kora-logo-img logo-for-light" src="/kora_logo_light_bg.png" alt="Kora" />
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className="kora-logo-img logo-for-dark" src="/kora_logo_dark_bg.png" alt="Kora" />
            </div>
          </div>
          <div className="auth-topbar-controls">
            {onBackHome && (
              <button
                type="button"
                className="ctrl-pill"
                onClick={onBackHome}
                aria-label={tr(lang, "back_to_home")}
                title={tr(lang, "back_to_home")}
              >
                <ArrowLeft size={13} />
                <span>{tr(lang, "back_to_home")}</span>
              </button>
            )}
            <button type="button" className="ctrl-pill" onClick={onToggleLang} title="Langue">
              <span className={lang === "fr" ? "lang-active" : "lang-inactive"}>FR</span>
              <span className="sep">|</span>
              <span className={lang === "en" ? "lang-active" : "lang-inactive"}>EN</span>
            </button>
            <button
              type="button"
              className="ctrl-pill"
              onClick={onToggleTheme}
              aria-label={theme === "dark" ? tr(lang, "theme_to_light") : tr(lang, "theme_to_dark")}
            >
              <MorphIcon morphKey={theme}>
                {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
              </MorphIcon>
              <span className="hidden sm:inline">
                {theme === "dark" ? tr(lang, "theme_to_light") : tr(lang, "theme_to_dark")}
              </span>
            </button>
          </div>
        </div>

        <div className="auth-main-stack">
          <div className="auth-desktop-brand">
            <div className="kora-logo-wrap auth-lg">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className="kora-logo-img logo-for-light" src="/kora_logo_light_bg.png" alt="Kora" />
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className="kora-logo-img logo-for-dark" src="/kora_logo_dark_bg.png" alt="Kora" />
            </div>
          </div>

          <div className="auth-mobile-hero mask-reveal">
            <h2>{tr(lang, "auth_mobile_headline")}</h2>
            <p>{tr(lang, "auth_mobile_sub")}</p>
          </div>

          <div className="auth-card mask-reveal">
            <div className="auth-card-head">
              <h1>{tr(lang, "auth_title")}</h1>
              <p>{tr(lang, "auth_subtitle")}</p>
            </div>

          <form onSubmit={handleSubmit} autoComplete="on" noValidate>
            <div className="sr-honeypot" aria-hidden="true">
              <label htmlFor="company-website-hp">Website</label>
              <input
                id="company-website-hp"
                name="company_website_hp"
                type="text"
                tabIndex={-1}
                autoComplete="new-password"
                value={honeypot}
                onChange={(e) => setHoneypot(e.target.value)}
              />
            </div>

            <div className="field">
              <label htmlFor="login-email">{tr(lang, "email_label")}</label>
              <div className="input-with-icons">
                <span className="field-lead-icon">
                  <Mail size={15} />
                </span>
                <input
                  id="login-email"
                  type="email"
                  required
                  className={showEmailErr ? "input-error" : showEmailOk ? "input-ok" : undefined}
                  aria-invalid={showEmailErr}
                  aria-describedby={showEmailErr ? "login-email-hint" : undefined}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  onBlur={() => setEmailTouched(true)}
                  placeholder="admin@kora.com"
                  autoComplete="username"
                />
              </div>
              {showEmailErr && (
                <span id="login-email-hint" className="field-hint-err" role="alert">
                  {tr(lang, "val_email_invalid")}
                </span>
              )}
              {showEmailOk && (
                <span className="field-hint-ok">{tr(lang, "val_ok")}</span>
              )}
            </div>

            <div className="field">
              <label htmlFor="login-password">{tr(lang, "password_label")}</label>
              <div className="input-with-icons has-trail">
                <span className="field-lead-icon">
                  <Lock size={15} />
                </span>
                <input
                  id="login-password"
                  type={showPw ? "text" : "password"}
                  required
                  className={showPwErr ? "input-error" : undefined}
                  aria-invalid={showPwErr}
                  aria-describedby={showPwErr ? "login-pw-hint" : undefined}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  onBlur={() => setPwTouched(true)}
                  placeholder="••••••••••••"
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  id="toggle-pw-btn"
                  className="icon-btn trail-btn"
                  aria-label="Afficher le mot de passe"
                  onClick={() => setShowPw((v) => !v)}
                >
                  <MorphIcon morphKey={showPw}>
                    {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
                  </MorphIcon>
                </button>
              </div>
              {showPwErr && (
                <span id="login-pw-hint" className="field-hint-err" role="alert">
                  {tr(lang, "val_pw_required")}
                </span>
              )}
            </div>

            <div className="auth-options-row">
              <label className="checkbox-row">
                <input
                  id="login-remember"
                  type="checkbox"
                  checked={rememberMe}
                  onChange={(e) => setRememberMe(e.target.checked)}
                />
                <span>{tr(lang, "remember_me")}</span>
              </label>
              <button
                type="button"
                className="link-btn crimson"
                onClick={() =>
                  void koraInfoModal({
                    title: tr(lang, "forgot_modal_title"),
                    text: tr(lang, "forgot_modal_desc"),
                    confirmText: tr(lang, "close"),
                  })
                }
              >
                {tr(lang, "forgot_password")}
              </button>
            </div>

            {error && <div className="form-error">{error}</div>}

            <ActionButton
              type="submit"
              id="login-submit-btn"
              variant="primary"
              size="hero"
              status={submitStatus}
              doneLabel={tr(lang, "done_short")}
              icon={<ArrowRight size={16} />}
            >
              {tr(lang, "sign_in")}
            </ActionButton>
          </form>

          <div className="auth-footer-note">
            <ShieldCheck size={14} className="shield-teal" />
            <span>{tr(lang, "auth_security_note")}</span>
          </div>
          </div>
        </div>

        <footer className="auth-version">
          <span>Kora · Assistant Marketing IA</span>
          <span className="sep" aria-hidden="true">·</span>
          <Link href="/privacy" className="legal-link">
            {tr(lang, "legal_privacy")}
          </Link>
          <span className="sep" aria-hidden="true">·</span>
          <Link href="/terms" className="legal-link">
            {tr(lang, "legal_terms")}
          </Link>
        </footer>
      </section>
    </div>
  );
}
