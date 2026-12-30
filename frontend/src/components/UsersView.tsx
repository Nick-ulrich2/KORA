"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Bell, Eye, EyeOff, Menu, PanelLeft, Plus } from "lucide-react";
import { koraConfirm, koraToast } from "@/lib/alerts";
import { apiFetch } from "@/lib/api";
import { tr } from "@/lib/i18n";
import type { AdminUsersPayload, Lang, UserOut, UserRole } from "@/lib/types";
import { ActionButton, HeaderBrandLogo, MorphIcon, triggerConfirmPulse, useElasticOverscroll } from "@/lib/ux";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function UsersView({
  lang,
  currentUser,
  unreadNotifications = 0,
  notifPulse = false,
  leftCollapsed,
  onExpandLeft,
  onOpenMobileMenu,
  onOpenNotifications,
  onToast,
  onUnauthorized,
}: {
  lang: Lang;
  currentUser: UserOut;
  unreadNotifications?: number;
  notifPulse?: boolean;
  leftCollapsed: boolean;
  onExpandLeft: () => void;
  onOpenMobileMenu: () => void;
  onOpenNotifications?: () => void;
  onToast: (msg: string, isError?: boolean) => void;
  onUnauthorized: () => void;
}) {
  const scrollRef = useElasticOverscroll<HTMLElement>();
  const submitBtnRef = useRef<HTMLButtonElement | null>(null);

  const [data, setData] = useState<AdminUsersPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [nameTouched, setNameTouched] = useState(false);
  const [emailTouched, setEmailTouched] = useState(false);
  const [recentEmail, setRecentEmail] = useState<string | null>(null);
  const [showPw, setShowPw] = useState(false);
  const [role, setRole] = useState<UserRole>("brand_manager");
  const [tenantSlug, setTenantSlug] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitDone, setSubmitDone] = useState(false);
  const [formErr, setFormErr] = useState("");
  const [resetTarget, setResetTarget] = useState<{ id: string; email: string } | null>(null);
  const [resetPwValue, setResetPwValue] = useState("");
  const [resetPwErr, setResetPwErr] = useState("");
  const [modalBusy, setModalBusy] = useState(false);

  const existingEmails = new Set((data?.users || []).map((u) => u.email.toLowerCase()));
  const cleanName = fullName.trim();
  const cleanEmail = email.trim().toLowerCase();
  const nameValid = cleanName.length >= 2;
  const emailFormatValid = EMAIL_RE.test(cleanEmail);
  const emailDuplicate = emailFormatValid && existingEmails.has(cleanEmail);
  const pwValid = password.length >= 8;
  const canCreate = nameValid && emailFormatValid && !emailDuplicate && pwValid;

  const loadUsers = useCallback(async () => {
    setLoading(true);
    try {
      const payload = await apiFetch<AdminUsersPayload>("/api/v1/admin/users", {}, onUnauthorized);
      setData(payload);
      setTenantSlug((prev) =>
        prev && payload.tenants.some((t) => t.slug === prev) ? prev : payload.tenants[0]?.slug || ""
      );
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Erreur", true);
    } finally {
      setLoading(false);
    }
  }, [onToast, onUnauthorized]);

  useEffect(() => {
    void loadUsers();
  }, [loadUsers]);

  const handleCreate = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setNameTouched(true);
    setEmailTouched(true);
    setFormErr("");
    if (!canCreate) return;
    setSubmitting(true);
    try {
      const createdEmail = cleanEmail;
      await apiFetch(
        "/api/v1/admin/users",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            full_name: cleanName,
            email: createdEmail,
            password,
            role,
            tenant_slug: role === "group_admin" ? null : tenantSlug,
          }),
        },
        onUnauthorized
      );
      setFullName("");
      setEmail("");
      setPassword("");
      setNameTouched(false);
      setEmailTouched(false);
      setRole("brand_manager");
      setRecentEmail(createdEmail);
      window.setTimeout(() => setRecentEmail(null), 2600);
      triggerConfirmPulse(submitBtnRef.current, "teal");
      setSubmitDone(true);
      window.setTimeout(() => setSubmitDone(false), 1100);
      onToast(tr(lang, "toast_user_created"));
      await loadUsers();
    } catch (err) {
      setFormErr(err instanceof Error ? err.message : "Erreur");
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleStatus = async (userId: string, nextActive: boolean) => {
    try {
      await apiFetch(
        `/api/v1/admin/users/${userId}/status`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ is_active: nextActive }),
        },
        onUnauthorized
      );
      onToast(tr(lang, "toast_user_updated"));
      await loadUsers();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Erreur", true);
    }
  };

  const handleConfirmResetPw = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!resetTarget) return;
    if (resetPwValue.length < 8) {
      setResetPwErr(tr(lang, "password_too_short"));
      return;
    }
    setModalBusy(true);
    setResetPwErr("");
    try {
      await apiFetch(
        `/api/v1/admin/users/${resetTarget.id}/password`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ new_password: resetPwValue }),
        },
        onUnauthorized
      );
      setResetTarget(null);
      setResetPwValue("");
      onToast(tr(lang, "toast_password_reset"));
    } catch (err) {
      setResetPwErr(err instanceof Error ? err.message : "Erreur");
    } finally {
      setModalBusy(false);
    }
  };

  const handleRequestDelete = async (target: { id: string; email: string }) => {
    const confirmed = await koraConfirm({
      title: tr(lang, "confirm_delete_user_title"),
      text: `${tr(lang, "confirm_delete_user")} (${target.email})`,
      confirmText: tr(lang, "modal_delete_user_confirm"),
      cancelText: tr(lang, "confirm_cancel"),
      danger: true,
    });
    if (!confirmed) return;
    try {
      await koraToast.promise(
        apiFetch(`/api/v1/admin/users/${target.id}`, { method: "DELETE" }, onUnauthorized),
        {
          loading: tr(lang, "toast_deleting"),
          success: tr(lang, "toast_user_deleted"),
          error: (err) => (err instanceof Error ? err.message : "Erreur"),
        }
      );
      await loadUsers();
    } catch {
      // Déjà affiché par koraToast.promise
    }
  };

  const roleLabel = (r: UserRole) =>
    r === "group_admin"
      ? tr(lang, "role_group_admin")
      : r === "crm_operator"
      ? tr(lang, "role_crm_operator")
      : tr(lang, "role_brand_manager");

  const users = data?.users || [];
  const countUnit = lang === "en" ? (users.length > 1 ? "accounts" : "account") : users.length > 1 ? "comptes" : "compte";

  return (
    <main id="view-users" className="settings-screen" ref={scrollRef}>
      <div className="mobile-page-topbar">
        <div className="mobile-topbar-left">
          <button
            type="button"
            className="icon-btn"
            onClick={onOpenMobileMenu}
            aria-label={tr(lang, "open_menu")}
          >
            <Menu size={20} />
          </button>
          <HeaderBrandLogo showOnDesktop={false} />
        </div>
        {onOpenNotifications && (
          <button
            type="button"
            className={`icon-btn mobile-bell-btn ${notifPulse ? "bell-ring-anim" : ""}`}
            onClick={onOpenNotifications}
            aria-label={tr(lang, "menu_notifications")}
          >
            <Bell size={19} />
            {unreadNotifications > 0 && <span className="notif-radar-dot" aria-hidden="true" />}
          </button>
        )}
      </div>
      <div className="settings-header">
        <div className="settings-title-wrap">
          {leftCollapsed && (
            <button type="button" className="icon-btn desktop-only-btn" onClick={onExpandLeft} aria-label={tr(lang, "open_menu")}>
              <PanelLeft size={18} />
            </button>
          )}
          <div className="desktop-only-logo">
            <HeaderBrandLogo showOnDesktop={leftCollapsed} />
          </div>
          <div>
            <h1>{tr(lang, "users_title")}</h1>
            <p>{tr(lang, "users_subtitle")}</p>
          </div>
        </div>
        <span className="status-pill sm">{`${users.length} ${countUnit}`}</span>
      </div>

      <div className="users-grid mask-reveal">
        <div className="s-card">
          <h2>{tr(lang, "users_create_card")}</h2>
          <form id="create-user-form" onSubmit={handleCreate} autoComplete="off" noValidate>
            <div className="field">
              <label htmlFor="new-user-name">{tr(lang, "user_fullname")}</label>
              <input
                id="new-user-name"
                type="text"
                required
                minLength={2}
                maxLength={100}
                className={nameTouched && !nameValid ? "input-error" : nameValid ? "input-ok" : undefined}
                aria-invalid={nameTouched && !nameValid}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                onBlur={() => setNameTouched(true)}
                placeholder="Ex : Marie Nguemo"
              />
              {nameTouched && !nameValid && (
                <span className="field-hint-err" role="alert">{tr(lang, "val_name_short")}</span>
              )}
            </div>

            <div className="field">
              <label htmlFor="new-user-email">{tr(lang, "user_email")}</label>
              <input
                id="new-user-email"
                type="email"
                required
                className={
                  emailTouched && (!emailFormatValid || emailDuplicate)
                    ? "input-error"
                    : emailFormatValid && !emailDuplicate
                    ? "input-ok"
                    : undefined
                }
                aria-invalid={emailTouched && (!emailFormatValid || emailDuplicate)}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                onBlur={() => setEmailTouched(true)}
                placeholder="marie@plateforme.com"
              />
              {emailTouched && !emailFormatValid && (
                <span className="field-hint-err" role="alert">{tr(lang, "val_email_invalid")}</span>
              )}
              {emailDuplicate && (
                <span className="field-hint-err" role="alert">{tr(lang, "val_email_exists")}</span>
              )}
            </div>

            <div className="field">
              <label htmlFor="new-user-password">{tr(lang, "user_password")}</label>
              <div className="input-with-icons has-trail">
                <input
                  id="new-user-password"
                  type={showPw ? "text" : "password"}
                  required
                  minLength={8}
                  maxLength={128}
                  className={password.length > 0 && !pwValid ? "input-error" : pwValid ? "input-ok" : undefined}
                  aria-invalid={password.length > 0 && !pwValid}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                />
                <button
                  type="button"
                  className="icon-btn trail-btn"
                  aria-label="Afficher le mot de passe"
                  onClick={() => setShowPw((v) => !v)}
                >
                  <MorphIcon morphKey={showPw}>
                    {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
                  </MorphIcon>
                </button>
              </div>
              <span className={pwValid ? "field-hint-ok" : password.length > 0 ? "field-hint-err" : "helper-text"}>
                {`${Math.min(password.length, 8)} / 8 ${tr(lang, "chars_unit")} · ${tr(lang, "user_password_hint")}`}
              </span>
            </div>

            <div className="field">
              <label htmlFor="new-user-role">{tr(lang, "user_role")}</label>
              <select
                id="new-user-role"
                value={role}
                onChange={(e) => setRole(e.target.value as UserRole)}
              >
                <option value="brand_manager">{tr(lang, "role_brand_manager")}</option>
                <option value="crm_operator">{tr(lang, "role_crm_operator")}</option>
                <option value="group_admin">{tr(lang, "role_group_admin")}</option>
              </select>
            </div>

            {role !== "group_admin" && (
              <div className="field">
                <label htmlFor="new-user-tenant">{tr(lang, "user_tenant")}</label>
                <select
                  id="new-user-tenant"
                  value={tenantSlug}
                  onChange={(e) => setTenantSlug(e.target.value)}
                >
                  {(data?.tenants || []).map((tn) => (
                    <option key={tn.slug} value={tn.slug}>
                      {tn.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {formErr && <div className="form-error">{formErr}</div>}

            <ActionButton
              ref={submitBtnRef}
              type="submit"
              id="create-user-submit-btn"
              variant="primary"
              fullWidth
              status={submitting ? "loading" : submitDone ? "done" : "idle"}
              doneLabel={tr(lang, "done_short")}
              disabled={!canCreate}
              icon={<Plus size={14} />}
            >
              {tr(lang, "user_create_btn")}
            </ActionButton>
          </form>
        </div>

        <div className="s-card users-list-card">
          <div className="card-head-row">
            <h2>{tr(lang, "users_list_card")}</h2>
          </div>
          <div className="users-table-wrap">
            <table className="users-table">
              <thead>
                <tr>
                  <th>{tr(lang, "col_user")}</th>
                  <th>{tr(lang, "col_role")}</th>
                  <th>{tr(lang, "col_platform")}</th>
                  <th>{tr(lang, "col_status")}</th>
                  <th className="ta-right">{tr(lang, "col_actions")}</th>
                </tr>
              </thead>
              <tbody id="users-table-body">
                {loading && !data ? (
                  [0, 1, 2].map((i) => (
                    <tr key={i}>
                      <td colSpan={5}>
                        <div className="skeleton-cell" />
                      </td>
                    </tr>
                  ))
                ) : (
                  users.map((usr) => {
                    const isSelf = usr.id === currentUser.id;
                    const isRecent = recentEmail !== null && usr.email.toLowerCase() === recentEmail;
                    return (
                      <tr key={usr.id} className={isRecent ? "row-highlight" : undefined}>
                        <td>
                          <div className="user-cell-name">
                            {usr.full_name}
                            {isSelf && <span className="you-tag">{tr(lang, "you_badge")}</span>}
                          </div>
                          <div className="user-cell-email">{usr.email}</div>
                        </td>
                        <td>
                          <span className={`role-badge ${usr.role === "group_admin" ? "admin" : ""}`}>
                            {roleLabel(usr.role)}
                          </span>
                        </td>
                        <td>
                          {usr.role === "group_admin"
                            ? tr(lang, "user_all_tenants")
                            : usr.tenant_name || usr.tenant_slug || "—"}
                        </td>
                        <td>
                          <span className={usr.is_active ? "status-badge-active" : "status-badge-off"}>
                            {usr.is_active && <span className="dot-teal" />}
                            <span>{usr.is_active ? tr(lang, "status_active") : tr(lang, "status_disabled")}</span>
                          </span>
                        </td>
                        <td className="ta-right">
                          <div className="user-actions-cell">
                            <button
                              type="button"
                              className="btn-outline xs"
                              onClick={() => {
                                setResetTarget({ id: usr.id, email: usr.email });
                                setResetPwValue("");
                                setResetPwErr("");
                              }}
                            >
                              {tr(lang, "action_reset_pw")}
                            </button>
                            <button
                              type="button"
                              className="btn-outline xs"
                              disabled={isSelf}
                              onClick={() => handleToggleStatus(usr.id, !usr.is_active)}
                            >
                              {usr.is_active ? tr(lang, "action_disable") : tr(lang, "action_enable")}
                            </button>
                            <span className="action-divider" aria-hidden="true" />
                            <button
                              type="button"
                              className="btn-danger-ghost"
                              disabled={isSelf}
                              onClick={() => void handleRequestDelete({ id: usr.id, email: usr.email })}
                            >
                              {tr(lang, "action_delete")}
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {resetTarget && (
        <div className="modal-backdrop" onClick={() => setResetTarget(null)}>
          <div className="modal-card wizard-modal" onClick={(e) => e.stopPropagation()}>
            <h2 style={{ fontSize: 18 }}>{tr(lang, "modal_reset_pw_title")}</h2>
            <p className="wizard-desc" style={{ marginBottom: 6 }}>
              {`${tr(lang, "modal_reset_pw_desc")} (${resetTarget.email})`}
            </p>
            <form onSubmit={handleConfirmResetPw}>
              <div className="field">
                <label htmlFor="reset-pw-modal-input">{tr(lang, "user_password")}</label>
                <input
                  id="reset-pw-modal-input"
                  type="password"
                  minLength={8}
                  value={resetPwValue}
                  onChange={(e) => setResetPwValue(e.target.value)}
                  placeholder="••••••••"
                  autoFocus
                />
                {resetPwErr && <span className="field-hint-err" role="alert">{resetPwErr}</span>}
              </div>
              <div className="wizard-footer" style={{ paddingTop: 10 }}>
                <button type="button" className="btn-outline sm" onClick={() => setResetTarget(null)}>
                  {tr(lang, "close")}
                </button>
                <button
                  type="submit"
                  className={`btn-primary sm ${modalBusy ? "is-busy" : ""}`}
                  disabled={modalBusy}
                >
                  {tr(lang, "modal_reset_pw_confirm")}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </main>
  );
}
