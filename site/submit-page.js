/* Submission drafts live only in this page, keyed by destination and language. */
(function () {
  "use strict";
  const labels = {
    zh: {
      title: "投稿", type: "投稿类型", method: "投稿方式", rules: "投稿规则 ↗",
      sz: "深圳活动", hk: "香港活动", hackathon: "全球黑客松", topic: "专题",
      label: "Agent 提示词", standard: "标准", custom: "自定义", copy: "复制提示词",
      lead: "复制提示词，连同官方链接或介绍一起发给你的 Agent。",
      editing: "直接编辑下方提示词，补充链接、介绍或其他要求，再复制给 Agent。",
      details: {
        sz: "活动时间、地点、主办方和票价，城市填深圳",
        hk: "活动时间、地点、主办方和票价，城市填香港",
        hackathon: "报名截止时间、比赛日期、地区、线上或线下形式和奖金",
        topic: "专题日期、城市、主办方、完整日程和边会链接"
      },
      prompt: (name, details, target) => [
        "请帮我向 Yat’s List 的「" + name + "」投稿。我会提供官方链接或介绍。",
        "请按 https://yatslist.com/AGENTS.md 的投稿规范，核实名称、官方链接、" + details + "。缺少必要信息时先问我。",
        "请" + target + "，然后把回执编号和进度链接或失败原因告诉我。"
      ],
      send: "通过 HTTP API 提交到 "
    },
    tw: {
      title: "投稿", type: "投稿類型", method: "投稿方式", rules: "投稿規則 ↗",
      sz: "深圳活動", hk: "香港活動", hackathon: "全球黑客松", topic: "專題",
      label: "Agent 提示詞", standard: "標準", custom: "自訂", copy: "複製提示詞",
      lead: "複製提示詞，連同官方連結或介紹一起發給你的 Agent。",
      editing: "直接編輯下方提示詞，補充連結、介紹或其他要求，再複製給 Agent。",
      details: {
        sz: "活動時間、地點、主辦方和票價，城市填深圳",
        hk: "活動時間、地點、主辦方和票價，城市填香港",
        hackathon: "報名截止時間、比賽日期、地區、線上或線下形式和獎金",
        topic: "專題日期、城市、主辦方、完整日程和周邊活動連結"
      },
      prompt: (name, details, target) => [
        "請幫我向 Yat’s List 的「" + name + "」投稿。我會提供官方連結或介紹。",
        "請按 https://yatslist.com/AGENTS.md 的投稿規範，核實名稱、官方連結、" + details + "。缺少必要資訊時先問我。",
        "請" + target + "，然後把回執編號和進度連結或失敗原因告訴我。"
      ],
      send: "透過 HTTP API 提交到 "
    },
    en: {
      title: "Submit", type: "Submission type", method: "Submission method", rules: "Submission rules ↗",
      sz: "Shenzhen events", hk: "Hong Kong events", hackathon: "Global hackathons", topic: "Topics",
      label: "Agent prompt", standard: "Standard", custom: "Custom", copy: "Copy prompt",
      lead: "Send this prompt to your Agent with the official link or a description.",
      editing: "Edit the prompt, add a link or any requests, then copy it to your Agent.",
      details: {
        sz: "date, venue, organizer and price. Set the city to Shenzhen",
        hk: "date, venue, organizer and price. Set the city to Hong Kong",
        hackathon: "registration deadline, dates, region, format and prizes",
        topic: "dates, city, organizer, full schedule and side event links"
      },
      prompt: (name, details, target) => [
        "Help me submit to Yat’s List (" + name + "). I’ll provide the official link or a description.",
        "Follow https://yatslist.com/AGENTS.md and verify the title, official URL, " + details + ". Ask me for any missing required information.",
        target + ". Report the receipt ID and status link or explain any failure."
      ],
      send: "Submit via the HTTP API at "
    }
  };

  const selector = document.getElementById("submit-kind");
  const params = new URLSearchParams(location.search);
  const kind = params.get("kind");
  selector.value = ["hackathon", "topic"].includes(kind) ? kind : params.get("city") === "hk" ? "hk" : "sz";
  const drafts = new Map();
  const headerLink = document.querySelector('a[data-yl="submit"]');

  function configure() {
    const key = selector.value;
    const event = key === "sz" || key === "hk";
    window.YL_SUBMIT = { kind: event ? "event" : key, city: event ? key : "sz" };
    const url = YL.submitUrl(window.YL_SUBMIT.kind, window.YL_SUBMIT.city);
    headerLink.href = url;
    history.replaceState(history.state, "", url);
  }
  configure();
  YL.onLang(configure);

  function standardPrompt(text) {
    const key = selector.value;
    const endpoint = key === "hackathon" ? "hackathons" : "events";
    let target = text.send + "https://submit.yatslist.com/v1/" + endpoint;
    if (key === "topic") target += ' (event.kind = "topic")';
    return text.prompt(text[key], text.details[key], target).join("\n\n");
  }

  const editor = document.getElementById("agent-editor").content;
  const prompt = editor.querySelector("#ysub-prompt");
  const standard = editor.querySelector("#prompt-standard");
  const custom = editor.querySelector("#prompt-custom");
  const copy = editor.querySelector("#ysub-copy");
  let current, resetCopyLabel;

  function fit() {
    if (!prompt.clientWidth) return;
    const top = prompt.scrollTop;
    prompt.style.height = "auto";
    prompt.style.height = prompt.scrollHeight + "px";
    prompt.scrollTop = top;
  }
  function updateMode() {
    standard.setAttribute("aria-pressed", String(!current.custom));
    custom.setAttribute("aria-pressed", String(current.custom));
    const text = labels[YL.lang] || labels.en;
    document.getElementById("ysub-lead").textContent = current.custom ? text.editing : text.lead;
    copy.disabled = !prompt.value.trim();
    if (copy.classList.contains("ok")) resetCopyLabel();
    fit();
  }
  function edit(useCustom) {
    current.custom = useCustom;
    prompt.value = useCustom ? current.draft : current.original;
    prompt.scrollTop = 0;
    updateMode();
    if (useCustom) {
      prompt.focus();
      prompt.setSelectionRange(prompt.value.length, prompt.value.length);
      prompt.scrollTop = prompt.scrollHeight;
    }
  }
  standard.onclick = () => edit(false);
  custom.onclick = () => edit(true);
  prompt.oninput = () => {
    current.draft = prompt.value;
    current.custom = true;
    updateMode();
  };
  window.addEventListener("resize", fit);

  function paint(language) {
    const text = labels[language] || labels.en;
    const key = selector.value + ":" + language;
    if (!drafts.has(key)) {
      const original = standardPrompt(text);
      drafts.set(key, { original, draft: original, custom: false });
    }
    current = drafts.get(key);
    document.documentElement.lang = ({zh: "zh-CN", tw: "zh-TW"})[language] || language;
    document.title = text.title + " · " + text[selector.value] + " · Yat's List";
    document.getElementById("submit-heading").textContent = text.title;
    selector.setAttribute("aria-label", text.type);
    for (const option of selector.options) option.textContent = text[option.value];
    document.querySelector(".ysub-tabs").setAttribute("aria-label", text.method);
    document.querySelector(".submit-page .rules").textContent = text.rules;
    document.getElementById("prompt-label").textContent = text.label;
    standard.textContent = text.standard;
    custom.textContent = text.custom;
    copy.dataset.label = text.copy;
    prompt.value = current.custom ? current.draft : current.original;
    updateMode();
  }

  window.YLSubmitPage = {
    paint,
    mount(onChange, setCopyLabel) {
      resetCopyLabel = () => setCopyLabel(copy, false);
      document.getElementById("ysub-p-agent").replaceChildren(editor);
      selector.addEventListener("change", () => {
        configure();
        onChange();
      });
      headerLink.addEventListener("click", event => {
        if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
        event.preventDefault();
        window.YLSubmit.open();
        window.scrollTo(0, 0);
      });
    }
  };
})();
