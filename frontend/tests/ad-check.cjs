/**
 * Проверка рекламного блока: тематика, CPM, цена, вердикт, валюта, CTR.
 * Запуск: node frontend/tests/ad-check.cjs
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
  input: "@crypto",
  capabilities: { has_subscribers: true, has_views: true, has_reactions: true, has_er: true, has_reach: true, subscriber_label: "Подписчики", views_label: "Охват постов" },
  entity: { title: "Крипто-сигналы", username: "crypto", type: "channel", type_label: "Канал", subscribers: 100000, verified: false },
  stats: { posts_analyzed: 60, posts_with_views: 60, avg_views: 12000, median_views: 11000, er_percent: 12, cv_percent: 20, views_series: [1, 2, 3, 4] },
  period: { requested_days: 90, actual_days: 90, mature_after_days: 7, mature_posts: 40, mature_median_views: 10000, slices: [
    { index: 0, posts: 20, median_views: 10000 },
    { index: 1, posts: 20, median_views: 10500 },
    { index: 2, posts: 20, median_views: 9800 }
  ], truncated_by_limit: false },
  theme: { code: "crypto", label: "Крипта / трейдинг", confidence: 0.82, matches: 45, total_posts: 60, demand: "очень высокий", cpm: { low: 40, mid: 100, high: 160 } },
  ad: {
    reach_estimate: 10000,
    price: { low: 4000, mid: 10000, high: 16000, currency: "RUB" },
    cpm: { low: 40, mid: 100, high: 160, unit: "RUB/1000 подписчиков" },
    ctr: { percent: 2, source: "theme", reason: "спрос в нише: очень высокий", clicks: 200, cpc: 50 },
    reach_per_1000_subscribers: 10,
    price_per_1000_subscribers: 100,
    disclaimer: "Ориентир для торга, а не приговор: цена зависит от формата, нативности, эксклюзивности и сезона. Просмотры ≠ уникальные люди."
  },
  risk: { score: 25, level: "low", label: "Низкий риск", summary: "ок", signals: [], confidence: "high" },
  chat_quality: null, notes: [], warnings: []
};

const win = boot(payload);
whenReady(win, () => {
  const doc = win.document;
  doc.getElementById("targetInput").value = "@crypto";
  doc.getElementById("searchForm").dispatchEvent(new win.Event("submit", { bubbles: true, cancelable: true }));

  setTimeout(() => {
    check("карточка рекламы показана", !doc.getElementById("potCard").hidden);
    check("тематика видна", doc.getElementById("themeLabel").textContent === "Крипта / трейдинг");
    check("уверенность показана", /82%/.test(doc.getElementById("themeMeta").textContent));
    check("бейдж тематики", doc.getElementById("themeBadge").textContent === "Крипта");
    check("дисклеймер про уникальных людей", /уникальные люди/.test(doc.getElementById("potDisclaimer").textContent));

    const labels = [...doc.querySelectorAll(".potential__metric-label")].map((n) => n.textContent);
    check("показан ожидаемый охват", labels.includes("Ожидаемый охват"));
    check("показан ориентир цены", labels.includes("Ориентир цены"));
    check("показана цена ниши за 1000 подписчиков", labels.includes("Цена ниши (за 1000 подписчиков)"));
    check("показан рекламный рейтинг", labels.includes("Рекламный рейтинг"));

    const ratingText = [...doc.querySelectorAll(".potential__metric")].find((n) => n.textContent.indexOf("Рекламный рейтинг") >= 0);
    check("рейтинг 75/100 (100-25)", Boolean(ratingText) && /75\/100/.test(ratingText.textContent));

    // Вердикт: вводим цену выше рынка
    const price = doc.getElementById("potPrice");
    price.value = "50000";
    price.dispatchEvent(new win.Event("input", { bubbles: true }));
    check("вердикт появился", !doc.getElementById("potVerdict").hidden);
    check("дорого распознано", /Дороже рынка/.test(doc.getElementById("potVerdict").textContent));
    check("переходы посчитаны", /переходов ≈/.test(doc.getElementById("potVerdict").textContent));

    // Дешёвая цена
    price.value = "5000";
    price.dispatchEvent(new win.Event("input", { bubbles: true }));
    check("дешевле рынка распознано", /Дешевле рынка/.test(doc.getElementById("potVerdict").textContent));

    // Цена в рынке
    price.value = "10000";
    price.dispatchEvent(new win.Event("input", { bubbles: true }));
    check("цена в рынке", /в рынке/i.test(doc.getElementById("potVerdict").textContent));

    // Прогноз переходов должен соответствовать серверному CTR (2%).
    check("переходов 200 при CTR 2%", /≈ 200 /.test(doc.getElementById("potVerdict").textContent));

    // Смена валюты
    doc.querySelector('[data-cur="USD"]').dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
    check("доллар активен", doc.querySelector('[data-cur="USD"]').classList.contains("is-active"));
    const usdText = [...doc.querySelectorAll(".potential__metric-value")].map((n) => n.textContent).join(" ");
    check("цена пересчитана в доллары", /\$/.test(usdText));

    // CTR больше не выбирается вручную: пресетов нет, значение приходит с сервера.
    check("пресетов CTR нет в разметке", !doc.querySelector("[data-ctr]"));
    check("подпись CTR объясняет автоматический расчёт", /тематик/i.test(doc.getElementById("potCtrNote").textContent));
    check("CTR темы показан в цифрах", /CTR ниши/.test(
      [...doc.querySelectorAll(".potential__metric-label")].map((n) => n.textContent).join(" ")
    ));

    // Евро из списка валют убран, ₽ и $ остались.
    const currencies = [...doc.querySelectorAll("[data-cur]")].map((n) => n.dataset.cur);
    check("валюты только RUB и USD", currencies.join(",") === "RUB,USD");
    check("евро отсутствует", !/€/.test(doc.getElementById("potCurrency").textContent));

    // CSV: 23 колонки и формулы
    const csvApi = win.ChjsCsv;
    check("csvNum: дробь с запятой", Boolean(csvApi) && csvApi.csvNum(3.5) === "3,5");
    const csvLines = csvApi ? csvApi.buildCsvRow(payload).split("\r\n") : [];
    check("CSV: 23 заголовка", csvLines.length === 2 && csvLines[0].split(";").length === 23);
    check("CSV: формула факт CPM", csvLines.length === 2 && /=IF\(N2>0/.test(csvLines[1]));
    const injected = csvApi
      ? csvApi.buildCsvRow({ ...payload, entity: { ...payload.entity, title: "=1+1" } }).split("\r\n")[1]
      : "";
    check("CSV: инъекция формулы в названии экранирована", injected.startsWith("'=1+1;"));

    // Чат: реклама не показывается
    const chatPayload = { ...payload, ad: null, theme: null, entity: { ...payload.entity, type: "supergroup", type_label: "Супергруппа" },
      capabilities: { has_subscribers: false, has_views: true, has_reactions: true, has_er: false, has_reach: false, subscriber_label: "Участники", views_label: "Просмотры сообщений" } };
    const win2 = boot(chatPayload);
    whenReady(win2, () => {
      win2.document.getElementById("targetInput").value = "@chat";
      win2.document.getElementById("searchForm").dispatchEvent(new win2.Event("submit", { bubbles: true, cancelable: true }));
      setTimeout(() => {
        check("чат: карточка рекламы скрыта", win2.document.getElementById("potCard").hidden);
        console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
        process.exit(failed === 0 ? 0 : 1);
      }, 150);
    });
  }, 150);
});
