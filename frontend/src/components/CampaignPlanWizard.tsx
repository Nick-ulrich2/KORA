"use client";

import React, { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Check, Plus, X } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { tr } from "@/lib/i18n";
import type { CampaignPlan, Lang, SettingsPayload } from "@/lib/types";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/;

const EXAMPLES_FR = {
  s1: [
    "Faire revenir les joueurs qui n'ont plus misé depuis 30 jours.",
    "Augmenter les paris avant les grandes affiches du week-end.",
    "Fidéliser nos parieurs réguliers pour éviter qu'ils ne partent.",
  ],
  s2: [
    "Relancer les amateurs de football avant les matchs de Ligue des Champions.",
    "Encourager les joueurs VIP à revenir sur les paris en direct.",
    "Proposer une relance douce aux joueurs casino et Aviator.",
  ],
  s3: [
    "Ramener au moins 150 joueurs actifs d'ici la fin du mois.",
    "Faire baisser le nombre de joueurs inactifs de 10 %.",
    "Obtenir une hausse visible des mises sur les 30 prochains jours.",
  ],
};

const EXAMPLES_EN = {
  s1: [
    "Bring back players who have not placed a bet for 30 days.",
    "Increase bets ahead of major weekend fixtures.",
    "Keep regular bettors engaged so they stay active.",
  ],
  s2: [
    "Reach football fans before Champions League games.",
    "Encourage VIP players to return for live betting.",
    "Send a light reminder to casino and Aviator players.",
  ],
  s3: [
    "Bring back at least 150 active players this month.",
    "Reduce inactive players by 10%.",
    "See a clear lift in total bets over the next 30 days.",
  ],
};

export function CampaignPlanWizard({
  open,
  lang,
  activeSlug,
  settings,
  initialPlan,
  onClose,
  onSaved,
  onToast,
  onUnauthorized,
}: {
  open: boolean;
  lang: Lang;
  activeSlug: string;
  settings: SettingsPayload | null;
  initialPlan: CampaignPlan | null;
  onClose: () => void;
  onSaved: () => Promise<void>;
  onToast: (msg: string, isError?: boolean) => void;
  onUnauthorized: () => void;
}) {
  const [step, setStep] = useState<number>(1);
  const [returnToRecap, setReturnToRecap] = useState(false);
  const [generalObjective, setGeneralObjective] = useState("");
  const [specificObjectives, setSpecificObjectives] = useState("");
  const [goalTarget, setGoalTarget] = useState("");
  const [durationDays, setDurationDays] = useState(30);
  const [frequency, setFrequency] = useState<"daily" | "weekly" | "monthly">("weekly");
  const [day, setDay] = useState("Vendredi");
  const [time, setTime] = useState("14:00");
  const [recipients, setRecipients] = useState<string[]>([]);
  const [emailInput, setEmailInput] = useState("");
  const [stepError, setStepError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setStep(1);
    setReturnToRecap(false);
    setStepError("");
    setGeneralObjective(initialPlan?.general_objective || "");
    setSpecificObjectives(initialPlan?.specific_objectives || "");
    setGoalTarget(initialPlan?.goal_target || "");
    setDurationDays(initialPlan?.duration_days || 30);
    setFrequency(initialPlan?.schedule_frequency || settings?.schedule.frequency || "weekly");
    setDay(initialPlan?.schedule_day || settings?.schedule.day || "Vendredi");
    setTime(initialPlan?.schedule_time || settings?.schedule.time || "14:00");
    setRecipients(
      (settings?.schedule.recipients || []).map((r) => r.recipient_email)
    );
    setEmailInput("");
  }, [open, initialPlan, settings]);

  useEffect(() => {
    if (!open) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const ex = lang === "en" ? EXAMPLES_EN : EXAMPLES_FR;
  const freqLabel =
    frequency === "daily"
      ? tr(lang, "freq_daily")
      : frequency === "monthly"
      ? tr(lang, "freq_monthly")
      : tr(lang, "freq_weekly");

  const addEmailToList = () => {
    const clean = emailInput.trim().toLowerCase();
    if (!clean) return;
    if (!EMAIL_RE.test(clean)) {
      setStepError(tr(lang, "val_email_invalid"));
      return;
    }
    setStepError("");
    if (!recipients.includes(clean)) {
      setRecipients((prev) => [...prev, clean]);
    }
    setEmailInput("");
  };

  const validateAndNext = () => {
    setStepError("");
    if (step === 1 && generalObjective.trim().length < 3) {
      setStepError(tr(lang, "wiz_err_short"));
      return;
    }
    if (step === 2 && specificObjectives.trim().length < 3) {
      setStepError(tr(lang, "wiz_err_short"));
      return;
    }
    if (step === 3 && goalTarget.trim().length < 2) {
      setStepError(tr(lang, "wiz_err_short"));
      return;
    }
    if (step === 4) {
      if (Number.isNaN(durationDays) || durationDays < 1 || durationDays > 365) {
        setStepError(tr(lang, "wiz_err_days"));
        return;
      }
      if (!TIME_RE.test(time.trim())) {
        setStepError(tr(lang, "val_time_invalid"));
        return;
      }
    }
    if (step === 5 && emailInput.trim()) {
      const clean = emailInput.trim().toLowerCase();
      if (!EMAIL_RE.test(clean)) {
        setStepError(tr(lang, "val_email_invalid"));
        return;
      }
      if (!recipients.includes(clean)) {
        setRecipients((prev) => [...prev, clean]);
      }
      setEmailInput("");
    }
    if (returnToRecap) {
      setReturnToRecap(false);
      setStep(6);
      return;
    }
    setStep((s) => Math.min(6, s + 1));
  };

  const handleActivate = async () => {
    setSaving(true);
    setStepError("");
    try {
      await apiFetch(
        `/api/v1/workspace/${activeSlug}/plan`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            general_objective: generalObjective.trim(),
            specific_objectives: specificObjectives.trim(),
            goal_target: goalTarget.trim(),
            duration_days: durationDays,
            schedule_frequency: frequency,
            schedule_day: day,
            schedule_time: time.trim(),
            recipient_emails: recipients,
          }),
        },
        onUnauthorized
      );
      await onSaved();
      onToast(tr(lang, "toast_plan_saved"));
      onClose();
    } catch (err) {
      setStepError(err instanceof Error ? err.message : "Erreur");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        id="campaign-plan-wizard"
        className="modal-card wizard-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="wizard-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="wizard-top">
          <div>
            <span className="wizard-step-tag">
              {`${tr(lang, "wiz_step_label")} ${step} / 6`}
            </span>
            <div className="wizard-steps-bar" aria-hidden="true">
              {[1, 2, 3, 4, 5, 6].map((n) => (
                <span key={n} className={`wizard-bar-seg ${n <= step ? "active" : ""}`} />
              ))}
            </div>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label={tr(lang, "close")}>
            <X size={17} />
          </button>
        </div>

        <div className="wizard-body">
          {step === 1 && (
            <>
              <h2 id="wizard-title">{tr(lang, "wiz_s1_title")}</h2>
              <p className="wizard-desc">{tr(lang, "wiz_s1_desc")}</p>
              <div className="field">
                <textarea
                  id="wiz-general-input"
                  rows={3}
                  value={generalObjective}
                  onChange={(e) => setGeneralObjective(e.target.value)}
                  placeholder={tr(lang, "wiz_s1_ph")}
                />
              </div>
              <div className="wizard-examples-label">{tr(lang, "wiz_examples_label")}</div>
              <div className="wizard-examples">
                {ex.s1.map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    className="wizard-example-chip"
                    onClick={() => {
                      setGeneralObjective(sample);
                      setStepError("");
                    }}
                  >
                    {sample}
                  </button>
                ))}
              </div>
            </>
          )}

          {step === 2 && (
            <>
              <h2 id="wizard-title">{tr(lang, "wiz_s2_title")}</h2>
              <p className="wizard-desc">{tr(lang, "wiz_s2_desc")}</p>
              <div className="field">
                <textarea
                  id="wiz-specific-input"
                  rows={3}
                  value={specificObjectives}
                  onChange={(e) => setSpecificObjectives(e.target.value)}
                  placeholder={tr(lang, "wiz_s2_ph")}
                />
              </div>
              <div className="wizard-examples-label">{tr(lang, "wiz_examples_label")}</div>
              <div className="wizard-examples">
                {ex.s2.map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    className="wizard-example-chip"
                    onClick={() => {
                      setSpecificObjectives(sample);
                      setStepError("");
                    }}
                  >
                    {sample}
                  </button>
                ))}
              </div>
            </>
          )}

          {step === 3 && (
            <>
              <h2 id="wizard-title">{tr(lang, "wiz_s3_title")}</h2>
              <p className="wizard-desc">{tr(lang, "wiz_s3_desc")}</p>
              <div className="field">
                <textarea
                  id="wiz-goal-input"
                  rows={3}
                  value={goalTarget}
                  onChange={(e) => setGoalTarget(e.target.value)}
                  placeholder={tr(lang, "wiz_s3_ph")}
                />
              </div>
              <div className="wizard-examples-label">{tr(lang, "wiz_examples_label")}</div>
              <div className="wizard-examples">
                {ex.s3.map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    className="wizard-example-chip"
                    onClick={() => {
                      setGoalTarget(sample);
                      setStepError("");
                    }}
                  >
                    {sample}
                  </button>
                ))}
              </div>
            </>
          )}

          {step === 4 && (
            <>
              <h2 id="wizard-title">{tr(lang, "wiz_s4_title")}</h2>
              <p className="wizard-desc">{tr(lang, "wiz_s4_desc")}</p>
              <div className="wizard-duration-presets">
                {[14, 30, 60].map((d) => (
                  <button
                    key={d}
                    type="button"
                    className={`seg-tab ${durationDays === d ? "active" : ""}`}
                    onClick={() => setDurationDays(d)}
                  >
                    {`${d} ${tr(lang, "wiz_days_unit")}`}
                  </button>
                ))}
              </div>
              <div className="field">
                <label htmlFor="wiz-duration-input">{tr(lang, "wiz_duration_label")}</label>
                <input
                  id="wiz-duration-input"
                  type="number"
                  min={1}
                  max={365}
                  value={durationDays}
                  onChange={(e) => setDurationDays(parseInt(e.target.value || "0", 10))}
                />
              </div>
              <div className="three-cols">
                <div className="field">
                  <label>{tr(lang, "frequency_label")}</label>
                  <select
                    value={frequency}
                    onChange={(e) => setFrequency(e.target.value as "daily" | "weekly" | "monthly")}
                  >
                    <option value="daily">{tr(lang, "freq_daily")}</option>
                    <option value="weekly">{tr(lang, "freq_weekly")}</option>
                    <option value="monthly">{tr(lang, "freq_monthly")}</option>
                  </select>
                </div>
                <div className="field">
                  <label>{tr(lang, "day_label")}</label>
                  <select value={day} onChange={(e) => setDay(e.target.value)}>
                    <option value="Lundi">{tr(lang, "day_mon")}</option>
                    <option value="Mardi">{tr(lang, "day_tue")}</option>
                    <option value="Mercredi">{tr(lang, "day_wed")}</option>
                    <option value="Jeudi">{tr(lang, "day_thu")}</option>
                    <option value="Vendredi">{tr(lang, "day_fri")}</option>
                    <option value="Samedi">{tr(lang, "day_sat")}</option>
                    <option value="Dimanche">{tr(lang, "day_sun")}</option>
                  </select>
                </div>
                <div className="field">
                  <label>{tr(lang, "time_label")}</label>
                  <input
                    type="text"
                    className={!TIME_RE.test(time.trim()) ? "input-error" : undefined}
                    value={time}
                    onChange={(e) => setTime(e.target.value)}
                    placeholder="14:00"
                  />
                </div>
              </div>
            </>
          )}

          {step === 5 && (
            <>
              <h2 id="wizard-title">{tr(lang, "wiz_s5_title")}</h2>
              <p className="wizard-desc">{tr(lang, "wiz_s5_desc")}</p>
              <div className="inline-add">
                <input
                  id="wiz-email-input"
                  type="email"
                  value={emailInput}
                  onChange={(e) => setEmailInput(e.target.value)}
                  placeholder="marketing@plateforme.com"
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      addEmailToList();
                    }
                  }}
                />
                <button type="button" className="btn-outline sm" onClick={addEmailToList}>
                  <Plus size={13} />
                  <span>{tr(lang, "add")}</span>
                </button>
              </div>
              <div className="chips-list" style={{ marginTop: 12 }}>
                {recipients.length === 0 ? (
                  <span className="field-hint-err" style={{ marginTop: 0 }}>
                    {tr(lang, "wiz_no_email_warn")}
                  </span>
                ) : (
                  recipients.map((addr) => (
                    <span key={addr} className="chip-tag">
                      <span>{addr}</span>
                      <button
                        type="button"
                        aria-label="Retirer"
                        onClick={() => setRecipients((prev) => prev.filter((x) => x !== addr))}
                      >
                        ×
                      </button>
                    </span>
                  ))
                )}
              </div>
            </>
          )}

          {step === 6 && (
            <>
              <h2 id="wizard-title">{tr(lang, "wiz_s6_title")}</h2>
              <p className="wizard-desc">{tr(lang, "wiz_s6_desc")}</p>
              <div className="wizard-recap">
                <div className="wizard-recap-row">
                  <div>
                    <div className="wizard-recap-k">{tr(lang, "wiz_recap_general")}</div>
                    <div className="wizard-recap-v">{generalObjective}</div>
                  </div>
                  <button type="button" className="link-btn" onClick={() => { setReturnToRecap(true); setStep(1); }}>
                    {tr(lang, "wiz_edit")}
                  </button>
                </div>
                <div className="wizard-recap-row">
                  <div>
                    <div className="wizard-recap-k">{tr(lang, "wiz_recap_specific")}</div>
                    <div className="wizard-recap-v">{specificObjectives}</div>
                  </div>
                  <button type="button" className="link-btn" onClick={() => { setReturnToRecap(true); setStep(2); }}>
                    {tr(lang, "wiz_edit")}
                  </button>
                </div>
                <div className="wizard-recap-row">
                  <div>
                    <div className="wizard-recap-k">{tr(lang, "wiz_recap_goal")}</div>
                    <div className="wizard-recap-v">{goalTarget}</div>
                  </div>
                  <button type="button" className="link-btn" onClick={() => { setReturnToRecap(true); setStep(3); }}>
                    {tr(lang, "wiz_edit")}
                  </button>
                </div>
                <div className="wizard-recap-row">
                  <div>
                    <div className="wizard-recap-k">{tr(lang, "wiz_recap_schedule")}</div>
                    <div className="wizard-recap-v">
                      {`${durationDays} ${tr(lang, "wiz_days_unit")} · ${freqLabel} (${day} ${time})`}
                    </div>
                  </div>
                  <button type="button" className="link-btn" onClick={() => { setReturnToRecap(true); setStep(4); }}>
                    {tr(lang, "wiz_edit")}
                  </button>
                </div>
                <div className="wizard-recap-row">
                  <div>
                    <div className="wizard-recap-k">{tr(lang, "wiz_recap_emails")}</div>
                    <div className="wizard-recap-v">
                      {recipients.length > 0 ? recipients.join(", ") : tr(lang, "no_recipients")}
                    </div>
                  </div>
                  <button type="button" className="link-btn" onClick={() => { setReturnToRecap(true); setStep(5); }}>
                    {tr(lang, "wiz_edit")}
                  </button>
                </div>
              </div>
            </>
          )}

          {stepError && <div className="field-hint-err" role="alert" style={{ marginTop: 10 }}>{stepError}</div>}
        </div>

        <div className="wizard-footer">
          <button
            type="button"
            className="btn-outline sm"
            onClick={() => (step === 1 ? onClose() : setStep((s) => Math.max(1, s - 1)))}
          >
            {step > 1 && <ArrowLeft size={14} />}
            <span>{step === 1 ? tr(lang, "close") : tr(lang, "wiz_back")}</span>
          </button>

          {step < 6 ? (
            <button
              type="button"
              id="wizard-next-btn"
              className="btn-primary sm"
              onClick={validateAndNext}
            >
              <span>{returnToRecap ? tr(lang, "wiz_return_recap") : tr(lang, "wiz_next")}</span>
              <ArrowRight size={14} />
            </button>
          ) : (
            <button
              type="button"
              id="wizard-activate-btn"
              className={`btn-primary sm ${saving ? "is-busy" : ""}`}
              disabled={saving}
              onClick={() => void handleActivate()}
            >
              <Check size={14} />
              <span>{tr(lang, "wiz_activate")}</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
