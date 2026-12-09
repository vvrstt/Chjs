/**
 * Проверка блока «Динамика охвата»: срезы по 30 дней.
 * Запуск: node frontend/tests/period-check.cjs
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
  window.CHJS_CONFIG = { API_BASE_URL: "https://api.test" };
  window.fetch = () => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, data: payload }) });
  window.eval(historySrc);
  window.eval(appSrc);
  return window;
}

function whenReady(window, callback) {
  const form = window.document.getElementById("searchForm");
  const probe = new window.Event("submit", { bubbles: true, cancelable: true });
  form.dispatchEvent(probe);
  if (probe.defaultPrevented) return callback();
  setTimeout(() => whenReady(window, callback), 20);
}

const payload = {
  input: "@chan",
  capabilities: { has_subscribers: true, has_views: true, has_reactions: true, has_er: true, has_reach: true, subscriber_label: "Подписчики", views_label: "Охват постов" },
  entity: { title: "Тест", username: "chan", type: "channel", type_label: "Канал", subscribers: 50000 },
  stats: { posts_analyzed: 60, posts_with_views: 60, avg_views: 12000, median_views: 11000, er_percent: 24, views_series: [1, 2, 3, 4] },
  period: {
    requested_days: 90,
    actual_days: 90,
    mature_after_days: 7,
    mature_posts: 42,
    mature_median_views: 11000,
    mature_avg_views: 11500,
    truncated_by_limit: false,
    trend: {
      available: true,
      direction: "falling",
      change_percent: -33.3,
      newest_median: 9000,
      oldest_median: 13500,
      slices_compared: 3,
      label: "Охват падает: −33.3% за 90 дней"
    },
    slices: [
      { index: 0, posts: 12, median_views: 9000, avg_views: 9500 },
      { index: 1, posts: 25, median_views: 14000, avg_views: 14500 },
      { index: 2, posts: 23, median_views: 13500, avg_views: 13800 }
    ]
  },
  risk: { score: 20, level: "low", label: "Низкий риск", summary: "ок", signals: [], confidence: "high" },
  chat_quality: null, bot_info: null, notes: [], warnings: []
};

const win = boot(payload);
whenReady(win, () => {
  const doc = win.document;
  doc.getElementById("targetInput").value = "@chan";
  doc.getElementById("searchForm").dispatchEvent(new win.Event("submit", { bubbles: true, cancelable: true }));

  setTimeout(() => {
    check("карточка периода показана", !doc.getElementById("periodCard").hidden);
    const slices = doc.querySelectorAll(".slice");
    check("три среза", slices.length === 3);
    const labels = [...doc.querySelectorAll(".slice__label")].map((n) => n.textContent);
    check("подписи срезов", labels[0] === "Последние 30 дн" && labels[2] === "60–90 дн назад");
    const values = [...doc.querySelectorAll(".slice__value")].map((n) => n.textContent.replace(/\u00a0/g, " "));
    check("значения срезов", values[0] === "9 000" && values[1] === "14 тыс.");
    check("подпись про зрелые посты", /42 зрелым постам/.test(doc.getElementById("periodNote").textContent));
    check("метаданные периода", doc.getElementById("periodMeta").textContent.indexOf("90 дн") >= 0);

    // Тренд охвата: 9000 в свежем срезе против 13500 в старом — падение.
    const trend = doc.getElementById("periodTrend");
    check("тренд показан", !trend.hidden);
    check("тренд: падение распознано", /падает/.test(trend.textContent));
    check("тренд: класс falling", trend.className.indexOf("period__trend--falling") >= 0);

    // Без тренда в ответе — карточка периода остаётся, но строка тренда скрыта.
    const noTrend = JSON.parse(JSON.stringify(payload));
    delete noTrend.period.trend;

    // Без тренда — строка тренда скрыта.
    const winTrend = boot(noTrend);
    whenReady(winTrend, () => {
      winTrend.document.getElementById("targetInput").value = "@chan";
      winTrend.document.getElementById("searchForm").dispatchEvent(new winTrend.Event("submit", { bubbles: true, cancelable: true }));
      setTimeout(() => {
        check("без тренда строка скрыта", winTrend.document.getElementById("periodTrend").hidden);
      }, 120);
    });

    // Нет периода — карточка скрыта (старый бэкенд)
    const legacy = JSON.parse(JSON.stringify(payload));
    delete legacy.period;
    const win2 = boot(legacy);
    whenReady(win2, () => {
      win2.document.getElementById("targetInput").value = "@chan";
      win2.document.getElementById("searchForm").dispatchEvent(new win2.Event("submit", { bubbles: true, cancelable: true }));
      setTimeout(() => {
        check("без period карточка скрыта", win2.document.getElementById("periodCard").hidden);
        console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
        process.exit(failed === 0 ? 0 : 1);
      }, 120);
    });
  }, 150);
});
