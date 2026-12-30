"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  CalendarClock,
  Check,
  FileSpreadsheet,
  Image as ImageIcon,
  Mail,
  MessageSquare,
  Moon,
  ShieldCheck,
  Sparkles,
  Sun,
  Trophy,
  Users,
} from "lucide-react";
import { tr } from "@/lib/i18n";
import type { Lang, Theme } from "@/lib/types";
import { ActionButton, MorphIcon } from "@/lib/ux";

type DemoTab = "campaign" | "chat" | "auto";

export function LandingView({
  lang,
  theme,
  onToggleLang,
  onToggleTheme,
  onGoLogin,
}: {
  lang: Lang;
  theme: Theme;
  onToggleLang: () => void;
  onToggleTheme: () => void;
  onGoLogin: () => void;
}) {
  const [heroStep, setHeroStep] = useState(0);
  const [demoTab, setDemoTab] = useState<DemoTab>("campaign");

  useEffect(() => {
    const id = window.setInterval(() => {
      setHeroStep((s) => (s + 1) % 3);
    }, 2600);
    return () => window.clearInterval(id);
  }, []);

  const scrollToHow = () => {
    document.getElementById("landing-how")?.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <div id="view-landing" className="landing-page">
      <header className="landing-nav">
        <div className="landing-nav-inner">
          <div className="kora-logo-wrap sm">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="kora-logo-img logo-for-light" src="/kora_logo_light_bg.png" alt="Kora" />
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="kora-logo-img logo-for-dark" src="/kora_logo_dark_bg.png" alt="Kora" />
          </div>

          <div className="landing-nav-actions">
            <button
              type="button"
              className="ctrl-pill landing-hide-xs"
              onClick={scrollToHow}
            >
              <span>{tr(lang, "landing_nav_how")}</span>
            </button>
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
            </button>
            <ActionButton
              type="button"
              variant="primary"
              size="sm"
              onClick={onGoLogin}
            >
              {tr(lang, "landing_nav_login")}
            </ActionButton>
          </div>
        </div>
      </header>

      <main className="landing-main">
        <section className="landing-hero">
          <div className="landing-hero-copy">
            <h1 className="font-editorial">{tr(lang, "landing_hero_title")}</h1>
            <p className="landing-hero-desc">{tr(lang, "landing_hero_desc")}</p>
            <div className="landing-hero-ctas">
              <ActionButton
                type="button"
                id="landing-login-cta"
                variant="primary"
                size="hero"
                icon={<ArrowRight size={17} />}
                onClick={onGoLogin}
              >
                {tr(lang, "landing_hero_cta")}
              </ActionButton>
              <button type="button" className="landing-text-link" onClick={scrollToHow}>
                {tr(lang, "landing_hero_secondary")}
              </button>
            </div>
          </div>

          <div className="landing-hero-visual" aria-label={tr(lang, "landing_demo_badge")}>
            <div className="landing-demo-card">
              <div className="landing-demo-head">
                <span className="landing-demo-dot" />
                <span>{tr(lang, "landing_demo_badge")}</span>
              </div>

              <div className="landing-demo-steps">
                <button
                  type="button"
                  className={`landing-demo-step ${heroStep === 0 ? "is-active" : heroStep > 0 ? "is-done" : ""}`}
                  onClick={() => setHeroStep(0)}
                >
                  <span className="landing-step-icon">
                    {heroStep > 0 ? <Check size={16} /> : <Users size={16} />}
                  </span>
                  <div className="landing-step-copy">
                    <strong>{tr(lang, "landing_demo_step_1_title")}</strong>
                    <span>{tr(lang, "landing_demo_step_1_sub")}</span>
                  </div>
                </button>

                <div className={`landing-step-line ${heroStep >= 1 ? "is-lit" : ""}`} />

                <button
                  type="button"
                  className={`landing-demo-step ${heroStep === 1 ? "is-active" : heroStep > 1 ? "is-done" : ""}`}
                  onClick={() => setHeroStep(1)}
                >
                  <span className="landing-step-icon">
                    {heroStep > 1 ? <Check size={16} /> : <Trophy size={16} />}
                  </span>
                  <div className="landing-step-copy">
                    <strong>{tr(lang, "landing_demo_step_2_title")}</strong>
                    <span>{tr(lang, "landing_demo_step_2_sub")}</span>
                  </div>
                </button>

                <div className={`landing-step-line ${heroStep >= 2 ? "is-lit" : ""}`} />

                <button
                  type="button"
                  className={`landing-demo-step ${heroStep === 2 ? "is-active" : ""}`}
                  onClick={() => setHeroStep(2)}
                >
                  <span className="landing-step-icon">
                    <Sparkles size={16} />
                  </span>
                  <div className="landing-step-copy">
                    <strong>{tr(lang, "landing_demo_step_3_title")}</strong>
                    <span>{tr(lang, "landing_demo_step_3_sub")}</span>
                  </div>
                </button>
              </div>

              <div className={`landing-demo-output ${heroStep === 2 ? "is-highlighted" : ""}`}>
                <span className="landing-mini-pill">
                  <ImageIcon size={13} /> {lang === "en" ? "Poster" : "Affiche"}
                </span>
                <span className="landing-mini-pill">
                  <MessageSquare size={13} /> SMS
                </span>
                <span className="landing-mini-pill">
                  <FileSpreadsheet size={13} /> Excel
                </span>
              </div>
            </div>
          </div>
        </section>

        <section id="landing-how" className="landing-section">
          <div className="landing-section-head">
            <h2 className="font-editorial">{tr(lang, "landing_how_title")}</h2>
            <p>{tr(lang, "landing_how_sub")}</p>
          </div>

          <div className="landing-cards-grid">
            <article className="landing-info-card">
              <div className="landing-card-visual">
                <Users size={22} />
                <span className="landing-visual-bar w1" />
                <span className="landing-visual-bar w2" />
              </div>
              <h3>{tr(lang, "landing_card_1_title")}</h3>
              <p>{tr(lang, "landing_card_1_desc")}</p>
            </article>

            <article className="landing-info-card">
              <div className="landing-card-visual is-accent">
                <ImageIcon size={22} />
                <span className="landing-visual-bar w2" />
                <span className="landing-visual-bar w1" />
              </div>
              <h3>{tr(lang, "landing_card_2_title")}</h3>
              <p>{tr(lang, "landing_card_2_desc")}</p>
            </article>

            <article className="landing-info-card">
              <div className="landing-card-visual">
                <ShieldCheck size={22} />
                <span className="landing-visual-bar w1" />
                <span className="landing-visual-bar w2" />
              </div>
              <h3>{tr(lang, "landing_card_3_title")}</h3>
              <p>{tr(lang, "landing_card_3_desc")}</p>
            </article>
          </div>
        </section>

        <section className="landing-section">
          <div className="landing-section-head">
            <h2 className="font-editorial">{tr(lang, "landing_try_title")}</h2>
          </div>

          <div className="landing-tabs-bar" role="tablist">
            {(
              [
                ["campaign", tr(lang, "landing_tab_campaign"), Sparkles],
                ["chat", tr(lang, "landing_tab_chat"), MessageSquare],
                ["auto", tr(lang, "landing_tab_auto"), CalendarClock],
              ] as [DemoTab, string, React.ComponentType<{ size?: number }>][]
            ).map(([key, label, Icon]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={demoTab === key}
                className={`landing-tab-btn ${demoTab === key ? "is-active" : ""}`}
                onClick={() => setDemoTab(key)}
              >
                <Icon size={15} />
                <span>{label}</span>
              </button>
            ))}
          </div>

          <div className="landing-tab-panel mask-reveal" key={demoTab}>
            <div className="landing-tab-copy">
              <h3>
                {demoTab === "campaign"
                  ? tr(lang, "landing_tab_campaign_title")
                  : demoTab === "chat"
                  ? tr(lang, "landing_tab_chat_title")
                  : tr(lang, "landing_tab_auto_title")}
              </h3>
              <p>
                {demoTab === "campaign"
                  ? tr(lang, "landing_tab_campaign_desc")
                  : demoTab === "chat"
                  ? tr(lang, "landing_tab_chat_desc")
                  : tr(lang, "landing_tab_auto_desc")}
              </p>
            </div>
            <div className="landing-tab-preview" aria-hidden="true">
              {demoTab === "campaign" && (
                <div className="landing-mock-box">
                  <div className="landing-mock-line strong">{lang === "en" ? "Match poster ready" : "Affiche du match prête"}</div>
                  <div className="landing-mock-line muted">{lang === "en" ? "« Arsenal vs Liverpool kicks off tonight. »" : "« Arsenal vs Liverpool commence ce soir. »"}</div>
                  <div className="landing-mock-badge-row">
                    <span className="landing-mini-pill">PNG</span>
                    <span className="landing-mini-pill">SMS</span>
                    <span className="landing-mini-pill">Excel</span>
                  </div>
                </div>
              )}
              {demoTab === "chat" && (
                <div className="landing-mock-box">
                  <div className="landing-mock-bubble user">
                    {lang === "en" ? "Which sport is most popular?" : "Quel sport attire le plus de paris ?"}
                  </div>
                  <div className="landing-mock-bubble ai">
                    {lang === "en" ? "Football leads this month with 62% of bets." : "Le football arrive en tête avec 62 % des mises."}
                  </div>
                </div>
              )}
              {demoTab === "auto" && (
                <div className="landing-mock-box">
                  <div className="landing-mock-mail">
                    <Mail size={16} />
                    <span>{lang === "en" ? "Every Friday · 14:00" : "Chaque vendredi · 14:00"}</span>
                  </div>
                  <div className="landing-mock-line muted">
                    {lang === "en" ? "Your campaign pack arrives straight in your inbox." : "Votre pack arrive directement dans votre boîte e-mail."}
                  </div>
                </div>
              )}
            </div>
          </div>
        </section>

        <section className="landing-bottom-cta">
          <h2 className="font-editorial">{tr(lang, "landing_bottom_title")}</h2>
          <p>{tr(lang, "landing_bottom_desc")}</p>
          <ActionButton
            type="button"
            variant="primary"
            size="hero"
            icon={<ArrowRight size={17} />}
            onClick={onGoLogin}
          >
            {tr(lang, "landing_hero_cta")}
          </ActionButton>
        </section>
      </main>

      <footer className="landing-footer">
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
    </div>
  );
}
