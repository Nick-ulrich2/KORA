"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { tr } from "@/lib/i18n";
import type { Lang } from "@/lib/types";

const CONSENT_KEY = "kora_cookie_consent";
const PLAUSIBLE_DOMAIN = process.env.NEXT_PUBLIC_PLAUSIBLE_DOMAIN || "";
const PLAUSIBLE_SCRIPT_ID = "kora-plausible-script";

type ConsentValue = "essential" | "all";

function loadPlausibleScript(domain: string) {
  if (!domain || typeof document === "undefined") return;
  if (document.getElementById(PLAUSIBLE_SCRIPT_ID)) return;
  const script = document.createElement("script");
  script.id = PLAUSIBLE_SCRIPT_ID;
  script.defer = true;
  script.dataset.domain = domain;
  script.src = "https://plausible.io/js/script.js";
  document.head.appendChild(script);
}

export function CookieBanner() {
  const [visible, setVisible] = useState(false);
  const [lang, setLang] = useState<Lang>("fr");

  useEffect(() => {
    const savedLang = (localStorage.getItem("kora_lang") as Lang | null) || "fr";
    setLang(savedLang === "en" ? "en" : "fr");
    const saved = localStorage.getItem(CONSENT_KEY) as ConsentValue | null;
    if (saved === "all") {
      loadPlausibleScript(PLAUSIBLE_DOMAIN);
      return;
    }
    if (saved === "essential") {
      return;
    }
    setVisible(true);
  }, []);

  const choose = (choice: ConsentValue) => {
    localStorage.setItem(CONSENT_KEY, choice);
    if (choice === "all") {
      loadPlausibleScript(PLAUSIBLE_DOMAIN);
    }
    setVisible(false);
  };

  if (!visible) return null;

  return (
    <aside className="cookie-banner" role="dialog" aria-label={tr(lang, "cookie_title")}>
      <div className="cookie-banner-copy">
        <div className="cookie-banner-title">{tr(lang, "cookie_title")}</div>
        <p>
          {tr(lang, "cookie_desc")}{" "}
          <Link href="/privacy" className="legal-link">
            {tr(lang, "legal_privacy")}
          </Link>
        </p>
      </div>
      <div className="cookie-banner-actions">
        <button type="button" className="btn-outline sm" onClick={() => choose("essential")}>
          {tr(lang, "cookie_essential")}
        </button>
        <button type="button" className="btn-primary sm" onClick={() => choose("all")}>
          {tr(lang, "cookie_accept")}
        </button>
      </div>
    </aside>
  );
}
