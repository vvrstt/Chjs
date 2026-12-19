/* ==========================================================================
   Chjs Mini App — Vanilla JS (без сборки и фреймворков).
   Работает и внутри Telegram (Telegram.WebApp), и в обычном браузере
   (тогда тема берётся из prefers-color-scheme, а initData недоступна).
   ========================================================================== */
(function () {
  "use strict";

  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  const cfg = window.CHJS_CONFIG || {};
  const SVG_NS = "http://www.w3.org/2000/svg";
  const GAUGE_CIRCUMFERENCE = 2 * Math.PI * 52; // r=52 в разметке gauge

  const $ = (id) => document.getElementById(id);
  const el = {
    form: $("searchForm"),
    input: $("targetInput"),
    clear: $("clearBtn"),
    analyzeBtn: $("analyzeBtn"),
    chips: $("chips"),
    errorBox: $("errorBox"),
    errorTitle: $("errorTitle"),
    errorText: $("errorText"),
    errorClose: $("errorClose"),
    loading: $("loading"),
    loadingTitle: $("loadingTitle"),
    loadingText: $("loadingText"),
    empty: $("emptyState"),
    result: $("result"),
    statusPill: $("statusPill"),
    statusPillText: $("statusPillText"),
    heroCard: $("heroCard"),
    heroAvatar: $("heroAvatar"),
    heroBadges: $("heroBadges"),
    heroTitle: $("heroTitle"),
    heroLink: $("heroLink"),
    heroDescription: $("heroDescription"),
    heroMeta: $("heroMeta"),
    shareBtn: $("shareBtn"),
    shareLinkBtn: $("shareLinkBtn"),
    shortlistBtn: $("shortlistBtn"),
    watchBtn: $("watchBtn"),
    retryBtn: $("retryBtn"),
    riskCard: $("riskCard"),
    riskBadge: $("riskBadge"),
    gaugeValue: $("gaugeValue"),
    riskScore: $("riskScore"),
    riskSummary: $("riskSummary"),
    signalsList: $("signalsList"),
    potCard: $("potCard"),
    themeBadge: $("themeBadge"),
    themeRow: $("themeRow"),
    themeLabel: $("themeLabel"),
    themeMeta: $("themeMeta"),
    potGrid: $("potGrid"),
    potPrice: $("potPrice"),
    potCurrency: $("potCurrency"),
    potCtrNote: $("potCtrNote"),
    planCard: $("planCard"),
    planBadge: $("planBadge"),
    planTitle: $("planTitle"),
    planText: $("planText"),
    planQuota: $("planQuota"),
    planBarFill: $("planBarFill"),
    planQuotaText: $("planQuotaText"),
    promoForm: $("promoForm"),
    promoInput: $("promoInput"),
    promoSubmit: $("promoSubmit"),
    promoNote: $("promoNote"),
    planPlans: $("planPlans"),
    planPlansList: $("planPlansList"),
    plansNote: $("plansNote"),
    adLoadBlock: $("adLoadBlock"),
    adLoadLevel: $("adLoadLevel"),
    adLoadBar: $("adLoadBar"),
    adLoadOrganic: $("adLoadOrganic"),
    adLoadAds: $("adLoadAds"),
    adLoadDrop: $("adLoadDrop"),
    adLoadText: $("adLoadText"),
    periodTrend: $("periodTrend"),
    csvBtn: $("csvBtn"),
    botNameHint: $("botNameHint"),
    batchBlock: $("batchBlock"),
    batchToggle: $("batchToggle"),
    batchBody: $("batchBody"),
    batchInput: $("batchInput"),
    batchCount: $("batchCount"),
    batchRunBtn: $("batchRunBtn"),
    batchProgress: $("batchProgress"),
    batchProgressFill: $("batchProgressFill"),
    batchProgressText: $("batchProgressText"),
    batchNote: $("batchNote"),
    batchResults: $("batchResults"),
    batchSummary: $("batchSummary"),
    batchTable: $("batchTable"),
    batchCsvBtn: $("batchCsvBtn"),
    shortlistBlock: $("shortlistBlock"),
    shortlistToggle: $("shortlistToggle"),
    shortlistBody: $("shortlistBody"),
    shortlistFilters: $("shortlistFilters"),
    shortlistList: $("shortlistList"),
    shortlistEmpty: $("shortlistEmpty"),
    shortlistCsvBtn: $("shortlistCsvBtn"),
    potVerdict: $("potVerdict"),
    potDisclaimer: $("potDisclaimer"),
    periodCard: $("periodCard"),
    periodMeta: $("periodMeta"),
    periodSlices: $("periodSlices"),
    periodNote: $("periodNote"),
    metricsSection: $("metricsSection"),
    metricsMeta: $("metricsMeta"),
    metricsGrid: $("metricsGrid"),
    chartCard: $("chartCard"),
    viewsChart: $("viewsChart"),
    audienceCard: $("audienceCard"),
    audienceMeta: $("audienceMeta"),
    audienceBars: $("audienceBars"),
    notesCard: $("notesCard"),
    notesList: $("notesList"),
    footerMeta: $("footerMeta"),

    // Навигация
    tabs: $("tabs"),
    bottomnav: $("bottomnav"),
    viewHome: $("viewHome"),
    viewCompare: $("viewCompare"),
    viewProfile: $("viewProfile"),

    // История проверок
    historyBlock: $("historyBlock"),
    historyList: $("historyList"),
    historyEmpty: $("historyEmpty"),
    historyClear: $("historyClear"),

    // Сравнение
    compareForm: $("compareForm"),
    compareInput: $("compareInput"),
    compareAddBtn: $("compareAddBtn"),
    compareList: $("compareList"),
    compareHint: $("compareHint"),
    compareTableWrap: $("compareTableWrap"),
    compareTable: $("compareTable"),
    compareError: $("compareError"),
    compareErrorTitle: $("compareErrorTitle"),
    compareErrorText: $("compareErrorText"),
    compareErrorClose: $("compareErrorClose"),
    overlapBtn: $("overlapBtn"),
    overlapResult: $("overlapResult"),

    // Профиль
    profileAvatar: $("profileAvatar"),
    profileName: $("profileName"),
    profileUsername: $("profileUsername"),
    profileMeta: $("profileMeta"),
    profileNote: $("profileNote"),
    profileFooter: $("profileFooter"),
    planWaitBtn: $("planWaitBtn")
  };

  const history = window.ChjsHistory || null;
  const COMPARE_LIMIT = 3;

  const API_PLACEHOLDER = "https://chjs-api.onrender.com";

  const state = {
    apiBase: resolveApiBase(),
    loading: false,
    current: null,
    lastQuery: "",
    loadingTimer: null,
    tab: "home",
    compare: [],
    compareBusy: false,
    currency: "RUB",
    subscription: null,
    subscriptionFailed: false,
    plans: null,
    plansFailed: false,
    batch: null,
    batchBusy: false,
    shortlistFilter: "all",
    reportMode: false,
  };

  // Курсы — грубые ориентиры, чтобы пересчитать валюту. Обновляются вручную
  // вместе с таблицей CPM: точность здесь не критична, важен порядок.
  // Курсы — ориентир для пересчёта; € в интерфейсе нет, только ₽ и $.
  const FX = { RUB: 1, USD: 100 };
  const CURRENCY_SYMBOL = { RUB: "₽", USD: "$" };
  // CTR больше не выбирается вручную: сервер считает его по тематике.
  const FALLBACK_CTR = 1.2;
  const POTENTIAL_KEY = "chjs_potential_prefs_v1";

  const TABS = ["home", "compare", "profile"];
  const TAB_TITLES = {
    home: "Главная",
    compare: "Сравнение",
    profile: "Профиль"
  };
  const COMPARE_KEY = "chjs_compare_v1";
  const SHORTLIST_KEY = "chjs_shortlist_v1";
  const SHORTLIST_LIMIT = 100;
  const SHORTLIST_STATUSES = { checked: "Проверен", bought: "Куплен", rejected: "Отказ" };
  const SHORTLIST_FILTERS = [{ key: "all", label: "Все" }].concat(
    Object.keys(SHORTLIST_STATUSES).map((key) => ({ key, label: SHORTLIST_STATUSES[key] }))
  );
  // Билет промокода переживает рестарт Render: подписки на сервере лежат
  // в памяти, а билет (подписанный сервером) хранится здесь и шлётся
  // назад в X-Promo-Ticket — премиум восстанавливается без повторного
  // ввода кода. Срок внутри билета абсолютный, рестарт его не продлевает.
  const PROMO_TICKET_KEY = "chjs_promo_ticket_v1";

  function promoTicket() {
    try {
      return window.localStorage.getItem(PROMO_TICKET_KEY) || "";
    } catch (_) {
      return "";
    }
  }

  function withPromo(headers) {
    const ticket = promoTicket();
    if (ticket) headers["X-Promo-Ticket"] = ticket;
    return headers;
  }

  /**
   * Флаги «что вообще можно посчитать» для этого типа ресурса.
   * Бэкенд отдаёт их в data.capabilities; если ответ старый (или из кэша
   * до обновления), выводим сами — чтобы UI не сломался.
   */
  function capabilitiesOf(data) {
    const entity = (data && data.entity) || {};
    const kind = entity.type || "channel";
    if (data && data.capabilities) return data.capabilities;
    const isChannel = kind === "channel";
    const hasViews = kind === "channel" || kind === "supergroup" || kind === "group";
    return {
      has_subscribers: isChannel,
      has_views: hasViews,
      has_reactions: hasViews,
      has_er: isChannel,
      has_reach: isChannel,
      subscriber_label: isChannel ? "Подписчики" : hasViews ? "Участники" : null,
      views_label: isChannel ? "Охват постов" : hasViews ? "Просмотры сообщений" : null
    };
  }

  const LOADING_STEPS = [
    "Подключаемся к Telegram…",
    "Собираем метаданные ресурса…",
    "Читаем последние посты…",
    "Считаем охваты и вовлечённость…",
    "Оцениваем признаки накрутки…"
  ];

  /* ------------------------------------------------------------------ */
  /* Telegram WebApp                                                    */
  /* ------------------------------------------------------------------ */

  function initTelegram() {
    if (!tg) {
      setStatus("Браузер", false);
      return;
    }
    try {
      tg.ready();
      tg.expand();
      if (tg.setHeaderColor) {
        try {
          tg.setHeaderColor("bg_color");
        } catch (_) {
          /* старые клиенты */
        }
      }
      if (tg.setBackgroundColor) {
        try {
          tg.setBackgroundColor("bg_color");
        } catch (_) {
          /* старые клиенты */
        }
      }
      if (tg.enableClosingConfirmation) {
        tg.enableClosingConfirmation();
      }
    } catch (err) {
      console.warn("[Ad Ways] Telegram WebApp init:", err);
    }
    applyTheme();
    if (tg.onEvent) {
      tg.onEvent("themeChanged", applyTheme);
      tg.onEvent("viewportChanged", () => {});
    }
    setStatus(tg.initData ? "Telegram" : "Браузер", Boolean(tg.initData));
  }

  function applyTheme() {
    if (!tg || !tg.themeParams) {
      const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      document.documentElement.dataset.theme = prefersDark ? "dark" : "light";
      return;
    }
    const p = tg.themeParams;
    const isDark = (p.bg_color || "#ffffff").toLowerCase() !== "#ffffff" ? isDarkColor(p.bg_color) : false;
    document.documentElement.dataset.theme = isDark ? "dark" : "light";

    const map = {
      "--tg-bg": p.bg_color,
      "--tg-secondary-bg": p.secondary_bg_color,
      "--tg-text": p.text_color,
      "--tg-hint": p.hint_color,
      "--tg-link": p.link_color,
      "--tg-button": p.button_color,
      "--tg-button-text": p.button_text_color,
      "--tg-accent": p.link_color || p.button_color,
      "--tg-destructive": p.destructive_text_color,
      "--tg-section-bg": p.section_bg_color,
      "--tg-header-bg": p.header_bg_color,
      "--tg-section-separator": p.section_separator_color
    };
    Object.keys(map).forEach((name) => {
      if (map[name]) {
        document.documentElement.style.setProperty(name, map[name]);
      }
    });
  }

  function isDarkColor(hex) {
    if (!hex) return false;
    const clean = String(hex).replace("#", "");
    if (clean.length !== 6) return false;
    const r = parseInt(clean.slice(0, 2), 16);
    const g = parseInt(clean.slice(2, 4), 16);
    const b = parseInt(clean.slice(4, 6), 16);
    return (r * 299 + g * 587 + b * 114) / 1000 < 128;
  }

  function setStatus(text, online) {
    el.statusPill.hidden = false;
    el.statusPillText.textContent = text;
    el.statusPill.classList.toggle("status-pill--offline", !online);
  }

  function haptic(type) {
    if (!tg || !tg.HapticFeedback) return;
    try {
      if (type === "success" || type === "error" || type === "warning") {
        tg.HapticFeedback.notificationOccurred(type);
      } else {
        tg.HapticFeedback.impactOccurred(type || "light");
      }
    } catch (_) {
      /* no-op */
    }
  }

  function showAlert(text) {
    if (tg && tg.showAlert) {
      tg.showAlert(text);
    } else {
      window.alert(text);
    }
  }

  /* ------------------------------------------------------------------ */
  /* API                                                                */
  /* ------------------------------------------------------------------ */

  /**
   * Возвращает базовый URL API:
   *   ""     — тот же origin (бэкенд раздаёт frontend/);
   *   "https://…" — отдельный сервис на Render;
   *   null   — не настроен, показываем подсказку.
   */
  function resolveApiBase() {
    const normalize = (value) => {
      const trimmed = String(value || "").trim();
      if (!trimmed) return "";
      if (trimmed === "same") return "";
      return trimmed.replace(/\/+$/, "");
    };
    const remember = (value) => {
      try {
        window.localStorage.setItem("chjs_api_base", value === "" ? "same" : value);
      } catch (_) {
        /* приватный режим */
      }
    };

    const params = new URLSearchParams(window.location.search);
    if (params.has("api")) {
      const value = normalize(params.get("api"));
      remember(value);
      return value;
    }

    try {
      const stored = window.localStorage.getItem("chjs_api_base");
      if (stored) return normalize(stored);
    } catch (_) {
      /* no-op */
    }

    const fromCfg = (cfg.API_BASE_URL || "").trim().replace(/\/+$/, "");
    if (fromCfg && fromCfg !== API_PLACEHOLDER) return normalize(fromCfg);
    return null;
  }

  async function analyze(target) {
    if (state.apiBase === null) {
      throw new ApiError(
        "Бэкенд ещё не подключён",
        "Укажите адрес сервиса на Render в frontend/config.js (API_BASE_URL) и запушьте изменения — " +
          "страница обновится автоматически. Адрес виден в Render: ваш Web Service → URL."
      );
    }

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 70000);

    const headers = { "Content-Type": "application/json" };
    if (tg && tg.initData) {
      headers["X-Telegram-Init-Data"] = tg.initData;
    }
    withPromo(headers);

    let response = null;
    let networkError = null;
    try {
      // window.fetch — чтобы тесты (jsdom) могли подменить сеть; в браузере это тот же fetch.
      // Бесплатный Render засыпает после 15 минут простоя: первый запрос может
      // упасть по сети или отдать 502/503/504, пока контейнер поднимается.
      // Делаем до трёх попыток с паузой тем длиннее, чем дольше спит сервис.
      const delays = [0, 4000, 9000];
      for (let attempt = 0; attempt < delays.length; attempt += 1) {
        if (delays[attempt]) {
          setLoadingMessage("Поднимаем сервер после простоя…", attempt + 1);
          await sleep(delays[attempt]);
        }
        try {
          response = await window.fetch(state.apiBase + "/api/analyze", {
            method: "POST",
            headers,
            body: JSON.stringify({
              url: target,
              init_data: tg && tg.initData ? tg.initData : null
            }),
            signal: controller.signal
          });
          networkError = null;
        } catch (err) {
          networkError = err;
          if (err.name === "AbortError") break;
          continue;
        }
        // Холодный старт Render отдаёт 502/503/504 — повторяем.
        if (response.status !== 502 && response.status !== 503 && response.status !== 504) break;
        if (attempt === delays.length - 1) break;
      }
    } finally {
      clearTimeout(timeout);
    }

    if (!response) {
      if (networkError && networkError.name === "AbortError") {
        throw new ApiError("Тайм-аут", "Сервер не ответил за 70 секунд. Попробуйте ещё раз.");
      }
      throw new ApiError(
        "Нет связи с сервером",
        "Проверили несколько раз: сервер не отвечает. Бесплатный Render просыпается до 50 секунд — " +
          "подождите минуту и нажмите «Проверить» ещё раз."
      );
    }

    let payload = null;
    try {
      payload = await response.json();
    } catch (_) {
      throw new ApiError("Неверный ответ сервера", "Сервер вернул не JSON (HTTP " + response.status + ").");
    }

    if (!response.ok || !payload.ok) {
      const error = (payload && payload.error) || {};
      throw new ApiError(
        error.message || "Ошибка " + response.status,
        hintForCode(error.code),
        { code: error.code, retryAfter: error.retry_after, subscription: error.subscription }
      );
    }
    if (payload.subscription) applySubscription(payload.subscription);
    ensureStoreLoaded();
    if (payload.report && payload.data) payload.data.report = payload.report;
    return payload.data;
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  function setLoadingMessage(text, attempt) {
    if (!el.loadingTitle) return;
    // Останавливаем автопрокрутку шагов, чтобы текст про холодный старт не перебивался.
    clearInterval(state.loadingTimer);
    el.loadingTitle.textContent = text || "";
    if (el.loadingText) {
      el.loadingText.textContent =
        "Бесплатный сервер засыпает после простоя — первая проверка может занять до минуты." +
        (attempt ? " Попытка " + attempt + " из 3." : "");
    }
  }

  class ApiError extends Error {
    constructor(message, hint, meta) {
      super(message);
      this.name = "ApiError";
      this.hint = hint || "";
      this.code = meta && meta.code;
      this.retryAfter = meta && meta.retry_after;
      this.subscription = meta && meta.subscription;
    }
  }

  function hintForCode(code) {
    switch (code) {
      case "invalid_init_data":
      case "init_data_expired":
        return "Откройте приложение заново из бота: кнопка Mini App в чате.";
      case "server_misconfigured":
        return "На сервере не задан или неверен BOT_TOKEN.";
      case "flood_wait":
      case "rate_limited":
        return "Telegram или сервер ограничил частоту запросов — подождите немного.";
      case "private_target":
        return "Аккаунт из настроек сервера не состоит в этом ресурсе.";
      case "telegram_unauthorized":
        return "Сессия TELETHON_SESSION устарела — обновите её на Render.";
      case "analyzer_unavailable":
        return "Telegram-клиент на сервере не подключён. Проверьте переменные окружения.";
      case "weekly_limit_reached": {
        const limit = state.subscription && state.subscription.free_limit;
        if (limit) {
          return (
            "Бесплатные " + limit + " " + plural(limit, ["проверка", "проверки", "проверок"]) +
            " в неделю закончились. Откройте «Профиль» и введите промокод — премиум снимает лимит."
          );
        }
        return "Недельный лимит бесплатных проверок исчерпан. Откройте «Профиль» и введите промокод — премиум снимает лимит.";
      }
      case "promo_invalid":
        return "Проверьте код: он чувствителен к регистру только в мелочах — попробуйте ещё раз в «Профиле».";
      case "not_found":
      case "invalid_target":
        return "Проверьте ссылку: @username, https://t.me/username или t.me/+invite.";
      default:
        return "";
    }
  }

  /* ------------------------------------------------------------------ */
  /* UI: состояния                                                      */
  /* ------------------------------------------------------------------ */

  function hide(elToHide) {
    if (elToHide) elToHide.hidden = true;
  }

  function show(elToShow) {
    if (elToShow) elToShow.hidden = false;
  }

  function clearError() {
    hide(el.errorBox);
  }

  function showError(err) {
    if (err instanceof ApiError && err.subscription) applySubscription(err.subscription);
    const title = err instanceof ApiError ? err.message : "Что-то пошло не так";
    const hint = err instanceof ApiError ? err.hint : String(err && err.message ? err.message : err);
    el.errorTitle.textContent = title;
    el.errorText.textContent = hint || "Попробуйте ещё раз.";
    show(el.errorBox);
    hide(el.loading);
  }

  function setLoading(isLoading) {
    state.loading = isLoading;
    el.analyzeBtn.disabled = isLoading;
    el.analyzeBtn.classList.toggle("is-loading", isLoading);
    el.input.disabled = isLoading;

    clearInterval(state.loadingTimer);
    if (isLoading) {
      hide(el.result);
      hide(el.empty);
      show(el.loading);
      let step = 0;
      el.loadingTitle.textContent = LOADING_STEPS[0];
      if (el.loadingText) {
        el.loadingText.textContent = "Проверяем посты, реакции и аудиторию. Обычно 3–10 секунд.";
      }
      state.loadingTimer = setInterval(() => {
        step = (step + 1) % LOADING_STEPS.length;
        el.loadingTitle.textContent = LOADING_STEPS[step];
      }, 2600);
      if (tg && tg.MainButton) {
        try {
          tg.MainButton.showProgress();
        } catch (_) {
          /* no-op */
        }
      }
    } else {
      hide(el.loading);
      clearInterval(state.loadingTimer);
      if (tg && tg.MainButton) {
        try {
          tg.MainButton.hideProgress();
        } catch (_) {
          /* no-op */
        }
      }
    }
  }

  /* ------------------------------------------------------------------ */
  /* Форматирование                                                     */
  /* ------------------------------------------------------------------ */

  const nf = new Intl.NumberFormat("ru-RU");

  function num(value, digits) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
    if (typeof digits === "number" && digits > 0) {
      return new Intl.NumberFormat("ru-RU", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits
      }).format(Number(value));
    }
    return nf.format(Math.round(Number(value)));
  }

  function compact(value) {
    if (value === null || value === undefined) return "—";
    const n = Number(value);
    const abs = Math.abs(n);
    if (abs >= 1e9) return (n / 1e9).toFixed(1).replace(".", ",") + " млрд";
    if (abs >= 1e6) return (n / 1e6).toFixed(abs >= 1e7 ? 0 : 1).replace(".", ",") + " млн";
    if (abs >= 1e4) return (n / 1e3).toFixed(0) + " тыс.";
    return num(n);
  }

  function percent(value, digits) {
    if (value === null || value === undefined) return "—";
    const d = typeof digits === "number" ? digits : value !== 0 && Math.abs(value) < 10 ? 2 : 1;
    return Number(value).toFixed(d).replace(".", ",") + "%";
  }

  function plural(n, forms) {
    const abs = Math.abs(n) % 100;
    const last = abs % 10;
    if (abs > 10 && abs < 20) return forms[2];
    if (last > 1 && last < 5) return forms[1];
    if (last === 1) return forms[0];
    return forms[2];
  }

  function formatDate(iso) {
    if (!iso) return null;
    const d = new Date(iso + (iso.length <= 10 ? "T00:00:00Z" : ""));
    if (Number.isNaN(d.getTime())) return null;
    return d.toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" });
  }

  function elNew(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function fmtDuration(ms) {
    if (!ms && ms !== 0) return "";
    if (ms < 1000) return ms + " мс";
    return (ms / 1000).toFixed(1).replace(".", ",") + " с";
  }

  /* ------------------------------------------------------------------ */
  /* Рендер                                                             */
  /* ------------------------------------------------------------------ */

  function render(data) {
    state.current = data;
    // Сначала убираем оверлей загрузки и старую ошибку, чтобы они не
    // накладывались на готовую карточку.
    hide(el.loading);
    clearError();
    hide(el.empty);
    show(el.result);

    renderHero(data);
    renderRisk(data.risk);
    renderPotential(data);
    renderPeriod(data);
    renderStats(data);
    renderAudience(data.chat_quality);
    renderNotes(data);
    syncShortlistBtn();
    rememberAnalysis(data);

    if (tg && tg.BackButton) {
      try {
        tg.BackButton.show();
      } catch (_) {
        /* no-op */
      }
    }

    window.scrollTo({ top: 0, behavior: "smooth" });
    requestAnimationFrame(() => animateRisk(data.risk));
  }

  function renderHero(data) {
    const entity = data.entity || {};
    const title = entity.title || "Без названия";

    el.heroTitle.textContent = title;
    el.heroAvatar.textContent = initials(title);
    applyAvatarColor(title);

    const caps = capabilitiesOf(data);
    const reportCheck = data.report && data.report.verified;
    el.heroBadges.replaceChildren(
      badge(entity.type_label || "Ресурс", "accent"),
      ...(caps.has_views && !caps.has_er ? [badge("Без ER", "neutral")] : []),
      ...(entity.verified ? [badge("✓ Проверен", "ok")] : []),
      ...(entity.scam ? [badge("Скам", "bad")] : []),
      ...(entity.fake ? [badge("Фейк", "bad")] : []),
      ...(entity.is_private ? [badge("Приватный", "neutral")] : []),
      ...(reportCheck === "verified" ? [badge("Проверено сервером", "ok")] : []),
      ...(reportCheck === "unavailable"
        ? [badge("Подпись не проверена (сервер недоступен)", "warn")]
        : []),
      ...(reportCheck === "none" ? [badge("Подпись не проверена", "warn")] : [])
    );

    if (entity.username) {
      el.heroLink.hidden = false;
      el.heroLink.textContent = "@" + entity.username;
      el.heroLink.href = entity.link || "https://t.me/" + entity.username;
    } else {
      el.heroLink.hidden = true;
    }

    if (entity.description) {
      el.heroDescription.hidden = false;
      el.heroDescription.textContent = entity.description;
    } else {
      el.heroDescription.hidden = true;
    }

    if (el.watchBtn) {
      el.watchBtn.hidden = entity.type !== "channel" || !entity.username;
    }

    const meta = [];
    const subs = entity.subscribers != null ? entity.subscribers : entity.participants;
    if (subs != null && caps.subscriber_label) {
      meta.push(metaItem(caps.subscriber_label, compact(subs)));
    }
    if (entity.created_at) {
      meta.push(metaItem("Создан", formatDate(entity.created_at)));
    }
    if (entity.contact) {
      const node = elNew("span", "meta-item");
      node.append(document.createTextNode("Менеджер: "));
      const link = elNew("a", "", entity.contact);
      link.href = "https://t.me/" + entity.contact.replace(/^@/, "");
      link.target = "_blank";
      link.rel = "noopener";
      node.append(link);
      meta.push(node);
    }
    if (data.stats && data.stats.posts_analyzed) {
      meta.push(metaItem("Постов в выборке", String(data.stats.posts_analyzed)));
    }
    meta.push(metaItem("Кэш", data.cached ? "да" : "нет"));
    el.heroMeta.replaceChildren(...meta);
  }

  function initials(title) {
    const clean = String(title || "?").trim();
    if (!clean) return "?";
    const words = clean.replace(/[^\p{L}\p{N}\s]/gu, " ").trim().split(/\s+/).filter(Boolean);
    if (!words.length) return clean.slice(0, 1).toUpperCase();
    if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
    return (words[0][0] + words[1][0]).toUpperCase();
  }

  function applyAvatarColor(seed) {
    let hash = 0;
    for (let i = 0; i < seed.length; i += 1) {
      hash = (hash * 31 + seed.charCodeAt(i)) % 360;
    }
    const hue = hash;
    el.heroAvatar.style.background =
      "linear-gradient(140deg, hsl(" + hue + " 64% 52%), hsl(" + ((hue + 40) % 360) + " 70% 42%))";
    el.heroAvatar.style.boxShadow = "0 6px 16px hsla(" + hue + ", 64%, 40%, 0.32)";
  }

  function metaItem(label, value) {
    const node = elNew("span", "meta-item");
    node.append(document.createTextNode(label + ": "));
    node.append(elNew("strong", "", value));
    return node;
  }

  function badge(text, tone) {
    return elNew("span", "badge badge--" + (tone || "neutral"), text);
  }

  function renderRisk(risk) {
    if (!risk) {
      el.riskCard.hidden = true;
      return;
    }
    el.riskCard.hidden = false;
    el.riskCard.classList.remove("risk--low", "risk--medium", "risk--high");
    el.riskCard.classList.add("risk--" + risk.level);

    const tone = risk.level === "low" ? "ok" : risk.level === "medium" ? "warn" : "bad";
    el.riskBadge.textContent = risk.label || risk.level;
    el.riskBadge.className = "badge badge--" + tone;
    el.riskScore.textContent = String(risk.score);
    el.riskSummary.textContent = risk.summary || "";

    const signals = risk.signals || [];
    el.signalsList.replaceChildren();
    if (!signals.length) {
      const ok = elNew("div", "risk__clean");
      ok.append(elNew("span", "", "✓"));
      ok.append(elNew("span", "", "Подозрительных признаков не найдено."));
      el.signalsList.append(ok);
    } else {
      signals.forEach((signal) => {
        const row = elNew("div", "signal signal--" + (signal.severity || "low"));
        row.append(elNew("div", "signal__points", signal.points != null ? "+" + signal.points : ""));
        const body = elNew("div", "signal__body");
        body.append(elNew("span", "signal__title", signal.title));
        body.append(elNew("p", "signal__detail", signal.detail));
        row.append(body);
        el.signalsList.append(row);
      });
    }
  }

  function animateRisk(risk) {
    if (!risk) return;
    const score = Math.max(0, Math.min(100, Number(risk.score) || 0));
    const offset = GAUGE_CIRCUMFERENCE * (1 - score / 100);
    el.gaugeValue.style.strokeDasharray = String(GAUGE_CIRCUMFERENCE);
    el.gaugeValue.style.strokeDashoffset = String(GAUGE_CIRCUMFERENCE);
    requestAnimationFrame(() => {
      el.gaugeValue.style.strokeDashoffset = String(offset);
    });
  }

  function loadAdPrefs() {
    try {
      const raw = JSON.parse(window.localStorage.getItem(POTENTIAL_KEY) || "{}");
      if (raw.currency && FX[raw.currency]) state.currency = raw.currency;
    } catch (_) {
      /* noop */
    }
  }

  function saveAdPrefs() {
    try {
      window.localStorage.setItem(
        POTENTIAL_KEY,
        JSON.stringify({ currency: state.currency })
      );
    } catch (_) {
      /* noop */
    }
  }

  function money(valueRub, currency) {
    const symbol = CURRENCY_SYMBOL[currency || state.currency];
    const converted = Number(valueRub) / FX[currency || state.currency];
    const rounded = converted >= 100000 ? Math.round(converted / 1000) * 1000 : converted >= 1000 ? Math.round(converted / 100) * 100 : Math.round(converted);
    return num(rounded) + " " + symbol;
  }

  function renderPotential(data) {
    if (!el.potCard) return;
    const theme = data.theme;
    const ad = data.ad;
    const caps = capabilitiesOf(data);

    if (!theme && !ad) {
      el.potCard.hidden = true;
      return;
    }
    el.potCard.hidden = false;

    // Тематика
    if (theme && theme.label) {
      el.themeRow.hidden = false;
      el.themeLabel.textContent = theme.label;
      const conf = Math.round((theme.confidence || 0) * 100);
      el.themeMeta.textContent =
        "уверенность " + conf + "% · совпадений " + theme.matches + " из " + theme.total_posts;
      el.themeBadge.hidden = false;
      el.themeBadge.textContent = theme.label.split(" / ")[0];
    } else if (theme) {
      el.themeRow.hidden = false;
      el.themeLabel.textContent = "Смешанная тематика";
      el.themeMeta.textContent = "выраженной ниши не нашлось — берём среднюю цену за 1000 подписчиков";
      el.themeBadge.hidden = true;
    } else {
      el.themeRow.hidden = true;
    }

    // Ключевые цифры
    const grid = [];
    if (ad) {
      grid.push(adMetric("Ожидаемый охват", compact(ad.reach_estimate), "медиана зрелых постов"));
      if (ad.price) {
        const low = ad.price.low != null ? ad.price.low : ad.price.mid;
        const high = ad.price.high != null ? ad.price.high : ad.price.mid;
        grid.push(
          adMetric(
            "Ориентир цены",
            money(low) + " – " + money(high),
            "медиана " + money(ad.price.mid)
          )
        );
      }
      if (ad.cpm) {
        grid.push(adMetric("Цена ниши (за 1000 подписчиков)", ad.cpm.low + "–" + ad.cpm.high + " ₽", "CPM ниши"));
      }
      if (ad.ctr && ad.ctr.percent) {
        grid.push(
          adMetric(
            "CTR ниши",
            String(ad.ctr.percent).replace(".", ",") + "%",
            "прогноз ≈ " + num(ad.ctr.clicks || 0) + " переходов",
            "neutral"
          )
        );
      }
      if (ad.reach_per_1000_subscribers != null) {
        const tone = ad.reach_per_1000_subscribers < 10 ? "bad" : ad.reach_per_1000_subscribers < 20 ? "warn" : "ok";
        grid.push(
          adMetric("Охват на 1000 подписчиков", num(ad.reach_per_1000_subscribers, 0), "норма 15–40%", tone)
        );
      }
      if (caps.has_er && data.risk && data.risk.score != null) {
        const rating = adRating(data);
        grid.push(adMetric("Рекламный рейтинг", rating + "/100", "риск и качество", rating >= 70 ? "ok" : rating >= 40 ? "warn" : "bad"));
      }
    }
    el.potGrid.replaceChildren(...grid);

    renderAdLoad(ad && ad.ad_load);

    if (ad && ad.disclaimer) {
      el.potDisclaimer.hidden = false;
      el.potDisclaimer.textContent = ad.disclaimer;
    } else if (!ad) {
      el.potDisclaimer.hidden = false;
      el.potDisclaimer.textContent = "Данных для оценки цены нет: нужны зрелые посты с просмотрами.";
    } else {
      el.potDisclaimer.hidden = true;
    }

    if (el.potCtrNote) {
      const ctr = ad && ad.ctr;
      el.potCtrNote.textContent = ctr && ctr.percent
        ? "Считается по тематике: " + String(ctr.percent).replace(".", ",") + "% · " + (ctr.reason || "спрос в нише")
        : "Считается автоматически по тематике канала.";
    }

    updateAdVerdict(data);
  }

  function renderAdLoad(load) {
    if (!el.adLoadBlock) return;
    if (!load || !load.available || load.share_percent == null) {
      el.adLoadBlock.hidden = true;
      return;
    }
    el.adLoadBlock.hidden = false;

    const share = Number(load.share_percent) || 0;
    const levelText = { low: "мало", medium: "умеренно", high: "плотно", unknown: "—" }[load.level] || "—";
    el.adLoadLevel.textContent = levelText + " · " + share + "%";
    el.adLoadLevel.className = "adload__level adload__level--" + (load.level || "unknown");
    el.adLoadBar.style.width = Math.min(100, Math.max(2, share)) + "%";
    el.adLoadBar.className = "adload__bar-fill adload__bar-fill--" + (load.level || "unknown");

    el.adLoadOrganic.textContent = load.organic_median_views ? compact(load.organic_median_views) : "—";
    el.adLoadAds.textContent = load.ad_median_views ? compact(load.ad_median_views) : "—";

    if (load.drop_percent == null) {
      el.adLoadDrop.textContent = "—";
      el.adLoadDrop.className = "adload__cell-value";
    } else if (load.drop_percent >= 20) {
      el.adLoadDrop.textContent = "−" + Math.round(load.drop_percent) + "%";
      el.adLoadDrop.className = "adload__cell-value adload__cell-value--bad";
    } else if (load.drop_percent > -10) {
      el.adLoadDrop.textContent = "ровно";
      el.adLoadDrop.className = "adload__cell-value adload__cell-value--ok";
    } else {
      el.adLoadDrop.textContent = "+" + Math.round(-load.drop_percent) + "%";
      el.adLoadDrop.className = "adload__cell-value adload__cell-value--ok";
    }

    el.adLoadText.textContent = load.summary || "";
  }

  function adRating(data) {
    const risk = data.risk || {};
    const stats = data.stats || {};
    const entity = data.entity || {};
    let score = 100 - (risk.score || 0);
    if (stats.cv_percent != null) {
      if (stats.cv_percent < 8) score -= 15;
      else if (stats.cv_percent < 15) score -= 5;
      else if (stats.cv_percent > 35) score += 3;
    }
    if (data.chat_quality && data.chat_quality.available) {
      const q = data.chat_quality;
      const penalty = Math.min(25, Math.round((q.deleted_percent || 0) * 0.8 + (q.bots_percent || 0) * 0.6 + (q.no_photo_percent || 0) * 0.15));
      score -= penalty;
    }
    if (entity.verified) score += 3;
    return Math.max(0, Math.min(100, Math.round(score)));
  }

  function adMetric(label, value, sub, tone) {
    const node = elNew("div", "potential__metric");
    node.append(elNew("span", "potential__metric-label", label));
    node.append(elNew("span", "potential__metric-value" + (tone ? " ad__metric-value--" + tone : ""), value));
    if (sub) node.append(elNew("span", "potential__metric-sub", sub));
    return node;
  }

  function updateAdVerdict(data) {
    if (!el.potVerdict) return;
    const ad = data && data.ad;
    const priceInput = el.potPrice ? Number(el.potPrice.value) : 0;
    if (!ad || !priceInput || priceInput <= 0 || !ad.price || !(ad.price.mid > 0)) {
      el.potVerdict.hidden = true;
      return;
    }
    const rub = priceInput * FX[state.currency];
    const ratio = rub / ad.price.mid;
    let tone = "ok";
    let title = "Цена в рынке";
    let detail = "";
    if (ratio < 0.7) {
      tone = "bad";
      title = "Дешевле рынка на " + Math.round((1 - ratio) * 100) + "%";
      detail = "Подозрительно дёшево: проверьте охват и накрутку перед размещением.";
    } else if (ratio < 0.9) {
      tone = "ok";
      title = "Немного дешевле рынка";
      detail = "Хорошее предложение, если метрики честные.";
    } else if (ratio <= 1.15) {
      title = "Цена в рынке";
      detail = "Обычная цена для этой ниши и числа подписчиков.";
    } else if (ratio <= 1.5) {
      tone = "warn";
      title = "Дороже рынка на " + Math.round((ratio - 1) * 100) + "%";
      detail = "Переплата: торгуйтесь или сравните с другими каналами ниши.";
    } else {
      tone = "bad";
      title = "Дороже рынка на " + Math.round((ratio - 1) * 100) + "%";
      detail = "Существенно выше ориентира. Просите скидку или ищите другой канал.";
    }

    // CPM введённой цены (за 1000 подписчиков) и прогноз переходов
    const reach = ad.reach_estimate || 0;
    const subscribers = (data.entity && data.entity.subscribers) || 0;
    const cpmActual = subscribers ? Math.round((rub / subscribers) * 1000) : null;
    // CTR приходит с сервера вместе с тематикой; локальный пресет — только
    // запасной вариант, если поле не пришло (старый кэш ответа).
    const ctrPercent = ad.ctr && ad.ctr.percent ? ad.ctr.percent : FALLBACK_CTR;
    const clicks = Math.round((reach * ctrPercent) / 100);
    const cpc = clicks ? rub / clicks : null;
    const bits = [];
    if (cpmActual) bits.push("ваш CPM — " + num(cpmActual) + " ₽");
    const ctrText = String(ctrPercent).replace(".", ",");
    bits.push("переходов ≈ " + num(clicks) + " при CTR " + ctrText + "%");
    if (ad.ctr && ad.ctr.reason) bits.push(ad.ctr.reason);
    if (cpc) bits.push("цена перехода ≈ " + money(Math.round(cpc)));

    el.potVerdict.hidden = false;
    el.potVerdict.className = "potential__verdict ad__verdict--" + tone;
    el.potVerdict.replaceChildren(
      elNew("strong", "potential__verdict-title", title),
      elNew("p", "potential__verdict-text", detail),
      elNew("p", "potential__verdict-meta", bits.join(" · "))
    );
  }

  function bindPotential() {
    if (!el.potCard) return;
    loadAdPrefs();

    if (el.potPrice) {
      el.potPrice.addEventListener("input", () => updateAdVerdict(state.current));
    }

    if (el.potCurrency) {
      el.potCurrency.addEventListener("click", (event) => {
        const button = event.target.closest("[data-cur]");
        if (!button) return;
        state.currency = button.dataset.cur;
        el.potCurrency.querySelectorAll("[data-cur]").forEach((node) => {
          node.classList.toggle("is-active", node.dataset.cur === state.currency);
        });
        saveAdPrefs();
        renderPotential(state.current || {});
        haptic("light");
      });
    }

  }

  function syncAdControls() {
    if (el.potCurrency) {
      el.potCurrency.querySelectorAll("[data-cur]").forEach((node) => {
        node.classList.toggle("is-active", node.dataset.cur === state.currency);
      });
    }
  }

  function renderTrend(trend) {
    if (!el.periodTrend) return;
    if (!trend || !trend.available) {
      el.periodTrend.hidden = true;
      return;
    }
    el.periodTrend.hidden = false;
    el.periodTrend.textContent = trend.label;
    el.periodTrend.className = "period__trend period__trend--" + trend.direction;
  }

  function monitoringText(data) {
    const mon = data && data.monitoring;
    if (!mon || mon.change_percent == null) return "";
    const change = Number(mon.change_percent);
    const abs = Math.abs(change).toString().replace(".", ",");
    const changeText =
      change > 0 ? "вырос на " + abs + "%" : change < 0 ? "упал на " + abs + "%" : "изменился на 0%";
    return (
      "С прошлой проверки охват " + changeText +
      " · данные в памяти — сбрасываются при перезапуске сервера"
    );
  }

  function renderPeriod(data) {
    const period = data.period;
    if (!el.periodCard) return;
    const monText = monitoringText(data);
    // Мониторинг показываем даже без срезов (группы, старые ответы).
    if (!period || !period.slices || !period.slices.length) {
      if (monText) {
        el.periodCard.hidden = false;
        el.periodMeta.textContent = "";
        el.periodSlices.replaceChildren();
        renderTrend(null);
        el.periodNote.textContent = monText;
        el.periodNote.hidden = false;
      } else {
        el.periodCard.hidden = true;
      }
      return;
    }
    el.periodCard.hidden = false;

    renderTrend(period.trend);

    const caps = capabilitiesOf(data);
    const valueLabel = caps.has_reach ? "медиана охвата" : "медиана просмотров";
    el.periodMeta.textContent = "за " + period.actual_days + " дн · " + valueLabel;

    const filled = period.slices.filter((slice) => slice.posts > 0);
    const max = Math.max(1, ...filled.map((slice) => slice.median_views || 0));

    el.periodSlices.replaceChildren(
      ...period.slices.map((slice, index) => {
        const row = elNew("div", "slice");
        const label =
          index === 0 ? "Последние 30 дн" : index === 1 ? "30–60 дн назад" : "60–90 дн назад";
        row.append(elNew("span", "slice__label", label));

        const track = elNew("div", "slice__track");
        const fill = elNew("div", "slice__fill");
        const ratio = slice.median_views ? Math.max(3, (slice.median_views / max) * 100) : 0;
        fill.style.width = ratio + "%";
        if (slice.posts === 0) fill.classList.add("slice__fill--empty");
        track.append(fill);
        row.append(track);

        row.append(
          elNew(
            "span",
            "slice__value",
            slice.median_views != null ? compact(slice.median_views) : "—"
          )
        );
        row.append(elNew("span", "slice__posts", slice.posts + " " + plural(slice.posts, ["пост", "поста", "постов"])));
        return row;
      })
    );

    const bits = [];
    if (period.mature_posts) {
      bits.push(
        "Медиана по " + period.mature_posts + " " + plural(period.mature_posts, ["зрелому посту", "зрелым постам", "зрелым постам"]) +
          " (старше " + period.mature_after_days + " дней) — просмотры уже набраны"
      );
    } else {
      bits.push("Зрелых постов пока нет: свежие просмотры ещё не набраны");
    }
    if (period.truncated_by_limit) {
      bits.push("В окне больше постов, чем разрешает лимит Telegram, — взяты последние");
    }
    if (monText) bits.push(monText);
    el.periodNote.textContent = bits.join(" · ");
    el.periodNote.hidden = false;
  }

  function ageLabel(days) {
    if (days == null) return "";
    const n = Number(days);
    if (Number.isNaN(n)) return String(days);
    if (n < 365) return n + " дн.";
    return Math.floor(n / 365) + " г. " + Math.floor((n % 365) / 30) + " мес.";
  }

  function renderStats(data) {
    const stats = data.stats;
    const entity = data.entity || {};
    const caps = capabilitiesOf(data);
    if (!stats) {
      el.metricsSection.hidden = true;
      return;
    }
    el.metricsSection.hidden = false;
    el.metricsMeta.textContent =
      (stats.posts_analyzed || 0) + " " + plural(stats.posts_analyzed || 0, ["пост", "поста", "постов"]);

    const grid = [];
    const subs = entity.subscribers != null ? entity.subscribers : entity.participants;

    if (caps.subscriber_label && subs != null) {
      grid.push(metric(caps.subscriber_label, compact(subs), num(subs), null));
    }

    if (stats.avg_views != null && caps.has_views) {
      grid.push(
        metric(
          caps.has_reach ? "Средний охват" : "Просмотры сообщений",
          compact(stats.avg_views),
          num(stats.avg_views),
          stats.views_series
        )
      );
    }
    // ER в чатах не считается: просмотры сообщений не соотносятся с участниками.
    if (stats.er_percent != null && caps.has_er) {
      const tone = stats.er_percent < 1 ? "bad" : stats.er_percent < 3 ? "warn" : stats.er_percent > 120 ? "warn" : "ok";
      grid.push(metric("ER", percent(stats.er_percent, 2), "просмотры / подписчики", null, tone));
    }
    if (stats.avg_reactions != null) {
      grid.push(metric("Реакции", num(stats.avg_reactions, stats.avg_reactions < 10 ? 1 : 0), "в среднем на пост", null));
    }
    if (stats.avg_forwards != null) {
      grid.push(metric("Репосты", num(stats.avg_forwards, stats.avg_forwards < 10 ? 1 : 0), "в среднем на пост", null));
    }
    if (stats.avg_comments != null) {
      grid.push(metric("Комментарии", num(stats.avg_comments, stats.avg_comments < 10 ? 1 : 0), "в среднем на пост", null));
    }
    if (stats.posts_per_day != null) {
      grid.push(
        metric(
          "Частота постинга",
          num(stats.posts_per_day, 1),
          "постов в день",
          null
        )
      );
    }
    if (stats.median_views != null && caps.has_views) {
      grid.push(
        metric(caps.has_reach ? "Медиана охвата" : "Медиана просмотров", compact(stats.median_views), num(stats.median_views), null)
      );
    }
    if (stats.cv_percent != null) {
      const tone = stats.cv_percent < 8 ? "bad" : stats.cv_percent < 15 ? "warn" : "ok";
      grid.push(metric("Стабильность охвата", percent(stats.cv_percent), "коэф. вариации (CV)", null, tone));
    }
    const language = data.language;
    if (language && language.top) {
      const share = language.top_share != null ? Number(language.top_share) : null;
      const value =
        String(language.top).toUpperCase() +
        (share != null ? " " + percent(share, Number.isInteger(share) ? 0 : 1) : "");
      const tile = metric(
        language.source === "participants" ? "Язык аудитории" : "Язык контента",
        value,
        null,
        null
      );
      if (language.detail) {
        tile.title = Object.entries(language.detail)
          .sort((a, b) => b[1] - a[1])
          .map(([code, part]) => code + " " + part + "%")
          .join(", ");
      }
      grid.push(tile);
    }
    if (stats.inactive_subscribers_percent != null) {
      grid.push(
        metric(
          "Неактивные подписчики (оценка)",
          percent(stats.inactive_subscribers_percent),
          "по доле просмотров от подписчиков",
          null
        )
      );
    }
    if (entity.age_days != null) {
      grid.push(metric("Возраст канала", ageLabel(entity.age_days), null, null));
    }
    if (entity.comments_status) {
      grid.push(metric("Комментарии", entity.comments_status, null, null));
    }

    const series = stats.views_series || [];
    el.metricsGrid.replaceChildren(...grid);
    renderChart(series);
  }

  function metric(label, value, sub, series, tone) {
    const node = elNew("div", "metric");
    node.append(elNew("span", "metric__label", label));
    const valueNode = elNew(
      "span",
      "metric__value" + (tone ? " metric__value--" + tone : ""),
      value
    );
    node.append(valueNode);
    if (sub) node.append(elNew("span", "metric__sub", sub));
    if (series && series.length >= 4) {
      const spark = sparkline(series);
      if (spark) node.append(spark);
    }
    return node;
  }

  function sparkline(series) {
    const w = 80;
    const h = 30;
    const max = Math.max(...series);
    const min = Math.min(...series);
    const span = max - min || 1;
    const step = series.length > 1 ? w / (series.length - 1) : w;
    const points = series
      .map((value, index) => {
        const x = index * step;
        const y = h - 3 - ((value - min) / span) * (h - 6);
        return x.toFixed(1) + "," + y.toFixed(1);
      })
      .join(" ");
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    svg.setAttribute("class", "metric__spark");
    svg.setAttribute("preserveAspectRatio", "none");
    const poly = document.createElementNS(SVG_NS, "polyline");
    poly.setAttribute("points", points);
    poly.setAttribute("fill", "none");
    poly.setAttribute("stroke", "currentColor");
    poly.setAttribute("stroke-width", "1.6");
    poly.setAttribute("stroke-linecap", "round");
    poly.setAttribute("stroke-linejoin", "round");
    poly.setAttribute("opacity", "0.55");
    svg.append(poly);
    return svg;
  }

  function renderChart(series) {
    if (!series || series.length < 4) {
      el.chartCard.hidden = true;
      return;
    }
    el.chartCard.hidden = false;

    const width = 320;
    const height = 140;
    const padding = { top: 12, right: 4, bottom: 20, left: 4 };
    const innerW = width - padding.left - padding.right;
    const innerH = height - padding.top - padding.bottom;
    const max = Math.max(...series);
    const min = Math.min(...series);
    const span = max - min || 1;
    const barGap = series.length > 30 ? 1 : 2.5;
    const barW = Math.max(1.4, innerW / series.length - barGap);
    const avg = series.reduce((a, b) => a + b, 0) / series.length;

    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 " + width + " " + height);
    svg.setAttribute("class", "chart__svg");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "График просмотров последних постов");

    [0.25, 0.5, 0.75, 1].forEach((part) => {
      const y = padding.top + innerH * (1 - part);
      const line = document.createElementNS(SVG_NS, "line");
      line.setAttribute("x1", String(padding.left));
      line.setAttribute("x2", String(width - padding.right));
      line.setAttribute("y1", y.toFixed(1));
      line.setAttribute("y2", y.toFixed(1));
      line.setAttribute("class", "chart__grid");
      svg.append(line);
    });

    series.forEach((value, index) => {
      const barH = Math.max(2, ((value - min) / span) * (innerH - 4) + 2);
      const x = padding.left + index * (innerW / series.length) + barGap / 2;
      const y = padding.top + innerH - barH;
      const rect = document.createElementNS(SVG_NS, "rect");
      rect.setAttribute("x", x.toFixed(1));
      rect.setAttribute("y", y.toFixed(1));
      rect.setAttribute("width", barW.toFixed(1));
      rect.setAttribute("height", barH.toFixed(1));
      rect.setAttribute("rx", Math.min(3, barW / 2).toFixed(1));
      rect.setAttribute("class", "chart__bar" + (value >= avg * 1.35 ? " chart__bar--high" : ""));
      const title = document.createElementNS(SVG_NS, "title");
      title.textContent = "Пост " + (index + 1) + ": " + num(value) + " просмотров";
      rect.append(title);
      svg.append(rect);
    });

    const labelLeft = document.createElementNS(SVG_NS, "text");
    labelLeft.setAttribute("x", String(padding.left));
    labelLeft.setAttribute("y", String(height - 4));
    labelLeft.setAttribute("class", "chart__label");
    labelLeft.textContent = "старые";
    svg.append(labelLeft);

    const labelRight = document.createElementNS(SVG_NS, "text");
    labelRight.setAttribute("x", String(width - padding.right));
    labelRight.setAttribute("y", String(height - 4));
    labelRight.setAttribute("text-anchor", "end");
    labelRight.setAttribute("class", "chart__label");
    labelRight.textContent = "новые";
    svg.append(labelRight);

    el.viewsChart.replaceChildren(svg);
  }

  function renderAudience(quality) {
    if (!quality || !quality.available) {
      el.audienceCard.hidden = true;
      return;
    }
    el.audienceCard.hidden = false;
    el.audienceMeta.textContent = "выборка: " + quality.participants_sampled + " участников";

    const bars = [
      bar("Без фото", quality.no_photo_percent, quality.no_photo_count, [50, 70]),
      bar("Без username", quality.no_username_percent, quality.no_username_count, [60, 80]),
      bar("Удалённые аккаунты", quality.deleted_percent, quality.deleted_count, [5, 15]),
      bar("Боты", quality.bots_percent, quality.bots_count, [5, 10])
    ];

    if (quality.author_diversity_percent != null) {
      bars.push(bar("Уникальные авторы", quality.author_diversity_percent, quality.distinct_authors, null, true));
    }
    if (quality.sampling_note) {
      bars.push(elNew("p", "period__note", quality.sampling_note));
    }

    el.audienceBars.replaceChildren(...bars);
  }

  function bar(label, percentValue, count, thresholds, inverted) {
    const value = percentValue == null ? 0 : Number(percentValue);
    const wrap = elNew("div", "bar");
    const head = elNew("div", "bar__head");
    head.append(elNew("span", "bar__label", label));
    head.append(
      elNew(
        "span",
        "bar__value",
        (count != null ? num(count) + " · " : "") + percent(value)
      )
    );
    wrap.append(head);

    const track = elNew("div", "bar__track");
    const fill = elNew("div", "bar__fill");
    fill.style.width = Math.min(100, value) + "%";
    let tone = "";
    if (thresholds) {
      const [warnAt, badAt] = thresholds;
      if (inverted) {
        tone = value < warnAt ? "bad" : value < badAt ? "warn" : "ok";
      } else {
        tone = value >= badAt ? "bad" : value >= warnAt ? "warn" : "ok";
      }
    }
    if (tone) fill.classList.add("bar__fill--" + tone);
    track.append(fill);
    wrap.append(track);
    requestAnimationFrame(() => {
      fill.style.width = Math.min(100, value) + "%";
    });
    return wrap;
  }

  function renderNotes(data) {
    const notes = (data.notes || []).slice();
    (data.warnings || []).forEach((warning) => notes.unshift(warning));

    if (!notes.length) {
      el.notesCard.hidden = true;
      return;
    }
    el.notesCard.hidden = false;
    el.notesList.replaceChildren(...notes.map((note) => elNew("li", "", note)));

    const parts = [];
    if (data.analyzed_at) {
      const d = new Date(data.analyzed_at);
      if (!Number.isNaN(d.getTime())) {
        parts.push("Проверено " + d.toLocaleString("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }));
      }
    }
    if (data.analysis_ms) parts.push("Анализ " + fmtDuration(data.analysis_ms));
    if (data.cached) parts.push("из кэша");
    if (data.risk && data.risk.confidence) {
      parts.push("уверенность: " + ({ high: "высокая", medium: "средняя", low: "низкая" }[data.risk.confidence] || data.risk.confidence));
    }
    el.footerMeta.textContent = parts.join(" · ");
  }

  /* ------------------------------------------------------------------ */
  /* Вкладки и hash-роутинг                                             */
  /* ------------------------------------------------------------------ */

  function currentTabFromHash() {
    const raw = String(window.location.hash || "").replace(/^#\/?/, "").split("?")[0];
    return TABS.indexOf(raw) >= 0 ? raw : "home";
  }

  function switchTab(tab, options) {
    const next = TABS.indexOf(tab) >= 0 ? tab : "home";
    const prev = state.tab;
    state.tab = next;

    el.viewHome.hidden = next !== "home";
    el.viewCompare.hidden = next !== "compare";
    el.viewProfile.hidden = next !== "profile";

    [el.tabs, el.bottomnav].forEach((nav) => {
      if (!nav) return;
      nav.querySelectorAll("[data-tab]").forEach((button) => {
        const active = button.dataset.tab === next;
        button.classList.toggle("is-active", active);
        if (active) {
          button.setAttribute("aria-current", "page");
        } else {
          button.removeAttribute("aria-current");
        }
      });
    });

    const withHash = !options || options.hash !== false;
    if (withHash) {
      const target = next === "home" ? "#/" : "#/" + next;
      if (window.location.hash !== target) {
        try {
          window.history.replaceState(null, "", target);
        } catch (_) {
          window.location.hash = target;
        }
      }
    }

    if (next !== prev) {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }

    if (next === "profile") {
      updateProfile();
      ensureStoreLoaded();
    }
    if (next === "compare") {
      renderCompare();
      renderShortlist();
    }
    if (next === "home") renderHistory();
  }

  function bindTabNavigation() {
    [el.tabs, el.bottomnav].forEach((nav) => {
      if (!nav) return;
      nav.addEventListener("click", (event) => {
        const button = event.target.closest("[data-tab]");
        if (!button) return;
        haptic("light");
        switchTab(button.dataset.tab);
      });
    });

    window.addEventListener("hashchange", () => {
      const tab = currentTabFromHash();
      if (tab !== state.tab) switchTab(tab, { hash: false });
    });
  }

  /* ------------------------------------------------------------------ */
  /* История проверок                                                   */
  /* ------------------------------------------------------------------ */

  function renderHistory() {
    if (!el.historyBlock) return;
    if (!history) {
      el.historyBlock.hidden = true;
      return;
    }
    const items = history.load();
    el.historyBlock.hidden = items.length === 0;
    if (el.historyEmpty) el.historyEmpty.hidden = items.length > 0;
    if (!items.length) {
      el.historyList.replaceChildren();
      return;
    }

    el.historyList.replaceChildren(
      ...items.map((item) => {
        const li = elNew("li", "history__item");

        const open = elNew("button", "history__open");
        open.type = "button";
        open.dataset.key = item.key;

        const avatar = elNew("span", "history__avatar", initials(item.title));
        avatar.style.background = avatarGradient(item.title || item.key);
        open.append(avatar);

        const body = elNew("span", "history__body");
        body.append(elNew("span", "history__title", item.title));
        const bits = [];
        if (item.type_label && item.type !== "channel") bits.push(item.type_label);
        if (item.subscribers != null) {
          bits.push(compact(item.subscribers) + (item.type === "channel" ? " подписчиков" : " участников"));
        }
        if (item.avg_views != null) bits.push("охват " + compact(item.avg_views));
        bits.push(relativeTime(item.saved_at));
        body.append(elNew("span", "history__meta", bits.join(" · ")));
        open.append(body);

        if (item.risk_score != null) {
          const tone = item.risk_score <= 29 ? "low" : item.risk_score <= 59 ? "medium" : "high";
          open.append(elNew("span", "history__risk history__risk--" + tone, String(item.risk_score)));
        }

        const removeBtn = elNew("button", "history__remove");
        removeBtn.type = "button";
        removeBtn.dataset.remove = item.key;
        removeBtn.setAttribute("aria-label", "Удалить " + item.title + " из истории");
        removeBtn.innerHTML =
          '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>';

        li.append(open, removeBtn);
        return li;
      })
    );
  }

  function bindHistory() {
    if (!history || !el.historyList) return;

    el.historyList.addEventListener("click", (event) => {
      const removeBtn = event.target.closest("[data-remove]");
      if (removeBtn) {
        haptic("light");
        history.remove(removeBtn.dataset.remove);
        renderHistory();
        return;
      }
      const openBtn = event.target.closest("[data-key]");
      if (!openBtn) return;
      const entry = history.load().find((item) => item.key === openBtn.dataset.key);
      if (!entry) return;
      switchTab("home");
      el.input.value = entry.username ? "@" + entry.username : entry.input || entry.key;
      el.clear.hidden = !el.input.value;
      runAnalysis(el.input.value);
    });

    if (el.historyClear) {
      el.historyClear.addEventListener("click", () => {
        if (!el.historyList.children.length) return;
        history.clear();
        renderHistory();
        haptic("success");
      });
    }
  }

  function rememberAnalysis(data) {
    if (!history) return;
    const entry = history.fromAnalysis(data);
    if (!entry) return;
    history.add(entry);
    renderHistory();
  }

  function relativeTime(iso) {
    const then = new Date(iso);
    if (Number.isNaN(then.getTime())) return "";
    const diff = Date.now() - then.getTime();
    const min = Math.floor(diff / 60000);
    if (min < 1) return "только что";
    if (min < 60) return min + " мин назад";
    const hours = Math.floor(min / 60);
    if (hours < 24) return hours + " ч назад";
    const days = Math.floor(hours / 24);
    if (days === 1) return "вчера";
    if (days < 7) return days + " дн назад";
    return then.toLocaleDateString("ru-RU", { day: "numeric", month: "short" });
  }

  function avatarGradient(seed) {
    const text = String(seed || "?");
    let hash = 0;
    for (let i = 0; i < text.length; i += 1) {
      hash = (hash * 31 + text.charCodeAt(i)) % 360;
    }
    return "linear-gradient(140deg, hsl(" + hash + " 64% 52%), hsl(" + ((hash + 40) % 360) + " 70% 42%))";
  }

  /* ------------------------------------------------------------------ */
  /* Сравнение каналов                                                  */
  /* ------------------------------------------------------------------ */

  function loadCompare() {
    try {
      const parsed = JSON.parse(window.localStorage.getItem(COMPARE_KEY) || "[]");
      state.compare = Array.isArray(parsed) ? parsed.slice(0, COMPARE_LIMIT) : [];
    } catch (_) {
      state.compare = [];
    }
  }

  function saveCompare() {
    try {
      window.localStorage.setItem(COMPARE_KEY, JSON.stringify(state.compare.slice(0, COMPARE_LIMIT)));
    } catch (_) {
      /* приватный режим */
    }
  }

  function compareEntry(data) {
    const base = history ? history.fromAnalysis(data) : null;
    if (!base) return null;
    return {
      key: base.key,
      title: base.title,
      username: base.username,
      type: base.type,
      type_label: base.type_label,
      subscribers: base.subscribers,
      avg_views: base.avg_views,
      er_percent: base.er_percent,
      risk_score: base.risk_score,
      theme: base.theme,
      ad_price_mid: data.ad && data.ad.price ? data.ad.price.mid : null,
      ad_reach: data.ad ? data.ad.reach_estimate : null,
      reach_per_1000: data.ad ? data.ad.reach_per_1000_subscribers : null,
      cpm_mid: data.theme && data.theme.cpm ? data.theme.cpm.mid : null,
      rating: data.risk && data.risk.score != null ? 100 - data.risk.score : null,
      posts: data.stats ? data.stats.posts_analyzed : null,
      added_at: new Date().toISOString()
    };
  }

  function renderCompareTable(items) {
    if (!el.compareTable || !el.compareTableWrap) return;
    if (items.length < 2) {
      el.compareTableWrap.hidden = true;
      el.compareTable.replaceChildren();
      return;
    }
    el.compareTableWrap.hidden = false;

    const rows = [
      { label: "Тематика", key: "theme", better: null, format: (v) => v || "—" },
      { label: "Подписчики / участники", key: "subscribers", better: "high", format: compact },
      { label: "Охват (зрелый)", key: "ad_reach", better: "high", format: compact },
      { label: "Охват на 1000", key: "reach_per_1000", better: "high", format: (v) => (v == null ? "—" : num(v, 0) + "‰") },
      { label: "ER", key: "er_percent", better: "high", format: (v) => (v == null ? "—" : percent(v, 2)) },
      { label: "Риск накрутки", key: "risk_score", better: "low", format: (v) => (v == null ? "—" : v + "/100") },
      { label: "CPM ниши (за 1000 подписчиков), ₽", key: "cpm_mid", better: null, format: num },
      { label: "Справедливая цена", key: "ad_price_mid", better: null, format: (v) => (v == null ? "—" : num(v) + " ₽") }
    ];

    const table = elNew("div", "ctable");
    // Заголовок: строки-колонки на мобильном
    const head = elNew("div", "ctable__head");
    head.append(elNew("span", "ctable__head-cell", ""));
    items.forEach((item, index) => {
      const cell = elNew("span", "ctable__head-cell ctable__head-cell--chan");
      cell.append(elNew("span", "ctable__dot", String(index + 1)));
      cell.append(elNew("span", "ctable__name", item.title));
      head.append(cell);
    });
    table.append(head);

    rows.forEach((row) => {
      const values = items.map((item) => item[row.key]);
      let bestIndex = -1;
      const numeric = values.filter((v) => v != null).map(Number);
      if (row.better && numeric.length > 1) {
        const target = row.better === "high" ? Math.max(...numeric) : Math.min(...numeric);
        if (numeric.filter((v) => v === target).length === 1) {
          bestIndex = values.findIndex((v) => v != null && Number(v) === target);
        }
      }
      const line = elNew("div", "ctable__row");
      line.append(elNew("span", "ctable__label", row.label));
      values.forEach((value, index) => {
        const cell = elNew(
          "span",
          "ctable__cell" + (index === bestIndex ? " ctable__cell--best" : ""),
          row.format(value)
        );
        line.append(cell);
      });
      table.append(line);
    });

    el.compareTable.replaceChildren(table);
  }

  function renderCompare() {
    if (!el.compareList) return;
    const items = state.compare;
    if (el.compareHint) {
      el.compareHint.hidden = items.length > 0;
      el.compareHint.textContent =
        items.length >= COMPARE_LIMIT
          ? "Максимум " + COMPARE_LIMIT + " канала. Удалите один, чтобы добавить другой."
          : "Пока пусто. Добавьте канал — он появится в списке.";
    }

    el.compareList.replaceChildren(
      ...items.map((item, index) => {
        const li = elNew("li", "compare__item");
        li.append(elNew("span", "compare__index", String(index + 1)));

        const body = elNew("div", "compare__body");
        body.append(elNew("span", "compare__title", item.title));
        const bits = [];
        if (item.subscribers != null) {
          bits.push(compact(item.subscribers) + (item.type === "channel" ? " подписчиков" : " участников"));
        }
        if (item.avg_views != null) bits.push("охват " + compact(item.avg_views));
        if (item.risk_score != null) bits.push("риск " + item.risk_score);
        if (item.ad_price_mid != null) bits.push("пост ≈ " + num(item.ad_price_mid) + " ₽");
        body.append(elNew("span", "compare__meta", bits.length ? bits.join(" · ") : "нет данных"));
        if (item.theme) body.append(elNew("span", "compare__theme", item.theme));
        li.append(body);

        const removeBtn = elNew("button", "compare__remove");
        removeBtn.type = "button";
        removeBtn.dataset.remove = item.key;
        removeBtn.setAttribute("aria-label", "Убрать " + item.title + " из сравнения");
        removeBtn.innerHTML =
          '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>';
        li.append(removeBtn);

        return li;
      })
    );

    if (el.compareAddBtn) {
      el.compareAddBtn.disabled = state.compareBusy || items.length >= COMPARE_LIMIT;
    }

    renderCompareTable(items);
  }

  function showCompareError(title, hint) {
    if (!el.compareError) return;
    el.compareErrorTitle.textContent = title;
    el.compareErrorText.textContent = hint || "Попробуйте ещё раз.";
    el.compareError.hidden = false;
  }

  function clearCompareError() {
    if (el.compareError) el.compareError.hidden = true;
  }

  async function addToCompare(rawTarget) {
    const target = (rawTarget || "").trim();
    if (!target) {
      showCompareError("Введите ссылку", "Например: @durov или https://t.me/telegram");
      return;
    }
    if (state.compareBusy) return;
    if (state.compare.length >= COMPARE_LIMIT) {
      showCompareError("Уже " + COMPARE_LIMIT + " канала", "Удалите один из списка, чтобы добавить новый.");
      return;
    }

    state.compareBusy = true;
    clearCompareError();
    if (el.compareAddBtn) {
      el.compareAddBtn.disabled = true;
      el.compareAddBtn.classList.add("is-loading");
    }
    haptic("light");

    try {
      const data = await analyze(target);
      const entry = compareEntry(data);
      if (!entry) throw new ApiError("Не удалось разобрать ответ", "Сервер вернул неожиданные данные.");
      if (state.compare.some((item) => item.key === entry.key)) {
        showCompareError("Канал уже добавлен", entry.title + " уже есть в списке.");
      } else {
        state.compare.push(entry);
        saveCompare();
        haptic("success");
      }
      if (history) {
        const summary = history.fromAnalysis(data);
        if (summary) {
          history.add(summary);
          renderHistory();
        }
      }
    } catch (err) {
      const title = err instanceof ApiError ? err.message : "Не удалось добавить канал";
      showCompareError(title, err instanceof ApiError ? err.hint : "");
      haptic("error");
    } finally {
      state.compareBusy = false;
      if (el.compareAddBtn) el.compareAddBtn.classList.remove("is-loading");
      renderCompare();
    }
  }

  function bindCompare() {
    if (!el.compareForm) return;

    el.compareForm.addEventListener("submit", (event) => {
      event.preventDefault();
      addToCompare(el.compareInput.value);
    });

    el.compareList.addEventListener("click", (event) => {
      const removeBtn = event.target.closest("[data-remove]");
      if (!removeBtn) return;
      haptic("light");
      state.compare = state.compare.filter((item) => item.key !== removeBtn.dataset.remove);
      saveCompare();
      renderCompare();
    });

    if (el.compareErrorClose) {
      el.compareErrorClose.addEventListener("click", clearCompareError);
    }

    if (el.overlapBtn) el.overlapBtn.addEventListener("click", runOverlap);

    loadCompare();
    renderCompare();
  }

  function compareTarget(item) {
    if (item.username) return "@" + item.username;
    const key = String(item.key || "");
    if (key.startsWith("+")) return "https://t.me/+" + key.slice(1);
    if (key.startsWith("@")) return key;
    return key;
  }

  async function runOverlap() {
    if (!el.overlapResult) return;
    if (state.apiBase === null) {
      el.overlapResult.hidden = false;
      el.overlapResult.textContent = "Сервер не настроен.";
      return;
    }
    const items = state.compare.slice(0, 2);
    if (items.length < 2) {
      el.overlapResult.hidden = false;
      el.overlapResult.textContent = "Добавьте два канала для сравнения.";
      return;
    }
    if (items.some((item) => item && item.type === "channel")) {
      el.overlapResult.hidden = false;
      el.overlapResult.textContent = "Пересечение доступно только для чатов и групп — у каналов Telegram не отдаёт список подписчиков.";
      return;
    }
    if (!tg || !tg.initData) {
      el.overlapResult.hidden = false;
      el.overlapResult.textContent = "Пересечение аудитории доступно внутри Telegram.";
      return;
    }
    const targetA = compareTarget(items[0]);
    const targetB = compareTarget(items[1]);
    el.overlapResult.hidden = false;
    el.overlapResult.textContent = "Считаем пересечение…";
    if (el.overlapBtn) el.overlapBtn.disabled = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 20000);
    try {
      const response = await window.fetch(state.apiBase + "/api/overlap", {
        method: "POST",
        headers: withPromo({
          "Content-Type": "application/json",
          "X-Telegram-Init-Data": tg.initData
        }),
        body: JSON.stringify({
          a: targetA,
          b: targetB,
          init_data: tg.initData
        }),
        signal: controller.signal
      });
      let payload = null;
      try {
        payload = await response.json();
      } catch (_) {
        payload = null;
      }
      if (!response.ok || !payload || !payload.ok) {
        const error = (payload && payload.error) || {};
        el.overlapResult.textContent =
          error.message || "Не удалось посчитать пересечение (HTTP " + response.status + ").";
        return;
      }
      if (!payload.available) {
        el.overlapResult.textContent = payload.reason || "Пересечение недоступно для этих каналов.";
        return;
      }
      el.overlapResult.textContent =
        "Пересечение " + targetA + " ↔ " + targetB + ": ≈ " +
        String(payload.overlap_percent).replace(".", ",") + "% (общих " + payload.shared + ")" +
        (payload.note ? " · " + payload.note : "");
      haptic("success");
    } catch (err) {
      el.overlapResult.textContent =
        err && err.name === "AbortError"
          ? "Сервер не ответил за 20 секунд. Попробуйте ещё раз."
          : "Сервер не ответил. Проверьте соединение и попробуйте ещё раз.";
    } finally {
      clearTimeout(timer);
      if (el.overlapBtn) el.overlapBtn.disabled = false;
    }
  }

  /* ------------------------------------------------------------------ */
  /* Шорт-лист / медиаплан                                              */
  /* ------------------------------------------------------------------ */

  function loadShortlist() {
    try {
      const parsed = JSON.parse(window.localStorage.getItem(SHORTLIST_KEY) || "[]");
      return Array.isArray(parsed)
        ? parsed.filter((item) => item && typeof item === "object" && item.key)
        : [];
    } catch (_) {
      return [];
    }
  }

  function saveShortlist(list) {
    const clean = (Array.isArray(list) ? list : []).slice(0, SHORTLIST_LIMIT);
    try {
      window.localStorage.setItem(SHORTLIST_KEY, JSON.stringify(clean));
    } catch (_) {
      /* приватный режим */
    }
    return clean;
  }

  function addToShortlist(entry) {
    if (!entry || !entry.key) return loadShortlist();
    const list = loadShortlist();
    const prev = list.find((item) => item.key === entry.key);
    const record = {
      key: entry.key,
      username: entry.username != null ? entry.username : null,
      title: entry.title || entry.username || entry.key,
      type: entry.type != null ? entry.type : null,
      subscribers: entry.subscribers != null ? entry.subscribers : null,
      reach: entry.reach != null ? entry.reach : null,
      price_mid: entry.price_mid != null ? entry.price_mid : null,
      risk_score: entry.risk_score != null ? entry.risk_score : null,
      status: prev && SHORTLIST_STATUSES[prev.status] ? prev.status : entry.status || "checked",
      added_at: entry.added_at || new Date().toISOString()
    };
    const rest = list.filter((item) => item.key !== entry.key);
    rest.unshift(record);
    return saveShortlist(rest);
  }

  function setShortlistStatus(key, status) {
    if (!SHORTLIST_STATUSES[status]) return loadShortlist();
    const list = loadShortlist().map((item) =>
      item.key === key ? Object.assign({}, item, { status }) : item
    );
    saveShortlist(list);
    return list;
  }

  function removeFromShortlist(key) {
    const list = loadShortlist().filter((item) => item.key !== key);
    saveShortlist(list);
    return list;
  }

  function shortlistEntry(data) {
    if (!data) return null;
    const entity = data.entity || {};
    const ad = data.ad || {};
    const period = data.period || {};
    const risk = data.risk || {};
    const price = ad.price || {};
    const rawKey = entity.username || data.input || entity.title || "";
    let key = history
      ? history.normalizeKey(rawKey)
      : String(rawKey).trim().toLowerCase().replace(/^https?:\/\//, "").replace(/^t\.me\//, "").replace(/^@/, "");
    if (key.startsWith("invite:")) key = "+" + key.slice(7);
    if (!key) return null;
    const subscribers = entity.subscribers != null ? entity.subscribers : entity.participants;
    return {
      key,
      username: entity.username || null,
      title: entity.title || "Без названия",
      type: entity.type || null,
      subscribers: subscribers != null ? subscribers : null,
      reach: ad.reach_estimate != null ? ad.reach_estimate : period.mature_median_views != null ? period.mature_median_views : null,
      price_mid: price.mid != null ? price.mid : null,
      risk_score: risk.score != null ? risk.score : null,
      added_at: new Date().toISOString()
    };
  }

  function syncShortlistBtn() {
    if (!el.shortlistBtn) return;
    const entry = shortlistEntry(state.current);
    if (!entry) {
      el.shortlistBtn.disabled = true;
      el.shortlistBtn.textContent = "В список";
      return;
    }
    const saved = loadShortlist().some((item) => item.key === entry.key);
    el.shortlistBtn.disabled = false;
    el.shortlistBtn.textContent = saved ? "В списке ✓" : "В список";
  }

  function saveCurrentToShortlist() {
    const entry = shortlistEntry(state.current);
    if (!entry) return;
    addToShortlist(entry);
    syncShortlistBtn();
    renderShortlist();
    haptic("success");
  }

  function renderShortlist() {
    if (!el.shortlistList) return;
    const all = loadShortlist();
    const active = state.shortlistFilter || "all";
    const items = active === "all" ? all : all.filter((item) => item.status === active);

    if (el.shortlistFilters) {
      el.shortlistFilters.replaceChildren(
        ...SHORTLIST_FILTERS.map((filter) => {
          const button = elNew("button", "chip" + (filter.key === active ? " is-active" : ""), filter.label);
          button.type = "button";
          button.dataset.filter = filter.key;
          return button;
        })
      );
    }

    if (el.shortlistEmpty) {
      el.shortlistEmpty.hidden = items.length > 0;
      el.shortlistEmpty.textContent =
        all.length && !items.length
          ? "В этом статусе пока пусто."
          : "Пока пусто — нажмите «В список» на карточке проверенного канала.";
    }
    if (el.shortlistCsvBtn) el.shortlistCsvBtn.disabled = all.length === 0;

    el.shortlistList.replaceChildren(
      ...items.map((item) => {
        const li = elNew("li", "history__item shortlist__item");
        const body = elNew("div", "history__body");
        body.append(elNew("span", "history__title", item.title || item.username || item.key));

        const meta = elNew("span", "history__meta");
        const bits = [];
        if (item.username) bits.push("@" + item.username);
        if (item.reach != null) bits.push("охват " + compact(item.reach));
        if (item.price_mid != null) bits.push(num(item.price_mid) + " ₽");
        if (bits.length) {
          meta.append(document.createTextNode(bits.join(" · ") + (item.risk_score != null ? " · " : "")));
        }
        if (item.risk_score != null) {
          const tone =
            item.risk_score >= 60 ? "batch__cell-bad" : item.risk_score >= 30 ? "batch__cell-warn" : "batch__cell-ok";
          meta.append(elNew("span", tone, "риск " + item.risk_score + "/100"));
        }
        if (!meta.childNodes.length) meta.textContent = "нет данных";
        body.append(meta);
        li.append(body);

        const select = elNew("select", "shortlist__status");
        select.dataset.shortlistStatus = item.key;
        select.setAttribute("aria-label", "Статус " + (item.title || item.key));
        Object.keys(SHORTLIST_STATUSES).forEach((status) => {
          const option = elNew("option", "", SHORTLIST_STATUSES[status]);
          option.value = status;
          if ((item.status || "checked") === status) option.selected = true;
          select.append(option);
        });
        li.append(select);

        const removeBtn = elNew("button", "compare__remove", "✕");
        removeBtn.type = "button";
        removeBtn.dataset.shortlistRemove = item.key;
        removeBtn.setAttribute("aria-label", "Удалить " + (item.title || item.key) + " из шорт-листа");
        li.append(removeBtn);
        return li;
      })
    );
  }

  function downloadShortlistCsv() {
    const items = loadShortlist();
    if (!items.length) return;
    const headers = ["Канал", "Подписчики", "Охват", "Цена", "Риск", "Статус"];
    const lines = [headers.map(csvCell).join(";")];
    items.forEach((item) => {
      lines.push(
        [
          item.title || item.username || item.key,
          item.subscribers != null ? item.subscribers : "",
          item.reach != null ? item.reach : "",
          item.price_mid != null ? item.price_mid : "",
          item.risk_score != null ? item.risk_score : "",
          SHORTLIST_STATUSES[item.status] || "Проверен"
        ]
          .map(csvCell)
          .join(";")
      );
    });
    const csv = "\ufeff" + lines.join("\r\n");
    try {
      const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "adways-shortlist-" + new Date().toISOString().slice(0, 10) + ".csv";
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      haptic("success");
    } catch (_) {
      showAlert(csv.replace(/^\ufeff/, ""));
    }
  }

  function toggleShortlist(force) {
    if (!el.shortlistBody || !el.shortlistToggle) return;
    const open = force != null ? force : el.shortlistBody.hidden;
    el.shortlistBody.hidden = !open;
    el.shortlistToggle.setAttribute("aria-expanded", open ? "true" : "false");
    if (el.shortlistBlock) el.shortlistBlock.classList.toggle("is-open", open);
    if (open) renderShortlist();
  }

  function setupShortlist() {
    if (el.shortlistToggle) {
      el.shortlistToggle.addEventListener("click", () => toggleShortlist());
    }
    if (el.shortlistFilters) {
      el.shortlistFilters.addEventListener("click", (event) => {
        const button = event.target.closest("[data-filter]");
        if (!button) return;
        state.shortlistFilter = button.dataset.filter;
        renderShortlist();
      });
    }
    if (el.shortlistList) {
      el.shortlistList.addEventListener("change", (event) => {
        const select = event.target.closest("select[data-shortlist-status]");
        if (!select) return;
        setShortlistStatus(select.dataset.shortlistStatus, select.value);
        renderShortlist();
        haptic("light");
      });
      el.shortlistList.addEventListener("click", (event) => {
        const button = event.target.closest("[data-shortlist-remove]");
        if (!button) return;
        removeFromShortlist(button.dataset.shortlistRemove);
        renderShortlist();
        syncShortlistBtn();
        haptic("light");
      });
    }
    if (el.shortlistCsvBtn) el.shortlistCsvBtn.addEventListener("click", downloadShortlistCsv);
    if (el.shortlistBtn) el.shortlistBtn.addEventListener("click", saveCurrentToShortlist);
    syncShortlistBtn();
    renderShortlist();
  }

  /* ------------------------------------------------------------------ */
  /* Профиль                                                            */
  /* ------------------------------------------------------------------ */

  function parseInitUser() {
    if (!tg || !tg.initData) return null;
    try {
      const params = new URLSearchParams(tg.initData);
      const raw = params.get("user");
      if (!raw) return null;
      return JSON.parse(raw);
    } catch (_) {
      return null;
    }
  }

  // Имя бота = заголовок Mini App. Telegram показывает в шапке имя из
  // BotFather, а не <title> страницы, поэтому расхождение бренда и шапки
  // замечает только пользователь. Если Telegram отдаёт bot_name и оно не
  // совпало с брендом — говорим прямо и подсказываем, где менять.
  //
  // «Ad Ways» и «AdWays» считаем совпадением: Telegram/BotFather не всегда
  // держат пробел, а для пользователя это один и тот же бренд.
  const BRAND_TITLE = "Ad Ways";
  const BRAND_TITLE_COMPACT = BRAND_TITLE.replace(/\s+/g, "").toLowerCase();

  function matchesBrand(name) {
    const compact = String(name || "").replace(/\s+/g, "").toLowerCase();
    return compact.indexOf(BRAND_TITLE_COMPACT) === 0;
  }

  function renderBotName() {
    if (!el.botNameHint) return;
    const botName = ((tg && tg.initDataUnsafe && tg.initDataUnsafe.bot_name) || "").trim();
    if (!botName || matchesBrand(botName)) {
      el.botNameHint.hidden = true;
      el.botNameHint.textContent = "";
      el.botNameHint.classList.remove("brand__botname--warn");
      return;
    }
    el.botNameHint.hidden = false;
    el.botNameHint.classList.add("brand__botname--warn");
    el.botNameHint.textContent =
      "В шапке видно «" + botName + "» — это имя бота из BotFather, а не заголовок страницы. " +
      "Меняется там же: /setname → «" + BRAND_TITLE + " — проверка каналов».";
  }

  function updateProfile() {
    if (!el.profileName) return;
    const user = parseInitUser();
    if (user) {
      const name = [user.first_name, user.last_name].filter(Boolean).join(" ") || "Пользователь Telegram";
      el.profileName.textContent = name;
      el.profileUsername.textContent = user.username ? "@" + user.username : "id " + (user.id || "—");
      el.profileAvatar.textContent = initials(user.first_name || name);
      el.profileAvatar.style.background = avatarGradient(user.username || String(user.id || name));
      el.profileAvatar.style.boxShadow = "none";

      const meta = [];
      meta.push(metaItem("Telegram ID", String(user.id || "—")));
      if (user.language_code) meta.push(metaItem("Язык", String(user.language_code).toUpperCase()));
      if (user.is_premium) meta.push(metaItem("Подписка", "Telegram Premium"));
      el.profileMeta.replaceChildren(...meta);
      el.profileNote.textContent =
        "Данные берутся из подписи Telegram при открытии приложения. Сервер их не сохраняет.";
    } else {
      el.profileName.textContent = "Гость";
      el.profileUsername.textContent = "—";
      el.profileAvatar.textContent = "?";
      el.profileAvatar.style.background = "linear-gradient(140deg, hsl(210 40% 55%), hsl(220 45% 45%))";
      el.profileMeta.replaceChildren(metaItem("Режим", "Браузер"));
      el.profileNote.textContent =
        "Откройте приложение из бота в Telegram — тогда здесь появятся ваши данные.";
    }
  }

  /* ------------------------------------------------------------------ */
  /* Пакетная проверка: до 25 каналов одной пачкой                      */
  /* ------------------------------------------------------------------ */

  const BATCH_LIMIT = 25;

  function parseBatchInput(raw) {
    // Разделители — любые: запятая, точка с запятой, перевод строки, пробел.
    const parts = String(raw || "")
      .split(/[\s,;]+/)
      .map((item) => item.trim())
      .filter(Boolean);
    const seen = new Set();
    const unique = [];
    for (const item of parts) {
      const key = item.toLowerCase().replace(/^@/, "").replace(/^https?:\/\/t\.me\//, "").replace(/^t\.me\//, "");
      if (!key || seen.has(key)) continue;
      seen.add(key);
      unique.push(item);
    }
    return unique.slice(0, BATCH_LIMIT);
  }

  function updateBatchCount() {
    if (!el.batchCount || !el.batchInput) return;
    const items = parseBatchInput(el.batchInput.value);
    const total = String(el.batchInput.value || "").trim()
      ? String(el.batchInput.value).split(/[\s,;]+/).filter(Boolean).length
      : 0;
    let text = items.length + " " + plural(items.length, ["канал", "канала", "каналов"]);
    if (total > items.length) text += " (дубликаты убраны)";
    if (total > BATCH_LIMIT) text += " · больше " + BATCH_LIMIT + " не берём";
    el.batchCount.textContent = text;
    el.batchCount.className = "batch__count" + (items.length > BATCH_LIMIT ? " is-over" : "");
  }

  function setBatchProgress(done, total) {
    if (!el.batchProgress) return;
    el.batchProgress.hidden = false;
    const percent = total ? Math.round((done / total) * 100) : 0;
    el.batchProgressFill.style.width = percent + "%";
    el.batchProgressText.textContent = "Проверено " + done + " из " + total + " · " + percent + "%";
  }

  async function runBatch() {
    if (!el.batchInput || state.batchBusy) return;
    const items = parseBatchInput(el.batchInput.value);

    clearBatchNote();
    if (!items.length) {
      setBatchNote("Добавьте хотя бы один канал.", "bad");
      el.batchInput.focus();
      return;
    }
    if (!tg || !tg.initData) {
      setBatchNote("Пакетная проверка работает внутри Telegram — откройте приложение из бота.", "bad");
      return;
    }

    const plan = state.subscription;
    if (plan && !plan.is_premium) {
      const left = Number(plan.left || 0);
      if (left < items.length) {
        setBatchNote(
          "Пакетная проверка тратит квоту за каждый канал: осталось " + left + ", а каналов " + items.length + ". " +
            "Сократите список или оформите подписку в профиле.",
          "bad"
        );
        return;
      }
    }

    state.batchBusy = true;
    el.batchRunBtn.disabled = true;
    el.batchRunBtn.classList.add("is-loading");
    if (el.batchResults) el.batchResults.hidden = true;
    setBatchProgress(0, items.length);
    let fakeTimer = null;

    try {
      // Реальный прогресс по пачке сервер отдаёт только в конце (это один
      // запрос), поэтому показываем оценку: первый канал поднимает контейнер,
      // остальные идут по ~3 секунды с паузами.
      let fakeDone = 0;
      fakeTimer = setInterval(() => {
        fakeDone = Math.min(items.length - 1, fakeDone + 1);
        if (!state.batchBusy) return;
        setBatchProgress(fakeDone, items.length);
      }, 3600);

      const response = await window.fetch(state.apiBase + "/api/batch", {
        method: "POST",
        headers: withPromo({
          "Content-Type": "application/json",
          "X-Telegram-Init-Data": tg.initData
        }),
        body: JSON.stringify({ urls: items, init_data: tg.initData })
      });
      const payload = await response.json();

      if (!payload || !payload.ok) {
        const error = (payload && payload.error) || {};
        if (error.subscription) applySubscription(error.subscription);
        setBatchNote(error.message || "Не удалось проверить пачку.", "bad");
        if (el.batchProgress) el.batchProgress.hidden = true;
        return;
      }

      if (payload.subscription) applySubscription(payload.subscription);
      state.batch = payload.results || [];
      setBatchProgress(items.length, items.length);
      renderBatchResults(payload);
      haptic("success");
    } catch (_) {
      setBatchNote("Сервер не ответил. Проверка могла не начаться — попробуйте ещё раз.", "bad");
      if (el.batchProgress) el.batchProgress.hidden = true;
    } finally {
      clearInterval(fakeTimer);
      state.batchBusy = false;
      el.batchRunBtn.disabled = false;
      el.batchRunBtn.classList.remove("is-loading");
    }
  }

  function setBatchNote(text, tone) {
    if (!el.batchNote) return;
    el.batchNote.textContent = text || "";
    el.batchNote.className = "batch__note" + (tone ? " is-" + tone : "");
  }

  function clearBatchNote() {
    setBatchNote("", null);
    if (el.batchProgress) el.batchProgress.hidden = true;
  }

  function renderBatchResults(payload) {
    if (!el.batchResults || !el.batchTable) return;
    const rows = payload.results || [];
    if (!rows.length) {
      el.batchResults.hidden = true;
      return;
    }
    el.batchResults.hidden = false;

    const okCount = payload.ok_count || 0;
    const failed = payload.failed_count || 0;
    el.batchSummary.textContent =
      "Готово: " + okCount + " из " + rows.length + (failed ? " · ошибок " + failed : "");

    const head = ["Канал", "Охват", "Справедливая цена", "Реклама", "CPC", "Риск", "Тренд"];
    const thead = elNew("thead");
    const headRow = elNew("tr");
    head.forEach((label) => {
      const th = elNew("th", "", label);
      headRow.append(th);
    });
    thead.append(headRow);

    const tbody = elNew("tbody");
    rows.forEach((row) => {
      const tr = elNew("tr");
      if (!row.ok) {
        tr.className = "is-error";
        const td = elNew("td", "", row.input || "—");
        td.colSpan = head.length;
        const err = (row.error || {});
        td.append(elNew("span", "batch__error", " — " + (err.message || "ошибка")));
        tr.append(td);
        tbody.append(tr);
        return;
      }
      const d = row.data || {};
      const price = d.price || {};
      const risk = d.risk_score;
      const cells = [
        { text: d.title || d.input || "—", cls: "batch__cell-name" },
        { text: d.median_views != null ? compact(d.median_views) : "—" },
        { text: price.mid != null ? num(price.mid) + " ₽" : "—", cls: "batch__cell-price" },
        {
          text: d.ad_share_percent != null ? Math.round(d.ad_share_percent) + "%" : "—",
          cls: d.ad_share_percent >= 35 ? "batch__cell-bad" : d.ad_share_percent >= 20 ? "batch__cell-warn" : ""
        },
        { text: d.cpc != null ? num(d.cpc) + " ₽" : "—" },
        {
          text: risk != null ? risk + "/100" : "—",
          cls: risk >= 60 ? "batch__cell-bad" : risk >= 30 ? "batch__cell-warn" : "batch__cell-ok"
        },
        {
          text: d.trend_percent != null ? (d.trend_percent > 0 ? "+" : "") + Math.round(d.trend_percent) + "%" : "—",
          cls: d.trend_percent != null && d.trend_percent <= -15 ? "batch__cell-bad" : ""
        }
      ];
      cells.forEach((cell) => {
        const td = elNew("td", cell.cls || "", cell.text);
        tr.append(td);
      });
      tbody.append(tr);
    });

    el.batchTable.replaceChildren(thead, tbody);
  }

  function downloadBatchCsv() {
    const rows = state.batch;
    if (!rows || !rows.length) return;
    const headers = ["Канал", "Ссылка", "Охват", "Справедливая цена", "CPM mid", "Реклама %", "Просадка %", "CTR %", "CPC ₽", "Риск", "Тематика", "Тренд %"];
    const lines = [headers.map(csvCell).join(";")];
    rows.forEach((row) => {
      if (!row.ok) {
        const d = row.data || {};
        lines.push([row.input || "", "", "", "", "", "", "", "", "", "", "", ""].map(csvCell).join(";"));
        return;
      }
      const d = row.data || {};
      const price = d.price || {};
      const cpm = d.cpm || {};
      lines.push(
        [
          d.title || "",
          d.username ? "@" + d.username : d.input || "",
          d.median_views ?? "",
          price.mid ?? "",
          cpm.mid ?? "",
          d.ad_share_percent ?? "",
          d.ad_drop_percent ?? "",
          d.ctr_percent ?? "",
          d.cpc ?? "",
          d.risk_score ?? "",
          d.theme || "",
          d.trend_percent ?? ""
        ]
          .map(csvCell)
          .join(";")
      );
    });

    const csv = "\ufeff" + lines.join("\r\n");
    try {
      const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "adways-batch-" + new Date().toISOString().slice(0, 10) + ".csv";
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      haptic("success");
    } catch (_) {
      showAlert(csv.replace(/^\ufeff/, ""));
    }
  }

  function toggleBatch(force) {
    if (!el.batchBody || !el.batchToggle) return;
    const open = force != null ? force : el.batchBody.hidden;
    el.batchBody.hidden = !open;
    el.batchToggle.setAttribute("aria-expanded", open ? "true" : "false");
    if (el.batchBlock) el.batchBlock.classList.toggle("is-open", open);
    if (open) {
      setTimeout(() => el.batchInput && el.batchInput.focus(), 60);
    }
  }

  function bindBatch() {
    if (!el.batchBlock) return;
    if (el.batchToggle) {
      el.batchToggle.addEventListener("click", () => toggleBatch());
    }
    if (el.batchInput) {
      el.batchInput.addEventListener("input", updateBatchCount);
      updateBatchCount();
    }
    if (el.batchRunBtn) el.batchRunBtn.addEventListener("click", runBatch);
    if (el.batchCsvBtn) el.batchCsvBtn.addEventListener("click", downloadBatchCsv);
  }

  /* ------------------------------------------------------------------ */
  /* Подписка: бесплатный лимит анализов в неделю или премиум по промокоду */
  /* ------------------------------------------------------------------ */

  function applySubscription(sub) {
    if (!sub) return;
    state.subscription = sub;
    renderSubscription(sub);
    // Тарифы могли отрисоваться раньше, чем пришла подписка.
    if (sub.is_premium && el.planPlans) {
      el.planPlans.hidden = true;
    } else if (!sub.is_premium && state.plans && el.planPlans) {
      renderPlans(state.plans);
    }
  }

  function renderSubscription(sub) {
    if (!el.planCard || !sub) return;

    const premium = Boolean(sub.is_premium);
    el.planBadge.textContent = premium ? "Премиум" : "Бесплатно";
    el.planBadge.className = "badge " + (premium ? "badge--ok" : "badge--neutral");

    if (premium) {
      el.planTitle.textContent = sub.premium_forever ? "Премиум навсегда" : "Премиум активен";
      const until = sub.premium_until
        ? " до " + new Date(sub.premium_until * 1000).toLocaleDateString("ru-RU")
        : "";
      el.planText.textContent =
        (sub.premium_forever
          ? "Анализов без ограничений — бессрочно."
          : "Анализов без ограничений" + until + ".") + " Спасибо, что вы с нами!";
      el.planQuota.hidden = true;
      if (el.planPlans) el.planPlans.hidden = true;
    } else {
      const limit = Number(sub.free_limit) || 20;
      const used = Number(sub.used) || 0;
      const left = Math.max(0, Number(sub.left != null ? sub.left : limit - used));
      el.planTitle.textContent = left ? "Осталось " + left + " из " + limit : "Лимит на неделю исчерпан";
      el.planText.textContent = left
        ? "Бесплатно доступно " + limit + " проверки каналов за неделю. С подпиской — без ограничений."
        : "Следующие " + limit + " проверки откроются " + pluralDays(sub.resets_in_seconds) + ". Промокод снимает лимит сразу.";
      el.planQuota.hidden = false;
      // Тайлы есть только когда отрисованы: пустой заголовок «Купить
      // звёздами» без цен выглядел бы сломанным.
      if (el.planPlans && state.plans) el.planPlans.hidden = false;
      el.planBarFill.style.width = Math.round(((limit - left) / Math.max(1, limit)) * 100) + "%";
      el.planBarFill.className = "plan__bar-fill" + (left ? "" : " is-full");
      el.planQuotaText.textContent = "Использовано " + used + " из " + limit + " · сброс " + pluralDays(sub.resets_in_seconds);
    }

    // Уже активированный промокод: поле больше не нужно.
    if (sub.promo_used) {
      el.promoInput.value = sub.promo_used;
      el.promoInput.disabled = true;
      el.promoSubmit.disabled = true;
      el.promoNote.textContent = premium ? "Промокод активирован." : "Промокод уже использован.";
      el.promoNote.className = "plan__promo-note is-ok";
    }
  }

  async function loadPlans() {
    if (!el.planPlans || state.apiBase === null) return;
    try {
      const response = await window.fetch(state.apiBase + "/api/plans");
      const payload = await response.json();
      if (payload && payload.ok && Array.isArray(payload.plans)) {
        state.plans = payload.plans;
        state.plansFailed = false;
        renderPlans(payload.plans);
      } else {
        state.plansFailed = true;
      }
    } catch (_) {
      // Витрина не критична сама по себе, но пропавший блок покупки
      // выглядит как баг — отмечаем падение для повторной попытки.
      state.plansFailed = true;
    }
  }

  function renderPlans(plans) {
    if (!el.planPlans || !el.planPlansList) return;
    // Премиуму витрина не нужна: гонка «подписка загрузилась раньше тарифов»
    // иначе показывала бы кнопки покупки активному подписчику.
    if (state.subscription && state.subscription.is_premium) {
      el.planPlans.hidden = true;
      return;
    }
    const canBuy = !tg || !tg.initData ? false : true;
    el.planPlans.hidden = false;

    const cards = plans.map((plan) => {
      const card = elNew("div", "plan__tile" + (plan.popular ? " plan__tile--popular" : ""));
      if (plan.popular) card.append(elNew("span", "plan__tile-badge", "Выгодно"));
      card.append(elNew("span", "plan__tile-title", plan.title));
      const price = elNew("span", "plan__tile-price");
      price.append(elNew("strong", "", String(plan.stars)));
      price.append(elNew("span", "plan__tile-star", " ★"));
      card.append(price);
      if (plan.discount) {
        card.append(elNew("span", "plan__tile-old", String(plan.base_stars) + " ★"));
        card.append(elNew("span", "plan__tile-save", "−" + plan.discount + "%"));
      }
      // Тариф без скидки: «старая цена» не показывается — она совпадала
      // с текущей и читалась как нулевая скидка.
      card.append(elNew("span", "plan__tile-note", plan.note));

      const button = elNew("button", "btn btn--primary plan__tile-btn", "Купить");
      button.type = "button";
      button.dataset.plan = plan.code;
      button.disabled = !canBuy;
      if (!canBuy) button.title = "Оплата звёздами доступна внутри Telegram";
      card.append(button);
      return card;
    });

    el.planPlansList.replaceChildren(...cards);
    if (!canBuy) {
      el.plansNote.textContent = "Оплата звёздами доступна внутри Telegram — откройте приложение из бота.";
    }
  }

  async function buyPlan(planCode) {
    if (!el.plansNote) return;
    if (!tg || !tg.initData) {
      el.plansNote.textContent = "Оплата звёздами доступна только внутри Telegram.";
      return;
    }
    const buttons = [...el.planPlansList.querySelectorAll("[data-plan]")];
    buttons.forEach((button) => {
      button.disabled = true;
    });
    el.plansNote.textContent = "Готовим счёт…";
    el.plansNote.className = "plan__plans-note";

    try {
      const response = await window.fetch(state.apiBase + "/api/checkout", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Telegram-Init-Data": tg.initData
        },
        body: JSON.stringify({ plan: planCode, init_data: tg.initData })
      });
      const payload = await response.json();
      if (payload && payload.ok && payload.invoice_url) {
        el.plansNote.textContent = "Счёт на " + payload.price + " ★ готов — подтвердите оплату в Telegram.";
        haptic("medium");
        // Открываем счёт средствами Telegram: это официальный способ
        // показать звёздный инвойс из Mini App.
        if (tg.openInvoice) {
          openStarsInvoice(payload.invoice_url);
        } else if (tg.openLink) {
          tg.openLink(payload.invoice_url);
        } else {
          window.open(payload.invoice_url, "_blank");
        }
      } else {
        const error = (payload && payload.error) || {};
        el.plansNote.textContent = error.message || "Не удалось выставить счёт.";
        el.plansNote.className = "plan__plans-note is-bad";
      }
    } catch (_) {
      el.plansNote.textContent = "Сервер не ответил. Попробуйте ещё раз.";
      el.plansNote.className = "plan__plans-note is-bad";
    } finally {
      buttons.forEach((button) => {
        button.disabled = false;
      });
    }
  }

  function openStarsInvoice(url) {
    // openInvoice принимает ссылку и закрывает её сам на стороне Telegram.
    try {
      tg.openInvoice(url, (status) => {
        if (status === "paid") {
          el.plansNote.textContent = "Оплачено! Обновляем подписку…";
          el.plansNote.className = "plan__plans-note is-ok";
          setTimeout(loadSubscription, 1500);
        } else if (status === "cancelled") {
          el.plansNote.textContent = "Оплата отменена — подписка не изменилась.";
        } else if (status === "failed") {
          el.plansNote.textContent = "Telegram не смог провести платёж. Попробуйте ещё раз.";
          el.plansNote.className = "plan__plans-note is-bad";
        }
      });
    } catch (_) {
      window.open(url, "_blank");
    }
  }

  function bindPlans() {
    if (!el.planPlansList) return;
    el.planPlansList.addEventListener("click", (event) => {
      const button = event.target.closest("[data-plan]");
      if (!button || button.disabled) return;
      buyPlan(button.dataset.plan);
    });
  }

  function pluralDays(seconds) {
    const days = Math.max(1, Math.ceil((Number(seconds) || 0) / 86400));
    const mod10 = days % 10;
    const mod100 = days % 100;
    let word = "дней";
    if (mod10 === 1 && mod100 !== 11) word = "день";
    else if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) word = "дня";
    return "через " + days + " " + word;
  }

  async function loadSubscription() {
    if (!el.planCard || state.apiBase === null) return;
    if (!tg || !tg.initData) {
      // Без Telegram подписки нет — честно показываем это в профиле.
      if (el.planBadge) el.planBadge.textContent = "Только в Telegram";
      if (el.planQuota) el.planQuota.hidden = true;
      if (el.promoForm) el.promoForm.hidden = true;
      return;
    }
    try {
      const response = await window.fetch(state.apiBase + "/api/subscription", {
        method: "GET",
        headers: withPromo({ "X-Telegram-Init-Data": tg.initData })
      });
      const payload = await response.json();
      if (payload && payload.ok && payload.subscription) {
        state.subscriptionFailed = false;
        applySubscription(payload.subscription);
      } else {
        state.subscriptionFailed = true;
      }
    } catch (_) {
      // Тихо при открытии: повторная попытка будет после первого анализа
      // и при входе в профиль (см. ensureStoreLoaded).
      state.subscriptionFailed = true;
    }
  }

  // Открытие приложения на спящем Render: оба запроса могут упасть по сети
  // (502/503/504), и витрина с подпиской не появятся до перезагрузки страницы.
  // Догружаем только то, что не получилось, — после первого анализа и при
  // каждом входе в профиль: к этому моменту инстанс обычно уже проснулся.
  function ensureStoreLoaded() {
    if (state.apiBase === null) return;
    if (state.plansFailed) {
      state.plansFailed = false;
      loadPlans();
    }
    if (state.subscriptionFailed) {
      state.subscriptionFailed = false;
      loadSubscription();
    }
  }

  async function redeemPromo(event) {
    if (event) event.preventDefault();
    if (!el.promoInput || !el.promoSubmit) return;
    const code = (el.promoInput.value || "").trim();
    if (!code) {
      el.promoNote.textContent = "Введите промокод.";
      el.promoNote.className = "plan__promo-note is-bad";
      el.promoInput.focus();
      return;
    }
    if (!tg || !tg.initData) {
      el.promoNote.textContent = "Промокоды доступны внутри Telegram.";
      el.promoNote.className = "plan__promo-note is-bad";
      return;
    }

    el.promoSubmit.disabled = true;
    el.promoNote.textContent = "Проверяем…";
    el.promoNote.className = "plan__promo-note";
    try {
      const response = await window.fetch(state.apiBase + "/api/promo", {
        method: "POST",
        headers: withPromo({
          "Content-Type": "application/json",
          "X-Telegram-Init-Data": tg.initData
        }),
        body: JSON.stringify({ code, init_data: tg.initData })
      });
      const payload = await response.json();
      if (payload && payload.ok) {
        if (payload.promo_ticket) {
          try {
            window.localStorage.setItem(PROMO_TICKET_KEY, payload.promo_ticket);
          } catch (_) {
            /* без хранилища премиум просто не переживёт рестарт */
          }
        }
        applySubscription(payload.subscription);
        el.promoNote.textContent = payload.message || "Промокод активирован.";
        el.promoNote.className = "plan__promo-note is-ok";
        haptic("medium");
      } else {
        const error = (payload && payload.error) || {};
        if (error.subscription) applySubscription(error.subscription);
        el.promoNote.textContent = error.message || "Не удалось активировать промокод.";
        el.promoNote.className = "plan__promo-note is-bad";
      }
    } catch (_) {
      el.promoNote.textContent = "Сервер не ответил. Попробуйте ещё раз.";
      el.promoNote.className = "plan__promo-note is-bad";
    } finally {
      el.promoSubmit.disabled = Boolean(state.subscription && state.subscription.promo_used);
    }
  }

  function bindSubscription() {
    if (el.promoForm) el.promoForm.addEventListener("submit", redeemPromo);
  }

  /* ------------------------------------------------------------------ */
  /* Действия                                                           */
  /* ------------------------------------------------------------------ */

  async function runAnalysis(rawTarget) {
    const target = (rawTarget || "").trim();
    if (!target) {
      showError(new ApiError("Введите ссылку", "Например: @durov или https://t.me/telegram"));
      el.input.focus();
      return;
    }
    if (state.loading) return;

    clearError();
    state.lastQuery = target;
    setLoading(true);
    haptic("light");

    let watchdog = null;
    try {
      // Страховка: что бы ни случилось, оверлей не должен висеть дольше 75 с.
      watchdog = setTimeout(() => {
        if (state.loading) {
          setLoading(false);
          showError(new ApiError("Сервер не ответил", "Попробуйте ещё раз через несколько секунд."));
        }
      }, 75000);

      const data = await analyze(target);
      setLoading(false);
      render(data);
      haptic("success");
    } catch (err) {
      setLoading(false);
      showError(err);
      show(el.empty);
      hide(el.result);
      haptic("error");
    } finally {
      clearTimeout(watchdog);
    }
  }

  function buildReport(data) {
    const entity = data.entity || {};
    const risk = data.risk || {};
    const stats = data.stats || {};
    const lines = [];
    lines.push("Ad Ways — отчёт по " + (entity.title || data.input));
    lines.push("Тип: " + (entity.type_label || "—"));
    if (entity.username) lines.push("Ссылка: https://t.me/" + entity.username);
    lines.push("Риск накрутки: " + (risk.score != null ? risk.score + "/100 (" + risk.label + ")" : "нет данных"));
    if (risk.summary) lines.push(risk.summary);
    lines.push("");
    const subs = entity.subscribers != null ? entity.subscribers : entity.participants;
    if (subs != null) lines.push("Подписчики/участники: " + num(subs));
    const caps = capabilitiesOf(data);
    if (stats.avg_views != null) {
      lines.push((caps.has_reach ? "Средний охват: " : "Просмотры сообщений: ") + num(stats.avg_views));
    }
    if (stats.er_percent != null && caps.has_er) lines.push("ER: " + percent(stats.er_percent, 2));
    if (stats.avg_reactions != null) lines.push("Средние реакции: " + num(stats.avg_reactions, 1));
    if (stats.posts_per_day != null) lines.push("Постов в день: " + num(stats.posts_per_day, 1));
    if ((risk.signals || []).length) {
      lines.push("");
      lines.push("Признаки:");
      risk.signals.forEach((signal) => lines.push("• +" + signal.points + " " + signal.title));
    }
    lines.push("");
    lines.push("Проверено в Ad Ways");
    return lines.join("\n");
  }

  async function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return;
    }
    if (!document.execCommand) throw new Error("clipboard unavailable");
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.append(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    if (!ok) throw new Error("copy failed");
  }

  function flashShareLabel(btn, text) {
    if (!btn) return;
    const label = btn.querySelector("span");
    if (!label) return;
    if (label.dataset.originalText === undefined) {
      label.dataset.originalText = label.textContent;
    }
    label.textContent = text;
    clearTimeout(btn._flashTimer);
    btn._flashTimer = setTimeout(() => {
      label.textContent = label.dataset.originalText;
    }, 1800);
  }

  async function copyReport() {
    if (!state.current) return;
    const text = buildReport(state.current);
    try {
      await copyText(text);
      flashShareLabel(el.shareBtn, "Скопировано");
      haptic("success");
    } catch (_) {
      showAlert(text);
    }
  }

  async function shareReportLink() {
    const report = state.current && state.current.report;
    if (!report || !report.payload || !report.sig) {
      showAlert("Отчёт недоступен (обновите проверку)");
      return;
    }
    const url =
      window.location.origin + window.location.pathname +
      "?report=" + report.payload + "." + report.sig;
    try {
      await copyText(url);
      flashShareLabel(el.shareLinkBtn, "Ссылка скопирована");
      haptic("success");
    } catch (_) {
      showAlert(url);
    }
  }

  function csvCell(value, options) {
    if (value == null) return "";
    let text = String(value);
    // Инъекция формул: текст с ведущим =, +, -, @, табом или CR Excel выполнит.
    if (!(options && options.formula) && /^[=+\-@\t\r]/.test(text)) {
      text = "'" + text;
    }
    // Точка с запятой — разделитель, который Excel ждёт в русской локали;
    // саму точку с запятой внутри значения экранируем кавычками.
    return /[";\n]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  }

  function csvNum(v) {
    if (v == null || v === "") return "";
    const n = Number(v);
    if (Number.isNaN(n)) return String(v);
    return String(n).replace(".", ",");
  }

  function buildCsvRow(data) {
    const entity = data.entity || {};
    const stats = data.stats || {};
    const period = data.period || {};
    const theme = data.theme || {};
    const ad = data.ad || {};
    const risk = data.risk || {};
    const load = ad.ad_load || {};
    const price = ad.price || {};
    const cpm = ad.cpm || {};
    const trend = period.trend || {};
    const signals = risk.signals || [];
    const mainSignal = signals.length
      ? signals.reduce((best, sig) => ((sig.points || 0) > (best.points || 0) ? sig : best)).title
      : "Чисто";

    const headers = [
      "Название", "Ссылка", "Тематика", "Контакт админа", "Возраст канала",
      "Подписчики", "Охват (зрелый)", "Охват рекламы", "ER (%)",
      "Реакции (ср.)", "Репосты (ср.)", "Рыночный CPM", "Справедливая цена",
      "Цена админа", "Факт CPM", "Факт Ad CPM", "Переплата (%)",
      "Вердикт по цене", "Риск (0-100)", "Главный сигнал", "Тренд охвата (%)",
      "Доля рекламы (%)", "Комментарии"
    ];
    const row = [
      entity.title || "",
      entity.username ? "@" + entity.username : (entity.link || ""),
      theme.label || "Смешанная",
      entity.contact || "",
      ageLabel(entity.age_days),
      csvNum(entity.subscribers ?? entity.participants),
      csvNum(period.mature_median_views ?? stats.median_views),
      csvNum(load.expected_views ?? ad.reach_estimate),
      csvNum(stats.er_percent),
      csvNum(stats.avg_reactions),
      csvNum(stats.avg_forwards),
      csvNum(cpm.mid),
      csvNum(price.mid),
      "",
      { formula: '=IF(N2>0; IF(G2>0; ROUND(N2/G2*1000; 0); ""); "")' },
      { formula: '=IF(N2>0; IF(IF(H2>0; H2; G2)>0; ROUND(N2/IF(H2>0; H2; G2)*1000; 0); ""); "")' },
      { formula: '=IF(N2>0; IF(M2>0; ROUND((N2-M2)/M2*100; 0)&"%"; ""); "")' },
      { formula: '=IF(N2=""; ""; IF(AND(N2>0; M2>0); IF(N2<=M2*1.1; "В рынке"; IF(N2<=M2*1.35; "Торговаться"; "Оверпрайс")); ""))' },
      csvNum(risk.score),
      mainSignal,
      csvNum(trend.change_percent),
      csvNum(load.share_percent),
      entity.comments_status || ""
    ];
    return [headers, row]
      .map((cells) =>
        cells
          .map((cell) =>
            cell && typeof cell === "object" ? csvCell(cell.formula, { formula: true }) : csvCell(cell)
          )
          .join(";")
      )
      .join("\r\n");
  }

  window.ChjsCsv = { buildCsvRow, csvNum };

  function downloadCsv() {
    if (!state.current) return;
    const csv = "\ufeff" + buildCsvRow(state.current);
    const name = "adways-" + ((state.current.entity && state.current.entity.username) || "channel") +
      "-" + new Date().toISOString().slice(0, 10) + ".csv";

    try {
      const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = name;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      haptic("success");
    } catch (_) {
      // В старых webview скачивание недоступно — отдаём текст, его можно
      // сохранить в файл вручную.
      showAlert(csv.replace(/^\ufeff/, ""));
    }
  }

  function bindCsv() {
    if (!el.csvBtn) return;
    el.csvBtn.addEventListener("click", downloadCsv);
  }

  function shareViaTelegram() {
    if (!state.current) return;
    const text = buildReport(state.current);
    try {
      tg.shareMessage(text);
      haptic("success");
    } catch (_) {
      copyReport();
    }
  }

  async function runWatch() {
    if (!state.current || !el.watchBtn) return;
    const entity = state.current.entity || {};
    if (entity.type !== "channel" || !entity.username) return;
    if (!tg || !tg.initData) {
      showAlert("Слежка доступна внутри Telegram.");
      return;
    }
    if (state.apiBase === null) {
      showAlert("Сервер не настроен.");
      return;
    }
    el.watchBtn.disabled = true;
    try {
      const response = await window.fetch(state.apiBase + "/api/watch", {
        method: "POST",
        headers: withPromo({
          "Content-Type": "application/json",
          "X-Telegram-Init-Data": tg.initData
        }),
        body: JSON.stringify({
          url: "@" + entity.username,
          init_data: tg.initData
        })
      });
      let payload = null;
      try {
        payload = await response.json();
      } catch (_) {
        payload = null;
      }
      const message =
        (payload && (payload.message || (payload.error && payload.error.message))) ||
        "Не удалось включить слежку (HTTP " + response.status + ").";
      if (response.ok && payload && payload.ok) {
        haptic("success");
      }
      showAlert(message);
    } catch (_) {
      showAlert("Сервер не ответил. Проверьте соединение и попробуйте ещё раз.");
    } finally {
      el.watchBtn.disabled = false;
    }
  }

  /* ------------------------------------------------------------------ */
  /* События                                                            */
  /* ------------------------------------------------------------------ */

  function bindEvents() {
    el.form.addEventListener("submit", (event) => {
      event.preventDefault();
      runAnalysis(el.input.value);
    });

    el.input.addEventListener("input", () => {
      el.clear.hidden = !el.input.value;
    });

    el.clear.addEventListener("click", () => {
      el.input.value = "";
      el.clear.hidden = true;
      el.input.focus();
    });

    el.chips.addEventListener("click", (event) => {
      const chip = event.target.closest(".chip");
      if (!chip) return;
      el.input.value = chip.dataset.target || "";
      el.clear.hidden = !el.input.value;
      runAnalysis(el.input.value);
    });

    el.errorClose.addEventListener("click", clearError);

    el.retryBtn.addEventListener("click", () => {
      if (state.lastQuery) runAnalysis(state.lastQuery);
    });

    el.shareBtn.addEventListener("click", () => {
      if (tg && tg.isVersionAtLeast && tg.isVersionAtLeast("7.0") && tg.shareMessage) {
        shareViaTelegram();
      } else {
        copyReport();
      }
    });

    if (el.shareLinkBtn) {
      el.shareLinkBtn.addEventListener("click", shareReportLink);
    }

    if (el.watchBtn) {
      el.watchBtn.addEventListener("click", runWatch);
    }

    if (tg) {
      // Ссылки, которые приложение отдаёт наружу, лучше открывать через Telegram.
      document.addEventListener("click", (event) => {
        const link = event.target.closest("a[href^='https://t.me/']");
        if (!link) return;
        event.preventDefault();
        if (tg.openTelegramLink) {
          tg.openTelegramLink(link.href);
        } else {
          window.open(link.href, "_blank", "noopener");
        }
      });
    }

    if (tg && tg.BackButton) {
      try {
        tg.BackButton.onClick(() => {
          if (!el.result.hidden) {
            hide(el.result);
            show(el.empty);
            tg.BackButton.hide();
          }
        });
      } catch (_) {
        /* no-op */
      }
    }

    window.addEventListener("online", () => setStatus(tg && tg.initData ? "Telegram" : "Онлайн", true));
    window.addEventListener("offline", () => setStatus("Офлайн", false));
  }

  /* ------------------------------------------------------------------ */
  /* Гостевой отчёт (?report=payload.sig)                               */
  /* ------------------------------------------------------------------ */

  async function decodeReport(payload) {
    try {
      const b64 = payload.replace(/-/g, "+").replace(/_/g, "/");
      const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
      const bin = atob(padded);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
      const stream = new Response(bytes).body.pipeThrough(new DecompressionStream("deflate"));
      const text = await new Response(stream).text();
      return JSON.parse(text);
    } catch (_) {
      return null;
    }
  }

  async function verifyReportSignature(payload, sig) {
    if (state.apiBase === null) return "none";
    try {
      const response = await window.fetch(
        state.apiBase +
          "/api/report/verify?payload=" +
          encodeURIComponent(payload) +
          "&sig=" +
          encodeURIComponent(sig)
      );
      let body = null;
      try {
        body = await response.json();
      } catch (_) {
        body = null;
      }
      if (response.ok && body && body.ok) return "verified";
      if (response.status === 400 || (body && body.error && body.error.code === "invalid_report")) {
        return "invalid";
      }
      return "unavailable";
    } catch (_) {
      return "unavailable";
    }
  }

  function reportToCurrent(data) {
    const score = data.risk_score;
    const level = score == null ? "low" : score >= 60 ? "high" : score >= 30 ? "medium" : "low";
    const hasRisk = score != null || data.risk_label || data.risk_summary;
    return {
      entity: {
        title: data.title,
        username: data.username,
        type: data.type,
        subscribers: data.subscribers,
        contact: data.contact,
        comments_status: data.comments_status,
        age_days: data.age_days
      },
      stats: {
        posts_analyzed: data.posts_analyzed,
        er_percent: data.er_percent,
        avg_reactions: data.avg_reactions,
        avg_forwards: data.avg_forwards
      },
      period: { trend: { change_percent: data.trend_percent } },
      theme: data.theme
        ? {
            label: data.theme,
            confidence: data.theme_confidence,
            matches: data.theme_matches,
            total_posts: data.theme_total_posts
          }
        : null,
      ad:
        data.fair_price != null || data.ad_share_percent != null
          ? {
              reach_estimate: data.reach,
              price: data.fair_price != null ? { mid: data.fair_price } : null,
              ad_load: {
                available: data.ad_share_percent != null,
                share_percent: data.ad_share_percent
              }
            }
          : null,
      risk: hasRisk
        ? {
            score: score == null ? 0 : score,
            level,
            label: data.risk_label || "—",
            summary: data.risk_summary || "",
            signals: (data.top_signals || []).map((title) => ({
              title,
              points: null,
              severity: "low",
              detail: ""
            }))
          }
        : null,
      analyzed_at: data.analyzed_at
    };
  }

  async function enterReportMode(raw) {
    state.reportMode = true;
    const searchCard = el.form ? el.form.closest(".search-card") : null;
    if (searchCard) hide(searchCard);
    hide(el.empty);
    hide(el.historyBlock);
    hide(el.tabs);
    hide(el.bottomnav);
    if (el.viewCompare) hide(el.viewCompare);
    if (el.viewProfile) hide(el.viewProfile);
    const actions = el.heroCard ? el.heroCard.querySelector(".hero__actions") : null;
    if (actions) hide(actions);

    const dot = raw.lastIndexOf(".");
    if (dot <= 0 || dot === raw.length - 1) {
      showError(new ApiError("Отчёт повреждён", "Ссылка на отчёт неполная или устарела."));
      return;
    }
    const payload = raw.slice(0, dot);
    const sig = raw.slice(dot + 1);
    const data = await decodeReport(payload);
    if (!data) {
      showError(new ApiError("Отчёт повреждён", "Не удалось прочитать данные отчёта."));
      return;
    }
    const verified = await verifyReportSignature(payload, sig);
    if (verified === "invalid") {
      showError(
        new ApiError("Подпись отчёта недействительна", "Ссылка на отчёт изменена или подпись не совпала.")
      );
      return;
    }

    const current = reportToCurrent(data);
    current.report = { payload, sig, verified };
    state.current = current;
    hide(el.loading);
    clearError();
    hide(el.empty);
    show(el.result);
    renderHero(current);
    renderRisk(current.risk);
    renderPotential(current);
    renderPeriod(current);
    renderStats(current);
  }

  /* ------------------------------------------------------------------ */
  /* Старт                                                              */
  /* ------------------------------------------------------------------ */

  function boot() {
    const params = new URLSearchParams(window.location.search);
    const reportParam = params.get("report");
    if (reportParam) {
      initTelegram();
      enterReportMode(reportParam);
      return;
    }

    initTelegram();
    bindEvents();
    bindTabNavigation();
    bindHistory();
    bindCompare();
    bindPotential();
    bindSubscription();
    bindPlans();
    bindCsv();
    bindBatch();
    setupShortlist();
    renderBotName();
    loadSubscription();
    loadPlans();
    syncAdControls();
    updateProfile();
    renderHistory();

    if (el.planWaitBtn) {
      el.planWaitBtn.addEventListener("click", () => showAlert("Платные тарифы появятся позже — сейчас всё бесплатно."));
    }

    if (state.apiBase === null) {
      console.warn(
        "[Ad Ways] API_BASE_URL не задан: откройте frontend/config.js и укажите URL сервиса на Render.\n" +
          "Быстрая проверка без передеплоя: добавьте к адресу страницы ?api=https://<service>.onrender.com"
      );
    } else {
      console.info("[Ad Ways] API:", state.apiBase || "тот же origin");
    }

    const preset = params.get("url");
    if (preset) {
      el.input.value = preset;
      el.clear.hidden = false;
      switchTab("home");
      runAnalysis(preset);
      return;
    }

    // Восстанавливаемся на той вкладке, которая была открыта (или пришли по ссылке).
    switchTab(currentTabFromHash(), { hash: false });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
