/**
 * Регрессионный тест: скрытые элементы не должны показываться.
 *
 * Баг: у .notice/.loading задан display:flex, который перебивал атрибут hidden,
 * из-за чего плашка «Ошибка» и оверлей «Подключаемся к Telegram…» висели всегда.
 *
 * Запуск: node frontend/tests/hidden-check.cjs
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..");
const css = fs.readFileSync(path.join(ROOT, "style.css"), "utf8");

let failed = 0;
function check(name, condition) {
  console.log(`${condition ? "PASS" : "FAIL"}  ${name}`);
  if (!condition) failed += 1;
}

// 1. В CSS есть правило, которое гарантированно скрывает [hidden].
const rule = css.match(/\[hidden\]\s*\{([^}]*)\}/);
check("в style.css есть правило [hidden]", Boolean(rule));
check("[hidden] использует display:none !important", Boolean(rule && /display:\s*none\s*!important/.test(rule[1])));

// 2. Контейнеры, которые прячутся через hidden, не задают display с !important.
for (const selector of [".notice {", ".loading {", ".status-pill {"]) {
  const block = css.match(new RegExp(selector.replace(".", "\\.").replace("{", "\\{") + "([^}]*)\\}"));
  const display = block ? block[1] : "";
  check(`${selector.replace("{", "").trim()} без !important на display`, !/display:[^;]*!important/.test(display));
}

// 3. В разметке стартовые состояния скрыты.
const dom = new JSDOM(fs.readFileSync(path.join(ROOT, "index.html"), "utf8"));
const doc = dom.window.document;
for (const id of ["errorBox", "loading", "result", "audienceCard", "botCard", "notesCard"]) {
  const node = doc.getElementById(id);
  check(`#${id} есть в разметке`, Boolean(node));
  check(`#${id} скрыт при загрузке`, Boolean(node) && node.hasAttribute("hidden"));
}

// 4. Блоки с рекламным калькулятором не должны называться ad*.
//    Фильтры (uBlock, AdGuard) вырезают элементы с классом ad/adbanner и т.п.,
//    из-за чего карточка «Рекламный потенциал» пропадала у части пользователей.
const adClasses = [...doc.querySelectorAll("[class]")].filter((node) =>
  [...node.classList].some((cls) => /^ad([-_]|$)|^ads?[-_]?(banner|box|slot|unit)/i.test(cls))
);
check("нет классов, похожих на рекламные", adClasses.length === 0);
const adIds = [...doc.querySelectorAll("[id]")].filter((node) => /^ad([-_]|$)|^ads?[-_]?(banner|box|slot|unit)/i.test(node.id));
check("нет id, начинающихся с ad", adIds.length === 0);
check("в CSS нет селекторов .ad__", !/\.ad__/.test(css));

console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
process.exit(failed === 0 ? 0 : 1);
