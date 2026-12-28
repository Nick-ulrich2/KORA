// Logique client de la Mini-UI Web Kora V3 (Auth, Chat + Data Analyst SQL, Livrables, Réglages).

(function () {
  "use strict";

  const ICON_MOON = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3a7 7 0 0 0 9.79 9.79z"/></svg>';
  const ICON_SUN = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>';
  const ICON_EYE_OPEN = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>';
  const ICON_EYE_OFF = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/><line x1="1" y1="1" x2="23" y2="23"/></svg>';
  const ICON_CHECK = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>';

  // --- OUTILS UX (Pulsation, Morph flou, Élastique, Lightbox FLIP, Loi de Hick, Doherty) ---
  function triggerConfirmPulse(el, variant = "crimson") {
    if (!el) return;
    const cls = variant === "teal" ? "confirm-pulse-teal" : "confirm-pulse";
    el.classList.remove("confirm-pulse", "confirm-pulse-teal");
    void el.offsetWidth; // redémarre proprement l'animation
    el.classList.add(cls);
    setTimeout(() => el.classList.remove(cls), 620);
  }

  function morphIcon(el, newSvgHtml) {
    if (!el) return;
    el.classList.add("icon-morph-target");
    if (!el.innerHTML.trim()) {
      el.innerHTML = newSvgHtml;
      return;
    }
    el.classList.remove("icon-morph-in");
    el.classList.add("icon-morph-out");
    setTimeout(() => {
      el.innerHTML = newSvgHtml;
      el.classList.remove("icon-morph-out");
      el.classList.add("icon-morph-in");
    }, 105);
  }

  function setButtonBusy(btn, busy) {
    if (!btn) return;
    btn.disabled = !!busy;
    btn.classList.toggle("is-busy", !!busy);
  }

  function syncQuickChipsHick() {
    const chips = document.querySelector(".quick-chips");
    const box = $("chat-messages");
    if (!chips || !box) return;
    const hasConversation = box.querySelectorAll(".msg-row").length > 0;
    chips.classList.toggle("is-compact", hasConversation);
  }

  function attachElasticOverscroll(container) {
    if (!container || container.dataset.elasticReady === "1") return;
    container.dataset.elasticReady = "1";
    let offset = 0;
    let resetTimer = null;
    const release = () => {
      offset = 0;
      container.classList.remove("rubber-dragging");
      container.style.transform = "";
    };
    container.addEventListener("wheel", (ev) => {
      const atTop = container.scrollTop <= 0 && ev.deltaY < 0;
      const atBottom = container.scrollTop + container.clientHeight >= container.scrollHeight - 1 && ev.deltaY > 0;
      if (!atTop && !atBottom) return;
      container.classList.add("rubber-target", "rubber-dragging");
      const delta = Math.sign(-ev.deltaY) * Math.min(10, Math.abs(ev.deltaY) * 0.14);
      offset = Math.max(-18, Math.min(18, offset + delta));
      container.style.transform = `translateY(${offset.toFixed(1)}px)`;
      clearTimeout(resetTimer);
      resetTimer = setTimeout(release, 110);
    }, { passive: true });
  }

  let _lightboxOriginRect = null;
  function openPosterZoom(sourceImg) {
    if (!sourceImg || !sourceImg.src) return;
    const lb = $("poster-lightbox");
    const lbImg = $("poster-lightbox-img");
    if (!lb || !lbImg) return;
    _lightboxOriginRect = sourceImg.getBoundingClientRect();
    lbImg.src = sourceImg.src;
    lb.classList.remove("hidden");
    lbImg.style.transition = "none";
    lbImg.style.transform = "";
    const targetRect = lbImg.getBoundingClientRect();
    if (_lightboxOriginRect.width > 0 && targetRect.width > 0) {
      const dx = (_lightboxOriginRect.left + _lightboxOriginRect.width / 2) - (targetRect.left + targetRect.width / 2);
      const dy = (_lightboxOriginRect.top + _lightboxOriginRect.height / 2) - (targetRect.top + targetRect.height / 2);
      const sx = _lightboxOriginRect.width / targetRect.width;
      const sy = _lightboxOriginRect.height / targetRect.height;
      lbImg.style.transform = `translate(${dx}px, ${dy}px) scale(${sx}, ${sy})`;
      void lbImg.offsetWidth;
    }
    lb.classList.add("open");
    lbImg.style.transition = "transform 0.34s cubic-bezier(0.22, 1, 0.36, 1)";
    lbImg.style.transform = "translate(0, 0) scale(1)";
  }

  function closePosterZoom() {
    const lb = $("poster-lightbox");
    const lbImg = $("poster-lightbox-img");
    if (!lb || lb.classList.contains("hidden")) return;
    lb.classList.remove("open");
    if (_lightboxOriginRect && lbImg) {
      const srcImg = $("poster-img");
      const curRect = srcImg ? srcImg.getBoundingClientRect() : _lightboxOriginRect;
      const baseW = lbImg.offsetWidth || 1;
      const baseH = lbImg.offsetHeight || 1;
      const targetRect = {
        left: (window.innerWidth - baseW) / 2,
        top: (window.innerHeight - baseH) / 2,
        width: baseW,
        height: baseH,
      };
      const dx = (curRect.left + curRect.width / 2) - (targetRect.left + targetRect.width / 2);
      const dy = (curRect.top + curRect.height / 2) - (targetRect.top + targetRect.height / 2);
      const sx = Math.max(0.1, curRect.width / targetRect.width);
      const sy = Math.max(0.1, curRect.height / targetRect.height);
      lbImg.style.transition = "transform 0.26s cubic-bezier(0.4, 0, 0.2, 1)";
      lbImg.style.transform = `translate(${dx}px, ${dy}px) scale(${sx}, ${sy})`;
    }
    setTimeout(() => {
      lb.classList.add("hidden");
      if (lbImg) lbImg.style.transform = "";
    }, 250);
  }

  const state = {
    lang: localStorage.getItem("kora_lang") || "fr",
    theme: localStorage.getItem("kora_theme") || "dark",
    user: null,
    activeSlug: null,
    activeView: "chat",
    activeThreadId: null,
    deliverables: null,
    settings: null,
    activeSourceType: "csv",
    isSending: false,
    leftCollapsed: localStorage.getItem("kora_left_collapsed") === "1",
    rightCollapsed: localStorage.getItem("kora_right_collapsed") === "1",
    adminUsersData: null,
  };

  function escapeHtml(raw) {
    return String(raw || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatInlineMarkdown(line) {
    let out = escapeHtml(line);
    out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
    out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    return out;
  }

  function renderFormattedMarkdown(rawText) {
    const lines = String(rawText || "").split(/\r?\n/);
    const blocks = [];
    let currentList = [];

    function flushList() {
      if (!currentList.length) return;
      // Si chaque puce suit le format "**Titre (N)** : détail", affiche une grille 2 colonnes élégante !
      const parsedCards = currentList.map((item) => {
        const m = item.match(/^\*\*([^*()]+?)(?:\s*\((\d+)\))?\*\*\s*[:：]\s*(.+)$/);
        if (m) return { title: m[1].trim(), count: m[2] || "", body: m[3].trim() };
        const m2 = item.match(/^\*\*([^*]+?)\*\*\s*[:：]\s*(.+)$/);
        if (m2) return { title: m2[1].trim(), count: "", body: m2[2].trim() };
        return null;
      });

      const isCardGrid = parsedCards.length >= 4 && parsedCards.every((c) => c !== null);
      if (isCardGrid) {
        const cardsHtml = parsedCards
          .map((c) => {
            const countHtml = c.count
              ? `<span class="cat-card-count">${escapeHtml(c.count)}</span>`
              : "";
            return (
              `<div class="cat-card">` +
              `<div class="cat-card-head"><span class="cat-card-title">${escapeHtml(c.title)}</span>${countHtml}</div>` +
              `<div class="cat-card-body">${formatInlineMarkdown(c.body)}</div>` +
              `</div>`
            );
          })
          .join("");
        blocks.push(`<div class="cat-cards-grid">${cardsHtml}</div>`);
      } else {
        const lis = currentList.map((item) => `<li>${formatInlineMarkdown(item)}</li>`).join("");
        blocks.push(`<ul>${lis}</ul>`);
      }
      currentList = [];
    }

    for (const rawLine of lines) {
      const trimmed = rawLine.trim();
      if (!trimmed) {
        flushList();
        continue;
      }
      if (/^[-*•]\s+/.test(trimmed)) {
        currentList.push(trimmed.replace(/^[-*•]\s+/, ""));
      } else {
        flushList();
        blocks.push(`<p>${formatInlineMarkdown(trimmed)}</p>`);
      }
    }
    flushList();
    return blocks.join("");
  }

  function applySidebarsState() {
    const sb = $("sidebar");
    const rp = $("right-pane");
    const expChat = $("expand-left-btn");
    const expSet = $("expand-left-settings-btn");
    const expUsers = $("expand-left-users-btn");
    if (sb) sb.classList.toggle("collapsed", state.leftCollapsed);
    if (expChat) expChat.classList.toggle("hidden", !state.leftCollapsed);
    if (expSet) expSet.classList.toggle("hidden", !state.leftCollapsed);
    if (expUsers) expUsers.classList.toggle("hidden", !state.leftCollapsed);
    if (rp) rp.classList.toggle("collapsed", state.rightCollapsed);
  }

  function setLeftCollapsed(val) {
    state.leftCollapsed = !!val;
    localStorage.setItem("kora_left_collapsed", state.leftCollapsed ? "1" : "0");
    applySidebarsState();
  }

  function setRightCollapsed(val) {
    state.rightCollapsed = !!val;
    localStorage.setItem("kora_right_collapsed", state.rightCollapsed ? "1" : "0");
    applySidebarsState();
  }

  function t(key) {
    const dict = window.KORA_I18N[state.lang] || window.KORA_I18N.fr;
    return dict[key] || window.KORA_I18N.fr[key] || key;
  }

  function $(id) {
    return document.getElementById(id);
  }

  function showToast(msg, isError = false) {
    const container = $("toast-container");
    const el = document.createElement("div");
    el.className = "toast" + (isError ? " err" : "");
    el.textContent = msg;
    container.appendChild(el);
    setTimeout(() => el.remove(), 3400);
  }

  async function apiFetch(url, options = {}) {
    const resp = await fetch(url, {
      credentials: "same-origin",
      ...options,
    });
    if (resp.status === 401 && !url.includes("/auth/login")) {
      showAuthView();
      throw new Error("Session expirée");
    }
    const contentType = resp.headers.get("content-type") || "";
    const data = contentType.includes("application/json") ? await resp.json() : null;
    if (!resp.ok) {
      throw new Error((data && data.detail) || `HTTP ${resp.status}`);
    }
    return data;
  }

  // --- THÈME & LANGUE ---
  function applyTheme() {
    document.documentElement.setAttribute("data-theme", state.theme);
    const isDark = state.theme === "dark";
    document.querySelectorAll(".theme-icon").forEach((el) => {
      morphIcon(el, isDark ? ICON_SUN : ICON_MOON);
    });
    document.querySelectorAll('[data-i18n="toggle_theme_label"]').forEach((el) => {
      el.textContent = isDark ? t("theme_to_light") : t("theme_to_dark");
    });
    document.querySelectorAll('[data-i18n="toggle_theme_short"]').forEach((el) => {
      el.textContent = isDark ? t("theme_short_light") : t("theme_short_dark");
    });
  }

  function applyLang() {
    document.documentElement.lang = state.lang;
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const k = el.getAttribute("data-i18n");
      if (k === "toggle_theme_label" || k === "toggle_theme_short") return;
      el.textContent = t(k);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      el.setAttribute("placeholder", t(el.getAttribute("data-i18n-placeholder")));
    });
    document.querySelectorAll(".lang-fr").forEach((el) => {
      el.className = "lang-fr " + (state.lang === "fr" ? "lang-active" : "lang-inactive");
    });
    document.querySelectorAll(".lang-en").forEach((el) => {
      el.className = "lang-en " + (state.lang === "en" ? "lang-active" : "lang-inactive");
    });
    applyTheme();
    updateChatHeader();
    if (state.settings) renderDynamicLabels();
    if (state.adminUsersData) renderAdminUsers(state.adminUsersData);
  }

  function formatShortDay(frenchDay) {
    const mapFr = {
      lundi: "Lun.", mardi: "Mar.", mercredi: "Mer.", jeudi: "Jeu.",
      vendredi: "Ven.", samedi: "Sam.", dimanche: "Dim.",
    };
    const mapEn = {
      lundi: "Mon.", mardi: "Tue.", mercredi: "Wed.", jeudi: "Thu.",
      vendredi: "Fri.", samedi: "Sat.", dimanche: "Sun.",
      monday: "Mon.", tuesday: "Tue.", wednesday: "Wed.", thursday: "Thu.",
      friday: "Fri.", saturday: "Sat.", sunday: "Sun.",
    };
    const key = (frenchDay || "Vendredi").trim().toLowerCase();
    return state.lang === "en" ? (mapEn[key] || frenchDay) : (mapFr[key] || frenchDay);
  }

  function renderDynamicLabels() {
    const data = state.settings;
    if (!data) return;
    const isEn = state.lang === "en";
    $("tenant-sub").textContent =
      data.allowed_tenants.length > 1
        ? `${data.allowed_tenants.length} ${isEn ? "platforms" : "plateformes"}`
        : data.brand_kit.domain;
    const sch = data.schedule;
    $("agent-status-text").textContent = sch.autonomous_enabled
      ? `${t("agent_active")} · ${formatShortDay(sch.day)} ${sch.time}`
      : t("disabled");
    $("set-autonomous-label").textContent = sch.autonomous_enabled ? t("agent_enabled_pill") : t("agent_paused_pill");
    const autoPill = $("set-autonomous").closest(".toggle-pill");
    if (autoPill) autoPill.classList.toggle("is-off", !sch.autonomous_enabled);
    $("ds-api-token").placeholder = data.data_source.config.has_api_token
      ? t("saved_hint_token")
      : "Token / Bearer key";
    $("ds-sql-url").placeholder = data.data_source.config.has_sql_url
      ? t("saved_hint_token")
      : "postgresql://readonly:***@host:5432/db";
    const playersLabel = `${Number(data.data_source.players_loaded || 0).toLocaleString(isEn ? "en-US" : "fr-FR")} ${isEn ? "players" : "joueurs"}`;
    $("csv-loaded-info").textContent = playersLabel;
    const loadedPill = $("csv-loaded-pill");
    if (loadedPill) loadedPill.textContent = playersLabel;
    const odds = data.odds_budget;
    $("odds-cached-label").textContent = `${odds.cached_matches} ${isEn ? "matches cached" : "matchs en cache"}`;
    $("odds-key-status").textContent = odds.api_key_configured ? (isEn ? "API key OK" : "Clé API OK") : (isEn ? "Demo mode" : "Mode démo");
    if (state.deliverables) {
      $("sms-char-count").textContent = `${($("sms-textarea").value || "").length} ${t("chars_unit")}`;
      $("excel-targets-count").textContent = `${state.deliverables.exported_targets_count || 0} ${isEn ? "players (RG excluded)" : "joueurs (RG exclus)"}`;
    }
    if (data.brand_kit.has_logo) {
      $("logo-dropzone-label").textContent = t("logo_uploaded");
    } else {
      $("logo-dropzone-label").textContent = t("upload_logo");
    }
  }

  function toggleTheme() {
    state.theme = state.theme === "dark" ? "light" : "dark";
    localStorage.setItem("kora_theme", state.theme);
    applyTheme();
  }

  function toggleLang() {
    state.lang = state.lang === "fr" ? "en" : "fr";
    localStorage.setItem("kora_lang", state.lang);
    applyLang();
  }

  // --- NAVIGATION ---
  function showAuthView() {
    $("view-auth").classList.remove("hidden");
    $("view-app").classList.add("hidden");
  }

  function showAppView() {
    $("view-auth").classList.add("hidden");
    $("view-app").classList.remove("hidden");
    switchView(state.activeView);
  }

  function syncAdminNavVisibility() {
    const isAdmin = Boolean(state.user && state.user.role === "group_admin");
    const usersBtn = $("nav-users-btn");
    if (usersBtn) usersBtn.classList.toggle("hidden", !isAdmin);
    if (!isAdmin && state.activeView === "users") {
      state.activeView = "chat";
    }
  }

  function switchView(viewName) {
    const isAdmin = Boolean(state.user && state.user.role === "group_admin");
    if (viewName === "users" && !isAdmin) viewName = "chat";
    state.activeView = viewName;
    const isChat = viewName === "chat";
    const isSettings = viewName === "settings";
    const isUsers = viewName === "users";
    $("view-chat").classList.toggle("hidden", !isChat);
    $("view-settings").classList.toggle("hidden", !isSettings);
    $("view-users").classList.toggle("hidden", !isUsers);
    $("nav-chat-btn").classList.toggle("active", isChat);
    $("nav-settings-btn").classList.toggle("active", isSettings);
    const navUsersBtn = $("nav-users-btn");
    if (navUsersBtn) navUsersBtn.classList.toggle("active", isUsers);
    if (isSettings) loadSettings();
    if (isUsers) loadAdminUsers();
  }

  function syncNewUserTenantField() {
    const roleSel = $("new-user-role");
    const tenantWrap = $("new-user-tenant-wrap");
    const tenantSel = $("new-user-tenant");
    if (!roleSel || !tenantWrap || !tenantSel) return;
    const isGroupAdmin = roleSel.value === "group_admin";
    tenantWrap.classList.toggle("hidden", isGroupAdmin);
    tenantSel.disabled = isGroupAdmin;
  }

  function formatRoleLabel(role) {
    if (role === "group_admin") return t("role_group_admin");
    if (role === "crm_operator") return t("role_crm_operator");
    return t("role_brand_manager");
  }

  async function loadAdminUsers() {
    if (!state.user || state.user.role !== "group_admin") return;
    const tbody = $("users-table-body");
    if (tbody && !state.adminUsersData) {
      tbody.innerHTML = Array.from({ length: 3 })
        .map(() => '<tr><td colspan="5"><div class="skeleton-cell"></div></td></tr>')
        .join("");
    }
    try {
      const data = await apiFetch("/api/v1/admin/users");
      state.adminUsersData = data;
      renderAdminUsers(data);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function renderAdminUsers(data) {
    const tbody = $("users-table-body");
    const countPill = $("users-count-pill");
    const tenantSel = $("new-user-tenant");
    if (!tbody || !data) return;

    const users = data.users || [];
    const tenants = data.tenants || [];
    if (countPill) {
      const unit = state.lang === "en"
        ? (users.length > 1 ? "accounts" : "account")
        : (users.length > 1 ? "comptes" : "compte");
      countPill.textContent = `${users.length} ${unit}`;
    }

    if (tenantSel) {
      const prevValue = tenantSel.value;
      tenantSel.innerHTML = "";
      tenants.forEach((tn) => {
        const opt = document.createElement("option");
        opt.value = tn.slug;
        opt.textContent = tn.name;
        tenantSel.appendChild(opt);
      });
      if (prevValue && tenants.some((tn) => tn.slug === prevValue)) {
        tenantSel.value = prevValue;
      }
      syncNewUserTenantField();
    }

    tbody.innerHTML = "";
    users.forEach((usr) => {
      const isSelf = state.user && usr.id === state.user.id;
      const tr = document.createElement("tr");

      const tdUser = document.createElement("td");
      const nameDiv = document.createElement("div");
      nameDiv.className = "user-cell-name";
      nameDiv.textContent = usr.full_name;
      if (isSelf) {
        const badge = document.createElement("span");
        badge.className = "you-tag";
        badge.textContent = t("you_badge");
        nameDiv.appendChild(badge);
      }
      const emailDiv = document.createElement("div");
      emailDiv.className = "user-cell-email";
      emailDiv.textContent = usr.email;
      tdUser.appendChild(nameDiv);
      tdUser.appendChild(emailDiv);

      const tdRole = document.createElement("td");
      const roleSpan = document.createElement("span");
      roleSpan.className = "role-badge" + (usr.role === "group_admin" ? " admin" : "");
      roleSpan.textContent = formatRoleLabel(usr.role);
      tdRole.appendChild(roleSpan);

      const tdPlat = document.createElement("td");
      tdPlat.textContent = usr.role === "group_admin"
        ? t("user_all_tenants")
        : (usr.tenant_name || usr.tenant_slug || "—");

      const tdStatus = document.createElement("td");
      const statusSpan = document.createElement("span");
      statusSpan.className = usr.is_active ? "status-badge-active" : "status-badge-off";
      if (usr.is_active) {
        const dot = document.createElement("span");
        dot.className = "dot-teal";
        statusSpan.appendChild(dot);
      }
      const statusText = document.createElement("span");
      statusText.textContent = usr.is_active ? t("status_active") : t("status_disabled");
      statusSpan.appendChild(statusText);
      tdStatus.appendChild(statusSpan);

      const tdActions = document.createElement("td");
      tdActions.className = "ta-right";
      const actWrap = document.createElement("div");
      actWrap.className = "user-actions-cell";

      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "btn-outline xs";
      toggleBtn.disabled = isSelf;
      toggleBtn.textContent = usr.is_active ? t("action_disable") : t("action_enable");
      toggleBtn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/v1/admin/users/${usr.id}/status`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ is_active: !usr.is_active }),
          });
          showToast(t("toast_user_updated"));
          await loadAdminUsers();
        } catch (err) {
          showToast(err.message, true);
        }
      });

      const resetPwBtn = document.createElement("button");
      resetPwBtn.type = "button";
      resetPwBtn.className = "btn-outline xs";
      resetPwBtn.textContent = t("action_reset_pw");
      resetPwBtn.addEventListener("click", async () => {
        const nextPw = window.prompt(t("prompt_new_password"));
        if (nextPw === null) return;
        if (nextPw.length < 8) {
          showToast(t("password_too_short"), true);
          return;
        }
        try {
          await apiFetch(`/api/v1/admin/users/${usr.id}/password`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ new_password: nextPw }),
          });
          showToast(t("toast_password_reset"));
        } catch (err) {
          showToast(err.message, true);
        }
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn-danger-ghost";
      delBtn.disabled = isSelf;
      delBtn.textContent = t("action_delete");
      delBtn.addEventListener("click", async () => {
        if (!window.confirm(t("confirm_delete_user"))) return;
        try {
          await apiFetch(`/api/v1/admin/users/${usr.id}`, { method: "DELETE" });
          showToast(t("toast_user_deleted"));
          await loadAdminUsers();
        } catch (err) {
          showToast(err.message, true);
        }
      });

      actWrap.appendChild(resetPwBtn);
      actWrap.appendChild(toggleBtn);
      actWrap.appendChild(delBtn);
      tdActions.appendChild(actWrap);

      tr.appendChild(tdUser);
      tr.appendChild(tdRole);
      tr.appendChild(tdPlat);
      tr.appendChild(tdStatus);
      tr.appendChild(tdActions);
      tbody.appendChild(tr);
    });
  }

  function updateChatHeader() {
    if (!state.settings) return;
    const name = state.settings.tenant_name || state.activeSlug || "";
    $("chat-header-label").textContent = `Kora V3 · ${name}`;
    $("settings-title").textContent = `${t("nav_settings")} · ${name}`;
  }

  // --- CHARGEMENT DU WORKSPACE ---
  async function bootstrapWorkspace(slug) {
    state.activeSlug = slug;
    state.activeThreadId = null;
    state.deliverables = null;
    await loadSettings();
    await loadThreads();
    renderEmptyChat();
    renderDeliverables(null);
  }

  async function loadSettings() {
    if (!state.activeSlug) return;
    const data = await apiFetch(`/api/v1/workspace/${state.activeSlug}/settings`);
    state.settings = data;
    updateChatHeader();

    // Sélecteur de plateforme
    const sel = $("tenant-select");
    sel.innerHTML = "";
    data.allowed_tenants.forEach((tn) => {
      const opt = document.createElement("option");
      opt.value = tn.slug;
      opt.textContent = tn.name;
      if (tn.slug === data.tenant_slug) opt.selected = true;
      sel.appendChild(opt);
    });
    sel.disabled = data.allowed_tenants.length <= 1;
    $("tenant-sub").textContent =
      data.allowed_tenants.length > 1
        ? `${data.allowed_tenants.length} ${state.lang === "en" ? "platforms" : "plateformes"}`
        : data.brand_kit.domain;
    $("tenant-dot").style.background = data.brand_kit.secondary_color || "#10B981";

    // Statut agent
    const sch = data.schedule;
    $("agent-status-text").textContent = sch.autonomous_enabled
      ? `${t("agent_active")} · ${formatShortDay(sch.day)} ${sch.time}`
      : t("disabled");

    // Carte 1 : Source de données
    setSourceTab(data.data_source.type || "csv");
    $("ds-api-url").value = data.data_source.config.api_url || "";
    $("ds-api-token").value = "";
    $("ds-api-token").placeholder = data.data_source.config.has_api_token
      ? t("saved_hint_token")
      : "Token / Bearer key";
    $("ds-sql-url").placeholder = data.data_source.config.has_sql_url
      ? t("saved_hint_token")
      : "postgresql://readonly:***@host:5432/db";
    $("ds-sql-url").value = "";
    $("ds-sql-url").placeholder = data.data_source.config.has_sql_url
      ? t("saved_hint_token")
      : "postgresql://readonly:***@host:5432/db";
    $("ds-sql-view").value = data.data_source.config.sql_view || "v_kora_players_daily";
    $("ds-webhook-url").value = `${window.location.origin}/api/v1/workspace/${data.tenant_slug}/events/webhook`;
    $("csv-loaded-info").textContent = `${data.data_source.players_loaded} ${state.lang === "en" ? "players loaded" : "joueurs chargés"}`;

    // Carte 2 : Planification & E-mails
    $("set-autonomous").checked = !!sch.autonomous_enabled;
    $("set-autonomous-label").textContent = sch.autonomous_enabled ? t("agent_enabled_pill") : t("agent_paused_pill");
    const autoPillEl = $("set-autonomous").closest(".toggle-pill");
    if (autoPillEl) autoPillEl.classList.toggle("is-off", !sch.autonomous_enabled);
    $("set-frequency").value = sch.frequency || "weekly";
    $("set-day").value = sch.day || "Vendredi";
    $("set-time").value = sch.time || "14:00";
    $("set-default-lang").value = sch.default_language || "fr";
    renderEmailChips(sch.recipients || []);

    // Carte 3 : Kit Marque Blanche
    $("set-color-primary").value = data.brand_kit.primary_color || "#1E3A8A";
    $("hex-primary").textContent = $("set-color-primary").value.toUpperCase();
    $("set-color-secondary").value = data.brand_kit.secondary_color || "#10B981";
    $("hex-secondary").textContent = $("set-color-secondary").value.toUpperCase();
    $("set-color-accent").value = data.brand_kit.accent_color || "#DC2626";
    $("hex-accent").textContent = $("set-color-accent").value.toUpperCase();
    $("set-domain").value = data.brand_kit.domain || "";
    $("set-payments").value = (data.brand_kit.payment_methods || []).join(", ");
    if (data.brand_kit.has_logo && data.brand_kit.logo_url) {
      $("brand-logo-preview").src = `${data.brand_kit.logo_url}?t=${Date.now()}`;
      $("brand-logo-preview").classList.remove("hidden");
      $("logo-dropzone-label").textContent = t("logo_uploaded");
    } else {
      $("brand-logo-preview").classList.add("hidden");
      $("logo-dropzone-label").textContent = t("upload_logo");
    }

    // Carte 4 : Budget API The Odds
    const odds = data.odds_budget;
    document.querySelectorAll('input[name="odds_mode"]').forEach((r) => {
      r.checked = r.value === odds.mode;
      const card = r.closest(".radio-card");
      if (card) card.classList.toggle("selected", r.checked);
    });
    const isEn = state.lang === "en";
    const pPill = $("csv-loaded-pill");
    if (pPill) {
      pPill.textContent = `${Number(data.data_source.players_loaded || 0).toLocaleString(isEn ? "en-US" : "fr-FR")} ${isEn ? "players" : "joueurs"}`;
    }
    $("odds-cached-label").textContent = `${odds.cached_matches} ${isEn ? "matches cached" : "matchs en cache"}`;
    $("odds-key-status").textContent = odds.api_key_configured ? (isEn ? "API key OK" : "Clé API OK") : (isEn ? "Demo mode" : "Mode démo");
    const pct = odds.api_key_configured ? Math.min(100, Math.max(12, Math.round((odds.cached_matches / 800) * 100))) : 15;
    $("odds-progress-fill").style.width = `${pct}%`;
  }

  function renderEmailChips(recipients) {
    const list = $("email-chips-list");
    list.innerHTML = "";
    if (!recipients.length) {
      const none = document.createElement("span");
      none.style.cssText = "font-size:12px;color:var(--subtle);";
      none.textContent = t("no_recipients");
      list.appendChild(none);
      return;
    }
    recipients.forEach((rec) => {
      const chip = document.createElement("span");
      chip.className = "chip-tag";
      chip.innerHTML = `<span></span><button type="button" aria-label="Supprimer">×</button>`;
      chip.querySelector("span").textContent = rec.recipient_email;
      chip.querySelector("button").addEventListener("click", async () => {
        try {
          await apiFetch(`/api/v1/workspace/${state.activeSlug}/email-schedules/${rec.schedule_id}`, {
            method: "DELETE",
          });
          await loadSettings();
        } catch (err) {
          showToast(err.message, true);
        }
      });
      list.appendChild(chip);
    });
  }

  function setSourceTab(sourceType) {
    state.activeSourceType = sourceType;
    document.querySelectorAll("#source-tabs .seg-tab").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-source") === sourceType);
    });
    ["api_rest", "sql_readonly", "webhook", "csv"].forEach((k) => {
      $(`src-fields-${k}`).classList.toggle("hidden", k !== sourceType);
    });
  }

  // --- DISCUSSIONS & CHAT ---
  async function loadThreads() {
    if (!state.activeSlug) return;
    const data = await apiFetch(`/api/v1/workspace/${state.activeSlug}/chat/threads`);
    const list = $("threads-list");
    list.innerHTML = "";
    const threads = data.threads || [];
    if (!threads.length) {
      const empty = document.createElement("div");
      empty.style.cssText = "padding:8px 10px;font-size:12px;color:var(--subtle);";
      empty.textContent = t("no_threads");
      list.appendChild(empty);
      return;
    }
    threads.forEach((th) => {
      const item = document.createElement("div");
      item.className = "thread-item" + (th.id === state.activeThreadId ? " active" : "");
      const title = document.createElement("span");
      title.className = "thread-title";
      title.textContent = th.title;
      const del = document.createElement("button");
      del.className = "thread-del";
      del.type = "button";
      del.textContent = "×";
      del.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        try {
          await apiFetch(`/api/v1/workspace/${state.activeSlug}/chat/threads/${th.id}`, { method: "DELETE" });
          if (state.activeThreadId === th.id) {
            state.activeThreadId = null;
            renderEmptyChat();
            renderDeliverables(null);
          }
          await loadThreads();
        } catch (err) {
          showToast(err.message, true);
        }
      });
      item.appendChild(title);
      item.appendChild(del);
      item.addEventListener("click", () => openThread(th.id));
      list.appendChild(item);
    });
  }

  async function openThread(threadId) {
    switchView("chat");
    const detail = await apiFetch(`/api/v1/workspace/${state.activeSlug}/chat/threads/${threadId}`);
    state.activeThreadId = threadId;
    const box = $("chat-messages");
    box.innerHTML = "";
    (detail.messages || []).forEach((m) => appendMessage(m));
    renderDeliverables(detail.latest_deliverables || null);
    await loadThreads();
    box.scrollTop = box.scrollHeight;
  }

  function renderEmptyChat() {
    const box = $("chat-messages");
    box.innerHTML = `
      <div class="welcome-box">
        <h2 data-i18n="welcome_title">${t("welcome_title")}</h2>
        <p data-i18n="welcome_desc">${t("welcome_desc")}</p>
      </div>
    `;
    syncQuickChipsHick();
  }

  function appendMessage(msg, { animateReveal = false } = {}) {
    const box = $("chat-messages");
    const welcome = box.querySelector(".welcome-box");
    if (welcome) welcome.remove();

    const row = document.createElement("div");
    row.className = "msg-row " + msg.role;

    if (msg.role === "user") {
      const bubble = document.createElement("div");
      bubble.className = "user-bubble";
      bubble.textContent = msg.content;
      row.appendChild(bubble);
    } else {
      const block = document.createElement("div");
      block.className = "ai-block" + (animateReveal ? " mask-reveal" : "");

      const author = document.createElement("div");
      author.className = "ai-author";
      author.innerHTML = `<span class="ai-k-badge">K</span><span>Kora V3</span>`;
      block.appendChild(author);

      const txt = document.createElement("div");
      txt.className = "ai-text";
      txt.innerHTML = renderFormattedMarkdown(msg.content);
      block.appendChild(txt);

      if (Array.isArray(msg.metrics) && msg.metrics.length > 0) {
        const grid = document.createElement("div");
        grid.className = "metrics-row";
        msg.metrics.forEach((m) => {
          const card = document.createElement("div");
          card.className = "metric-card";
          card.innerHTML = `<div class="m-label"></div><div class="m-val"></div>${m.sub ? '<div class="m-sub"></div>' : ""}`;
          card.querySelector(".m-label").textContent = m.label || "";
          card.querySelector(".m-val").textContent = m.value || "";
          if (m.sub) card.querySelector(".m-sub").textContent = m.sub;
          grid.appendChild(card);
        });
        block.appendChild(grid);
      }

      if (Array.isArray(msg.rows) && msg.rows.length > 0 && typeof msg.rows[0] === "object") {
        const cols = Object.keys(msg.rows[0]);
        if (cols.length > 0) {
          const wrap = document.createElement("div");
          wrap.className = "data-table-wrap";
          const table = document.createElement("table");
          table.className = "data-table";
          const thead = document.createElement("thead");
          const hr = document.createElement("tr");
          cols.forEach((c) => {
            const th = document.createElement("th");
            th.textContent = c.replace(/_/g, " ");
            hr.appendChild(th);
          });
          thead.appendChild(hr);
          const tbody = document.createElement("tbody");
          msg.rows.slice(0, 10).forEach((r) => {
            const tr = document.createElement("tr");
            cols.forEach((c) => {
              const td = document.createElement("td");
              const v = r[c];
              td.textContent = v === null || v === undefined ? "—" : String(v);
              tr.appendChild(td);
            });
            tbody.appendChild(tr);
          });
          table.appendChild(thead);
          table.appendChild(tbody);
          wrap.appendChild(table);
          block.appendChild(wrap);
        }
      }

      if (Array.isArray(msg.steps) && msg.steps.length > 0) {
        const cl = document.createElement("div");
        cl.className = "checklist-card";
        msg.steps.forEach((s) => {
          const line = document.createElement("div");
          line.className = "check-line";
          line.innerHTML = `<span class="ck">✓</span><span class="lbl"></span>${s.meta ? '<span class="meta"></span>' : ""}`;
          line.querySelector(".lbl").textContent = s.label || "";
          if (s.meta) line.querySelector(".meta").textContent = s.meta;
          cl.appendChild(line);
        });
        block.appendChild(cl);
      }

      if (msg.sql_executed) {
        const det = document.createElement("details");
        det.className = "sql-details";
        const sum = document.createElement("summary");
        sum.textContent = t("view_sql");
        const pre = document.createElement("pre");
        pre.textContent = msg.sql_executed;
        det.appendChild(sum);
        det.appendChild(pre);
        block.appendChild(det);
      }

      row.appendChild(block);
    }

    box.appendChild(row);
    box.scrollTop = box.scrollHeight;
    syncQuickChipsHick();
  }

  async function sendChatMessage(text) {
    const clean = (text || "").trim();
    if (!clean || state.isSending || !state.activeSlug) return;
    state.isSending = true;
    setButtonBusy($("chat-send-btn"), true);

    appendMessage({ role: "user", content: clean });
    const chatInp = $("chat-input");
    chatInp.value = "";
    chatInp.style.height = "auto";

    // Seuil de Doherty : feedback riche immédiat (< 16 ms) + progression des étapes
    const typing = document.createElement("div");
    typing.className = "doherty-thinking mask-reveal";
    typing.innerHTML =
      `<div class="doherty-head"><span class="doherty-spinner"></span><span class="doherty-label">${escapeHtml(t("doherty_step_1"))}</span></div>` +
      `<div class="doherty-bars"><div class="doherty-bar mid"></div><div class="doherty-bar short"></div></div>`;
    $("chat-messages").appendChild(typing);
    $("chat-messages").scrollTop = $("chat-messages").scrollHeight;
    const stepLabel = typing.querySelector(".doherty-label");
    const tStep2 = setTimeout(() => { if (stepLabel) stepLabel.textContent = t("doherty_step_2"); }, 1200);
    const tStep3 = setTimeout(() => { if (stepLabel) stepLabel.textContent = t("doherty_step_3"); }, 3400);

    try {
      const resp = await apiFetch(`/api/v1/workspace/${state.activeSlug}/chat/message`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: clean,
          thread_id: state.activeThreadId,
          language: state.lang,
        }),
      });
      clearTimeout(tStep2);
      clearTimeout(tStep3);
      typing.remove();
      state.activeThreadId = resp.thread_id;
      appendMessage(resp.message, { animateReveal: true });
      if (resp.deliverables) {
        renderDeliverables(resp.deliverables);
        setRightCollapsed(false);
        triggerConfirmPulse($("poster-preview-box"), "teal");
      }
      await loadThreads();
    } catch (err) {
      clearTimeout(tStep2);
      clearTimeout(tStep3);
      typing.remove();
      showToast(err.message, true);
    } finally {
      state.isSending = false;
      setButtonBusy($("chat-send-btn"), false);
    }
  }

  // --- LIVRABLES PANNEAU DROIT ---
  function renderDeliverables(del) {
    state.deliverables = del;
    if (!del) {
      $("deliverables-empty").classList.remove("hidden");
      $("deliverables-content").classList.add("hidden");
      return;
    }
    $("deliverables-empty").classList.add("hidden");
    $("deliverables-content").classList.remove("hidden");

    const ts = Date.now();
    const previewBox = $("poster-preview-box");
    if (previewBox) {
      previewBox.classList.remove("mask-reveal");
      void previewBox.offsetWidth;
      previewBox.classList.add("mask-reveal");
    }
    $("poster-img").src = `${del.poster_url}?t=${ts}`;
    $("poster-meta-title").textContent = del.title || "";
    $("sms-textarea").value = del.sms_text || "";
    $("sms-mini-text").textContent = del.sms_text || "—";
    $("sms-char-count").textContent = `${(del.sms_text || "").length} ${t("chars_unit")}`;
    $("excel-targets-count").textContent = `${del.exported_targets_count || 0} ${state.lang === "en" ? "players (RG excluded)" : "joueurs (RG exclus)"}`;

    $("download-pdf-link").href = del.pdf_url;
    $("download-excel-link").href = del.excel_url;
    $("download-poster-link").href = del.poster_url;
    $("pack-zip-link").href = del.pack_zip_url;
  }

  function switchRightTab(tab) {
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-tab") === tab);
    });
    ["poster", "sms", "files"].forEach((k) => {
      $(`panel-${k}`).classList.toggle("hidden", k !== tab);
    });
    $("sms-mini-card").classList.toggle("hidden", tab === "sms");
  }

  // --- ÉVÉNEMENTS ---
  function bindEvents() {
    $("auth-lang-btn").addEventListener("click", toggleLang);
    $("app-lang-btn").addEventListener("click", toggleLang);
    $("auth-theme-btn").addEventListener("click", toggleTheme);
    $("app-theme-btn").addEventListener("click", toggleTheme);

    $("collapse-left-btn").addEventListener("click", () => setLeftCollapsed(true));
    $("expand-left-btn").addEventListener("click", () => setLeftCollapsed(false));
    $("expand-left-settings-btn").addEventListener("click", () => setLeftCollapsed(false));
    $("expand-left-users-btn").addEventListener("click", () => setLeftCollapsed(false));
    $("toggle-right-btn").addEventListener("click", () => setRightCollapsed(!state.rightCollapsed));
    $("close-right-btn").addEventListener("click", () => setRightCollapsed(true));

    $("toggle-pw-btn").addEventListener("click", () => {
      const inp = $("login-password");
      const show = inp.type === "password";
      inp.type = show ? "text" : "password";
      morphIcon($("toggle-pw-btn"), show ? ICON_EYE_OFF : ICON_EYE_OPEN);
    });
    $("toggle-new-user-pw-btn").addEventListener("click", () => {
      const inp = $("new-user-password");
      const show = inp.type === "password";
      inp.type = show ? "text" : "password";
      morphIcon($("toggle-new-user-pw-btn"), show ? ICON_EYE_OFF : ICON_EYE_OPEN);
    });
    const posterImgEl = $("poster-img");
    if (posterImgEl) posterImgEl.addEventListener("click", () => openPosterZoom(posterImgEl));
    const lbEl = $("poster-lightbox");
    if (lbEl) lbEl.addEventListener("click", closePosterZoom);
    const lbCloseEl = $("poster-lightbox-close");
    if (lbCloseEl) lbCloseEl.addEventListener("click", (ev) => { ev.stopPropagation(); closePosterZoom(); });
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") closePosterZoom();
    });
    $("new-user-role").addEventListener("change", syncNewUserTenantField);
    $("forgot-pw-btn").addEventListener("click", () => $("forgot-modal").classList.remove("hidden"));
    $("forgot-close-btn").addEventListener("click", () => $("forgot-modal").classList.add("hidden"));

    $("login-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      $("login-error").classList.add("hidden");
      setButtonBusy($("login-submit-btn"), true);
      try {
        const res = await apiFetch("/api/v1/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email: $("login-email").value.trim(),
            password: $("login-password").value,
            remember_me: $("login-remember").checked,
          }),
        });
        state.user = res.user;
        syncAdminNavVisibility();
        await bootstrapWorkspace(res.user.tenant_slug);
        showAppView();
      } catch (err) {
        $("login-error").textContent = err.message || t("login_failed");
        $("login-error").classList.remove("hidden");
      } finally {
        setButtonBusy($("login-submit-btn"), false);
      }
    });

    $("logout-btn").addEventListener("click", async () => {
      try {
        await apiFetch("/api/v1/auth/logout", { method: "POST" });
      } catch (_err) {
        // Ignore
      }
      state.user = null;
      state.activeSlug = null;
      state.adminUsersData = null;
      syncAdminNavVisibility();
      showAuthView();
    });

    $("tenant-select").addEventListener("change", (ev) => bootstrapWorkspace(ev.target.value));
    $("nav-chat-btn").addEventListener("click", () => switchView("chat"));
    $("nav-settings-btn").addEventListener("click", () => switchView("settings"));
    $("nav-users-btn").addEventListener("click", () => switchView("users"));

    $("create-user-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const errBox = $("create-user-error");
      const submitBtn = $("create-user-submit-btn");
      errBox.classList.add("hidden");
      submitBtn.disabled = true;
      const role = $("new-user-role").value;
      try {
        await apiFetch("/api/v1/admin/users", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            full_name: $("new-user-name").value.trim(),
            email: $("new-user-email").value.trim(),
            password: $("new-user-password").value,
            role,
            tenant_slug: role === "group_admin" ? null : $("new-user-tenant").value,
          }),
        });
        $("create-user-form").reset();
        syncNewUserTenantField();
        triggerConfirmPulse(submitBtn, "teal");
        showToast(t("toast_user_created"));
        await loadAdminUsers();
      } catch (err) {
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
      } finally {
        setButtonBusy(submitBtn, false);
      }
    });
    $("new-chat-btn").addEventListener("click", () => {
      switchView("chat");
      state.activeThreadId = null;
      renderEmptyChat();
      renderDeliverables(null);
      loadThreads();
    });

    const chatInputEl = $("chat-input");
    chatInputEl.addEventListener("input", () => {
      chatInputEl.style.height = "auto";
      chatInputEl.style.height = Math.min(chatInputEl.scrollHeight, 160) + "px";
    });
    chatInputEl.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey) {
        ev.preventDefault();
        sendChatMessage(chatInputEl.value);
      }
    });
    $("chat-form").addEventListener("submit", (ev) => {
      ev.preventDefault();
      sendChatMessage(chatInputEl.value);
    });
    document.querySelectorAll(".q-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const key = chip.getAttribute("data-prompt-key");
        sendChatMessage(t("prompt_" + key));
      });
    });

    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchRightTab(btn.getAttribute("data-tab")));
    });
    $("open-sms-tab-btn").addEventListener("click", () => switchRightTab("sms"));

    const tryCampChatBtn = $("try-campaign-chat-btn");
    if (tryCampChatBtn) {
      tryCampChatBtn.addEventListener("click", () => {
        sendChatMessage(t("prompt_chip_campaign"));
      });
    }

    const testCampNowBtn = $("test-campaign-now-btn");
    if (testCampNowBtn) {
      testCampNowBtn.addEventListener("click", async () => {
        const pill = $("test-campaign-status");
        testCampNowBtn.disabled = true;
        pill.classList.remove("hidden", "err");
        pill.textContent = t("test_campaign_running");
        try {
          const runRes = await apiFetch(`/api/v1/workspace/${state.activeSlug}/agent/run`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              trigger_source: "manual",
              language: state.lang,
              dry_run: false,
              idempotency_key: `manual_test_${Date.now()}`,
              refresh_sports: true,
              use_vision_qa: true,
            }),
          });
          const qaScore = runRes.qa_verdict ? `QA ${runRes.qa_verdict.score}/100` : "OK";
          const okRun = runRes.status === "completed" || runRes.status === "dry_run_completed";
          pill.textContent = okRun
            ? `● ${t("test_campaign_done")} · ${qaScore}`
            : `× ${runRes.error_message || runRes.status}`;
          pill.classList.toggle("err", !okRun);
          showToast(okRun ? `${t("test_campaign_done")} (${qaScore})` : (runRes.error_message || runRes.status), !okRun);
          if (runRes.campaign_id) {
            const base = `/api/v1/workspace/${state.activeSlug}/campaigns/${runRes.campaign_id}`;
            renderDeliverables({
              campaign_id: runRes.campaign_id,
              title: runRes.deliverables?.title || "",
              sms_text: runRes.deliverables?.sms_text || "",
              exported_targets_count: runRes.deliverables?.exported_targets_count || 0,
              poster_url: `${base}/poster`,
              pdf_url: `${base}/pdf`,
              excel_url: `${base}/excel`,
              pack_zip_url: `${base}/pack.zip`,
            });
          }
        } catch (err) {
          pill.textContent = "× " + err.message;
          pill.classList.add("err");
          showToast(err.message, true);
        } finally {
          testCampNowBtn.disabled = false;
        }
      });
    }

    $("sms-textarea").addEventListener("input", (ev) => {
      $("sms-char-count").textContent = `${ev.target.value.length} ${t("chars_unit")}`;
    });
    $("sms-copy-btn").addEventListener("click", async () => {
      const copyBtn = $("sms-copy-btn");
      await navigator.clipboard.writeText($("sms-textarea").value || "");
      const originalText = copyBtn.textContent;
      copyBtn.innerHTML = ICON_CHECK + " " + escapeHtml(t("copied_short"));
      triggerConfirmPulse(copyBtn, "teal");
      showToast(t("toast_sms_copied"));
      setTimeout(() => { copyBtn.textContent = originalText; }, 1600);
    });
    $("sms-save-btn").addEventListener("click", async () => {
      if (!state.deliverables) return;
      const saveBtn = $("sms-save-btn");
      setButtonBusy(saveBtn, true);
      try {
        const newSms = $("sms-textarea").value;
        await apiFetch(
          `/api/v1/workspace/${state.activeSlug}/campaigns/${state.deliverables.campaign_id}/sms`,
          {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sms_text: newSms }),
          }
        );
        state.deliverables.sms_text = newSms;
        $("sms-mini-text").textContent = newSms;
        triggerConfirmPulse(saveBtn, "teal");
        showToast(t("toast_sms_saved"));
      } catch (err) {
        showToast(err.message, true);
      } finally {
        setButtonBusy(saveBtn, false);
      }
    });

    $("send-pack-email-btn").addEventListener("click", async () => {
      if (!state.deliverables) return;
      const mailBtn = $("send-pack-email-btn");
      setButtonBusy(mailBtn, true);
      try {
        const res = await apiFetch(`/api/v1/workspace/${state.activeSlug}/email-schedules/send-now`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ campaign_id: state.deliverables.campaign_id }),
        });
        triggerConfirmPulse(mailBtn, "teal");
        showToast(res.message || t("toast_email_sent"));
      } catch (err) {
        showToast(err.message, true);
      } finally {
        setButtonBusy(mailBtn, false);
      }
    });

    // Réglages
    document.querySelectorAll("#source-tabs .seg-tab").forEach((b) => {
      b.addEventListener("click", () => setSourceTab(b.getAttribute("data-source")));
    });
    $("set-autonomous").addEventListener("change", (ev) => {
      $("set-autonomous-label").textContent = ev.target.checked ? t("agent_enabled_pill") : t("agent_paused_pill");
      const autoPill = ev.target.closest(".toggle-pill");
      if (autoPill) autoPill.classList.toggle("is-off", !ev.target.checked);
    });
    document.querySelectorAll('input[name="odds_mode"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        document.querySelectorAll('input[name="odds_mode"]').forEach((r) => {
          const card = r.closest(".radio-card");
          if (card) card.classList.toggle("selected", r.checked);
        });
      });
    });
    [
      ["set-color-primary", "hex-primary"],
      ["set-color-secondary", "hex-secondary"],
      ["set-color-accent", "hex-accent"],
    ].forEach(([inpId, hexId]) => {
      $(inpId).addEventListener("input", (ev) => {
        $(hexId).textContent = ev.target.value.toUpperCase();
      });
    });

    $("save-settings-btn").addEventListener("click", async () => {
      const saveBtn = $("save-settings-btn");
      setButtonBusy(saveBtn, true);
      try {
        const oddsRadio = document.querySelector('input[name="odds_mode"]:checked');
        const payments = $("set-payments")
          .value.split(",")
          .map((s) => s.trim())
          .filter(Boolean);
        await apiFetch(`/api/v1/workspace/${state.activeSlug}/settings`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            data_source_type: state.activeSourceType,
            data_source_config: {
              api_url: $("ds-api-url").value.trim(),
              api_token: $("ds-api-token").value.trim(),
              sql_url: $("ds-sql-url").value.trim(),
              sql_view: $("ds-sql-view").value.trim(),
            },
            autonomous_enabled: $("set-autonomous").checked,
            schedule_frequency: $("set-frequency").value,
            schedule_day: $("set-day").value.trim() || "Vendredi",
            schedule_time: $("set-time").value.trim() || "14:00",
            default_language: $("set-default-lang").value,
            primary_color: $("set-color-primary").value,
            secondary_color: $("set-color-secondary").value,
            accent_color: $("set-color-accent").value,
            domain: $("set-domain").value.trim(),
            payment_methods: payments,
            odds_mode: oddsRadio ? oddsRadio.value : "eco",
          }),
        });
        await loadSettings();
        triggerConfirmPulse(saveBtn, "teal");
        showToast(t("toast_settings_saved"));
      } catch (err) {
        showToast(err.message, true);
      } finally {
        setButtonBusy(saveBtn, false);
      }
    });

    $("test-source-btn").addEventListener("click", async () => {
      const testBtn = $("test-source-btn");
      const pill = $("test-source-status");
      pill.classList.remove("hidden", "err");
      pill.textContent = "…";
      setButtonBusy(testBtn, true);
      try {
        const res = await apiFetch(`/api/v1/workspace/${state.activeSlug}/settings/test-connection`, {
          method: "POST",
        });
        pill.textContent = (res.connected ? "● " : "× ") + res.message;
        pill.classList.toggle("err", !res.connected);
        if (res.connected) triggerConfirmPulse(pill, "teal");
      } catch (err) {
        pill.textContent = "× " + err.message;
        pill.classList.add("err");
      } finally {
        setButtonBusy(testBtn, false);
      }
    });

    $("add-email-btn").addEventListener("click", async () => {
      const email = $("add-email-input").value.trim();
      if (!email) return;
      try {
        await apiFetch(`/api/v1/workspace/${state.activeSlug}/email-schedules`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            recipient_email: email,
            frequency: $("set-frequency").value,
            include_pdf: true,
            include_excel: true,
          }),
        });
        $("add-email-input").value = "";
        await loadSettings();
        showToast(t("toast_email_added"));
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("logo-upload-input").addEventListener("change", async (ev) => {
      const file = ev.target.files[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("file", file);
      try {
        await apiFetch(`/api/v1/workspace/${state.activeSlug}/settings/logo`, {
          method: "POST",
          body: fd,
        });
        await loadSettings();
        showToast(t("toast_logo_saved"));
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("csv-upload-input").addEventListener("change", async (ev) => {
      const file = ev.target.files[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("file", file);
      try {
        await apiFetch(`/api/v1/workspace/${state.activeSlug}/settings/upload-csv`, {
          method: "POST",
          body: fd,
        });
        await loadSettings();
        showToast(t("toast_csv_saved"));
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  // --- DÉMARRAGE ---
  async function init() {
    applyLang();
    applySidebarsState();
    bindEvents();
    ["chat-messages", "right-pane", "view-settings", "view-users"].forEach((id) => {
      attachElasticOverscroll($(id));
    });
    document.querySelectorAll(".sb-threads-wrap").forEach(attachElasticOverscroll);
    try {
      const me = await apiFetch("/api/v1/auth/me");
      state.user = me;
      syncAdminNavVisibility();
      await bootstrapWorkspace(me.tenant_slug);
      showAppView();
    } catch (_err) {
      syncAdminNavVisibility();
      showAuthView();
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
