/* The list templates group the complete result set. Only mount cards as requested. */
(function () {
  const banner = document.getElementById("agentbox");
  const compactAfter = performance.now() + 1100;
  let bannerTimeout = setTimeout(bannerLoaded, 10000);

  function compactBanner() {
    banner.classList.replace("ab-loading", "ab-compact");
    banner.removeAttribute("aria-busy");
  }

  function bannerLoaded() {
    if (bannerTimeout === null) return;
    clearTimeout(bannerTimeout);
    bannerTimeout = null;
    const remaining = Math.ceil(compactAfter - performance.now());
    if (remaining > 0) setTimeout(compactBanner, remaining);
    else compactBanner();
  }
  window.YLBannerLoaded = bannerLoaded;

  const PAGE_SIZE = 15;
  const NUDGE_AFTER_LOADS = 2;
  const DISMISS_KEY = "ylAgentReminderUntil";
  const list = document.getElementById("list");
  const submit = document.querySelector(".yl-inline-submit");
  const guide = document.querySelector(".yl-list-links .yl-inline-guide");
  const bannerGuide = document.querySelector(".ab-banner .yl-inline-guide");
  const benefit = document.getElementById("ab-benefit");
  const generator = document.querySelector(".ab-generator");
  const labels = {
    zh: {
      more: n => "加载更多活动（剩余 " + n + " 场）", done: n => "已展示全部 " + n + " 场",
      benefit: "Agent 每天查清单，按城市和兴趣筛选，只在有合适的活动时提醒你。",
      generator: "按我的兴趣生成话术 →", shortGuide: "订阅说明",
      prompt: "怕错过报名？让 Agent 提前提醒你。",
      setup: "去设置 Agent →", guide: "订阅说明", hide: "30 天内不再提醒", submit: "提交活动 →", hack: "提交黑客松 →"
    },
    tw: {
      more: n => "載入更多活動（剩餘 " + n + " 場）", done: n => "已顯示全部 " + n + " 場",
      benefit: "Agent 每天查清單，按城市和興趣篩選，只在有合適的活動時提醒你。",
      generator: "按我的興趣生成話術 →", shortGuide: "訂閱說明",
      prompt: "怕錯過報名？讓 Agent 提前提醒你。",
      setup: "去設定 Agent →", guide: "訂閱說明", hide: "30 天內不再提醒", submit: "提交活動 →", hack: "提交黑客松 →"
    },
    en: {
      more: n => "Load more (" + n + " left)", done: n => "Showing all " + n,
      benefit: "Skip the daily search. Your Agent checks listings by city and interest and alerts you only to matches.",
      generator: "Build a prompt for my interests →", shortGuide: "Guide",
      prompt: "Get a reminder before registration closes.",
      setup: "Set up your Agent →", guide: "Subscription guide", hide: "Dismiss for 30 days", submit: "Submit an event →", hack: "Submit a hackathon →"
    }
  };
  let previousKey, loads = 0, dismissedUntil = 0;
  try { dismissedUntil = Number(localStorage.getItem(DISMISS_KEY)) || 0; } catch {}

  function translate(lang) {
    const t = labels[lang] || labels.en;
    submit.textContent = location.pathname.startsWith("/hackathons/") ? t.hack : t.submit;
    guide.textContent = t.guide;
    bannerGuide.textContent = t.shortGuide;
    generator.textContent = t.generator;
    if (benefit) benefit.textContent = t.benefit;
    return t;
  }
  translate(window.YL?.lang || "zh");
  window.YL?.onLang(translate);

  function reminder(t) {
    const bar = document.createElement("aside");
    bar.className = "yl-nudge";
    bar.innerHTML = `<span class="yl-nudge-txt">${t.prompt}</span>
      <div class="yl-nudge-acts">
        <button type="button" class="yl-nudge-go">${t.setup}</button>
        <a class="yl-nudge-link" href="${guide.getAttribute("href")}">${t.guide}</a>
        <button type="button" class="yl-nudge-x" title="${t.hide}" aria-label="${t.hide}">×</button>
      </div>`;
    bar.querySelector(".yl-nudge-go").onclick = () => window.openModal("sub");
    bar.querySelector(".yl-nudge-x").onclick = () => {
      dismissedUntil = Date.now() + 30 * 86400000;
      try { localStorage.setItem(DISMISS_KEY, String(dismissedUntil)); } catch {}
      bar.remove();
    };
    return bar;
  }

  // One shared fold can contain several organizer groups, even across page breaks.
  function mountFold(parent, fold) {
    if (!fold.body) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "foldhead";
      button.textContent = fold.title;
      button.insertAdjacentHTML("beforeend", '<span class="chev">▾</span>');
      fold.body = document.createElement("div");
      fold.body.className = "foldbody";
      button.setAttribute("aria-expanded", "false");
      button.onclick = () => {
        button.setAttribute("aria-expanded", String(fold.body.classList.toggle("open")));
        button.classList.toggle("open");
      };
      parent.append(button, fold.body);
    }
    return fold.body;
  }

  window.YLList = function ({ lang, filters, query, view, card }) {
    const key = JSON.stringify([filters, query, view], (_, value) => value instanceof Set ? [...value] : value);
    if (key !== previousKey) loads = 0;
    previousKey = key;
    const t = translate(lang);
    const groups = [];
    let total = 0, shown = 0, index = 0;
    const reminderAt = PAGE_SIZE * NUDGE_AFTER_LOADS;
    const controls = document.createElement("div");
    controls.className = "yl-loadmore-wrap";
    controls.setAttribute("aria-live", "polite");

    function add(items, heading = "", folds = []) {
      if (!items.length) return;
      groups.push({ items, heading, folds, offset: 0 });
      total += items.length;
    }

    function append(limit) {
      controls.remove();
      while (shown < Math.min(limit, total)) {
        const group = groups[index];
        if (!group.offset) {
          list.insertAdjacentHTML("beforeend", group.heading);
          const parent = group.folds.reduce(mountFold, list);
          group.rows = document.createElement("div");
          group.rows.className = "dlist";
          parent.append(group.rows);
        }
        if (shown === reminderAt && dismissedUntil <= Date.now()) {
          const folded = group.folds[0]?.body;
          if (folded) folded.previousElementSibling.before(reminder(t));
          else group.rows.append(reminder(t));
        }
        // A language or favorite change may redraw several batches in a single pass.
        const boundary = shown < reminderAt ? Math.min(limit, reminderAt) : limit;
        const count = Math.min(group.items.length - group.offset, boundary - shown);
        const batch = group.items.slice(group.offset, group.offset + count);
        group.rows.insertAdjacentHTML("beforeend", batch.map(item => card(item)).join(""));
        group.offset += count;
        shown += count;
        if (group.offset === group.items.length) index++;
      }
      if (shown === total) {
        controls.className = "yl-loadmore-done";
        controls.textContent = t.done(total);
      } else {
        more.textContent = t.more(total - shown);
      }
      list.append(controls);
    }

    const more = document.createElement("button");
    more.type = "button";
    more.className = "yl-loadmore-btn";
    more.setAttribute("aria-controls", "list");
    more.onclick = event => {
      const firstNew = shown;
      loads++;
      append(shown + PAGE_SIZE);
      if (event.detail === 0) {
        const row = list.querySelectorAll(".ev")[firstNew];
        const next = row?.closest(".foldbody:not(.open)")?.previousElementSibling || row?.querySelector("a");
        next?.focus({preventScroll: true});
      }
    };
    controls.append(more);

    function show(empty) {
      list.innerHTML = total ? "" : empty;
      if (!total) return;
      loads = Math.min(loads, Math.ceil(total / PAGE_SIZE) - 1);
      append((loads + 1) * PAGE_SIZE);
      bannerLoaded();
    }
    return { add, show };
  };
})();
