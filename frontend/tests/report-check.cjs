/**
 * Проверка гостевого отчёта: при ?report=<payload>.<sig> страница входит
 * в reportMode (скрывает хром), декодирует zlib+base64url и рисует заголовок,
 * не обращаясь к бэкенду.
 * Запуск: node frontend/tests/report-check.cjs
 *
 * payload сгенерирован так:
 *   python -c "import zlib,base64;print(base64.urlsafe_b64encode(zlib.compress(b'{\"title\":\"Test\",\"risk_score\":12}')).rstrip(b'=').decode())"
 *   -> eJyrVirJLMlJVbJSCkktLlHSUSrKLM6OL07OL0pVsjI0qgUAsxkKvg
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "index.html"), "utf8");
const historySrc = fs.readFileSync(path.join(ROOT, "history.js"), "utf8");
const appSrc = fs.readFileSync(path.join(ROOT, "app.js"), "utf8");

const PAYLOAD = "eJyrVirJLMlJVbJSCkktLlHSUSrKLM6OL07OL0pVsjI0qgUAsxkKvg";
const SIG = "deadbeefdeadbeefdeadbeefdeadbeef";

let failed = 0;
function check(name, condition) {
  console.log(`${condition ? "PASS" : "FAIL"}  ${name}`);
  if (!condition) failed += 1;
}

const dom = new JSDOM(html, {
  url: "https://vvrstt.github.io/Chjs/?report=" + PAYLOAD + "." + SIG,
  runScripts: "outside-only",
  pretendToBeVisual: true,
  beforeParse(window) {
    window.Response = globalThis.Response;
    window.DecompressionStream = globalThis.DecompressionStream;
    window.CHJS_CONFIG = { API_BASE_URL: "https://api.test" };
  }
});
const { window } = dom;
window.scrollTo = () => {};
window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
window.localStorage.clear();

let fetchCalls = 0;
let verifyUrl = "";
window.fetch = (url) => {
  fetchCalls += 1;
  verifyUrl = String(url);
  return Promise.resolve({
    ok: true,
    status: 200,
    json: async () => ({ ok: true })
  });
};

window.eval(historySrc);
window.eval(appSrc);

const doc = window.document;

setTimeout(() => {
  check("вкладки скрыты", doc.getElementById("tabs").hidden === true);
  check("нижнее меню скрыто", doc.getElementById("bottomnav").hidden === true);
  check("поиск скрыт", doc.getElementById("searchForm").closest(".search-card").hidden === true);
  check("пустое состояние скрыто", doc.getElementById("emptyState").hidden === true);
  check("результат показан", doc.getElementById("result").hidden === false);
  check("заголовок канала отрисован", doc.getElementById("heroTitle").textContent === "Test");
  check("ошибка не показана", doc.getElementById("errorBox").hidden === true);
  check(
    "подпись проверена на сервере",
    fetchCalls === 1 &&
      verifyUrl ===
        "https://api.test/api/report/verify?payload=" + encodeURIComponent(PAYLOAD) + "&sig=" + encodeURIComponent(SIG)
  );
  check("бейдж проверки показан", /Проверено сервером/.test(doc.getElementById("heroBadges").textContent));

  console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
  process.exit(failed === 0 ? 0 : 1);
}, 200);
