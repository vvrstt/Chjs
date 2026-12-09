/* ==========================================================================
   Chjs — журнал закупок (личная CRM закупщика).

   Закупщик помнит не «сколько стоит канал», а «сколько я за него отдал
   и что получил». Это данные, которых нет ни в одной бирже, и они решают
   больше любой аналитики: если канал дважды не окупился, третий раз его
   не берут.

   Модуль намеренно не зависит от DOM (как history.js): живёт в localStorage,
   в браузере кладёт себя в window.ChjsDeals. Данные личные и на сервер
   не уходят — в описании профиля мы обещаем не хранить их на сервере.

   Одна сделка:
     key          — нормализованный @username канала, связка с историей
     title        — название на момент закупки (канал могли переименовать)
     price_rub    — сколько заплатили
     views        — фактический охват поста (что обещали админы — не считаем)
     published_at — дата выхода поста
     conversions  — сколько пришло (переходов, регистраций — как считает закупщик)
     revenue_rub  — сколько заработали с размещения
     note         — свободная заметка
   ========================================================================== */
(function (root) {
  "use strict";

  const KEY = "chjs_deals_v1";
  const LIMIT = 200;

  function storage() {
    try {
      return root.localStorage || null;
    } catch (_) {
      // Приватный режим Safari бросает исключение уже на обращении.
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

  function read() {
    const store = storage();
    if (!store) return [];
    try {
      const parsed = JSON.parse(store.getItem(KEY) || "[]");
      return Array.isArray(parsed) ? parsed.filter((item) => item && item.key) : [];
    } catch (_) {
      return [];
    }
  }

  function write(items) {
    const store = storage();
    if (!store) return false;
    try {
      store.setItem(KEY, JSON.stringify(items.slice(0, LIMIT)));
      return true;
    } catch (_) {
      return false;
    }
  }

  /**
   * Считает экономику сделки: окупилась ли закупка.
   * CPM фактический = цена / охват * 1000 — то, что реально заплатили
   * за тысячу просмотров, в отличие от прайса админа.
   */
  function economics(deal) {
    const price = Number(deal.price_rub) || 0;
    const views = Number(deal.views) || 0;
    const revenue = Number(deal.revenue_rub) || 0;
    const conversions = Number(deal.conversions) || 0;

    const cpm = views > 0 ? round((price / views) * 1000, 1) : null;
    const cpc = conversions > 0 ? round(price / conversions, 1) : null;
    const profit = revenue > 0 ? round(revenue - price, 1) : null;
    const roi = profit !== null && price > 0 ? round((profit / price) * 100, 1) : null;
    const cpa = conversions > 0 && revenue > 0 ? round(revenue / conversions, 1) : null;

    let status = "unknown";
    if (profit !== null) {
      status = profit >= 0 ? "profitable" : "loss";
    }

    return { cpm, cpc, profit, roi, status, cpa };
  }

  function add(deal) {
    const key = normalizeKey(deal && (deal.key || deal.username || deal.title));
    if (!key) return null;
    const items = read();
    const record = {
      id: key + ":" + Date.now(),
      key,
      title: String(deal.title || key).slice(0, 120),
      price_rub: round(deal.price_rub, 0),
      views: round(deal.views, 0),
      conversions: round(deal.conversions, 0),
      revenue_rub: round(deal.revenue_rub, 0),
      published_at: deal.published_at || new Date().toISOString().slice(0, 10),
      note: String(deal.note || "").slice(0, 400),
      created_at: new Date().toISOString()
    };
    items.unshift(record);
    write(items);
    return record;
  }

  function update(id, patch) {
    const items = read();
    const index = items.findIndex((item) => item.id === id);
    if (index < 0) return false;
    items[index] = Object.assign({}, items[index], patch, { id: items[index].id, key: items[index].key });
    write(items);
    return true;
  }

  function remove(id) {
    const items = read().filter((item) => item.id !== id);
    write(items);
    return true;
  }

  function clear() {
    write([]);
    return true;
  }

  function forChannel(value) {
    const key = normalizeKey(value);
    return read().filter((item) => item.key === key);
  }

  /** Сводка: сколько вложено, сколько вернулось, средний ROI по сделкам. */
  function summary(items) {
    const list = Array.isArray(items) ? items : read();
    let spent = 0;
    let earned = 0;
    let profitable = 0;
    let measured = 0;
    let views = 0;

    list.forEach((deal) => {
      spent += Number(deal.price_rub) || 0;
      earned += Number(deal.revenue_rub) || 0;
      views += Number(deal.views) || 0;
      const eco = economics(deal);
      if (eco.profit !== null) {
        measured += 1;
        if (eco.profit >= 0) profitable += 1;
      }
    });

    return {
      deals: list.length,
      spent: round(spent, 0),
      earned: round(earned, 0),
      profit: round(earned - spent, 0),
      roi: spent > 0 ? round(((earned - spent) / spent) * 100, 1) : null,
      views: round(views, 0),
      profitable,
      measured,
      win_rate: measured > 0 ? round((profitable / measured) * 100, 0) : null
    };
  }

  /** Повторная закупка: что было в прошлый раз — чтобы не наступить второй раз. */
  function historySummary(value) {
    const deals = forChannel(value);
    if (!deals.length) return null;
    const eco = deals.map(economics);
    const cpmValues = eco.map((item) => item.cpm).filter((value) => value != null);
    return {
      deals: deals.length,
      last: deals[0],
      avg_cpm: cpmValues.length
        ? round(cpmValues.reduce((sum, item) => sum + item, 0) / cpmValues.length, 1)
        : null,
      profitable: eco.filter((item) => item.status === "profitable").length,
      loss: eco.filter((item) => item.status === "loss").length,
      totals: summary(deals)
    };
  }

  root.ChjsDeals = {
    KEY,
    normalizeKey,
    read,
    add,
    update,
    remove,
    clear,
    forChannel,
    economics,
    summary,
    historySummary
  };
})(typeof window !== "undefined" ? window : globalThis);
