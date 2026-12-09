/**
 * Проверка пакетного анализа: парсинг списка, прогресс, таблица, ошибки, CSV.
 * Запуск: node frontend/tests/batch-check.cjs
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "index.html"), "utf8");
const historySrc = fs.readFileSync(path.join(ROOT, "history.js"), "utf8");
const dealsSrc = fs.readFileSync(path.join(ROOT, "deals.js"), "utf8");
const appSrc = fs.readFileSync(path.join(ROOT, "app.js"), "utf8");

let failed = 0;
function check(name, condition) {
  console.log(`${condition ? "PASS" : "FAIL"}  ${name}`);
  if (!condition) failed += 1;
}

const INIT_DATA =
  "query_id=AAH&user=%7B%22id%22%3A42%2C%22first_name%22%3A%22Test%22%7D&auth_date=1700000000&hash=abc";

function row(title, { views = 10000, price = 20000, share = 10, cpc = 100, risk = 20, trend = 5 } = {}) {
  return {
    input: "@" + title.toLowerCase(),
    ok: true,
    data: {
      input: "@" + title.toLowerCase(),
      title,
      username: title.toLowerCase(),
      type: "channel",
      subscribers: 100000,
      median_views: views,
      price: { low: price * 0.6, mid: price, high: price * 1.4 },
      cpm: { low: 1000, mid: 2000, high: 3000 },
      ad_share_percent: share,
      ad_drop_percent: 30,
      ctr_percent: 2,
      cpc,
      risk_score: risk,
      risk_label: risk >= 60 ? "Высокий" : "Низкий",
      trend_percent: trend,
      theme: "Крипта / трейдинг"
    }
  };
}

const batchPayload = {
  ok: true,
  ok_count: 3,
  failed_count: 2,
  subscription: { plan: "premium", is_premium: true, premium_forever: true, free_limit: 3, used: 0, left: null },
  results: [
    row("Alpha"),
    row("Beta", { views: 25000, price: 40000, share: 40, cpc: 180, risk: 65, trend: -22 }),
    { input: "@broken", ok: false, error: { code: "not_found", message: "Канал не найден." } },
    row("Gamma", { views: 4000, price: 8000, share: 5, risk: 10, trend: 12 }),
    { input: "@flooded", ok: false, error: { code: "flood_wait", message: "Пропущено: Telegram ограничил частоту запросов." } }
  ]
};

function makeWindow({ handler, subscription } = {}) {
  const dom = new JSDOM(html, {
    url: "https://vvrstt.github.io/Chjs/#/compare",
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
  window.fetch = (url, options) => {
    const href = String(url);
    if (href.indexOf("/api/batch") >= 0) {
      return (handler || (() => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(batchPayload) })))(
        options
      );
    }
    if (href.indexOf("/api/subscription") >= 0) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () =>
          Promise.resolve({
            ok: true,
            subscription: subscription || {
              plan: "premium",
              is_premium: true,
              premium_forever: true,
              free_limit: 3,
              used: 0,
              left: null,
              promo_used: null
            }
          })
      });
    }
    if (href.indexOf("/api/plans") >= 0) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, plans: [] }) });
    }
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, data: null }) });
  };
  window.eval(historySrc);
  window.eval(dealsSrc);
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

const win = makeWindow();
whenReady(win, () => {
  const doc = win.document;

  check("блок пачки есть", Boolean(doc.getElementById("batchBlock")));
  check("тело пачки скрыто по умолчанию", doc.getElementById("batchBody").hidden);
  check("aria-expanded=false", doc.getElementById("batchToggle").getAttribute("aria-expanded") === "false");

  // Раскрытие.
  doc.getElementById("batchToggle").dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  check("пачка раскрылась", !doc.getElementById("batchBody").hidden);
  check("aria-expanded=true", doc.getElementById("batchToggle").getAttribute("aria-expanded") === "true");
  check("класс is-open", doc.getElementById("batchBlock").className.indexOf("is-open") >= 0);

  // Парсинг списка: разные разделители и дубликаты.
  const input = doc.getElementById("batchInput");
  input.value = "@alpha, @beta\n@alpha\nhttps://t.me/gamma; t.me/beta";
  input.dispatchEvent(new win.Event("input", { bubbles: true }));
  const countText = doc.getElementById("batchCount").textContent;
  check("уникальных каналов 3", countText.indexOf("3") === 0);
  check("сообщение про дубликаты", /дубликаты убраны/.test(countText));

  // Пустой ввод — ошибка без запроса.
  input.value = "   ";
  input.dispatchEvent(new win.Event("input", { bubbles: true }));
  doc.getElementById("batchRunBtn").dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  check("пустая пачка отклонена", /хотя бы один канал/.test(doc.getElementById("batchNote").textContent));

  // Полный прогон.
  input.value = "@alpha\n@beta\n@broken\n@gamma\n@flooded";
  input.dispatchEvent(new win.Event("input", { bubbles: true }));
  doc.getElementById("batchRunBtn").dispatchEvent(new win.MouseEvent("click", { bubbles: true }));

  setTimeout(() => {
    check("результаты показаны", !doc.getElementById("batchResults").hidden);
    check("итоговая строка", /3 из 5/.test(doc.getElementById("batchSummary").textContent));
    check("прогресс 100%", /100%/.test(doc.getElementById("batchProgressText").textContent));

    const rows = [...doc.querySelectorAll("#batchTable tbody tr")];
    check("5 строк в таблице", rows.length === 5);
    check("шапка из 7 колонок", doc.querySelectorAll("#batchTable thead th").length === 7);

    const okRows = rows.filter((tr) => !tr.classList.contains("is-error"));
    const errRows = rows.filter((tr) => tr.classList.contains("is-error"));
    check("3 успешных, 2 с ошибкой", okRows.length === 3 && errRows.length === 2);
    check("ошибка показывает причину", /Канал не найден/.test(errRows[0].textContent));
    check("flood_wait в ошибке", /ограничил частоту/.test(errRows[1].textContent));

    const alpha = [...okRows[0].querySelectorAll("td")].map((td) => td.textContent);
    check("название канала", alpha[0] === "Alpha");
    check("охват отформатирован", /10\s?тыс/.test(alpha[1].replace(/\u00a0/g, " ")));
    check("цена с рублём", /20\s?000\s?₽/.test(alpha[2].replace(/\u00a0/g, " ")));
    check("доля рекламы", alpha[3] === "10%");
    check("риск с оценкой", alpha[5] === "20/100");

    const beta = [...okRows[1].querySelectorAll("td")];
    check("высокая реклама красная", beta[3].className.indexOf("batch__cell-bad") >= 0);
    check("высокий риск красный", beta[5].className.indexOf("batch__cell-bad") >= 0);
    check("падение тренда красное", beta[6].className.indexOf("batch__cell-bad") >= 0);

    // CSV пачки.
    let csvText = null;
    const OrigBlob = win.Blob;
    win.Blob = function (parts) {
      csvText = String(parts[0]);
      return new OrigBlob(parts);
    };
    const origCreate = doc.createElement.bind(doc);
    doc.createElement = (tag) => {
      const node = origCreate(tag);
      if (tag === "a") node.click = () => {};
      return node;
    };
    doc.getElementById("batchCsvBtn").dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
    check("CSV пачки сформирован", Boolean(csvText));
    check("CSV с BOM", csvText && csvText.charCodeAt(0) === 0xfeff);
    check("CSV содержит Alpha и Gamma", /Alpha/.test(csvText) && /Gamma/.test(csvText));
    check("CSV: реклама и тренд", /;10;/.test(csvText) && /-22/.test(csvText));

    // -- премиум требуется: бесплатный пользователь не может превысить квоту --
    const winFree = makeWindow({
      subscription: {
        plan: "free",
        is_premium: false,
        premium_forever: false,
        free_limit: 3,
        used: 0,
        left: 2,
        promo_used: null
      }
    });
    whenReady(winFree, () => {
      const d2 = winFree.document;
      d2.getElementById("batchToggle").dispatchEvent(new winFree.MouseEvent("click", { bubbles: true }));
      d2.getElementById("batchInput").value = "@a\n@b\n@c";
      d2.getElementById("batchRunBtn").dispatchEvent(new winFree.MouseEvent("click", { bubbles: true }));
      check(
        "бесплатный: предупреждение о квоте",
        /осталось 2, а каналов 3/i.test(d2.getElementById("batchNote").textContent)
      );
      check("бесплатный: запрос не ушёл", d2.getElementById("batchResults").hidden);

      // -- сервер вернул 402 --
      const winLimit = makeWindow({
        handler: () =>
          Promise.resolve({
            ok: false,
            status: 402,
            json: () =>
              Promise.resolve({
                ok: false,
                error: {
                  code: "weekly_limit_reached",
                  message: "Бесплатные 3 анализа в неделю израсходованы.",
                  subscription: { plan: "free", is_premium: false, free_limit: 3, used: 3, left: 0 }
                }
              })
          })
      });
      whenReady(winLimit, () => {
        const d3 = winLimit.document;
        d3.getElementById("batchToggle").dispatchEvent(new winLimit.MouseEvent("click", { bubbles: true }));
        d3.getElementById("batchInput").value = "@a\n@b";
        d3.getElementById("batchRunBtn").dispatchEvent(new winLimit.MouseEvent("click", { bubbles: true }));
        setTimeout(() => {
          check(
            "402 от сервера показан",
            /израсходованы/i.test(d3.getElementById("batchNote").textContent)
          );
          check("кнопка разблокирована после ошибки", d3.getElementById("batchRunBtn").disabled === false);

          // -- сеть упала --
          const winNet = makeWindow({
            handler: () => Promise.reject(new Error("network"))
          });
          whenReady(winNet, () => {
            const d4 = winNet.document;
            d4.getElementById("batchToggle").dispatchEvent(new winNet.MouseEvent("click", { bubbles: true }));
            d4.getElementById("batchInput").value = "@a";
            d4.getElementById("batchRunBtn").dispatchEvent(new winNet.MouseEvent("click", { bubbles: true }));
            setTimeout(() => {
              check("сеть упала — понятная ошибка", /не ответил/i.test(d4.getElementById("batchNote").textContent));

              console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
              process.exit(failed === 0 ? 0 : 1);
            }, 200);
          });
        }, 250);
      });
    });
  }, 250);
});
