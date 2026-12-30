"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  Bell,
  CalendarClock,
  Check,
  Database,
  Download,
  FileSpreadsheet,
  FileUp,
  Image as ImageIcon,
  Lock,
  Mail,
  MessageSquare,
  Moon,
  Paperclip,
  Send,
  ShieldCheck,
  Sparkles,
  Sun,
  Webhook,
} from "lucide-react";
import type { Lang, Theme } from "@/lib/types";
import { ActionButton, MorphIcon } from "@/lib/ux";

type DemoTab = "campaign" | "chat" | "automation";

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
    window.setTimeout(() => setGenState("done"), 560);
  };

  const flowSteps = [
    {
      num: "01",
      icon: Database,
      tag: "CSV · SQL · API",
      isCompliance: false,
      title: isEn ? "1. Connected source" : "1. Source connectée",
      desc: isEn
        ? "CSV/Excel import or secure read-only database"
        : "Import CSV/Excel ou lecture base sécurisée",
    },
    {
      num: "02",
      icon: ShieldCheck,
      tag: isEn ? "RG filtered" : "RG filtré",
      isCompliance: true,
      title: isEn ? "2. Sorting & compliance" : "2. Tri & conformité",
      desc: isEn
        ? "Inactive players targeted, sensitive and self-excluded accounts filtered out"
        : "Inactifs ciblés, comptes sensibles et auto-exclus écartés",
    },
    {
      num: "03",
      icon: Send,
      tag: "PNG · SMS · XLSX",
      isCompliance: false,
      title: isEn ? "3. Flexible delivery" : "3. Livraison au choix",
      desc: isEn
        ? "Direct download or automatic email delivery"
        : "Téléchargement direct ou envoi par e-mail",
    },
  ];

  const dataSources = [
    {
      num: "01",
      icon: FileUp,
      foot: "CSV · XLSX",
      title: isEn ? "Manual file import" : "Import manuel de fichiers",
      desc: isEn
        ? "Upload your player exports (CSV, Excel) directly to run an immediate analysis."
        : "Chargez directement vos exports joueurs (CSV, Excel) pour lancer une analyse immédiate.",
    },
    {
      num: "02",
      icon: Database,
      foot: "SQL READ-ONLY",
      title: isEn
        ? "Read-only database account"
        : "Compte base de données en lecture seule",
      desc: isEn
        ? "Connect a strictly read-only account to pull only the required variables, with zero risk of writing to your database."
        : "Connectez un accès strictement en lecture seule (read-only) pour extraire uniquement les variables nécessaires, sans aucun risque d'écriture sur votre base.",
    },
    {
      num: "03",
      icon: Webhook,
      foot: "API REST · WEBHOOK",
      title: isEn
        ? "REST API & real-time Webhook"
        : "API REST & Webhook temps réel",
      desc: isEn
        ? "Automatically sync player activity from your backend through your secured endpoint or an incoming webhook."
        : "Synchronisez automatiquement l'activité de vos parieurs depuis votre backend via votre endpoint sécurisé ou un webhook entrant.",
    },
  ];

  const modeTabs: { id: DemoTab; label: string; icon: React.ComponentType<{ size?: number }> }[] = [
    {
      id: "campaign",
      label: isEn ? "Prepare a campaign" : "Préparer une campagne",
      icon: Sparkles,
    },
    {
      id: "chat",
      label: isEn ? "Chat with the assistant" : "Discuter avec l'assistant",
      icon: MessageSquare,
    },
    {
      id: "automation",
      label: isEn ? "Automate your routines" : "Automatiser vos routines",
      icon: CalendarClock,
    },
  ];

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
            <button type="button" className="ctrl-pill" onClick={onToggleLang} title={isEn ? "Language" : "Langue"}>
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
        {/* 1. Haut de page (Hero) */}
        <section className="lv3-hero">
          <div className="lv3-hero-copy">
            <h1 className="font-editorial">
              {isEn
                ? "Your marketing workspace to reactivate bettors without mistakes."
                : "Votre espace marketing pour relancer vos parieurs sans erreur."}
            </h1>
            <p className="lv3-hero-sub">
              {isEn
                ? "No more manual file sorting or risking contact with a sensitive or self-excluded account. Connect your data, let Kora prepare your campaigns, and automate your weekly routines."
                : "Fini le tri manuel de fichiers et le risque de contacter un compte sensible ou auto-exclu. Connectez vos données, laissez Kora préparer vos campagnes et automatisez vos routines hebdomadaires."}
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
                {isEn ? "Sign in to my workspace" : "Se connecter à mon espace"}
              </ActionButton>
            </div>
          </div>

          <div className="lv3-flow-stage">
            <div className="lv3-stage-glow" aria-hidden="true" />
            <div className="lv3-flow-panel">
              <div className="lv3-flow-rail" aria-hidden="true" />
              {flowSteps.map((step, idx) => {
                const Icon = step.icon;
                return (
                  <div
                    key={step.num}
                    className={`lv3-flow-step ${idx === 1 ? "is-highlight" : ""}`}
                    style={{ animationDelay: `${idx * 90}ms` }}
                  >
                    <div className={`lv3-flow-node ${step.isCompliance ? "is-green" : ""}`}>
                      <Icon size={17} />
                    </div>
                    <div className="lv3-flow-body">
                      <div className="lv3-flow-head">
                        <span className="lv3-flow-num">{step.num}</span>
                        <span className={`lv3-flow-tag ${step.isCompliance ? "is-green" : ""}`}>
                          {step.isCompliance && <Check size={11} />}
                          {step.tag}
                        </span>
                      </div>
                      <strong>{step.title}</strong>
                      <p>{step.desc}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* 2. Section « Comment alimenter Kora » */}
        <section id="landing-sources" className="lv3-sources-band">
          <div className="lv3-section-head is-left">
            <span className="lv3-kicker">
              {isEn ? "How to feed Kora" : "Comment alimenter Kora"}
            </span>
            <h2 className="font-editorial">
              {isEn
                ? "Connect your data to fit your workflow"
                : "Branchez vos données selon votre organisation"}
            </h2>
          </div>

          <div className="lv3-sources-grid">
            {dataSources.map((src) => {
              const Icon = src.icon;
              return (
                <article key={src.num} className="lv3-source-col">
                  <div className="lv3-source-top">
                    <span className="lv3-source-num font-editorial">{src.num}</span>
                    <span className="lv3-source-icon">
                      <Icon size={18} />
                    </span>
                  </div>
                  <h3>{src.title}</h3>
                  <p>{src.desc}</p>
                  <div className="lv3-source-foot">{src.foot}</div>
                </article>
              );
            })}
          </div>
        </section>

        {/* 3. Section « Ce que vous pouvez faire sur la plateforme » */}
        <section id="landing-modes" className="lv3-showcase-section">
          <div className="lv3-section-head">
            <span className="lv3-kicker">
              {isEn ? "What you can do on the platform" : "Ce que vous pouvez faire sur la plateforme"}
            </span>
            <h2 className="font-editorial">
              {isEn ? "Three ways to work with Kora" : "Trois façons de travailler avec Kora"}
            </h2>
          </div>

          <div className="lv3-seg-tabs" role="tablist" aria-label={isEn ? "Platform modes" : "Modes de la plateforme"}>
            {modeTabs.map((tab) => {
              const Icon = tab.icon;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={demoTab === tab.id}
                  className={`lv3-seg-btn ${demoTab === tab.id ? "is-active" : ""}`}
                  onClick={() => setDemoTab(tab.id)}
                >
                  <Icon size={14} />
                  <span>{tab.label}</span>
                </button>
              );
            })}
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
              <aside className="lv3-mini-sidebar">
                <div className="lv3-mini-brand">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img className="kora-logo-img logo-for-light" src="/kora_logo_light_bg.png" alt="Kora" />
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img className="kora-logo-img logo-for-dark" src="/kora_logo_dark_bg.png" alt="Kora" />
                </div>
                {modeTabs.map((tab) => {
                  const Icon = tab.icon;
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      className={`lv3-mini-nav-item ${demoTab === tab.id ? "is-active" : ""}`}
                      onClick={() => setDemoTab(tab.id)}
                    >
                      <Icon size={13} />
                      <span>
                        {tab.id === "campaign"
                          ? isEn ? "Campaigns" : "Campagnes"
                          : tab.id === "chat"
                            ? isEn ? "Assistant" : "Assistant"
                            : isEn ? "Routines" : "Routines"}
                      </span>
                    </button>
                  );
                })}
              </aside>

              <div className="lv3-app-canvas mask-reveal" key={demoTab}>
                {demoTab === "campaign" && (
                  <div className="lv3-canvas-mode">
                    <div className="lv3-canvas-toolbar">
                      <div className="lv3-mode-lead">
                        <strong>{isEn ? "Prepare a campaign" : "Préparer une campagne"}</strong>
                        <p>
                          {isEn
                            ? "Kora identifies your inactive bettors, automatically excludes sensitive or self-excluded accounts, picks the match of the day, and generates the visual (PNG) and SMS draft ready for review."
                            : "Kora identifie vos parieurs inactifs, exclut automatiquement les comptes sensibles ou auto-exclus, choisit l'affiche du jour et génère le visuel (PNG) ainsi que le texte SMS prêt à relire."}
                        </p>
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
                        <strong>{isEn ? "PNG Poster" : "Affiche PNG"}</strong>
                        <span>{isEn ? "Match of the day" : "Match du jour"}</span>
                      </div>
                      <div className="lv3-deliv-tile">
                        <span className="lv3-deliv-icon">
                          <MessageSquare size={17} />
                        </span>
                        <strong>{isEn ? "SMS draft" : "SMS prêt à relire"}</strong>
                        <span>{isEn ? "Editable short copy" : "Texte court modifiable"}</span>
                      </div>
                      <div className="lv3-deliv-tile">
                        <span className="lv3-deliv-icon is-green">
                          <FileSpreadsheet size={17} />
                        </span>
                        <strong>{isEn ? "Excel list" : "Liste Excel"}</strong>
                        <span>{isEn ? "Inactive, RG excluded" : "Inactifs hors comptes sensibles"}</span>
                      </div>
                    </div>
                  </div>
                )}

                {demoTab === "chat" && (
                  <div className="lv3-canvas-mode">
                    <div className="lv3-mode-lead">
                      <strong>{isEn ? "Chat with the assistant" : "Discuter avec l'assistant"}</strong>
                      <p>
                        {isEn
                          ? "Ask questions in plain language about your player segments, request a quick analysis, or generate marketing copy variations."
                          : "Posez vos questions en langage naturel sur vos segments joueurs, demandez une analyse rapide ou faites rédiger des variantes d'accroches marketing."}
                      </p>
                    </div>

                    <div className="lv3-chat-preview">
                      <div className="lv3-chat-user">
                        {isEn
                          ? "Who did not bet on football this weekend? Draft one SMS hook."
                          : "Qui n'a pas parié ce week-end sur le football ? Propose une accroche SMS."}
                      </div>

                      <div className="lv3-answer-panel">
                        <div className="lv3-answer-head">
                          <span className="lv3-answer-dot" />
                          <span>{isEn ? "Kora · Analysis" : "Kora · Analyse"}</span>
                        </div>
                        <div className="lv3-answer-metric">
                          <span className="lv3-answer-figure font-editorial">
                            {isEn ? "312" : "312"}
                          </span>
                          <span className="lv3-answer-unit">
                            {isEn
                              ? "inactive players · self-excluded filtered out"
                              : "joueurs inactifs · hors auto-exclus"}
                          </span>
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
                        <div className="lv3-chat-draft">
                          <strong>{isEn ? "Suggested SMS:" : "Accroche proposée :"}</strong>{" "}
                          {isEn
                            ? "Big match tonight! Come back and place your bet on your platform. 18+"
                            : "Grande affiche ce soir ! Revenez placer votre pari sur votre plateforme. 18+"}
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                {demoTab === "automation" && (
                  <div className="lv3-canvas-mode">
                    <div className="lv3-mode-lead">
                      <strong>{isEn ? "Automate your routines" : "Automatiser vos routines"}</strong>
                      <p>
                        {isEn
                          ? "Schedule your recurring scenarios so Kora prepares your player lists and campaign assets every week without manual work."
                          : "Programmez vos scénarios récurrents pour que Kora prépare chaque semaine vos listes et supports sans action manuelle de votre part."}
                      </p>
                    </div>

                    <div className="lv3-schedule-card">
                      <div className="lv3-schedule-head">
                        <span className="lv3-bell-circle">
                          <Bell size={18} />
                        </span>
                        <div>
                          <strong>
                            {isEn
                              ? "Every Monday at 9:00 AM — Weekly pack prepared"
                              : "Chaque lundi à 9h00 — Pack hebdomadaire préparé"}
                          </strong>
                          <span>
                            {isEn
                              ? "Ready in your workspace and sent to your inbox"
                              : "Disponible dans votre espace et transmis par e-mail"}
                          </span>
                        </div>
                      </div>
                      <div className="lv3-attachments">
                        <span><Paperclip size={12} /> Affiche.png</span>
                        <span><Paperclip size={12} /> SMS.txt</span>
                        <span><Paperclip size={12} /> {isEn ? "Target_players.xlsx" : "Joueurs_cibles.xlsx"}</span>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </section>

        {/* 4. Section « Contrôle et livraison » */}
        <section id="landing-control" className="lv3-control-section">
          <div className="lv3-section-head is-left">
            <span className="lv3-kicker">
              {isEn ? "Control and delivery" : "Contrôle et livraison"}
            </span>
            <h2 className="font-editorial">
              {isEn
                ? "Human approval and flexible delivery"
                : "Validation humaine et réception flexible"}
            </h2>
          </div>

          <div className="lv3-control-grid">
            <div className="lv3-control-col">
              <div className="lv3-control-icon is-green">
                <ShieldCheck size={20} />
              </div>
              <h3>
                {isEn
                  ? "Zero automatic sending to players"
                  : "Zéro envoi automatique aux joueurs"}
              </h3>
              <p>
                {isEn
                  ? "Kora prepares, you approve. No message is ever sent without your green light."
                  : "Kora prépare, vous validez. Aucun message n'est jamais expédié sans votre feu vert."}
              </p>
              <div className="lv3-control-pills">
                <span className="lv3-status-pill is-green">
                  <Lock size={13} />
                  {isEn
                    ? "Manual approval required before sending"
                    : "Validation manuelle requise avant tout envoi"}
                </span>
              </div>
            </div>

            <div className="lv3-control-col">
              <div className="lv3-control-icon">
                <Download size={20} />
              </div>
              <h3>
                {isEn ? "Two retrieval modes" : "Deux modes de récupération"}
              </h3>
              <p>
                {isEn
                  ? "Download your files (PNG visual, SMS text, Excel list) directly from your workspace, or receive your deliverables automatically by email as soon as they are ready."
                  : "Téléchargez vos fichiers (visuel PNG, texte SMS, liste Excel) directement depuis votre espace, ou recevez automatiquement vos livrables par e-mail dès qu'ils sont prêts."}
              </p>
              <div className="lv3-control-pills">
                <span className="lv3-status-pill">
                  <Download size={13} />
                  {isEn ? "Direct download" : "Téléchargement direct"}
                </span>
                <span className="lv3-status-pill">
                  <Mail size={13} />
                  {isEn ? "Email delivery" : "Envoi par e-mail"}
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* 5. Pied de page (CTA final) */}
        <section className="lv3-final-cta">
          <div className="lv3-final-glow" aria-hidden="true" />
          <h2 className="font-editorial">
            {isEn ? "Your workspace is ready." : "Votre espace de travail est prêt."}
          </h2>
          <p className="lv3-final-sub">
            {isEn
              ? "Sign in with your credentials to import your data or launch your first campaign."
              : "Connectez-vous avec vos identifiants pour importer vos données ou lancer votre première campagne."}
          </p>
          <ActionButton
            type="button"
            variant="primary"
            size="hero"
            icon={<ArrowRight size={17} />}
            onClick={onGoLogin}
          >
            {isEn ? "Sign in to my workspace" : "Se connecter à mon espace"}
          </ActionButton>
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
