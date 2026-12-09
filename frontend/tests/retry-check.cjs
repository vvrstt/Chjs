/**
 * Проверка ретраев холодного старта Render: сетевые сбои и 502/503/504.
 * Запуск: node frontend/tests/retry-check.cjs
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
  input: "@chan",
  capabilities: { has_subscribers: true, has_views: true, has_reactions: true, has_er: true, has_reach: true, subscriber_label: "Подписчики", views_label: "Охват постов" },
  entity: { title: "Тест", username: "chan", type: "channel", type_label: "Канал", subscribers: 1000 },
  stats: { posts_analyzed: 10, posts_with_views: 10, avg_views: 500, median_views: 500, er_percent: 50, views_series: [1, 2, 3, 4] },
  risk: { score: 5, level: "low", label: "Низкий", summary: "ок", signals: [], confidence: "high" },
  chat_quality: null, bot_info: null, notes: [], warnings: []
};

function makeWindow(responses) {
  const dom = new JSDOM(html, { url: "https://vvrstt.github.io/Chjs/", runScripts: "outside-only", pretendToBeVisual: true });
  const { window } = dom;
  window.scrollTo = () => {};
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  window.CHJS_CONFIG = { API_BASE_URL: "https://api.test" };
  let call = 0;
  window.fetch = (url) => {
    // Фоновые запросы страницы (подписка, тарифы) не считаем: они не
    // относятся к ретраям анализа и раньше сбивали счётчик.
    const href = String(url);
    if (href.indexOf("/api/subscription") >= 0) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, subscription: null }) });
    }
    if (href.indexOf("/api/plans") >= 0) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, plans: [] }) });
    }
    const item = responses[Math.min(call, responses.length - 1)];
    call += 1;
    if (item === "network") return Promise.reject(new TypeError("Failed to fetch"));
    if (typeof item === "number") {
      return Promise.resolve({ ok: false, status: item, json: () => Promise.resolve({ ok: false, error: { code: "x" } }) });
    }
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, data: payload }) });
  };
  window.__calls = () => call;
  window.eval(historySrc);
  window.eval(appSrc);
  return window;
}

function ready(window, cb) {
  const probe = new window.Event("submit", { bubbles: true, cancelable: true });
  window.document.getElementById("searchForm").dispatchEvent(probe);
  if (probe.defaultPrevented) return cb();
  setTimeout(() => ready(window, cb), 20);
}

function submit(window) {
  window.document.getElementById("targetInput").value = "@chan";
  window.document.getElementById("searchForm").dispatchEvent(new window.Event("submit", { bubbles: true, cancelable: true }));
}

// 1. Первый запрос — сетевой сбой, второй успешен.
const w1 = makeWindow(["network", "ok"]);
ready(w1, () => {
  submit(w1);
  setTimeout(() => {
    check("сеть: было 2 попытки", w1.__calls() === 2);
    check("сеть: результат показан", !w1.document.getElementById("result").hidden);
    check("сеть: ошибки нет", w1.document.getElementById("errorBox").hidden);

    // 2. Холодный старт: 503, потом успех.
    const w2 = makeWindow([503, "ok"]);
    ready(w2, () => {
      submit(w2);
      setTimeout(() => {
        check("503: было 2 попытки", w2.__calls() === 2);
        check("503: результат показан", !w2.document.getElementById("result").hidden);

        // 3. Все три попытки — сеть недоступна.
        const w3 = makeWindow(["network"]);
        ready(w3, () => {
          submit(w3);
          setTimeout(() => {
            check("полный обрыв: 3 попытки", w3.__calls() === 3);
            check("полный обрыв: ошибка показана", !w3.document.getElementById("errorBox").hidden);
            check("полный обрыв: текст про Render", /Render/.test(w3.document.getElementById("errorText").textContent));

            // 4. Бизнес-ошибка (404) не ретраится.
            const w4 = makeWindow([404]);
            ready(w4, () => {
              submit(w4);
              setTimeout(() => {
                check("404 без ретраев", w4.__calls() === 1);
                check("404: ошибка показана", !w4.document.getElementById("errorBox").hidden);
                console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
                process.exit(failed === 0 ? 0 : 1);
              }, 400);
            });
          }, 16000);
        });
      }, 7000);
    });
  }, 7000);
});
