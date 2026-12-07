/**
 * Тест каркаса: вкладки, нижнее меню, история проверок в localStorage.
 *
 * Запуск: node frontend/tests/nav-check.cjs
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "index.html"), "utf8");
const css = fs.readFileSync(path.join(ROOT, "style.css"), "utf8");

let failed = 0;
function check(name, condition) {
  console.log(`${condition ? "PASS" : "FAIL"}  ${name}`);
  if (!condition) failed += 1;
}

const dom = new JSDOM(html, { url: "https://vvrstt.github.io/Chjs/" });
const doc = dom.window.document;

// --- Разметка вкладок ------------------------------------------------------
for (const id of ["viewHome", "viewCompare", "viewCatalog", "viewProfile"]) {
  check(`#${id} есть в разметке`, Boolean(doc.getElementById(id)));
}
const views = ["viewHome", "viewCompare", "viewCatalog", "viewProfile"].map((id) => doc.getElementById(id));
check("только одна вкладка видима при старте", views.filter((node) => !node.hasAttribute("hidden")).length === 1);
check("стартовая вкладка — главная", !doc.getElementById("viewHome").hasAttribute("hidden"));

for (const navId of ["tabs", "bottomnav"]) {
  const nav = doc.getElementById(navId);
  check(`#${navId} есть в разметке`, Boolean(nav));
  const tabs = nav ? [...nav.querySelectorAll("[data-tab]")].map((b) => b.dataset.tab) : [];
  check(`#${navId} содержит 4 вкладки`, tabs.length === 4);
  check(`#${navId} порядок вкладок`, tabs.join(",") === "home,compare,catalog,profile");
}

// --- Нижнее меню не должно перекрывать контент ----------------------------
check("в CSS есть отступ под нижнее меню", /padding-bottom:\s*calc\([^;]*96px\)/.test(css));
check("нижнее меню закреплено", /\.bottomnav\s*\{[^}]*position:\s*fixed/.test(css));

// --- История, сравнение, профиль ------------------------------------------
for (const id of ["historyBlock", "historyList", "compareForm", "compareList", "profileName", "planCard", "promoForm", "promoInput"]) {
  check(`#${id} есть в разметке`, Boolean(doc.getElementById(id)));
}
check("блок истории скрыт при пустой истории", doc.getElementById("historyBlock").hasAttribute("hidden"));

const scripts = [...doc.querySelectorAll("script[src]")].map((node) => node.getAttribute("src"));
check("history.js подключён до app.js", scripts.indexOf("history.js") >= 0 && scripts.indexOf("history.js") < scripts.indexOf("app.js"));

// --- Модуль истории -------------------------------------------------------
const store = new Map();
const fakeWindow = {
  localStorage: {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k)
  }
};
const historyModule = path.join(ROOT, "history.js");
new Function("window", fs.readFileSync(historyModule, "utf8"))(fakeWindow);
const H = fakeWindow.ChjsHistory;

check("модуль истории загружен", Boolean(H));
check("localStorage доступен", H.available() === true);
check("пустая история — пустой массив", Array.isArray(H.load()) && H.load().length === 0);

const analysis = {
  input: "@durov",
  entity: {
    title: "Pavel Durov",
    username: "durov",
    type: "channel",
    type_label: "Канал",
    link: "https://t.me/durov",
    subscribers: 1234567
  },
  stats: { avg_views: 987654, er_percent: 12.3456 },
  risk: { score: 17, label: "низкий" },
  theme: { label: "IT / технологии" }
};

const entry = H.fromAnalysis(analysis);
check("fromAnalysis возвращает запись", Boolean(entry));
check("ключ нормализован (без @)", entry.key === "durov");
check("подписчики сохранены", entry.subscribers === 1234567);
check("ER округлён до 2 знаков", entry.er_percent === 12.35);
check("риск сохранён", entry.risk_score === 17);
check("тематика сохранена", entry.theme === "IT / технологии");

H.add(entry);
check("запись добавлена", H.load().length === 1);

H.add(H.fromAnalysis({ ...analysis, risk: { score: 5, label: "низкий" } }));
check("повторная проверка не дублирует канал", H.load().length === 1);
check("свежая проверка перезаписала старую", H.load()[0].risk_score === 5);

for (let i = 0; i < 30; i += 1) {
  H.add(H.fromAnalysis({ ...analysis, input: "@chan" + i, entity: { ...analysis.entity, username: "chan" + i, title: "Канал " + i } }));
}
check("история ограничена " + H.LIMIT + " записями", H.load().length === H.LIMIT);

H.remove(H.load()[0].key);
check("удаление работает", H.load().length === H.LIMIT - 1);

H.clear();
check("очистка работает", H.load().length === 0);

// Нормализация ссылок
check("normalizeKey: t.me/username", H.normalizeKey("https://t.me/Telegram") === "telegram");
check("normalizeKey: @username", H.normalizeKey("@Telegram") === "telegram");

console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
process.exit(failed === 0 ? 0 : 1);
