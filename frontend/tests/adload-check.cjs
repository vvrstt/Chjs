/**
 * Проверка рекламной нагрузки, CPC-бенчмарка и экспорта в CSV.
 * Запуск: node frontend/tests/adload-check.cjs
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

const payload = {
  input: "@crypto",
  analyzed_at: "2026-12-07T10:00:00Z",
  capabilities: { has_subscribers: true, has_views: true, has_reactions: true, has_er: true, has_reach: true, subscriber_label: "Подписчики", views_label: "Охват постов" },
  entity: { title: "Крипто-сигналы", username: "crypto", type: "channel", type_label: "Канал", subscribers: 100000, link: "https://t.me/crypto" },
  stats: { posts_analyzed: 60, posts_with_views: 60, avg_views: 9000, median_views: 8000, er_percent: 12, cv_percent: 20, views_series: [1, 2, 3] },
  period: {
    requested_days: 90, actual_days: 90, mature_after_days: 7, mature_posts: 40,
    mature_median_views: 12000, truncated_by_limit: false,
    trend: { available: true, direction: "falling", change_percent: -22, label: "Охват падает: −22% за 90 дней" },
    slices: [
      { index: 0, posts: 20, median_views: 8000 },
      { index: 1, posts: 20, median_views: 10000 },
      { index: 2, posts: 20, median_views: 10256 }
    ]
  },
  theme: { code: "crypto", label: "Крипта / трейдинг", confidence: 0.82, matches: 45, total_posts: 60, demand: "очень высокий", cpm: { low: 40, mid: 100, high: 160 } },
  ad: {
    reach_estimate: 4000,
    reach_all_posts: 12000,
    price_from_ads: true,
    price: { low: 1330, mid: 3300, high: 5300, currency: "RUB" },
    cpm: { low: 40, mid: 100, high: 160, unit: "RUB/1000 подписчиков" },
    ctr: { percent: 2, source: "theme", reason: "спрос в нише: очень высокий", clicks: 80, cpc: 41.2 },
    cpc_market: { available: true, cpc: 41.2, benchmark: 165, delta_percent: -75, verdict: "дешевле рынка", tone: "ok", theme_code: "crypto" },
    reach_per_1000_subscribers: 12,
    ad_load: {
      available: true, sample_posts: 60, ad_posts: 21, organic_posts: 39,
      share_percent: 35, level: "high",
      organic_median_views: 12000, ad_median_views: 4000, drop_percent: 66.7,
      expected_views: 4000,
      reasons: [["призыв", 21]],
      summary: "Канал плотно загружен рекламой: аудитория привыкла, но и устаёт. Реклама в 35% постов; рекламный охват ниже обычного на 66.7% (4000 против 12000) — закладывайте это в цену."
    },
    disclaimer: "Ориентир для торга."
  },
  risk: { score: 30, level: "low", label: "Низкий риск", summary: "ок", signals: [], confidence: "high" },
  chat_quality: null, notes: [], warnings: []
};

function boot(data) {
  const dom = new JSDOM(html, {
    url: "https://vvrstt.github.io/Chjs/",
    runScripts: "outside-only",
    pretendToBeVisual: true,
    // jsdom не умеет скачивать файлы: без этой заглушки «скачивание» CSV
    // печатает шумную ошибку навигации, хотя тест проверяет сам обработчик.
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
  window.fetch = (url) => {
    const href = String(url);
    if (href.indexOf("/api/subscription") >= 0) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, subscription: null }) });
    }
    if (href.indexOf("/api/plans") >= 0) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, plans: [] }) });
    }
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, data }) });
  };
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

function submit(window, target) {
  const doc = window.document;
  doc.getElementById("targetInput").value = target;
  doc.getElementById("searchForm").dispatchEvent(new window.Event("submit", { bubbles: true, cancelable: true }));
}

const win = boot(payload);
whenReady(win, () => {
  submit(win, "@crypto");
  setTimeout(() => {
    const doc = win.document;

    // -- блок рекламной нагрузки ---
    check("блок рекламы показан", !doc.getElementById("adLoadBlock").hidden);
    check("доля рекламы в бейдже", /35/.test(doc.getElementById("adLoadLevel").textContent));
    check("уровень «плотно»", /плотно/.test(doc.getElementById("adLoadLevel").textContent));
    check("класс уровня high", doc.getElementById("adLoadLevel").className.indexOf("adload__level--high") >= 0);
    check("ширина полосы 35%", doc.getElementById("adLoadBar").style.width === "35%");
    // В разметке числа приходят с неразрывным пробелом (\u00a0) — сравниваем без него.
    const squeeze = (node) => node.textContent.replace(/[\s\u00a0]/g, "");
    check(
      "охват обычных и рекламных",
      squeeze(doc.getElementById("adLoadOrganic")) === "12тыс." &&
        squeeze(doc.getElementById("adLoadAds")) === "4000"
    );
    check("просадка показана", /−67%/.test(doc.getElementById("adLoadDrop").textContent));
    check("просадка помечена красным", doc.getElementById("adLoadDrop").className.indexOf("--bad") >= 0);
    check("пояснение с цифрами", /закладывайте/.test(doc.getElementById("adLoadText").textContent));

    // -- цена по подписчикам снижена на просадку рекламы ---
    const metrics = [...doc.querySelectorAll(".potential__metric")].map((n) => n.textContent).join(" ");
    check("охват в карточке — рекламный", /4000/.test(metrics.replace(/[\s\u00a0]/g, "")));
    check("цена ниже из-за просадки рекламы", /3\s?300\s?₽/.test(metrics));

    // -- тренд ---
    check("тренд падения показан", /падает/.test(doc.getElementById("periodTrend").textContent));

    // -- CSV ---
    let csvText = null;
    const OrigBlob = win.Blob;
    win.Blob = function (parts) {
      csvText = String(parts[0]);
      return new OrigBlob(parts);
    };
    win.URL.createObjectURL = () => "blob:test";
    win.URL.revokeObjectURL = () => {};
    let clicked = 0;
    const origCreate = doc.createElement.bind(doc);
    const csvBtn = doc.getElementById("csvBtn");
    check("кнопка CSV есть", Boolean(csvBtn));

    // Перехватываем click на ссылке скачивания целиком: jsdom не умеет
    // переходить по blob-ссылке и без этого печатает ошибку навигации.
    doc.createElement = (tag) => {
      const node = origCreate(tag);
      if (tag === "a") {
        node.click = () => {
          clicked += 1;
        };
      }
      return node;
    };
    csvBtn.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));

    setTimeout(() => {
      check("скачивание запущено", clicked === 1);
      check("CSV начинается с BOM", csvText && csvText.charCodeAt(0) === 0xfeff);
      check("CSV: разделитель точка с запятой", /;/.test(csvText || ""));
      check("CSV: заголовок канала", /Крипто-сигналы/.test(csvText || ""));
      check("CSV: доля рекламы", /;35;/.test(csvText || ""));
      check("CSV: охват рекламы", /;4000;/.test(csvText || ""));
      check("CSV: справедливая цена и рыночный CPM", /;100;3300;/.test(csvText || ""));
      check("CSV: тренд", /-22/.test(csvText || ""));
      const lines = (csvText || "").replace(/^\ufeff/, "").split("\r\n");
      check("CSV: две строки — шапка и данные", lines.length === 2);
      check("CSV: 23 колонки", lines[0].split(";").length === 23);
      check("CSV: колонка Факт CPM", /Факт CPM/.test(lines[0]));

      // -- канал без рекламы: блок скрыт ---
      const clean = JSON.parse(JSON.stringify(payload));
      clean.ad.ad_load = { available: false, share_percent: null, expected_views: null };
      delete clean.ad.price_from_ads;
      const win2 = boot(clean);
      whenReady(win2, () => {
        submit(win2, "@crypto");
        setTimeout(() => {
          check("без данных блок рекламы скрыт", win2.document.getElementById("adLoadBlock").hidden);
          console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
          process.exit(failed === 0 ? 0 : 1);
        }, 150);
      });
    }, 120);
  }, 180);
});
