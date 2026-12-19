#!/usr/bin/env node
/**
 * Ручной переключатель темы в шапке: цикл auto → light → dark → auto
 * и сохранение выбора в localStorage.chjs_theme.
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

function boot() {
  const dom = new JSDOM(html, {
    url: "https://example.test/",
    runScripts: "outside-only",
    pretendToBeVisual: true,
  });
  const win = dom.window;
  win.localStorage.clear();
  win.matchMedia = () => ({
    matches: false,
    addEventListener() {},
    removeEventListener() {},
  });
  win.Telegram = {
    WebApp: {
      initData: "",
      initDataUnsafe: {},
      ready() {},
      expand() {},
      onEvent() {},
      offEvent() {},
      themeParams: {},
    },
  };
  win.fetch = () =>
    Promise.resolve({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ ok: true }),
    });
  win.eval(appJs);
  return win;
}

async function main() {
  const win = boot();
  await new Promise((resolve) => setTimeout(resolve, 100));
  const doc = win.document;
  const toggle = doc.getElementById("themeToggle");

  check("кнопка переключения темы есть", Boolean(toggle));
  check("стартовая тема light", doc.documentElement.dataset.theme === "light");

  toggle.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  check("auto → light", win.localStorage.getItem("chjs_theme") === "light");
  check("тема light применена", doc.documentElement.dataset.theme === "light");

  toggle.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  check("light → dark", win.localStorage.getItem("chjs_theme") === "dark");
  check("тема dark применена", doc.documentElement.dataset.theme === "dark");

  toggle.dispatchEvent(new win.MouseEvent("click", { bubbles: true }));
  check("dark → auto", win.localStorage.getItem("chjs_theme") === "auto");
  check("auto разрешился в light", doc.documentElement.dataset.theme === "light");

  console.log("\nИТОГ: " + passed + " PASS, " + failed + " FAIL");
  process.exit(failed === 0 ? 0 : 1);
}

main();
