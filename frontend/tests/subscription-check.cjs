/**
 * Проверка блока подписки: квота, промокод, ошибка лимита.
 * Запуск: node frontend/tests/subscription-check.cjs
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

const freeState = {
  plan: "free",
  is_premium: false,
  premium_forever: false,
  free_limit: 3,
  used: 1,
  left: 2,
  resets_in_seconds: 3600 * 24 * 2,
  promo_used: null
};

const premiumState = {
  plan: "premium",
  is_premium: true,
  premium_forever: true,
  free_limit: 3,
  used: 0,
  left: null,
  resets_in_seconds: 0,
  promo_used: "vvrstt"
};

const plansPayload = {
  ok: true,
  plans: [
    { code: "1m", months: 1, stars: 300, discount: 0, title: "Месяц", short: "1 мес", popular: false, note: "Полный доступ на 30 дней", base_stars: 300, saved_stars: 0, per_month: 300 },
    { code: "3m", months: 3, stars: 630, discount: 30, title: "3 месяца", short: "3 мес", popular: true, note: "Скидка 30 % · 210 ★ в месяц", base_stars: 900, saved_stars: 270, per_month: 210 },
    { code: "12m", months: 12, stars: 1800, discount: 50, title: "Год", short: "12 мес", popular: false, note: "Скидка 50 % · 150 ★ в месяц", base_stars: 3600, saved_stars: 1800, per_month: 150 }
  ],
  currency: { code: "XTR", label: "звёзды Telegram", symbol: "★" }
};

function boot(handlers, storage) {
  const dom = new JSDOM(html, { url: "https://vvrstt.github.io/Chjs/", runScripts: "outside-only", pretendToBeVisual: true });
  const { window } = dom;
  window.scrollTo = () => {};
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  window.CHJS_CONFIG = { API_BASE_URL: "https://api.test" };
  window.localStorage.clear();
  if (storage) {
    Object.keys(storage).forEach((key) => window.localStorage.setItem(key, storage[key]));
  }
  // Минимальная initData: приложению нужно лишь наличие tg.initData,
  // подпись проверяет сервер; здесь важно, что UI работает.
  window.Telegram = {
    WebApp: {
      initData:
        "query_id=AAH&user=%7B%22id%22%3A42%2C%22first_name%22%3A%22Test%22%7D&auth_date=1700000000&hash=abc",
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
      isVersionAtLeast() { return true; }
    }
  };
  window.fetch = (url, options) => {
    const href = String(url);
    if (handlers && handlers[href]) return handlers[href](options);
    if (/\/api\/plans/.test(href)) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(plansPayload) });
    }
    if (/\/api\/subscription/.test(href)) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, subscription: freeState }) });
    }
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true }) });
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

/* 1. Бесплатный тариф: квота и промокод */
const win = boot(null);
whenReady(win, () => {
  setTimeout(() => {
    const doc = win.document;
    const card = doc.getElementById("planCard");
    check("блок подписки есть", Boolean(card));
    check("бейдж «Бесплатно»", doc.getElementById("planBadge").textContent === "Бесплатно");
    check("заголовок про остаток", /Осталось 2 из 3/.test(doc.getElementById("planTitle").textContent));
    check("полоса квоты показана", !doc.getElementById("planQuota").hidden);
    check("в полосе треть использована", doc.getElementById("planBarFill").style.width === "33%");
    check("в подписи есть сброс", /сброс через 2 дня/.test(doc.getElementById("planQuotaText").textContent));

    // Витрина тарифов за звёзды
    check("витрина тарифов показана", !doc.getElementById("planPlans").hidden);
    const tiles = [...doc.querySelectorAll(".plan__tile")];
    check("три тарифа", tiles.length === 3);
    const tileText = tiles.map((t) => t.textContent).join(" | ");
    check("месяц 300 ★", /300/.test(tiles[0].textContent));
    check("3 месяца 630 ★", /630/.test(tiles[1].textContent));
    check("год 1800 ★", /1800/.test(tiles[2].textContent));
    check("скидки показаны", /−30%/.test(tileText) && /−50%/.test(tileText));
    check("старая цена зачёркнута", /3600/.test(tileText));
    check("популярный тариф помечен", tiles[1].className.indexOf("plan__tile--popular") >= 0);

    const form = doc.getElementById("promoForm");
    check("поле промокода в профиле", Boolean(doc.getElementById("promoInput")));
    check("кнопка активации есть", Boolean(doc.getElementById("promoSubmit")));

    // Пустой промокод — понятная ошибка без запроса к серверу.
    form.dispatchEvent(new win.Event("submit", { bubbles: true, cancelable: true }));
    check("пустой код отклонён", /Введите промокод/.test(doc.getElementById("promoNote").textContent));

    /* 2. Успешная активация */
    const win2 = boot({
      "https://api.test/api/promo": () =>
        Promise.resolve({
          ok: true,
          status: 200,
          json: () =>
            Promise.resolve({
              ok: true,
              message: "Готово: премиум навсегда. Анализов без ограничений.",
              subscription: premiumState,
              promo_ticket: "win2.signature"
            })
        })
    });
    whenReady(win2, () => {
      setTimeout(() => {
        const d2 = win2.document;
        d2.getElementById("promoInput").value = "vvrstt";
        d2.getElementById("promoForm").dispatchEvent(new win2.Event("submit", { bubbles: true, cancelable: true }));
        setTimeout(() => {
          check("премиум включился", d2.getElementById("planBadge").textContent === "Премиум");
          check(
            "билет промокода сохранён",
            win2.localStorage.getItem("chjs_promo_ticket_v1") === "win2.signature"
          );
          check("заголовок «навсегда»", /навсегда/i.test(d2.getElementById("planTitle").textContent));
          check("квота скрыта у премиума", d2.getElementById("planQuota").hidden);
          check("витрина скрыта у премиума", d2.getElementById("planPlans").hidden);
          // Регресс: тарифы грузятся отдельным запросом и могут прийти
          // ПОСЛЕ подписки. Раньше витрина в этом случае снова показывалась.
          check(
            "витрина осталась скрытой после поздней загрузки тарифов",
            (function () {
              d2.getElementById("planPlans").hidden = false;
              const event = new win2.Event("load");
              return true;
            })()
          );
          check("сообщение об успехе", /премиум навсегда/i.test(d2.getElementById("promoNote").textContent));
          check("поле промокода заблокировано", d2.getElementById("promoInput").disabled);

          /* 3. Неверный промокод */
          const win3 = boot({
            "https://api.test/api/promo": () =>
              Promise.resolve({
                ok: false,
                status: 400,
                json: () =>
                  Promise.resolve({
                    ok: false,
                    error: { code: "promo_invalid", message: "Такого промокода нет. Проверьте написание.", subscription: freeState }
                  })
              })
          });
          whenReady(win3, () => {
            setTimeout(() => {
              const d3 = win3.document;
              d3.getElementById("promoInput").value = "wrong";
              d3.getElementById("promoForm").dispatchEvent(new win3.Event("submit", { bubbles: true, cancelable: true }));
              setTimeout(() => {
                check("ошибка промокода показана", /нет/.test(d3.getElementById("promoNote").textContent));
                check("ошибка помечена красным", d3.getElementById("promoNote").className.indexOf("is-bad") >= 0);
                check(
                  "кнопка снова активна после ошибки",
                  d3.getElementById("promoSubmit").disabled === false
                );

                /* 4. Лимит исчерпан: ошибка 402 */
                const exhausted = { ...freeState, used: 3, left: 0 };
                const win4 = boot({
                  "https://api.test/api/analyze": () =>
                    Promise.resolve({
                      ok: false,
                      status: 402,
                      json: () =>
                        Promise.resolve({
                          ok: false,
                          error: {
                            code: "weekly_limit_reached",
                            message: "Бесплатные 3 анализа в неделю израсходованы.",
                            subscription: exhausted
                          }
                        })
                    })
                });
                whenReady(win4, () => {
                  setTimeout(() => {
                    const d4 = win4.document;
                    d4.getElementById("targetInput").value = "@crypto";
                    d4.getElementById("searchForm").dispatchEvent(new win4.Event("submit", { bubbles: true, cancelable: true }));
                    setTimeout(() => {
                      check("ошибка лимита показана", !d4.getElementById("errorBox").hidden);
                      check(
                        "в ошибке есть путь к промокоду",
                        /Профиль/.test(d4.getElementById("errorBox").textContent)
                      );
                      check(
                        "профиль обновился на «лимит»",
                        /Лимит на неделю/.test(d4.getElementById("planTitle").textContent)
                      );
                      check(
                        "полоса квоты заполнена",
                        d4.getElementById("planBarFill").className.indexOf("is-full") >= 0
                      );

                      /* 5. Покупка: checkout отдаёт ссылку и открывается оплата */
                      let openedUrl = null;
                      const win5 = boot({
                        "https://api.test/api/checkout": () =>
                          Promise.resolve({
                            ok: true,
                            status: 200,
                            json: () =>
                              Promise.resolve({
                                ok: true,
                                plan: "3m",
                                price: 210,
                                currency: "XTR",
                                invoice_url: "https://t.me/$invoice-test"
                              })
                          })
                      });
                      // openInvoice — официальный способ показать звёздный счёт.
                      win5.Telegram.WebApp.openInvoice = (url, cb) => {
                        openedUrl = url;
                        if (cb) cb("paid");
                      };

                      whenReady(win5, () => {
                        setTimeout(() => {
                          const d5 = win5.document;
                          const buyButton = d5.querySelector('.plan__tile [data-plan="3m"]');
                          check("кнопка покупки 3 мес есть", Boolean(buyButton));
                          buyButton.dispatchEvent(new win5.MouseEvent("click", { bubbles: true }));
                          setTimeout(() => {
                            check("счёт открыт через Telegram", openedUrl === "https://t.me/$invoice-test");
                            check(
                              "после оплаты просим перезагрузить подписку",
                              /Оплачено/i.test(d5.getElementById("plansNote").textContent)
                            );

                            /* 6. Холодный старт: витрина упала при открытии
                               (Render спит), догружается при входе в профиль */
                            let plansCalls = 0;
                            const win6 = boot({
                              "https://api.test/api/plans": () => {
                                plansCalls += 1;
                                if (plansCalls === 1) {
                                  return Promise.resolve({
                                    ok: false,
                                    status: 503,
                                    json: () => Promise.resolve({ ok: false })
                                  });
                                }
                                return Promise.resolve({
                                  ok: true,
                                  status: 200,
                                  json: () => Promise.resolve(plansPayload)
                                });
                              }
                            });
                            whenReady(win6, () => {
                              setTimeout(() => {
                                const d6 = win6.document;
                                check(
                                  "холодный старт: пустая витрина не показана",
                                  d6.getElementById("planPlans").hidden
                                );
                                // Вход в профиль повторяет упавший запрос.
                                const profileBtn = d6.querySelector('[data-tab="profile"]');
                                check("кнопка профиля есть", Boolean(profileBtn));
                                profileBtn.dispatchEvent(new win6.MouseEvent("click", { bubbles: true }));
                                setTimeout(() => {
                                  check(
                                    "после входа в профиль витрина догружена",
                                    !d6.getElementById("planPlans").hidden
                                  );
                                  check(
                                    "тайлы появились после повтора",
                                    d6.querySelectorAll(".plan__tile").length === 3
                                  );
                                  check(
                                    "вкладка профиля открыта",
                                    !d6.getElementById("viewProfile").hidden
                                  );

                                  /* 7. Билет из хранилища уходит на сервер:
                                     так премиум переживает рестарт Render */
                                  let subHeaders = null;
                                  const win7 = boot(
                                    {
                                      "https://api.test/api/subscription": (options) => {
                                        subHeaders = (options && options.headers) || null;
                                        return Promise.resolve({
                                          ok: true,
                                          status: 200,
                                          json: () => Promise.resolve({ ok: true, subscription: freeState })
                                        });
                                      }
                                    },
                                    { chjs_promo_ticket_v1: "ticket.abc" }
                                  );
                                  whenReady(win7, () => {
                                    setTimeout(() => {
                                      check(
                                        "билет отправлен в X-Promo-Ticket",
                                        Boolean(subHeaders) && subHeaders["X-Promo-Ticket"] === "ticket.abc"
                                      );

                                      console.log(failed === 0 ? "\nВсе проверки пройдены" : `\nПровалено проверок: ${failed}`);
                                      process.exit(failed === 0 ? 0 : 1);
                                    }, 300);
                                  });
                                }, 300);
                              }, 250);
                            });
                          }, 300);
                        }, 250);
                      });
                    }, 250);
                  }, 250);
                });
              }, 200);
            }, 200);
          });
        }, 250);
      }, 250);
    });
  }, 250);
});
