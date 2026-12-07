/**
 * Проверка семантики «чаты ≠ каналы»: фронтенд должен уважать capabilities.
 * Бэкенд отдаёт флаги; если флагов нет (старый ответ) — включается фолбэк.
 *
 * Запуск: node frontend/tests/caps-check.cjs
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "index.html"), "utf8");
const historySrc = fs.readFileSync(path.join(ROOT, "history.js"), "utf8");
const appSrc = fs.readFileSync(path.join(ROOT, "app.js"), "utf8");

let failed = 0;
function check(name, condition) {
  console.log(`${condition ? "PASS" : "FAIL"}  ${name}`);
  if (!condition) failed += 1;
}

function boot(payload) {
  const dom = new JSDOM(html, { url: "https://vvrstt.github.io/Chjs/", runScripts: "outside-only", pretendToBeVisual: true });
  const { window } = dom;
  window.scrollTo = () => {};
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  window.fetch = () =>
    Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, data: payload }) });
  // Без config.js apiBase = null и analyze() упал бы до fetch — подставляем адрес.
  window.CHJS_CONFIG = { API_BASE_URL: "https://api.test" };
  window.eval(historySrc);
  window.eval(appSrc);
  return window;
}

function analyze(window, target) {
  const doc = window.document;
  doc.getElementById("targetInput").value = target;
  doc.getElementById("searchForm").dispatchEvent(new window.Event("submit", { bubbles: true, cancelable: true }));
}

/**
 * jsdom с runScripts:"outside-only" держит readyState="loading" до следующего
 * тика, поэтому boot() навешивается на DOMContentLoaded. Ждём, пока форма
 * начнёт обрабатывать submit, и только потом работаем с ней.
 */
function whenReady(window, callback) {
  const started = Date.now();
  const tick = () => {
    const form = window.document.getElementById("searchForm");
    const probe = new window.Event("submit", { bubbles: true, cancelable: true });
    form.dispatchEvent(probe);
    if (probe.defaultPrevented) {
      callback();
      return;
    }
    if (Date.now() - started > 3000) {
      throw new Error("boot() так и не выполнился");
    }
    setTimeout(tick, 20);
  };
  setTimeout(tick, 0);
}

const baseStats = { posts_analyzed: 40, posts_with_views: 40, avg_views: 800, median_views: 750, views_series: [1, 2, 3, 4] };
const baseRisk = { score: 10, level: "low", label: "Низкий риск", summary: "ок", signals: [], confidence: "medium" };

const chatPayload = {
  input: "t.me/chat",
  capabilities: {
    has_subscribers: false, has_views: true, has_reactions: true, has_er: false, has_reach: false,
    subscriber_label: "Участники", views_label: "Просмотры сообщений"
  },
  entity: { title: "Тестовый чат", username: "chat", type: "supergroup", type_label: "Супергруппа", participants: 5000, subscribers: null },
  stats: { ...baseStats, er_percent: null },
  risk: baseRisk,
  chat_quality: { available: true, participants_sampled: 100, no_photo_percent: 10, no_photo_count: 10,
    no_username_percent: 10, no_username_count: 10, deleted_percent: 1, deleted_count: 1,
    bots_percent: 1, bots_count: 1, author_diversity_percent: 40, distinct_authors: 40 },
  bot_info: null, notes: [], warnings: []
};

const channelPayload = {
  input: "@chan",
  capabilities: {
    has_subscribers: true, has_views: true, has_reactions: true, has_er: true, has_reach: true,
    subscriber_label: "Подписчики", views_label: "Охват постов"
  },
  entity: { title: "Тестовый канал", username: "chan", type: "channel", type_label: "Канал", subscribers: 50000, participants: null },
  stats: { ...baseStats, avg_views: 12000, median_views: 11000, er_percent: 24 },
  risk: baseRisk,
  chat_quality: null, bot_info: null, notes: [], warnings: []
};

const win = boot(chatPayload);
whenReady(win, () => {
  analyze(win, "https://t.me/chat");

  setTimeout(() => {
    const doc = win.document;
    const chatLabels = [...doc.querySelectorAll(".metric__label")].map((n) => n.textContent);
    check("чат: метрики отрисованы", chatLabels.length > 0);
    check("чат: ER не показывается", !chatLabels.includes("ER"));
    check("чат: подпись «Участники»", chatLabels.includes("Участники"));
    check("чат: «Просмотры сообщений», а не «охват»", chatLabels.includes("Просмотры сообщений"));
    check("чат: нет подписи «Подписчики»", !chatLabels.includes("Подписчики"));
    const badges = [...doc.querySelectorAll("#heroBadges .badge")].map((n) => n.textContent);
    check("чат: бейдж «Без ER»", badges.includes("Без ER"));
    check("чат: попал в историю", doc.getElementById("historyList").children.length === 1);

    const win2 = boot(channelPayload);
    whenReady(win2, () => {
      analyze(win2, "@chan");
      setTimeout(() => {
        const doc2 = win2.document;
        const chLabels = [...doc2.querySelectorAll(".metric__label")].map((n) => n.textContent);
        check("канал: ER показывается", chLabels.includes("ER"));
        check("канал: подпись «Подписчики»", chLabels.includes("Подписчики"));
        check("канал: «Средний охват»", chLabels.includes("Средний охват"));
        const badges2 = [...doc2.querySelectorAll("#heroBadges .badge")].map((n) => n.textContent);
        check("канал: нет бейджа «Без ER»", !badges2.includes("Без ER"));

        const legacy = { ...channelPayload };
        delete legacy.capabilities;
        const win3 = boot(legacy);
        whenReady(win3, () => {
          analyze(win3, "@chan");
          setTimeout(() => {
            const labels3 = [...win3.document.querySelectorAll(".metric__label")].map((n) => n.textContent);
            check("старый ответ: фолбэк не ломает ER", labels3.includes("ER"));

            const legacyChat = { ...chatPayload, stats: { ...baseStats, er_percent: 3 } };
            delete legacyChat.capabilities;
            const win4 = boot(legacyChat);
            whenReady(win4, () => {
              analyze(win4, "https://t.me/chat");
              setTimeout(() => {
                const labels4 = [...win4.document.querySelectorAll(".metric__label")].map((n) => n.textContent);
                check("старый ответ: чат без ER даже если бэкенд его прислал", !labels4.includes("ER"));
                console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
                process.exit(failed === 0 ? 0 : 1);
              }, 120);
            });
          }, 120);
        });
      }, 120);
    });
  }, 120);
});
