/**
 * Проверка журнала закупок: расчёты, добавление, сводка, удаление, переход в анализ.
 * Запуск: node frontend/tests/deals-check.cjs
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

// -- чистая логика модуля (без DOM) -----------------------------------------

const memory = (() => {
  let store = {};
  return {
    getItem: (k) => (k in store ? store[k] : null),
    setItem: (k, v) => {
      store[k] = String(v);
    },
    removeItem: (k) => {
      delete store[k];
    },
    clear: () => {
      store = {};
    }
  };
})();

const sandbox = { localStorage: memory };
sandbox.window = sandbox;
new Function("window", "globalThis", dealsSrc)(sandbox, sandbox);
const Deals = sandbox.ChjsDeals;

check("модуль загружен", Boolean(Deals));
check("ключ хранилища", Deals.KEY === "chjs_deals_v1");

Deals.clear();
const good = Deals.add({ key: "@cryptosignals", title: "Крипто-сигналы", price_rub: 15000, views: 9000, conversions: 120, revenue_rub: 21000 });
const bad = Deals.add({ key: "t.me/lawnews", title: "Право", price_rub: 20000, views: 8000, conversions: 60, revenue_rub: 9000 });

check("две сделки сохранены", Deals.read().length === 2);
check("ключ канала нормализован", good.key === "cryptosignals" && bad.key === "lawnews");

const ecoGood = Deals.economics(good);
check("CPM факт = цена / охват × 1000", ecoGood.cpm === 1666.7);
check("CPC = цена / переходы", ecoGood.cpc === 125);
check("прибыль посчитана", ecoGood.profit === 6000);
check("ROI = прибыль / цена", ecoGood.roi === 40);
check("статус «окупилось»", ecoGood.status === "profitable");

const ecoBad = Deals.economics(bad);
check("убыток распознан", ecoBad.profit === -11000 && ecoBad.status === "loss");
check("ROI отрицательный", ecoBad.roi === -55);

const totals = Deals.summary();
check("сводка: сделок 2", totals.deals === 2);
check("сводка: потрачено 35000", totals.spent === 35000);
check("сводка: вернулось 30000", totals.earned === 30000);
check("сводка: общий ROI −14.3%", totals.roi === -14.3);
check("сводка: win rate 50%", totals.win_rate === 50);

const byKey = Deals.historySummary("@CRYPTOSIGNALS");
check("история по каналу найдена", Boolean(byKey) && byKey.deals === 1);
check("средний CPM по каналу", byKey.avg_cpm === 1666.7);

// Сделка без выручки — статус unknown, а не «убыток».
const unknown = Deals.add({ key: "plain", title: "Plain", price_rub: 5000, views: 4000 });
const ecoUnknown = Deals.economics(unknown);
check("без выручки статус unknown", ecoUnknown.status === "unknown");
check("CPM без выручки считается", ecoUnknown.cpm === 1250);

// Удаление и очистка.
Deals.remove(unknown.id);
check("сделка удалена", Deals.read().length === 2);
Deals.clear();
check("журнал очищен", Deals.read().length === 0);

// Пустой ключ не сохраняется.
check("пустой канал отклонён", Deals.add({ key: "   " }) === null);

// -- UI ---------------------------------------------------------------------

function boot() {
  const dom = new JSDOM(html, { url: "https://vvrstt.github.io/Chjs/#/profile", runScripts: "outside-only", pretendToBeVisual: true });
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

const win = boot();
whenReady(win, () => {
  const doc = win.document;

  check("карточка журнала есть", Boolean(doc.getElementById("dealsCard")));
  check("пустое состояние показано", /Пока пусто/.test(doc.getElementById("dealsList").textContent));
  check("бейдж 0 сделок", doc.getElementById("dealsBadge").textContent.indexOf("0") === 0);
  check("сводка скрыта без сделок", doc.getElementById("dealsSummary").hidden);
  check("кнопка очистки скрыта", doc.getElementById("dealsClearBtn").hidden);
  check("дата по умолчанию заполнена", /^\d{4}-\d{2}-\d{2}$/.test(doc.getElementById("dealDate").value));

  // Бренд: в шапке Mini App Telegram показывает имя бота, а не <title>.
  check("название в заголовке страницы — Ad Ways", /Ad Ways/.test(doc.title));
  check("в интерфейсе нет старого бренда «Chjs»", !/Chjs/i.test(doc.body.textContent));
  check("подпись бренда на месте", /Антинакрутка для Telegram/.test(doc.body.textContent));

  // Пустая форма — понятная ошибка, ничего не сохраняется.
  doc.getElementById("dealForm").dispatchEvent(new win.Event("submit", { bubbles: true, cancelable: true }));
  check("пустой канал отклонён в UI", /Укажите канал/.test(doc.getElementById("dealsNote").textContent));

  // Канал указан, но без цены.
  doc.getElementById("dealChannel").value = "@cryptosignals";
  doc.getElementById("dealForm").dispatchEvent(new win.Event("submit", { bubbles: true, cancelable: true }));
  check("цена обязательна", /сколько заплатили/i.test(doc.getElementById("dealsNote").textContent));

  // Полная сделка.
  doc.getElementById("dealPrice").value = "15000";
  doc.getElementById("dealViews").value = "9000";
  doc.getElementById("dealConversions").value = "120";
  doc.getElementById("dealRevenue").value = "21000";
  doc.getElementById("dealForm").dispatchEvent(new win.Event("submit", { bubbles: true, cancelable: true }));

  const listText = doc.getElementById("dealsList").textContent;
  check("сделка появилась в списке", /cryptosignals/.test(listText));
  check("CPM показан в карточке", /CPM факт 1\s?667|CPM факт 1667/.test(listText.replace(/\u00a0/g, " ")));
  check("статус «окупилось»", /окупилось/.test(listText));
  check("сводка показана", !doc.getElementById("dealsSummary").hidden);
  check("бейдж обновился", /1 сделка/.test(doc.getElementById("dealsBadge").textContent));
  check("форма очищена после сохранения", doc.getElementById("dealChannel").value === "");
  check("сообщение об успехе", /сохранена/i.test(doc.getElementById("dealsNote").textContent));

  // Вторая, убыточная сделка.
  doc.getElementById("dealChannel").value = "https://t.me/lawnews";
  doc.getElementById("dealPrice").value = "20000";
  doc.getElementById("dealViews").value = "8000";
  doc.getElementById("dealRevenue").value = "9000";
  doc.getElementById("dealForm").dispatchEvent(new win.Event("submit", { bubbles: true, cancelable: true }));

  const two = doc.getElementById("dealsList").textContent;
  check("две сделки в списке", doc.querySelectorAll(".deals__item").length === 2);
  check("убыток распознан в UI", /убыток/.test(two));
  check("ROI отрицательный в сводке", /-14,3%|-14.3%/.test(doc.getElementById("dealsRoi").textContent));
  check("кнопка очистки появилась", !doc.getElementById("dealsClearBtn").hidden);
  check("ссылка t.me нормализована", doc.querySelectorAll(".deals__item-title")[0].textContent === "lawnews");

  // Удаление одной сделки.
  const delBtn = doc.querySelector(".deals__link--bad");
  delBtn.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  setTimeout(() => {
    check("после удаления одна сделка", doc.querySelectorAll(".deals__item").length === 1);
    check("сообщение об удалении", /удалена/i.test(doc.getElementById("dealsNote").textContent));

    // Кнопка «Проверить канал» переносит в анализ.
    const goBtn = doc.querySelector(".deals__link");
    goBtn.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
    setTimeout(() => {
      check("перешли на вкладку анализа", !doc.getElementById("viewHome").hidden);
      check("канал подставлен в поле", doc.getElementById("targetInput").value === "cryptosignals");

      // Очистка журнала.
      doc.getElementById("dealsClearBtn").dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
      check("журнал очищен в UI", /Пока пусто/.test(doc.getElementById("dealsList").textContent));
      check("сводка снова скрыта", doc.getElementById("dealsSummary").hidden);

      console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
      process.exit(failed === 0 ? 0 : 1);
    }, 120);
  }, 120);
});
