"use client";

import React, { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { tr } from "@/lib/i18n";
import type { Lang } from "@/lib/types";

interface TourStepDef {
  selector: string;
  fallbackSelector?: string;
  inSidebar: boolean;
  titleKey:
    | "tour_s1_title"
    | "tour_s2_title"
    | "tour_s3_title"
    | "tour_s4_title"
    | "tour_s5_title";
  descKey:
    | "tour_s1_desc"
    | "tour_s2_desc"
    | "tour_s3_desc"
    | "tour_s4_desc"
    | "tour_s5_desc";
}

const TOUR_STEPS: TourStepDef[] = [
  {
    selector: ".tenant-box",
    inSidebar: true,
    titleKey: "tour_s1_title",
    descKey: "tour_s1_desc",
  },
  {
    selector: "#nav-campaigns-btn",
    inSidebar: true,
    titleKey: "tour_s2_title",
    descKey: "tour_s2_desc",
  },
  {
    selector: "#nav-chat-btn",
    inSidebar: true,
    titleKey: "tour_s3_title",
    descKey: "tour_s3_desc",
  },
  {
    selector: "#nav-settings-menu-btn",
    inSidebar: true,
    titleKey: "tour_s4_title",
    descKey: "tour_s4_desc",
  },
  {
    selector: "#prepare-campaign-now-btn",
    fallbackSelector: ".settings-header",
    inSidebar: false,
    titleKey: "tour_s5_title",
    descKey: "tour_s5_desc",
  },
];

interface RectBox {
  top: number;
  left: number;
  width: number;
  height: number;
}

export function OnboardingTour({
  open,
  lang,
  onSetMobileMenu,
  onClose,
}: {
  open: boolean;
  lang: Lang;
  onSetMobileMenu: (open: boolean) => void;
  onClose: () => void;
}) {
  const [mounted, setMounted] = useState(false);
  const [stepIndex, setStepIndex] = useState(0);
  const [targetRect, setTargetRect] = useState<RectBox | null>(null);
  const [viewport, setViewport] = useState({ w: 1200, h: 800 });

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (open) setStepIndex(0);
  }, [open]);

  const measureCurrent = useCallback(() => {
    if (typeof window === "undefined") return;
    setViewport({ w: window.innerWidth, h: window.innerHeight });
    const step = TOUR_STEPS[stepIndex];
    if (!step) return;
    const el =
      (document.querySelector(step.selector) as HTMLElement | null) ||
      (step.fallbackSelector
        ? (document.querySelector(step.fallbackSelector) as HTMLElement | null)
        : null);
    if (!el) {
      setTargetRect(null);
      return;
    }
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) {
      setTargetRect(null);
      return;
    }
    const pad = 6;
    setTargetRect({
      top: Math.max(4, r.top - pad),
      left: Math.max(4, r.left - pad),
      width: Math.min(window.innerWidth - 8, r.width + pad * 2),
      height: Math.min(window.innerHeight - 8, r.height + pad * 2),
    });
  }, [stepIndex]);

  useEffect(() => {
    if (!open) return;
    const step = TOUR_STEPS[stepIndex];
    const isMobile = window.innerWidth <= 860;
    if (isMobile && step) {
      onSetMobileMenu(step.inSidebar);
    }
    const delay = isMobile ? 250 : 60;
    const t = window.setTimeout(measureCurrent, delay);
    window.addEventListener("resize", measureCurrent);
    window.addEventListener("scroll", measureCurrent, true);
    return () => {
      window.clearTimeout(t);
      window.removeEventListener("resize", measureCurrent);
      window.removeEventListener("scroll", measureCurrent, true);
    };
  }, [open, stepIndex, measureCurrent, onSetMobileMenu]);

  useEffect(() => {
    if (!open) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        onSetMobileMenu(false);
        onClose();
      } else if (ev.key === "ArrowRight") {
        if (stepIndex < TOUR_STEPS.length - 1) setStepIndex((i) => i + 1);
      } else if (ev.key === "ArrowLeft") {
        if (stepIndex > 0) setStepIndex((i) => i - 1);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, stepIndex, onClose, onSetMobileMenu]);

  if (!open || !mounted) return null;

  const step = TOUR_STEPS[stepIndex];
  const isMobile = viewport.w <= 860;
  const isFirst = stepIndex === 0;
  const isLast = stepIndex === TOUR_STEPS.length - 1;

  // Position de la bulle coachmark sur bureau (à droite de la sidebar ou sous la cible).
  let cardStyle: React.CSSProperties = {};
  if (!isMobile && targetRect) {
    const cardW = 328;
    const spaceRight = viewport.w - (targetRect.left + targetRect.width);
    if (spaceRight >= cardW + 28) {
      cardStyle = {
        left: `${targetRect.left + targetRect.width + 18}px`,
        top: `${Math.min(Math.max(20, targetRect.top - 10), viewport.h - 230)}px`,
        width: `${cardW}px`,
      };
    } else {
      cardStyle = {
        left: `${Math.min(Math.max(20, targetRect.left + targetRect.width - cardW), viewport.w - cardW - 20)}px`,
        top: `${Math.min(targetRect.top + targetRect.height + 16, viewport.h - 230)}px`,
        width: `${cardW}px`,
      };
    }
  }

  const finish = () => {
    onSetMobileMenu(false);
    onClose();
  };

  return createPortal(
    <div className="tour-overlay" role="dialog" aria-modal="true" aria-label={tr(lang, step.titleKey)}>
      {targetRect && (
        <div
          className="tour-spotlight"
          style={{
            top: targetRect.top,
            left: targetRect.left,
            width: targetRect.width,
            height: targetRect.height,
          }}
        />
      )}
      {!targetRect && <div className="tour-dim-fallback" />}

      <div
        className={`tour-coachmark ${isMobile ? "is-mobile" : ""}`}
        style={cardStyle}
      >
        <div className="tour-coach-head">
          <div className="tour-dots" aria-label={`${stepIndex + 1} / ${TOUR_STEPS.length}`}>
            {TOUR_STEPS.map((_, idx) => (
              <span
                key={idx}
                className={`tour-dot ${idx === stepIndex ? "is-active" : idx < stepIndex ? "is-done" : ""}`}
              />
            ))}
          </div>
          <button
            type="button"
            className="icon-btn tour-close-btn"
            onClick={finish}
            aria-label={tr(lang, "tour_skip")}
          >
            <X size={15} />
          </button>
        </div>

        <h3 className="tour-title">{tr(lang, step.titleKey)}</h3>
        <p className="tour-desc">{tr(lang, step.descKey)}</p>

        <div className="tour-footer">
          <button type="button" className="tour-skip-btn" onClick={finish}>
            {tr(lang, "tour_skip")}
          </button>
          <div className="tour-nav-btns">
            {!isFirst && (
              <button
                type="button"
                className="btn-outline xs"
                onClick={() => setStepIndex((i) => Math.max(0, i - 1))}
              >
                {tr(lang, "tour_prev")}
              </button>
            )}
            <button
              type="button"
              className="btn-primary xs"
              onClick={() => {
                if (isLast) finish();
                else setStepIndex((i) => i + 1);
              }}
            >
              {isLast ? tr(lang, "tour_done") : tr(lang, "tour_next")}
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body
  );
}
