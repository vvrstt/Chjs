/**
 * Проверка таблицы сравнения: до 3 каналов, метрики, подсветка лучшего.
 * Запуск: node frontend/tests/compare-check.cjs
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

function makePayload({ username, title, subscribers, reach, er, risk, cpm, price }) {
  return {
    input: "@" + username,
    capabilities: { has_subscribers: true, has_views: true, has_reactions: true, has_er: true, has_reach: true, subscriber_label: "Подписчики", views_label: "Охват постов" },
    entity: { title, username, type: "channel", type_label: "Канал", subscribers },
    stats: { posts_analyzed: 50, posts_with_views: 50, avg_views: reach, median_views: reach, er_percent: er, cv_percent: 20, views_series: [1, 2, 3, 4] },
    period: { requested_days: 90, actual_days: 90, mature_after_days: 7, mature_posts: 40, mature_median_views: reach, slices: [], truncated_by_limit: false },
    theme: { label: "Крипта / трейдинг", confidence: 0.8, matches: 30, total_posts: 50, cpm_multiplier: 2.8, cpm: { low: cpm * 0.65, mid: cpm, high: cpm * 1.35 } },
    ad: { reach_estimate: reach, price: { low: price * 0.65, mid: price, high: price * 1.35 }, cpm: { low: cpm * 0.65, mid: cpm, high: cpm * 1.35 }, reach_per_1000_subscribers: Math.round((reach / subscribers) * 1000), disclaimer: "x" },
    risk: { score: risk, level: "low", label: "Низкий", summary: "ок", signals: [], confidence: "high" },
    chat_quality: null, bot_info: null, notes: [], warnings: []
  };
}

const dom = new JSDOM(html, { url: "https://vvrstt.github.io/Chjs/", runScripts: "outside-only", pretendToBeVisual: true });
const { window } = dom;
window.scrollTo = () => {};
window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
window.CHJS_CONFIG = { API_BASE_URL: "https://api.test" };

const payloads = [
  makePayload({ username: "alpha", title: "Alpha", subscribers: 100000, reach: 10000, er: 10, risk: 20, cpm: 1960, price: 19600 }),
  makePayload({ username: "beta", title: "Beta", subscribers: 50000, reach: 15000, er: 30, risk: 45, cpm: 700, price: 10500 }),
  makePayload({ username: "gamma", title: "Gamma", subscribers: 200000, reach: 5000, er: 2.5, risk: 70, cpm: 320, price: 1600 })
];
let idx = 0;
// Подписка и витрина тарифов подгружаются на старте и иначе съедят ответы
// анализа: отдаём им пустые заглушки, чтобы индекс шёл только по payloads.
window.fetch = (url) => {
  const href = String(url);
  if (href.indexOf("/api/subscription") >= 0) {
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, subscription: null }) });
  }
  if (href.indexOf("/api/plans") >= 0) {
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, plans: [] }) });
  }
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, data: payloads[idx++] }) });
};

window.eval(historySrc);
window.eval(appSrc);

const doc = window.document;

function ready(cb) {
  const probe = new window.Event("submit", { bubbles: true, cancelable: true });
  doc.getElementById("compareForm").dispatchEvent(probe);
  if (probe.defaultPrevented) return cb();
  setTimeout(() => ready(cb), 20);
}

ready(() => {
  // Переходим на вкладку сравнения
  doc.querySelector('#bottomnav [data-tab="compare"]').dispatchEvent(new window.MouseEvent("click", { bubbles: true }));

  const input = doc.getElementById("compareInput");
  const form = doc.getElementById("compareForm");

  function add(name) {
    input.value = "@" + name;
    form.dispatchEvent(new window.Event("submit", { bubbles: true, cancelable: true }));
  }

  add("alpha");
  setTimeout(() => {
    check("один канал добавлен", doc.querySelectorAll(".compare__item").length === 1);
    check("таблица скрыта для одного", doc.getElementById("compareTableWrap").hidden);

    add("beta");
    setTimeout(() => {
      check("два канала добавлены", doc.querySelectorAll(".compare__item").length === 2);
      check("таблица появилась", !doc.getElementById("compareTableWrap").hidden);

      const rows = [...doc.querySelectorAll(".ctable__row")];
      check("8 строк метрик", rows.length === 8);
      const labels = rows.map((r) => r.querySelector(".ctable__label").textContent);
      check("есть тематика", labels.includes("Тематика"));
      check("есть риск", labels.includes("Риск накрутки"));
      check("есть справедливая цена", labels.includes("Справедливая цена"));

      // Лучший охват у Beta (15000)
      const reachRow = rows.find((r) => r.textContent.indexOf("Охват (зрелый)") >= 0);
      const cells = [...reachRow.querySelectorAll(".ctable__cell")];
      check("лучший охват подсвечен у Beta", cells[1].classList.contains("ctable__cell--best"));
      // Лучший риск (наименьший) у Alpha
      const riskRow = rows.find((r) => r.textContent.indexOf("Риск накрутки") >= 0);
      const riskCells = [...riskRow.querySelectorAll(".ctable__cell")];
      check("лучший риск подсвечен у Alpha", riskCells[0].classList.contains("ctable__cell--best"));

      add("gamma");
      setTimeout(() => {
        if (process.env.DEBUG_COMPARE) {
          console.log("items:", doc.querySelectorAll(".compare__item").length,
                      "| err:", doc.getElementById("compareError").hidden,
                      "|", doc.getElementById("compareError").textContent.slice(0, 120));
        }
        check("три канала", doc.querySelectorAll(".compare__item").length === 3);
        check("добавление заблокировано на 3", doc.getElementById("compareAddBtn").disabled);

        add("extra");
        setTimeout(() => {
          check("четвёртый не добавился", doc.querySelectorAll(".compare__item").length === 3);
          check("показана ошибка лимита", !doc.getElementById("compareError").hidden);

          // Удаление освобождает слот
          doc.querySelector(".compare__remove").dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
          setTimeout(() => {
            check("после удаления два канала", doc.querySelectorAll(".compare__item").length === 2);
            check("добавление снова доступно", !doc.getElementById("compareAddBtn").disabled);
            console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
            process.exit(failed === 0 ? 0 : 1);
          }, 80);
        }, 120);
      }, 120);
    }, 120);
  }, 120);
});
