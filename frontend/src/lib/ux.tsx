"use client";

import React, { useEffect, useRef, useState } from "react";

/** 1. Pulsation de confirmation visible (halo émeraude ou cramoisi). */
export function triggerConfirmPulse(
  el: HTMLElement | null | undefined,
  variant: "crimson" | "teal" = "teal"
) {
  if (!el) return;
  const cls = variant === "teal" ? "confirm-pulse-teal" : "confirm-pulse";
  el.classList.remove("confirm-pulse", "confirm-pulse-teal");
  void el.offsetWidth;
  el.classList.add(cls);
  window.setTimeout(() => el.classList.remove(cls), 650);
}

/** 3. Enchaînement d'icônes avec léger flou (Blur Morph). */
export function MorphIcon({
  morphKey,
  children,
}: {
  morphKey: string | number | boolean;
  children: React.ReactNode;
}) {
  const [renderedKey, setRenderedKey] = useState(morphKey);
  const [renderedChild, setRenderedChild] = useState(children);
  const [phase, setPhase] = useState<"in" | "out">("in");

  useEffect(() => {
    if (morphKey === renderedKey) {
      setRenderedChild(children);
      return;
    }
    setPhase("out");
    const timer = window.setTimeout(() => {
      setRenderedKey(morphKey);
      setRenderedChild(children);
      setPhase("in");
    }, 110);
    return () => window.clearTimeout(timer);
  }, [morphKey, renderedKey, children]);

  return (
    <span className={`icon-morph-target ${phase === "out" ? "icon-morph-out" : "icon-morph-in"}`}>
      {renderedChild}
    </span>
  );
}

/** 4. Résistance élastique en bout de défilement (Rubber-band overscroll). */
export function useElasticOverscroll<T extends HTMLElement>() {
  const ref = useRef<T | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let offset = 0;
    let resetTimer: number | null = null;

    const release = () => {
      offset = 0;
      el.classList.remove("rubber-dragging");
      el.style.transform = "";
    };

    const onWheel = (ev: WheelEvent) => {
      const atTop = el.scrollTop <= 0 && ev.deltaY < 0;
      const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 1 && ev.deltaY > 0;
      if (!atTop && !atBottom) return;
      el.classList.add("rubber-target", "rubber-dragging");
      const delta = Math.sign(-ev.deltaY) * Math.min(12, Math.abs(ev.deltaY) * 0.16);
      offset = Math.max(-22, Math.min(22, offset + delta));
      el.style.transform = `translateY(${offset.toFixed(1)}px)`;
      if (resetTimer) window.clearTimeout(resetTimer);
      resetTimer = window.setTimeout(release, 115);
    };

    el.addEventListener("wheel", onWheel, { passive: true });
    return () => {
      el.removeEventListener("wheel", onWheel);
      if (resetTimer) window.clearTimeout(resetTimer);
    };
  }, []);

  return ref;
}

/** 2. Agrandissement continu FLIP de l'affiche HD (l'œil ne la perd jamais de vue). */
export function PosterFlipLightbox({
  open,
  src,
  originRect,
  onClose,
}: {
  open: boolean;
  src: string;
  originRect: DOMRect | null;
  onClose: () => void;
}) {
  const imgRef = useRef<HTMLImageElement | null>(null);
  const [visible, setVisible] = useState(false);
  const [backdropOn, setBackdropOn] = useState(false);

  useEffect(() => {
    if (!open) return;
    setVisible(true);
    const raf = window.requestAnimationFrame(() => {
      const img = imgRef.current;
      if (img && originRect && originRect.width > 0) {
        img.style.transition = "none";
        img.style.transform = "";
        const target = img.getBoundingClientRect();
        const dx = originRect.left + originRect.width / 2 - (target.left + target.width / 2);
        const dy = originRect.top + originRect.height / 2 - (target.top + target.height / 2);
        const sx = originRect.width / Math.max(1, target.width);
        const sy = originRect.height / Math.max(1, target.height);
        img.style.transform = `translate(${dx}px, ${dy}px) scale(${sx}, ${sy})`;
        void img.offsetWidth;
        img.style.transition = "transform 0.36s cubic-bezier(0.22, 1, 0.36, 1)";
        img.style.transform = "translate(0, 0) scale(1)";
      }
      setBackdropOn(true);
    });
    return () => window.cancelAnimationFrame(raf);
  }, [open, originRect]);

  const handleClose = () => {
    setBackdropOn(false);
    const img = imgRef.current;
    const thumb = document.getElementById("poster-img");
    const dest = thumb ? thumb.getBoundingClientRect() : originRect;
    if (img && dest && dest.width > 0) {
      const baseW = img.offsetWidth || 1;
      const baseH = img.offsetHeight || 1;
      const centerL = (window.innerWidth - baseW) / 2;
      const centerT = (window.innerHeight - baseH) / 2;
      const dx = dest.left + dest.width / 2 - (centerL + baseW / 2);
      const dy = dest.top + dest.height / 2 - (centerT + baseH / 2);
      const sx = Math.max(0.1, dest.width / baseW);
      const sy = Math.max(0.1, dest.height / baseH);
      img.style.transition = "transform 0.28s cubic-bezier(0.4, 0, 0.2, 1)";
      img.style.transform = `translate(${dx}px, ${dy}px) scale(${sx}, ${sy})`;
    }
    window.setTimeout(() => {
      setVisible(false);
      onClose();
    }, 260);
  };

  useEffect(() => {
    if (!open) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") handleClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  if (!open && !visible) return null;

  return (
    <div
      id="poster-lightbox"
      className={`poster-lightbox ${backdropOn ? "open" : ""}`}
      role="dialog"
      aria-modal="true"
      onClick={handleClose}
    >
      <button
        type="button"
        className="lightbox-close-btn"
        aria-label="Fermer"
        onClick={(ev) => {
          ev.stopPropagation();
          handleClose();
        }}
      >
        ×
      </button>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img ref={imgRef} id="poster-lightbox-img" src={src} alt="Affiche campagne agrandie" />
    </div>
  );
}

/** Barre de progression campagne : démarre lentement puis accélère et termine à 100 % avec le résultat. */
export function CampaignProgressBar({
  active,
  finishing = false,
  title,
  stages,
  doneLabel,
}: {
  active: boolean;
  finishing?: boolean;
  title: string;
  stages: string[];
  doneLabel: string;
}) {
  const [pct, setPct] = useState(4);

  useEffect(() => {
    if (!active && !finishing) {
      setPct(4);
      return;
    }
    if (finishing) {
      setPct(100);
      return;
    }
    const start = Date.now();
    setPct(4);
    const id = window.setInterval(() => {
      const t = (Date.now() - start) / 1000;
      let target = 4;
      if (t < 3.5) {
        // Démarrage volontairement lent et progressif (4 % → 18 %).
        target = 4 + (t / 3.5) * 14;
      } else if (t < 11) {
        // Accélération nette au milieu (18 % → 72 %).
        const u = (t - 3.5) / 7.5;
        target = 18 + Math.pow(u, 0.85) * 54;
      } else {
        // Continue d'avancer jusqu'à 92 % sans se bloquer.
        target = 72 + 20 * (1 - Math.exp(-(t - 11) / 10));
      }
      setPct(Math.min(92, Math.round(target)));
    }, 120);
    return () => window.clearInterval(id);
  }, [active, finishing]);

  if (!active && !finishing) return null;

  const idx = finishing
    ? stages.length - 1
    : pct < 22
    ? 0
    : pct < 50
    ? 1
    : pct < 78
    ? 2
    : Math.min(3, stages.length - 1);
  const stageText = finishing ? doneLabel : stages[idx] || stages[0] || title;

  return (
    <div className="campaign-progress-card mask-reveal" role="status" aria-live="polite">
      <div className="campaign-progress-head">
        <span className="campaign-progress-title">
          {!finishing && <span className="doherty-spinner" />}
          <span>{finishing ? doneLabel : title}</span>
        </span>
        <span className="campaign-progress-pct">{`${pct} %`}</span>
      </div>
      <div
        className="campaign-progress-track"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
      >
        <div
          className={`campaign-progress-fill ${finishing ? "is-finishing" : ""}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="campaign-progress-stage">{stageText}</div>
    </div>
  );
}

/** Barre globale automatique affichée après 3 s d'attente sur n'importe quelle action. */
export function GlobalSlowProgressBar({
  phase,
  title,
  subtitle,
  doneLabel,
}: {
  phase: "idle" | "active" | "finishing";
  title: string;
  subtitle: string;
  doneLabel: string;
}) {
  const [pct, setPct] = useState(6);

  useEffect(() => {
    if (phase === "idle") {
      setPct(6);
      return;
    }
    if (phase === "finishing") {
      setPct(100);
      return;
    }
    const start = Date.now();
    setPct(6);
    const id = window.setInterval(() => {
      const t = (Date.now() - start) / 1000;
      let target = 6;
      if (t < 3.0) {
        target = 6 + (t / 3.0) * 16;
      } else if (t < 9.5) {
        const u = (t - 3.0) / 6.5;
        target = 22 + Math.pow(u, 0.85) * 52;
      } else {
        target = 74 + 19 * (1 - Math.exp(-(t - 9.5) / 10));
      }
      setPct(Math.min(93, Math.round(target)));
    }, 120);
    return () => window.clearInterval(id);
  }, [phase]);

  if (phase === "idle") return null;

  return (
    <div className="global-slow-bar" role="status" aria-live="polite">
      <div className="global-slow-top-track">
        <div
          className={`global-slow-top-fill ${phase === "finishing" ? "is-finishing" : ""}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="global-slow-pill">
        {phase === "active" && <span className="doherty-spinner" />}
        <div className="global-slow-text">
          <strong>{phase === "finishing" ? doneLabel : title}</strong>
          <span>{`${phase === "finishing" ? "" : `${subtitle} · `}${pct} %`}</span>
        </div>
      </div>
    </div>
  );
}

/** Logo Kora affiché dans l'en-tête quand la barre latérale gauche est fermée ou sur mobile. */
export function HeaderBrandLogo({ showOnDesktop }: { showOnDesktop: boolean }) {
  return (
    <div className={`kora-logo-wrap xs header-brand-logo ${showOnDesktop ? "show-desktop" : ""}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img className="kora-logo-img logo-for-light" src="/kora_logo_light_bg.png" alt="Kora" />
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img className="kora-logo-img logo-for-dark" src="/kora_logo_dark_bg.png" alt="Kora" />
    </div>
  );
}
