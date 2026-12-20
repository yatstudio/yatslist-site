/* Yat's List · shared UI behaviour for the city event pages (/szevents/, /hkevents/). Styles: /events.css.
   Uses only ids both pages have; the page's own script keeps the filter state.
   1. Filter drawer (#fgroups): < 820px it is a bottom sheet (backdrop, own scroll, close ✕, "done · N events" button,
      Esc / back button close, page scroll locked). Opening/closing always goes through the page's #ftoggle button,
      so the page's aria-expanded state and measureBar() stay in sync. Desktop: unchanged inline panel.
   2. Quick filters show each applied condition and let the reader remove it. */
(function () {
  "use strict";
  var d = document, mq = window.matchMedia("(max-width:820px)");
  var L = {
    zh: { title: "筛选", close: "关闭", done: "完成", abMore: "展开订阅命令", abLess: "收起订阅命令" },
    tw: { title: "篩選", close: "關閉", done: "完成", abMore: "展開訂閱命令", abLess: "收起訂閱命令" },
    en: { title: "Filters", close: "Close", done: "Done", abMore: "Show subscribe command", abLess: "Hide subscribe command" },
    ja:{title:"絞り込み",close:"閉じる",done:"完了",abMore:"購読コマンドを表示",abLess:"購読コマンドを非表示"},
    ko:{title:"필터",close:"닫기",done:"완료",abMore:"구독 명령어 보기",abLess:"구독 명령어 숨기기"},
    hi:{title:"फ़िल्टर",close:"बंद करें",done:"हो गया",abMore:"सब्सक्राइब कमांड दिखाएँ",abLess:"सब्सक्राइब कमांड छिपाएँ"},
    ru:{title:"Фильтры",close:"Закрыть",done:"Готово",abMore:"Показать команду подписки",abLess:"Скрыть команду подписки"}
  };
  function t() { var l = window.YL && YL.lang; return L[L[l] ? l : "zh"]; }

  /* ---------- 1. filter bottom sheet ---------- */
  var fg = d.getElementById("fgroups"), tog = d.getElementById("ftoggle");
  var bg = null, pushed = false, lockY = 0;
  function isOpen() { return !!fg && fg.classList.contains("open"); }
  function lock() { var h = d.documentElement; if (h.classList.contains("fs-lock")) return; lockY = window.scrollY || 0; d.body.style.top = -lockY + "px"; h.classList.add("fs-lock"); }
  function unlock() { var h = d.documentElement; if (!h.classList.contains("fs-lock")) return; h.classList.remove("fs-lock"); d.body.style.top = ""; var b = h.style.scrollBehavior; h.style.scrollBehavior = "auto"; window.scrollTo(0, lockY); h.style.scrollBehavior = b; }
  function closeSheet() { if (isOpen() && tog) tog.click(); }
  const cityPage = d.body.classList.contains("city-events");
  const bar = tog.closest(".bar");
  const results = d.getElementById("list");
  function revealResults() {
    if (!cityPage || !mq.matches) return;
    const offset = results.getBoundingClientRect().top - bar.offsetHeight;
    if (offset < 0) window.scrollBy({top:offset, behavior:"instant"});
  }
  let changed = false;
  function filterChanged() {
    if (isOpen()) changed = true;
    else revealResults();
  }
  function sync() {
    if (!fg) return;
    var sheet = isOpen() && mq.matches;
    if (bg) bg.classList.toggle("open", sheet);
    fg.setAttribute("role", sheet ? "dialog" : "group");
    if (sheet) fg.setAttribute("aria-modal", "true"); else fg.removeAttribute("aria-modal");
    if (sheet) {
      lock();
      if (!pushed) { try { history.pushState({ ylSheet: 1 }, ""); pushed = true; } catch (e) {} }
    } else {
      unlock();
      if (changed) {
        changed = false;
        requestAnimationFrame(revealResults);
      }
      if (pushed) { pushed = false; try { if (history.state && history.state.ylSheet) history.back(); } catch (e) {} }
    }
  }
  function paintSheet() {
    if (!fg) return;
    var x = t(), ti = d.getElementById("fs-title"), cl = d.getElementById("fs-close"), ap = d.getElementById("fs-apply"), fr = d.getElementById("fres");
    if (ti) ti.textContent = x.title;
    if (cl) { cl.setAttribute("aria-label", x.close); cl.title = x.close; }
    if (ap) ap.textContent = x.done + (fr && fr.textContent ? " · " + fr.textContent : "");
  }
  if (fg && tog) {
    bg = d.createElement("div"); bg.className = "fsheet-bg"; bg.setAttribute("aria-hidden", "true");
    fg.before(bg);
    bg.addEventListener("click", closeSheet);
    var cl = d.getElementById("fs-close"), ap = d.getElementById("fs-apply");
    if (cl) cl.addEventListener("click", closeSheet);
    if (ap) ap.addEventListener("click", closeSheet);
    new MutationObserver(sync).observe(fg, { attributes: true, attributeFilter: ["class"] });
    var fr = d.getElementById("fres");
    if (fr) new MutationObserver(paintSheet).observe(fr, { childList: true, characterData: true, subtree: true });
    window.addEventListener("popstate", function () { if (pushed && isOpen()) { pushed = false; closeSheet(); } });
    d.addEventListener("keydown", function (e) { if (e.key === "Escape" && isOpen() && mq.matches) closeSheet(); });
    if (mq.addEventListener) mq.addEventListener("change", sync);
    paintSheet();
  }

  /* The talks pages still use a collapsible subscription card. */
  var ab = d.getElementById("agentbox"), abBtn = null;
  function paintAb() { if (!abBtn) return; var o = ab.classList.contains("ab-open"), x = t(); abBtn.setAttribute("aria-expanded", o ? "true" : "false"); abBtn.setAttribute("aria-label", o ? x.abLess : x.abMore); abBtn.title = abBtn.getAttribute("aria-label"); }
  if (ab && !cityPage) {
    abBtn = d.createElement("button"); abBtn.type = "button"; abBtn.className = "ab-toggle"; abBtn.innerHTML = '<span aria-hidden="true">▾</span>';
    ab.appendChild(abBtn);
    abBtn.addEventListener("click", function () { ab.classList.toggle("ab-open"); paintAb(); });
    paintAb();
  }

  if (window.YL && YL.onLang) YL.onLang(function () { setTimeout(function () { paintSheet(); paintAb(); }, 0); });
  if (!cityPage) return;

  fg.addEventListener("click", event => {
    if (event.target.closest(".chip, #fclear")) filterChanged();
  });
  fg.addEventListener("change", filterChanged);
  d.getElementById("q").addEventListener("input", () => requestAnimationFrame(revealResults));

  // Keep the quick filters in sync with the controls in the full filter panel.
  const row = d.getElementById("qchips");
  const shortcuts = Array.from(row.querySelectorAll("[data-q]"));
  const clear = d.getElementById("fclear");
  const date = d.getElementById("fdate");
  const saved = d.getElementById("favbtn");

  shortcuts.forEach(button => {
    const [key, value] = button.dataset.q.split(":");
    const group = d.getElementById("g-" + key);
    button.addEventListener("click", () => {
      const target = button.classList.contains("on") ? "all" : value;
      group.querySelector('[data-v="' + target + '"]').click();
    });
  });

  function addFilter(label, remove) {
    const button = d.createElement("button");
    button.type = "button";
    button.className = "chip on";
    button.textContent = label + " ×";
    button.addEventListener("click", remove);
    row.appendChild(button);
  }

  window.syncEventFilters = function (filters, savedOnly, labels) {
    row.querySelectorAll("button:not([data-q])").forEach(button => button.remove());
    const selected = new Set();
    shortcuts.forEach(button => {
      const [key, value] = button.dataset.q.split(":");
      const active = filters[key] === value;
      button.classList.toggle("on", active);
      button.setAttribute("aria-pressed", String(active));
      if (active) selected.add(key);
    });

    if (!filters.cats.size && filters.scope !== "all") {
      const label = filters.scope === "tech" ? labels.tech : labels.other;
      addFilter(label, () => d.querySelector('[data-scope="all"]').click());
    }
    fg.querySelectorAll(".seg[id]").forEach(group => {
      const key = group.id.slice(2);
      if (selected.has(key)) return;
      group.querySelectorAll("button").forEach(button => {
        if (button.dataset.c && filters.cats.has(button.dataset.c)) {
          addFilter(button.textContent, () => button.click());
        } else if (button.dataset.v && button.dataset.v !== "all" && filters[key] === button.dataset.v) {
          addFilter(button.textContent, () => group.querySelector('[data-v="all"]').click());
        }
      });
    });
    if (filters.date) addFilter(filters.date, () => {
      date.value = "";
      date.dispatchEvent(new Event("change"));
    });
    if (savedOnly) addFilter(labels.saved, () => saved.click());
    const count = row.querySelectorAll(".on").length;
    clear.hidden = count === 0;
    d.getElementById("fcount").textContent = count > 1 ? String(count) : "";
  };
})();
