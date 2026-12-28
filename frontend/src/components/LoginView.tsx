"use client";

import React, { useState } from "react";
import { ArrowRight, Eye, EyeOff, Lock, Mail, Moon, ShieldCheck, Sun } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { tr } from "@/lib/i18n";
import type { Lang, Theme, UserOut } from "@/lib/types";
import { MorphIcon } from "@/lib/ux";

export function LoginView({
  lang,
  theme,
  onToggleLang,
  onToggleTheme,
  onAuthenticated,
}: {
  lang: Lang;
  theme: Theme;
  onToggleLang: () => void;
  onToggleTheme: () => void;
  onAuthenticated: (user: UserOut) => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(true);
  const [showPw, setShowPw] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [forgotOpen, setForgotOpen] = useState(false);

  const handleSubmit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res = await apiFetch<{ user: UserOut }>("/api/v1/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: email.trim(),
          password,
          remember_me: rememberMe,
        }),
      });
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : tr(lang, "login_failed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div id="view-auth" className="auth-split">
      <aside className="auth-hero">
        <div className="auth-hero-top">
          <div className="kora-logo-wrap md">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="kora-logo-img logo-for-light" src="/kora_logo_light_bg.png" alt="Kora" />
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="kora-logo-img logo-for-dark" src="/kora_logo_dark_bg.png" alt="Kora" />
          </div>
        </div>

        <div className="auth-hero-center">
          <div className="status-pill">
            <span className="dot-teal" />
            <span>{tr(lang, "hero_pill")}</span>
          </div>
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
          <button type="button" className="ctrl-pill" onClick={onToggleLang} title="Langue">
            <span className={lang === "fr" ? "lang-active" : "lang-inactive"}>FR</span>
            <span className="sep">|</span>
            <span className={lang === "en" ? "lang-active" : "lang-inactive"}>EN</span>
          </button>
          <button type="button" className="ctrl-pill" onClick={onToggleTheme}>
            <MorphIcon morphKey={theme}>
              {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
            </MorphIcon>
            <span>{theme === "dark" ? tr(lang, "theme_to_light") : tr(lang, "theme_to_dark")}</span>
          </button>
        </div>

        <div className="auth-card mask-reveal">
          <div className="auth-card-head">
            <h1>{tr(lang, "auth_title")}</h1>
            <p>{tr(lang, "auth_subtitle")}</p>
          </div>

          <form onSubmit={handleSubmit} autoComplete="on">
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
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="admin@kora.com"
                  autoComplete="username"
                />
              </div>
            </div>

            <div className="field">
              <div className="label-split">
                <label htmlFor="login-password">{tr(lang, "password_label")}</label>
                <button
                  type="button"
                  className="link-btn crimson"
                  onClick={() => setForgotOpen(true)}
                >
                  {tr(lang, "forgot_password")}
                </button>
              </div>
              <div className="input-with-icons has-trail">
                <span className="field-lead-icon">
                  <Lock size={15} />
                </span>
                <input
                  id="login-password"
                  type={showPw ? "text" : "password"}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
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
            </div>

            <label className="checkbox-row">
              <input
                id="login-remember"
                type="checkbox"
                checked={rememberMe}
                onChange={(e) => setRememberMe(e.target.checked)}
              />
              <span>{tr(lang, "remember_me")}</span>
            </label>

            {error && <div className="form-error">{error}</div>}

            <button
              type="submit"
              id="login-submit-btn"
              className={`btn-primary full ${busy ? "is-busy" : ""}`}
              disabled={busy}
            >
              <span>{tr(lang, "sign_in")}</span>
              {!busy && <ArrowRight size={15} />}
            </button>
          </form>

          <div className="auth-footer-note">
            <ShieldCheck size={14} className="shield-teal" />
            <span>{tr(lang, "auth_security_note")}</span>
          </div>
        </div>

        <div className="auth-version">Kora V3 · Next.js · Assistant Marketing IA</div>
      </section>

      {forgotOpen && (
        <div className="modal-backdrop" onClick={() => setForgotOpen(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h3>{tr(lang, "forgot_modal_title")}</h3>
            <p>{tr(lang, "forgot_modal_desc")}</p>
            <button type="button" className="btn-primary full" onClick={() => setForgotOpen(false)}>
              {tr(lang, "close")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
