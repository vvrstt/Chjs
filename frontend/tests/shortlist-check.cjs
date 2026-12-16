/**
 * Проверка шорт-листа: добавление с карточки, дедупликация с сохранением
 * статуса, статусы и фильтры.
 * Запуск: node frontend/tests/shortlist-check.cjs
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

const INIT_DATA =
  "query_id=AAH&user=%7B%22id%22%3A42%2C%22first_name%22%3A%22Test%22%7D&auth_date=1700000000&hash=abc";

function makePayload(username, title, { reach = 10000, price = 20000, risk = 20 } = {}) {
  return {
    input: "@" + username,
    capabilities: { has_subscribers: true, has_views: true, has_reactions: true, has_er: true, has_reach: true, subscriber_label: "Подписчики", views_label: "Охват постов" },
    entity: { title, username, type: "channel", type_label: "Канал", subscribers: 100000 },
    stats: { posts_analyzed: 50, avg_views: reach, median_views: reach, er_percent: 10, cv_percent: 20, views_series: [1, 2, 3, 4] },
    period: { requested_days: 90, actual_days: 90, mature_after_days: 7, mature_posts: 40, mature_median_views: reach, slices: [], truncated_by_limit: false },
    theme: { label: "Крипта / трейдинг", confidence: 0.8, matches: 30, total_posts: 50, cpm: { low: 1000, mid: 2000, high: 3000 } },
    ad: { reach_estimate: reach, price: { low: price * 0.65, mid: price, high: price * 1.35 }, cpm: { low: 1000, mid: 2000, high: 3000 }, reach_per_1000_subscribers: 100, disclaimer: "x" },
    risk: { score: risk, level: risk >= 60 ? "high" : risk >= 30 ? "medium" : "low", label: "Оценка", summary: "ок", signals: [], confidence: "high" },
    chat_quality: null, notes: [], warnings: []
  };
}

const dom = new JSDOM(html, {
  url: "https://vvrstt.github.io/Chjs/",
  runScripts: "outside-only",
  pretendToBeVisual: true,
  beforeParse(window) {
    window.URL.createObjectURL = () => "blob:test";
    window.URL.revokeObjectURL = () => {};
  }
});
const { window } = dom;
window.scrollTo = () => {};
window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
window.CHJS_CONFIG = { API_BASE_URL: "https://api.test" };
window.localStorage.clear();
window.Telegram = {
  WebApp: {
    initData: INIT_DATA,
    initDataUnsafe: { user: { id: 42, first_name: "Test" } },
    ready() {},
    expand() {},
    close() {},
    colorScheme: "light",
    themeParams: {},
    onEvent() {},
    offEvent() {},
    HapticFeedback: null,
    enableClosingConfirmation() {},
    setHeaderColor() {},
    setBackgroundColor() {},
    isVersionAtLeast() {
      return true;
    }
  }
};

let alphaReach = 10000;
window.fetch = (url, options) => {
  const href = String(url);
  if (href.indexOf("/api/subscription") >= 0) {
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, subscription: null }) });
  }
  if (href.indexOf("/api/plans") >= 0) {
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, plans: [] }) });
  }
  if (href.indexOf("/api/analyze") >= 0) {
    const body = JSON.parse(options.body);
    const target = String(body.url || "").toLowerCase();
    const data = target.indexOf("beta") >= 0
      ? makePayload("beta", "Beta", { reach: 25000, price: 40000, risk: 65 })
      : makePayload("alpha", "Alpha", { reach: alphaReach, price: 20000, risk: 20 });
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, data }) });
  }
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, data: null }) });
};

window.eval(historySrc);
window.eval(appSrc);

const doc = window.document;
const form = doc.getElementById("searchForm");
const input = doc.getElementById("targetInput");

function ready(cb) {
  const probe = new window.Event("submit", { bubbles: true, cancelable: true });
  form.dispatchEvent(probe);
  if (probe.defaultPrevented) return cb();
  setTimeout(() => ready(cb), 20);
}

function stored() {
  try {
    return JSON.parse(window.localStorage.getItem("chjs_shortlist_v1") || "[]");
  } catch (_) {
    return [];
  }
}

function analyze(username, cb) {
  input.value = "@" + username;
  form.dispatchEvent(new window.Event("submit", { bubbles: true, cancelable: true }));
  setTimeout(cb, 150);
}

function openCompare() {
  doc.querySelector('#bottomnav [data-tab="compare"]').dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
}

ready(() => {
  check("вкладка compare содержит блок шорт-листа", Boolean(doc.getElementById("shortlistBlock")));
  check("шорт-лист скрыт по умолчанию", doc.getElementById("shortlistBody").hidden);

  analyze("alpha", () => {
    check("результат отрисован", !doc.getElementById("result").hidden);
    const addBtn = doc.getElementById("shortlistBtn");
    check("кнопка добавления активна", addBtn.disabled === false && addBtn.textContent === "В список");
    addBtn.dispatchEvent(new window.MouseEvent("click", { bubbles: true }));

    const list = stored();
    check("запись добавлена в localStorage", list.length === 1 && list[0].key === "alpha");
    check("поля записи заполнены", list[0].title === "Alpha" && list[0].reach === 10000 && list[0].price_mid === 20000 && list[0].risk_score === 20);
    check("стартовый статус checked", list[0].status === "checked");
    check("подпись кнопки изменилась", addBtn.textContent === "В списке ✓");

    openCompare();
    doc.getElementById("shortlistToggle").dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
    check("список отрисован", doc.querySelectorAll("#shortlistList li").length === 1);

    const select = doc.querySelector("#shortlistList select");
    check("в строке есть выбор статуса", Boolean(select));
    select.value = "bought";
    select.dispatchEvent(new window.Event("change", { bubbles: true }));
    check("статус сохранён в bought", stored()[0].status === "bought");

    // Повторное добавление того же канала: свежие данные, старый статус.
    alphaReach = 12000;
    doc.querySelector('#bottomnav [data-tab="home"]').dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
    analyze("alpha", () => {
      doc.getElementById("shortlistBtn").dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
      const afterDedup = stored();
      check("дубликат не добавился", afterDedup.length === 1);
      check("статус сохранён при перезаписи", afterDedup[0].status === "bought");
      check("данные обновлены", afterDedup[0].reach === 12000);

      analyze("beta", () => {
        doc.getElementById("shortlistBtn").dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
        check("второй канал добавлен", stored().length === 2);

        openCompare();
        // Блок уже мог быть открыт; renderShortlist вызывается при переключении вкладки.
        check("обе записи в списке", doc.querySelectorAll("#shortlistList li").length === 2);

        const boughtFilter = doc.querySelector('#shortlistFilters [data-filter="bought"]');
        boughtFilter.dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
        const boughtRows = [...doc.querySelectorAll("#shortlistList li")];
        check("фильтр «Куплен» оставляет одну запись", boughtRows.length === 1 && /Alpha/.test(boughtRows[0].textContent));
        check(
          "активный фильтр подсвечен",
          doc.querySelector('#shortlistFilters [data-filter="bought"]').classList.contains("is-active")
        );

        doc.querySelector('#shortlistFilters [data-filter="rejected"]').dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
        check("фильтр «Отказ» пуст", doc.querySelectorAll("#shortlistList li").length === 0);
        check("пустое состояние показано", !doc.getElementById("shortlistEmpty").hidden);

        doc.querySelector('#shortlistFilters [data-filter="all"]').dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
        check("фильтр «Все» показывает обе записи", doc.querySelectorAll("#shortlistList li").length === 2);

        console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
        process.exit(failed === 0 ? 0 : 1);
      });
    });
  });
});
