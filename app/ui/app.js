// Logique client de la Mini-UI Web Kora V3 (Auth, Chat + Data Analyst SQL, Livrables, Réglages).

(function () {
  "use strict";

  const ICON_MOON = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3a7 7 0 0 0 9.79 9.79z"/></svg>';
  const ICON_SUN = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>';

  const state = {
    lang: localStorage.getItem("kora_lang") || "fr",
    theme: localStorage.getItem("kora_theme") || "light",
    user: null,
    activeSlug: null,
    activeView: "chat",
    activeThreadId: null,
    deliverables: null,
    settings: null,
    activeSourceType: "csv",
    isSending: false,
  };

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
      el.innerHTML = isDark ? ICON_SUN : ICON_MOON;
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
      ? `${t("agent_active")} · ${sch.day.slice(0, 3)}. ${sch.time}`
      : t("disabled");
    $("csv-loaded-info").textContent = `${data.data_source.players_loaded} ${isEn ? "players loaded" : "joueurs chargés"}`;
    const odds = data.odds_budget;
    $("odds-cached-label").textContent = `${odds.cached_matches} ${isEn ? "matches cached" : "matchs en cache"}`;
    $("odds-key-status").textContent = odds.api_key_configured ? "API Key OK" : (isEn ? "Demo mode" : "Mode démo");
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

  function switchView(viewName) {
    state.activeView = viewName;
    const isChat = viewName === "chat";
    $("view-chat").classList.toggle("hidden", !isChat);
    $("view-settings").classList.toggle("hidden", isChat);
    $("nav-chat-btn").classList.toggle("active", isChat);
    $("nav-settings-btn").classList.toggle("active", !isChat);
    if (!isChat) loadSettings();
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
        ? `${data.allowed_tenants.length} plateformes`
        : data.brand_kit.domain;
    $("tenant-dot").style.background = data.brand_kit.secondary_color || "#10B981";

    // Statut agent
    const sch = data.schedule;
    $("agent-status-text").textContent = sch.autonomous_enabled
      ? `${t("agent_active")} · ${sch.day.slice(0, 3)}. ${sch.time}`
      : t("disabled");

    // Carte 1 : Source de données
    setSourceTab(data.data_source.type || "csv");
    $("ds-api-url").value = data.data_source.config.api_url || "";
    $("ds-api-token").value = "";
    $("ds-api-token").placeholder = data.data_source.config.has_api_token
      ? "•••••••••••• (enregistré)"
      : "Token / Bearer key";
    $("ds-sql-url").value = data.data_source.config.sql_url || "";
    $("ds-sql-view").value = data.data_source.config.sql_view || "v_kora_players_daily";
    $("ds-webhook-url").value = `${window.location.origin}/api/v1/workspace/${data.tenant_slug}/events/webhook`;
    $("csv-loaded-info").textContent = `${data.data_source.players_loaded} ${state.lang === "en" ? "players loaded" : "joueurs chargés"}`;

    // Carte 2 : Planification & E-mails
    $("set-autonomous").checked = !!sch.autonomous_enabled;
    $("set-autonomous-label").textContent = sch.autonomous_enabled ? t("enabled") : t("disabled");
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
    });
    $("odds-cached-label").textContent = `${odds.cached_matches} ${state.lang === "en" ? "matches cached" : "matchs en cache"}`;
    $("odds-key-status").textContent = odds.api_key_configured ? "API Key OK" : "Mode démo";
    const pct = odds.api_key_configured ? Math.min(100, Math.max(12, Math.round((odds.cached_matches / 800) * 100))) : 15;
    $("odds-progress-fill").style.width = `${pct}%`;
  }

  function renderEmailChips(recipients) {
    const list = $("email-chips-list");
    list.innerHTML = "";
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
        <h2>${t("welcome_title")}</h2>
        <p>${t("welcome_desc")}</p>
      </div>
    `;
  }

  function appendMessage(msg) {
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
      block.className = "ai-block";

      const txt = document.createElement("div");
      txt.className = "ai-text";
      txt.textContent = msg.content;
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
  }

  async function sendChatMessage(text) {
    const clean = (text || "").trim();
    if (!clean || state.isSending || !state.activeSlug) return;
    state.isSending = true;
    $("chat-send-btn").disabled = true;

    appendMessage({ role: "user", content: clean });
    $("chat-input").value = "";

    const typing = document.createElement("div");
    typing.className = "typing-pill";
    typing.textContent = t("thinking");
    $("chat-messages").appendChild(typing);
    $("chat-messages").scrollTop = $("chat-messages").scrollHeight;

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
      typing.remove();
      state.activeThreadId = resp.thread_id;
      appendMessage(resp.message);
      if (resp.deliverables) {
        renderDeliverables(resp.deliverables);
      }
      await loadThreads();
    } catch (err) {
      typing.remove();
      showToast(err.message, true);
    } finally {
      state.isSending = false;
      $("chat-send-btn").disabled = false;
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
    $("poster-img").src = `${del.poster_url}?t=${ts}`;
    $("poster-meta-title").textContent = del.title || "";
    $("sms-textarea").value = del.sms_text || "";
    $("sms-mini-text").textContent = del.sms_text || "—";
    $("sms-char-count").textContent = `${(del.sms_text || "").length} car.`;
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

    $("toggle-pw-btn").addEventListener("click", () => {
      const inp = $("login-password");
      inp.type = inp.type === "password" ? "text" : "password";
    });
    $("forgot-pw-btn").addEventListener("click", () => $("forgot-modal").classList.remove("hidden"));
    $("forgot-close-btn").addEventListener("click", () => $("forgot-modal").classList.add("hidden"));

    $("login-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      $("login-error").classList.add("hidden");
      $("login-submit-btn").disabled = true;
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
        await bootstrapWorkspace(res.user.tenant_slug);
        showAppView();
      } catch (err) {
        $("login-error").textContent = err.message || t("login_failed");
        $("login-error").classList.remove("hidden");
      } finally {
        $("login-submit-btn").disabled = false;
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
      showAuthView();
    });

    $("tenant-select").addEventListener("change", (ev) => bootstrapWorkspace(ev.target.value));
    $("nav-chat-btn").addEventListener("click", () => switchView("chat"));
    $("nav-settings-btn").addEventListener("click", () => switchView("settings"));
    $("new-chat-btn").addEventListener("click", () => {
      switchView("chat");
      state.activeThreadId = null;
      renderEmptyChat();
      renderDeliverables(null);
      loadThreads();
    });

    $("chat-form").addEventListener("submit", (ev) => {
      ev.preventDefault();
      sendChatMessage($("chat-input").value);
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

    $("sms-textarea").addEventListener("input", (ev) => {
      $("sms-char-count").textContent = `${ev.target.value.length} car.`;
    });
    $("sms-copy-btn").addEventListener("click", async () => {
      await navigator.clipboard.writeText($("sms-textarea").value || "");
      showToast(t("toast_sms_copied"));
    });
    $("sms-save-btn").addEventListener("click", async () => {
      if (!state.deliverables) return;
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
        showToast(t("toast_sms_saved"));
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("send-pack-email-btn").addEventListener("click", async () => {
      if (!state.deliverables) return;
      try {
        const res = await apiFetch(`/api/v1/workspace/${state.activeSlug}/email-schedules/send-now`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ campaign_id: state.deliverables.campaign_id }),
        });
        showToast(res.message || t("toast_email_sent"));
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Réglages
    document.querySelectorAll("#source-tabs .seg-tab").forEach((b) => {
      b.addEventListener("click", () => setSourceTab(b.getAttribute("data-source")));
    });
    $("set-autonomous").addEventListener("change", (ev) => {
      $("set-autonomous-label").textContent = ev.target.checked ? t("enabled") : t("disabled");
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
        showToast(t("toast_settings_saved"));
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("test-source-btn").addEventListener("click", async () => {
      const pill = $("test-source-status");
      pill.classList.remove("hidden", "err");
      pill.textContent = "…";
      try {
        const res = await apiFetch(`/api/v1/workspace/${state.activeSlug}/settings/test-connection`, {
          method: "POST",
        });
        pill.textContent = (res.connected ? "● " : "× ") + res.message;
        pill.classList.toggle("err", !res.connected);
      } catch (err) {
        pill.textContent = "× " + err.message;
        pill.classList.add("err");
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
    bindEvents();
    try {
      const me = await apiFetch("/api/v1/auth/me");
      state.user = me;
      await bootstrapWorkspace(me.tenant_slug);
      showAppView();
    } catch (_err) {
      showAuthView();
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
