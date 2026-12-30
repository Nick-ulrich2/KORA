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
  Paperclip,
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
    window.setTimeout(() => setGenState("done"), 580);
  };

  return (
    <div id="view-landing" className="lv3-page">
      <div className="lv3-grid-bg" aria-hidden="true" />

      <header className="lv3-nav">
        <div className="lv3-nav-inner">
          <div className="kora-logo-wrap sm">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="kora-logo-img logo-for-light" src="/kora_logo_light_bg.png" alt="Kora" />
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="kora-logo-img logo-for-dark" src="/kora_logo_dark_bg.png" alt="Kora" />
          </div>

          <div className="lv3-nav-actions">
            <button type="button" className="ctrl-pill" onClick={onToggleLang} title="Langue">
              <span className={lang === "fr" ? "lang-active" : "lang-inactive"}>FR</span>
              <span className="sep">|</span>
              <span className={lang === "en" ? "lang-active" : "lang-inactive"}>EN</span>
            </button>
            <button
              type="button"
              className="ctrl-pill"
              onClick={onToggleTheme}
              aria-label={theme === "dark" ? (isEn ? "Light mode" : "Mode clair") : isEn ? "Dark mode" : "Mode sombre"}
            >
              <MorphIcon morphKey={theme}>
                {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
              </MorphIcon>
            </button>
            <button type="button" className="lv3-nav-signin" onClick={onGoLogin}>
              {isEn ? "Sign in" : "Se connecter"}
            </button>
          </div>
        </div>
      </header>

      <main className="lv3-main">
        {/* 1. Haut de page : L'essentiel en 2 secondes */}
        <section className="lv3-hero">
          <div className="lv3-hero-copy">
            <h1 className="font-editorial">
              {isEn ? "Bring your absent bettors back." : "Faites revenir vos parieurs absents."}
            </h1>
            <p className="lv3-hero-sub">
              {isEn
                ? "Your poster, your SMS and your list ready in 1 click."
                : "Votre affiche, votre SMS et votre liste prêts en 1 clic."}
            </p>
            <div className="lv3-hero-actions">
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

          <div className="lv3-stage">
            <div className="lv3-stage-glow" aria-hidden="true" />
            <div className="lv3-lock-badge">
              <Lock size={13} />
              <span>{isEn ? "Nothing leaves without your approval" : "Rien ne part sans votre accord"}</span>
            </div>

            <div className="lv3-artifact-row">
              {/* 1. Miniature d'affiche sportive réaliste */}
              <div className="lv3-poster-card">
                <div className="lv3-poster-sheen" aria-hidden="true" />
                <div className="lv3-poster-top">
                  <span className="lv3-live-pill">LIVE</span>
                  <span className="lv3-comp-tag">PREMIER LEAGUE</span>
                </div>
                <div className="lv3-poster-teams">
                  <strong>ARSENAL</strong>
                  <span className="lv3-poster-vs">VS</span>
                  <strong>LIVERPOOL</strong>
                </div>
                <div className="lv3-poster-odds">
                  <span>2.15</span>
                  <span>3.40</span>
                  <span>3.20</span>
                </div>
                <div className="lv3-poster-bottom">
                  <span className="lv3-poster-cta">{isEn ? "BET NOW" : "PARIER"}</span>
                  <span className="lv3-age-pill">18+</span>
                </div>
              </div>

              {/* 2. Bulle SMS réaliste + 3. Fichier 744_joueurs.xlsx empilés côte à côte */}
              <div className="lv3-side-artifacts">
                <div className="lv3-sms-card">
                  <div className="lv3-sms-meta">
                    <span className="lv3-sms-sender">
                      <MessageSquare size={11} /> SMS
                    </span>
                    <span className="lv3-sms-time">{isEn ? "Now" : "Maintenant"}</span>
                  </div>
                  <p>
                    {isEn
                      ? "Arsenal vs Liverpool tonight! Place your bet on your site. 18+"
                      : "Arsenal vs Liverpool ce soir ! Placez votre pari sur votre site. 18+"}
                  </p>
                  <div className="lv3-sms-ok">
                    <Check size={11} />
                    <span>{isEn ? "Ready to edit" : "Prêt à modifier"}</span>
                  </div>
                </div>

                <div className="lv3-excel-card">
                  <div className="lv3-excel-head">
                    <span className="lv3-excel-badge">
                      <FileSpreadsheet size={16} />
                    </span>
                    <div className="lv3-excel-title">
                      <strong>{isEn ? "744_players.xlsx" : "744_joueurs.xlsx"}</strong>
                      <span>{isEn ? "Protected accounts out" : "Hors comptes sensibles"}</span>
                    </div>
                  </div>
                  <div className="lv3-excel-rows" aria-hidden="true">
                    <div>
                      <span className="lv3-row-id">#1042</span>
                      <span className="lv3-row-bar w-lg" />
                      <Check size={11} className="lv3-row-ok" />
                    </div>
                    <div>
                      <span className="lv3-row-id">#1088</span>
                      <span className="lv3-row-bar w-md" />
                      <Check size={11} className="lv3-row-ok" />
                    </div>
                    <div>
                      <span className="lv3-row-id">#1104</span>
                      <span className="lv3-row-bar w-sm" />
                      <Check size={11} className="lv3-row-ok" />
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* 2. Comment ça marche : Frise architecturale ouverte (zéro boîte lourde) */}
        <section id="landing-how" className="lv3-steps-band">
          <div className="lv3-section-head">
            <h2 className="font-editorial">
              {isEn ? "3 steps, zero hassle." : "3 étapes, zéro prise de tête."}
            </h2>
          </div>

          <div className="lv3-timeline">
            <div className="lv3-step-col">
              <div className="lv3-step-top">
                <span className="lv3-step-num font-editorial">01</span>
                <span className="lv3-step-icon">
                  <Filter size={20} />
                </span>
              </div>
              <h3>{isEn ? "1. Kora sorts" : "1. Kora trie"}</h3>
              <p>{isEn ? "Sets protected players aside." : "Écarte les joueurs à protéger."}</p>
            </div>

            <div className="lv3-step-connector" aria-hidden="true">
              <span className="lv3-connector-line" />
              <ArrowRight size={16} className="lv3-arrow-desk" />
              <ArrowDown size={16} className="lv3-arrow-mob" />
            </div>

            <div className="lv3-step-col">
              <div className="lv3-step-top">
                <span className="lv3-step-num font-editorial">02</span>
                <span className="lv3-step-icon is-tint">
                  <Gift size={20} />
                </span>
              </div>
              <h3>{isEn ? "2. Kora prepares" : "2. Kora prépare"}</h3>
              <p>{isEn ? "Creates poster, SMS and Excel." : "Crée l'affiche, le SMS et l'Excel."}</p>
            </div>

            <div className="lv3-step-connector" aria-hidden="true">
              <span className="lv3-connector-line" />
              <ArrowRight size={16} className="lv3-arrow-desk" />
              <ArrowDown size={16} className="lv3-arrow-mob" />
            </div>

            <div className="lv3-step-col">
              <div className="lv3-step-top">
                <span className="lv3-step-num font-editorial">03</span>
                <span className="lv3-step-icon">
                  <MousePointerClick size={20} />
                </span>
              </div>
              <h3>{isEn ? "3. You confirm" : "3. Vous validez"}</h3>
              <p>{isEn ? "You launch the sending." : "C'est vous qui lancez l'envoi."}</p>
            </div>
          </div>
        </section>

        {/* 3. Vos outils : Vrai faux écran Kora interactif */}
        <section className="lv3-showcase-section">
          <div className="lv3-section-head">
            <h2 className="font-editorial">
              {isEn ? "One tool, three uses." : "Un outil, trois usages."}
            </h2>
          </div>

          <div className="lv3-seg-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={demoTab === "campaign"}
              className={`lv3-seg-btn ${demoTab === "campaign" ? "is-active" : ""}`}
              onClick={() => setDemoTab("campaign")}
            >
              <Sparkles size={14} />
              <span>{isEn ? "Prepare a campaign" : "Préparer une campagne"}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={demoTab === "question"}
              className={`lv3-seg-btn ${demoTab === "question" ? "is-active" : ""}`}
              onClick={() => setDemoTab("question")}
            >
              <Search size={14} />
              <span>{isEn ? "Ask a question" : "Poser une question"}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={demoTab === "weekly"}
              className={`lv3-seg-btn ${demoTab === "weekly" ? "is-active" : ""}`}
              onClick={() => setDemoTab("weekly")}
            >
              <CalendarClock size={14} />
              <span>{isEn ? "Receive weekly" : "Recevoir chaque semaine"}</span>
            </button>
          </div>

          <div className="lv3-app-frame">
            <div className="lv3-app-chrome">
              <div className="lv3-chrome-dots" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
              <div className="lv3-chrome-pill">
                <Lock size={11} />
                <span>Kora · Plateforme Bet 1</span>
              </div>
              <div className="lv3-chrome-spacer" aria-hidden="true" />
            </div>

            <div className="lv3-app-body">
              <aside className="lv3-mini-sidebar" aria-hidden="true">
                <div className="lv3-mini-brand">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img className="kora-logo-img logo-for-light" src="/kora_logo_light_bg.png" alt="" />
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img className="kora-logo-img logo-for-dark" src="/kora_logo_dark_bg.png" alt="" />
                </div>
                <div className={`lv3-mini-nav-item ${demoTab === "campaign" ? "is-active" : ""}`}>
                  <Sparkles size={13} />
                  <span>{isEn ? "Prepare" : "Préparer"}</span>
                </div>
                <div className={`lv3-mini-nav-item ${demoTab === "question" ? "is-active" : ""}`}>
                  <Search size={13} />
                  <span>{isEn ? "Ask" : "Questions"}</span>
                </div>
                <div className={`lv3-mini-nav-item ${demoTab === "weekly" ? "is-active" : ""}`}>
                  <CalendarClock size={13} />
                  <span>{isEn ? "Weekly" : "Automatique"}</span>
                </div>
              </aside>

              <div className="lv3-app-canvas mask-reveal" key={demoTab}>
                {demoTab === "campaign" && (
                  <div className="lv3-canvas-campaign">
                    <div className="lv3-canvas-toolbar">
                      <div>
                        <strong>{isEn ? "Campaign pack" : "Pack de campagne"}</strong>
                        <span>{isEn ? "Click Generate to preview the 3 files" : "Cliquez sur Générer pour voir les 3 fichiers"}</span>
                      </div>
                      <ActionButton
                        type="button"
                        variant="primary"
                        size="md"
                        status={genState === "loading" ? "loading" : "idle"}
                        icon={<Sparkles size={15} />}
                        onClick={handleSimulateGenerate}
                      >
                        {isEn ? "Generate" : "Générer"}
                      </ActionButton>
                    </div>

                    <div className={`lv3-deliverables-trio ${genState === "done" ? "is-ready" : ""}`}>
                      <div className="lv3-deliv-tile">
                        <span className="lv3-deliv-icon">
                          <ImageIcon size={17} />
                        </span>
                        <strong>PNG</strong>
                        <span>Arsenal vs Liverpool</span>
                      </div>
                      <div className="lv3-deliv-tile">
                        <span className="lv3-deliv-icon">
                          <MessageSquare size={17} />
                        </span>
                        <strong>SMS</strong>
                        <span>{isEn ? "Short draft ready" : "Message court prêt"}</span>
                      </div>
                      <div className="lv3-deliv-tile">
                        <span className="lv3-deliv-icon is-green">
                          <FileSpreadsheet size={17} />
                        </span>
                        <strong>Excel</strong>
                        <span>{isEn ? "744 rows ready" : "744 lignes prêtes"}</span>
                      </div>
                    </div>
                  </div>
                )}

                {demoTab === "question" && (
                  <div className="lv3-canvas-question">
                    <div className="lv3-query-bar">
                      <Search size={16} />
                      <span>
                        {isEn
                          ? "Who did not bet this weekend?"
                          : "Qui n'a pas parié ce week-end ?"}
                      </span>
                    </div>

                    <div className="lv3-answer-panel">
                      <div className="lv3-answer-head">
                        <span className="lv3-answer-dot" />
                        <span>{isEn ? "Direct answer" : "Réponse directe"}</span>
                      </div>
                      <div className="lv3-answer-figure font-editorial">
                        {isEn ? "312 players" : "312 joueurs"}
                      </div>
                      <div className="lv3-mini-bars" aria-hidden="true">
                        <div className="lv3-bar-row">
                          <span>Football</span>
                          <div className="lv3-bar-track"><i style={{ width: "74%" }} /></div>
                        </div>
                        <div className="lv3-bar-row">
                          <span>Basket</span>
                          <div className="lv3-bar-track"><i style={{ width: "42%" }} /></div>
                        </div>
                        <div className="lv3-bar-row">
                          <span>Tennis</span>
                          <div className="lv3-bar-track"><i style={{ width: "26%" }} /></div>
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                {demoTab === "weekly" && (
                  <div className="lv3-canvas-weekly">
                    <div className="lv3-schedule-card">
                      <div className="lv3-schedule-head">
                        <span className="lv3-bell-circle">
                          <Bell size={18} />
                        </span>
                        <div>
                          <strong>
                            {isEn
                              ? "Monday 9am: your weekly pack is ready"
                              : "Lundi 9h : votre pack de la semaine est prêt"}
                          </strong>
                          <span>{isEn ? "Sent to your inbox" : "Reçu dans votre boîte e-mail"}</span>
                        </div>
                      </div>
                      <div className="lv3-attachments">
                        <span><Paperclip size={12} /> Affiche.png</span>
                        <span><Paperclip size={12} /> SMS.txt</span>
                        <span><Paperclip size={12} /> 744_joueurs.xlsx</span>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </section>

        {/* 4. Bas de page : Finale ouverte plein cadre (zéro boîte) */}
        <section className="lv3-final-cta">
          <div className="lv3-final-glow" aria-hidden="true" />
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
          <div className="lv3-trust-line">
            <span><Lock size={13} /> {isEn ? "No sending without you" : "Aucun envoi sans vous"}</span>
            <i aria-hidden="true">•</i>
            <span><ShieldCheck size={13} /> {isEn ? "Sensitive players protected" : "Joueurs sensibles protégés"}</span>
            <i aria-hidden="true">•</i>
            <span><FileSpreadsheet size={13} /> {isEn ? "Excel file ready" : "Fichier Excel prêt"}</span>
          </div>
        </section>
      </main>

      <footer className="landing-footer lv3-footer">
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
