#!/usr/bin/env node
/**
 * Подсказка про имя бота в шапке Mini App.
 *
 * Telegram показывает в шапке имя бота из BotFather, а не <title>
 * страницы. Набор держит поведение подсказки: молчим, когда имя
 * совпало с брендом, и объясняем, когда нет.
 */
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");

const root = path.resolve(__dirname, "..");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const appJs = fs.readFileSync(path.join(root, "app.js"), "utf8");

let passed = 0;
let failed = 0;

function check(name, condition) {
  if (condition) {
    passed += 1;
    console.log("PASS " + name);
  } else {
    failed += 1;
    console.log("FAIL " + name);
  }
}

/**
 * Поднимает страницу с подставным Telegram.WebApp.
 * `botName === undefined` — клиент старое, поле bot_name не приходит.
 */
function boot(botName) {
  const dom = new JSDOM(html, {
    url: "https://example.test/",
    runScripts: "outside-only",
    pretendToBeVisual: true,
  });
  const win = dom.window;

  win.matchMedia =
    win.matchMedia ||
    function () {
      return {
        matches: false,
        addEventListener() {},
        removeEventListener() {},
        addListener() {},
        removeListener() {},
      };
    };

  const initDataUnsafe = { user: { id: 1, first_name: "Тест", username: "tester" } };
  if (botName !== undefined) initDataUnsafe.bot_name = botName;

  win.Telegram = {
    WebApp: {
      initData: "query_id=1&user=%7B%7D&hash=abc",
      initDataUnsafe,
      ready() {},
      expand() {},
      openTelegramLink() {},
      onEvent() {},
      offEvent() {},
      setHeaderColor() {},
      setBackgroundColor() {},
      themeParams: {},
      viewportStableHeight: 800,
      HapticFeedback: { impactOccurred() {}, notificationOccurred() {} },
    },
  };

  win.fetch = function () {
    return Promise.resolve({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ ok: true, plans: [], left: 3, limit: 3 }),
      text: () => Promise.resolve("{}"),
    });
  };

  win.eval(appJs);
  return win.document;
}

/**
 * app.js инициализируется асинхронно: страницу надо поднять, а читать
 * подсказку — после того, как init доработает. Пробный submit/синхронный
 * замер здесь не годятся.
 */
function bootAndSettle(botName) {
  const doc = boot(botName);
  return new Promise((resolve) => {
    setTimeout(() => resolve(doc), 350);
  });
}

const hintOf = (doc) => doc.getElementById("botNameHint");

async function main() {
  console.log("# имя совпало с брендом");
  {
    const hint = hintOf(await bootAndSettle("Ad Ways — аналитика каналов"));
    check("подсказка скрыта", hint.hidden === true);
    check("текста не осталось", hint.textContent === "");
    check("warn-класс не навешен", !hint.classList.contains("brand__botname--warn"));
  }

  console.log("# имя начинается с бренда — тоже молчим");
  {
    const hint = hintOf(await bootAndSettle("Ad Ways"));
    check("«Ad Ways» без хвоста — не расхождение", hint.hidden === true);
  }

  console.log("# «AdWays» без пробела — тот же бренд");
  {
    const hint = hintOf(await bootAndSettle("AdWays"));
    check("слитное написание не считается расхождением", hint.hidden === true);
  }

  console.log("# имя чужое — объясняем причину и что делать");
  {
    const hint = hintOf(await bootAndSettle("Chjs"));
    const text = hint.textContent;
    check("подсказка показана", hint.hidden === false);
    check("видно фактическое имя", /Chjs/.test(text));
    check("сказано, что это имя бота, а не заголовок", /имя бота из BotFather/i.test(text));
    check("подсказан BotFather /setname", /\/setname/.test(text));
    check("подсказано новое имя", /Ad Ways — аналитика каналов/.test(text));
    check("warn-класс навешен", hint.classList.contains("brand__botname--warn"));
    check("текст не выглядит сырым HTML", text.indexOf("<") === -1);
  }

  console.log("# Telegram не отдал имя — не выдумываем расхождение");
  check("без bot_name подсказка скрыта", hintOf(await bootAndSettle(undefined)).hidden === true);

  console.log("# пробельное имя — как отсутствующее");
  check("пробелы подсказку не включают", hintOf(await bootAndSettle("   ")).hidden === true);

  console.log("\nИТОГ: " + passed + " PASS, " + failed + " FAIL");
  process.exit(failed === 0 ? 0 : 1);
}

main();
