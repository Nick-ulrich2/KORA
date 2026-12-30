"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  ArrowDown,
  ArrowRight,
  Bell,
  CalendarClock,
  Check,
  FileSpreadsheet,
  Filter,
  Gift,
  Image as ImageIcon,
  Lock,
  MessageSquare,
  Moon,
  MousePointerClick,
  Search,
  ShieldCheck,
  Sparkles,
  Sun,
} from "lucide-react";
import type { Lang, Theme } from "@/lib/types";
import { ActionButton, MorphIcon } from "@/lib/ux";

type DemoTab = "campaign" | "question" | "weekly";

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
  const isEn = lang === "en";
  const [demoTab, setDemoTab] = useState<DemoTab>("campaign");
  const [genState, setGenState] = useState<"idle" | "loading" | "done">("done");

  const handleSimulateGenerate = () => {
    if (genState === "loading") return;
    setGenState("loading");
    window.setTimeout(() => setGenState("done"), 620);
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
            <button type="button" className="ctrl-pill" onClick={onToggleLang} title="Langue">
              <span className={lang === "fr" ? "lang-active" : "lang-inactive"}>FR</span>
              <span className="sep">|</span>
              <span className={lang === "en" ? "lang-active" : "lang-inactive"}>EN</span>
            </button>
            <button
              type="button"
              className="ctrl-pill"
              onClick={onToggleTheme}
              aria-label={theme === "dark" ? (isEn ? "Light mode" : "Mode clair") : (isEn ? "Dark mode" : "Mode sombre")}
            >
              <MorphIcon morphKey={theme}>
                {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
              </MorphIcon>
            </button>
            <ActionButton type="button" variant="primary" size="sm" onClick={onGoLogin}>
              {isEn ? "Sign in" : "Se connecter"}
            </ActionButton>
          </div>
        </div>
      </header>

      <main className="landing-main lv2-main">
        {/* 1. Haut de page : L'essentiel en 2 secondes */}
        <section className="landing-hero lv2-hero">
          <div className="landing-hero-copy">
            <h1 className="font-editorial">
              {isEn ? "Bring your absent bettors back." : "Faites revenir vos parieurs absents."}
            </h1>
            <p className="landing-hero-desc">
              {isEn
                ? "Your poster, your SMS and your list ready in 1 click."
                : "Votre affiche, votre SMS et votre liste prêts en 1 clic."}
            </p>
            <div className="landing-hero-ctas">
              <ActionButton
                type="button"
                id="landing-login-cta"
                variant="primary"
                size="hero"
                icon={<ArrowRight size={17} />}
                onClick={onGoLogin}
              >
                {isEn ? "Sign in" : "Se connecter"}
              </ActionButton>
            </div>
          </div>

          <div className="lv2-hero-preview">
            <div className="lv2-lock-pill">
              <Lock size={13} />
              <span>{isEn ? "Nothing leaves without your approval" : "Rien ne part sans votre accord"}</span>
            </div>

            <div className="lv2-triptych">
              {/* Miniature affiche Arsenal vs Liverpool */}
              <div className="lv2-mini-poster">
                <div className="lv2-poster-top">
                  <span className="lv2-live-tag">LIVE</span>
                  <span className="lv2-league-tag">EPL</span>
                </div>
                <div className="lv2-poster-match">
                  <strong>Arsenal</strong>
                  <span className="lv2-vs">VS</span>
                  <strong>Liverpool</strong>
                </div>
                <div className="lv2-poster-odds">
                  <span>2.15</span>
                  <span>3.40</span>
                  <span>3.20</span>
                </div>
              </div>

              {/* Bulle SMS */}
              <div className="lv2-mini-sms">
                <div className="lv2-sms-head">
                  <MessageSquare size={12} />
                  <span>SMS</span>
                </div>
                <p>
                  {isEn
                    ? "Arsenal vs Liverpool tonight! Place your bet on your site. 18+"
                    : "Arsenal vs Liverpool ce soir ! Placez votre pari sur votre site. 18+"}
                </p>
              </div>

              {/* Fichier Excel */}
              <div className="lv2-mini-excel">
                <span className="lv2-excel-icon">
                  <FileSpreadsheet size={20} />
                </span>
                <strong>{isEn ? "744_players.xlsx" : "744_joueurs.xlsx"}</strong>
                <span className="lv2-excel-note">
                  {isEn ? "Protected accounts out" : "Hors comptes sensibles"}
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* 2. Comment ça marche : Frise en 3 icônes (zéro paragraphe) */}
        <section id="landing-how" className="landing-section lv2-section">
          <div className="landing-section-head lv2-center-head">
            <h2 className="font-editorial">
              {isEn ? "3 steps, zero hassle." : "3 étapes, zéro prise de tête."}
            </h2>
          </div>

          <div className="lv2-flow">
            <div className="lv2-flow-step">
              <div className="lv2-flow-icon">
                <Filter size={24} />
              </div>
              <strong>{isEn ? "1. Kora sorts" : "1. Kora trie"}</strong>
              <span>{isEn ? "Sets protected players aside." : "Écarte les joueurs à protéger."}</span>
            </div>

            <div className="lv2-flow-arrow" aria-hidden="true">
              <ArrowRight size={20} className="lv2-arrow-desktop" />
              <ArrowDown size={20} className="lv2-arrow-mobile" />
            </div>

            <div className="lv2-flow-step">
              <div className="lv2-flow-icon is-accent">
                <Gift size={24} />
              </div>
              <strong>{isEn ? "2. Kora prepares" : "2. Kora prépare"}</strong>
              <span>{isEn ? "Creates poster, SMS and Excel." : "Crée l'affiche, le SMS et l'Excel."}</span>
            </div>

            <div className="lv2-flow-arrow" aria-hidden="true">
              <ArrowRight size={20} className="lv2-arrow-desktop" />
              <ArrowDown size={20} className="lv2-arrow-mobile" />
            </div>

            <div className="lv2-flow-step">
              <div className="lv2-flow-icon">
                <MousePointerClick size={24} />
              </div>
              <strong>{isEn ? "3. You confirm" : "3. Vous validez"}</strong>
              <span>{isEn ? "You launch the sending." : "C'est vous qui lancez l'envoi."}</span>
            </div>
          </div>
        </section>

        {/* 3. Vos outils : Faux écran interactif */}
        <section className="landing-section lv2-section">
          <div className="landing-section-head lv2-center-head">
            <h2 className="font-editorial">
              {isEn ? "One tool, three uses." : "Un outil, trois usages."}
            </h2>
          </div>

          <div className="lv2-mock-window">
            <div className="lv2-window-bar">
              <div className="lv2-window-dots" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
              <span className="lv2-window-title">Kora</span>
              <span className="lv2-window-spacer" />
            </div>

            <div className="lv2-window-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={demoTab === "campaign"}
                className={`lv2-window-tab ${demoTab === "campaign" ? "is-active" : ""}`}
                onClick={() => setDemoTab("campaign")}
              >
                <Sparkles size={15} />
                <span>{isEn ? "Prepare a campaign" : "Préparer une campagne"}</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={demoTab === "question"}
                className={`lv2-window-tab ${demoTab === "question" ? "is-active" : ""}`}
                onClick={() => setDemoTab("question")}
              >
                <Search size={15} />
                <span>{isEn ? "Ask a question" : "Poser une question"}</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={demoTab === "weekly"}
                className={`lv2-window-tab ${demoTab === "weekly" ? "is-active" : ""}`}
                onClick={() => setDemoTab("weekly")}
              >
                <CalendarClock size={15} />
                <span>{isEn ? "Receive weekly" : "Recevoir chaque semaine"}</span>
              </button>
            </div>

            <div className="lv2-window-body mask-reveal" key={demoTab}>
              {demoTab === "campaign" && (
                <div className="lv2-tab-campaign">
                  <ActionButton
                    type="button"
                    variant="primary"
                    size="hero"
                    status={genState === "loading" ? "loading" : "idle"}
                    icon={<Sparkles size={18} />}
                    onClick={handleSimulateGenerate}
                  >
                    {isEn ? "Generate" : "Générer"}
                  </ActionButton>

                  <div className={`lv2-gen-outputs ${genState === "done" ? "is-ready" : ""}`}>
                    <div className="lv2-out-chip">
                      <ImageIcon size={18} />
                      <strong>PNG</strong>
                    </div>
                    <span className="lv2-plus">+</span>
                    <div className="lv2-out-chip">
                      <MessageSquare size={18} />
                      <strong>SMS</strong>
                    </div>
                    <span className="lv2-plus">+</span>
                    <div className="lv2-out-chip">
                      <FileSpreadsheet size={18} />
                      <strong>Excel</strong>
                    </div>
                  </div>
                </div>
              )}

              {demoTab === "question" && (
                <div className="lv2-tab-question">
                  <div className="lv2-search-bar">
                    <Search size={18} />
                    <span>
                      {isEn
                        ? "Who did not bet this weekend?"
                        : "Qui n'a pas parié ce week-end ?"}
                    </span>
                  </div>
                  <div className="lv2-answer-badge">
                    <Check size={16} />
                    <strong>{isEn ? "312 players" : "312 joueurs"}</strong>
                  </div>
                </div>
              )}

              {demoTab === "weekly" && (
                <div className="lv2-tab-weekly">
                  <div className="lv2-cal-alert">
                    <span className="lv2-cal-icon">
                      <Bell size={20} />
                    </span>
                    <div>
                      <strong>
                        {isEn
                          ? "Monday 9am: your weekly pack is ready"
                          : "Lundi 9h : votre pack de la semaine est prêt"}
                      </strong>
                      <span>
                        {isEn ? "Poster, SMS and Excel list attached" : "Affiche, SMS et fichier Excel joints"}
                      </span>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </section>

        {/* 4. Bas de page : Dernier clic */}
        <section className="landing-bottom-cta lv2-bottom-cta">
          <h2 className="font-editorial">
            {isEn ? "Ready to save time?" : "Prêt à gagner du temps ?"}
          </h2>
          <ActionButton
            type="button"
            variant="primary"
            size="hero"
            icon={<ArrowRight size={17} />}
            onClick={onGoLogin}
          >
            {isEn ? "Sign in to my workspace" : "Se connecter à mon espace"}
          </ActionButton>
          <div className="lv2-trust-badges">
            <span>
              <Lock size={13} /> {isEn ? "No sending without you" : "Aucun envoi sans vous"}
            </span>
            <span className="lv2-dot-sep" aria-hidden="true">•</span>
            <span>
              <ShieldCheck size={13} /> {isEn ? "Sensitive players protected" : "Joueurs sensibles protégés"}
            </span>
            <span className="lv2-dot-sep" aria-hidden="true">•</span>
            <span>
              <FileSpreadsheet size={13} /> {isEn ? "Excel file ready" : "Fichier Excel prêt"}
            </span>
          </div>
        </section>
      </main>

      <footer className="landing-footer">
        <span>Kora · Assistant Marketing IA</span>
        <span className="sep" aria-hidden="true">·</span>
        <Link href="/privacy" className="legal-link">
          {isEn ? "Privacy" : "Confidentialité"}
        </Link>
        <span className="sep" aria-hidden="true">·</span>
        <Link href="/terms" className="legal-link">
          {isEn ? "Terms" : "Conditions générales"}
        </Link>
      </footer>
    </div>
  );
}
