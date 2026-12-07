/* ==========================================================================
   Chjs — история проверок в localStorage.

   Модуль намеренно не зависит от DOM: его можно тестировать в обычном Node
   (см. frontend/tests/nav-check.cjs). В браузере сам кладёт себя в
   window.ChjsHistory; app.js только рисует карточки.

   Формат записи — компактная сводка (~0.5–1 КБ), а не весь ответ API:
   localStorage ограничен (обычно 5 МБ на origin), и хранить сотни постов
   с сигналами бессмысленно — полный отчёт всегда можно получить заново.
   ========================================================================== */
(function (root) {
  "use strict";

  const KEY = "chjs_history_v1";
  const LIMIT = 20;

  function storage() {
    try {
      return root.localStorage || null;
    } catch (_) {
      // Приватный режим Safari бросает исключение уже на обращении к localStorage.
      return null;
    }
  }

  function round(value, digits) {
    const n = Number(value);
    if (!Number.isFinite(n)) return null;
    const factor = Math.pow(10, digits || 0);
    return Math.round(n * factor) / factor;
  }

  function normalizeKey(value) {
    return String(value || "")
      .trim()
      .toLowerCase()
      .replace(/^https?:\/\//, "")
      .replace(/^t\.me\//, "")
      .replace(/^@/, "");
  }

  /**
   * Превращает ответ API в компактную запись истории.
   * Возвращает null, если ответ не похож на результат анализа.
   */
  function fromAnalysis(data) {
    if (!data || typeof data !== "object") return null;
    const entity = data.entity || {};
    const risk = data.risk || {};
    const stats = data.stats || {};

    const subscribers =
      entity.subscribers != null ? entity.subscribers : entity.participants;

    const key = normalizeKey(
      entity.username || data.input || entity.title || ""
    );
    if (!key) return null;

    return {
      key: key,
      input: data.input || (entity.username ? "@" + entity.username : key),
      title: entity.title || "Без названия",
      username: entity.username || null,
      type: entity.type || null,
      type_label: entity.type_label || "Ресурс",
      link: entity.link || null,
      subscribers: subscribers != null ? round(subscribers, 0) : null,
      avg_views: stats.avg_views != null ? round(stats.avg_views, 0) : null,
      er_percent: stats.er_percent != null ? round(stats.er_percent, 2) : null,
      risk_score: risk.score != null ? round(risk.score, 0) : null,
      risk_label: risk.label || null,
      theme: data.theme && data.theme.label ? data.theme.label : null,
      saved_at: new Date().toISOString()
    };
  }

  function load() {
    const store = storage();
    if (!store) return [];
    let parsed;
    try {
      parsed = JSON.parse(store.getItem(KEY) || "[]");
    } catch (_) {
      return [];
    }
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(function (item) {
      return item && typeof item === "object" && item.key && item.title;
    });
  }

  function save(list) {
    const store = storage();
    if (!store) return false;
    const clean = (Array.isArray(list) ? list : []).slice(0, LIMIT);
    try {
      store.setItem(KEY, JSON.stringify(clean));
      return true;
    } catch (_) {
      // Квота переполнена — пробуем ужать историю вдвое и записать снова.
      try {
        store.setItem(KEY, JSON.stringify(clean.slice(0, Math.max(1, Math.floor(clean.length / 2)))));
        return true;
      } catch (__) {
        return false;
      }
    }
  }

  /** Добавляет запись в начало, убирая дубликат по тому же каналу. */
  function add(entry) {
    if (!entry || !entry.key) return load();
    const list = load().filter(function (item) {
      return item.key !== entry.key;
    });
    list.unshift(entry);
    const trimmed = list.slice(0, LIMIT);
    save(trimmed);
    return trimmed;
  }

  function remove(key) {
    const list = load().filter(function (item) {
      return item.key !== key;
    });
    save(list);
    return list;
  }

  function clear() {
    const store = storage();
    if (store) {
      try {
        store.removeItem(KEY);
      } catch (_) {
        /* no-op */
      }
    }
    return [];
  }

  /** Доступна ли запись в localStorage (иначе история живёт только в памяти). */
  function available() {
    const store = storage();
    if (!store) return false;
    try {
      const probe = KEY + "__probe";
      store.setItem(probe, "1");
      store.removeItem(probe);
      return true;
    } catch (_) {
      return false;
    }
  }

  root.ChjsHistory = {
    KEY: KEY,
    LIMIT: LIMIT,
    load: load,
    save: save,
    add: add,
    remove: remove,
    clear: clear,
    available: available,
    fromAnalysis: fromAnalysis,
    normalizeKey: normalizeKey
  };
})(typeof window !== "undefined" ? window : globalThis);
