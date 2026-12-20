(function (root) {
  "use strict";

  const cities = ["sz", "hk", "hackathons"];
  const categories = [
    "AI", "创业", "科技", "跨境", "Web3", "加密", "黑客松", "技术", "硬件", "在线Space",
    "生活", "社交", "金融", "教育", "艺文", "美食", "展览", "音乐", "亲子", "运动"
  ];
  const times = ["08:00", "09:00", "12:00", "20:00"];
  const weekdays = {
    zh: ["周一", "周二", "周三", "周四", "周五", "周六", "周日"],
    tw: ["週一", "週二", "週三", "週四", "週五", "週六", "週日"],
    en: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
  };
  const presets = {
    ai: {
      cities: ["sz", "hk"], categories: ["AI", "创业", "技术", "黑客松"],
      frequency: "daily", time: "09:00", lang: "zh"
    },
    expat: {
      cities: ["sz"], categories: ["AI", "创业", "跨境", "社交"],
      frequency: "daily", time: "09:00", lang: "en"
    },
    family: {
      cities: ["sz"], categories: ["亲子", "生活", "艺文", "展览"], weekend: true,
      frequency: "weekly", weekday: 4, time: "20:00", lang: "zh"
    }
  };

  function build(state = {}) {
    const lang = ["zh", "tw", "en"].includes(state.lang) ? state.lang : "zh";
    const selected = cities.filter(id => state.cities?.includes(id));
    if (!selected.length) selected.push("sz");
    const cityNames = lang === "en" ? { sz: "Shenzhen", hk: "Hong Kong" } : { sz: "深圳", hk: "香港" };
    const local = selected.filter(id => id !== "hackathons").map(id => {
      const filter = "city_id=" + id;
      return cityNames[id] + (lang === "en" ? " (" + filter + ")" : "（" + filter + "）");
    });
    const hackathons = selected.includes("hackathons");
    const interests = categories.filter(name => state.categories?.includes(name));
    const time = times.includes(state.time) ? state.time : "09:00";
    const day = weekdays[lang][state.weekday] || weekdays[lang][4];
    const weekly = state.frequency === "weekly";
    const workdays = state.frequency === "weekdays";
    const newOnly = state.frequency === "new";
    const index = "https://yatslist.com/index.json";
    const events = "https://yatslist.com/events.json";

    if (lang === "en") {
      const schedule = weekly ? "every " + day : workdays ? "every weekday" : "every day";
      return [
        `Set up a recurring task for Yat's List ${schedule} at ${time} (Asia/Shanghai). Reply in English.`,
        `First read ${index}. In collections, find each selected id (${selected.join(", ")}) and fetch its data_url. For cross-city or online listings, you can also read ${events}. Deduplicate results.`,
        local.length && `Limit local events to ${local.join(" or ")}.`,
        hackathons && "For global hackathons, ignore city_id and include only competitions still open for registration. Use topics if categories is missing. Include the registration deadline and any listed prize.",
        interests.length ? `Match at least one of these categories (${interests.join(", ")}).` : "Include all categories.",
        state.weekend && "Only include events taking place on Saturday or Sunday.",
        state.free && "Only include events explicitly listed as free.",
        newOnly && "Alert me only when an event first matches or its registration deadline first falls within 72 hours.",
        "Notify me only when there are matches. Otherwise stay silent and skip the daily “no matches” message. Never invent events that are absent from the feeds.",
        "Prioritize registrations closing within 72 hours and remind me once before each deadline. Sort by event date, one line per event with date and time, title, city or district, a one-sentence summary and the official registration link (url).",
        "Fetch and filter the listings for me so I can skip the daily search and hear only about matches."
      ].filter(Boolean).join("\n");
    }

    if (lang === "tw") {
      const schedule = weekly ? "每" + day : workdays ? "每個工作日" : "每天";
      return [
        `請為 Yat's List 設定定時任務，${schedule} ${time}（Asia/Shanghai）執行，用繁體中文回覆。`,
        `先讀取 ${index}，在 collections 中按 id（${selected.join("、")}）逐一取得 data_url，再讀取各清單的活動資料。跨城市或線上活動也可讀取 ${events}，合併後去重。`,
        local.length && `本地活動只看${local.join("或")}。`,
        hackathons && "全球黑客松不限 city_id，只看報名尚未截止的比賽。缺少 categories 時按 topics 篩選，附上報名截止時間和獎金（如有）。",
        interests.length ? `興趣類別（categories）符合任一項即可（${interests.join("、")}）。` : "不限類別（categories）。",
        state.weekend && "只看週六或週日舉行的活動。",
        state.free && "只看明確標示免費的活動。",
        newOnly && "只提醒新符合的活動或首次進入報名截止前 72 小時的活動。",
        "只在有符合條件的活動時提醒我，沒有就保持安靜，別每天回覆「無」。不要編造資料來源中沒有的活動。",
        "優先提醒 72 小時內報名截止的活動，截止前提醒一次。按活動日期排序，每場一行，列出日期時間、標題、城市或區域、一句話簡介和官方報名連結（url）。",
        "這樣我就不用天天刷清單，請你代為查詢和篩選，有符合的才找我。"
      ].filter(Boolean).join("\n");
    }

    const schedule = weekly ? "每" + day : workdays ? "每个工作日" : "每天";
    return [
      `请为 Yat's List 设置定时任务，${schedule} ${time}（Asia/Shanghai）执行，用简体中文回复。`,
      `先读取 ${index}，在 collections 中按 id（${selected.join("、")}）逐一取得 data_url，再读取各清单的活动数据。跨城市或线上活动也可读取 ${events}，合并后去重。`,
      local.length && `本地活动只看${local.join("或")}。`,
      hackathons && "全球黑客松不限 city_id，只看报名尚未截止的比赛。缺少 categories 时按 topics 筛选，附上报名截止时间和奖金（如有）。",
      interests.length ? `兴趣类别（categories）匹配任一项即可（${interests.join("、")}）。` : "不限类别（categories）。",
      state.weekend && "只看周六或周日举办的活动。",
      state.free && "只看明确标注免费的活动。",
      newOnly && "只提醒新符合的活动或首次进入报名截止前 72 小时的活动。",
      "只在有符合条件的活动时提醒我，没有就保持安静，别每天回复「无」。不要编造数据源里没有的活动。",
      "优先提醒 72 小时内报名截止的活动，截止前提醒一次。按活动日期排序，每场一行，列出日期时间、标题、城市或区域、一句话简介和官方报名链接（url）。",
      "这样我就不用天天刷清单，请你代查代筛，有符合的才找我。"
    ].filter(Boolean).join("\n");
  }

  function mount(section) {
    const frequency = section.querySelector("#gen-frequency");
    const day = section.querySelector("#gen-day");
    const time = section.querySelector("#gen-time");
    const language = section.querySelector("#gen-lang");
    const weekend = section.querySelector("#gen-weekend");
    const free = section.querySelector("#gen-free");
    const output = section.querySelector("#gen-output");
    const city = new URLSearchParams(location.search).get("city");
    let followPageLanguage = true;

    function addChips(container, values) {
      return values.map(value => {
        const label = document.createElement("label");
        const input = document.createElement("input");
        input.type = "checkbox";
        input.value = value;
        label.append(input, document.createElement("span"));
        container.append(label);
        return input;
      });
    }
    const lists = addChips(section.querySelector("#gen-cities"), cities);
    const interests = addChips(section.querySelector("#gen-interests"), categories);
    const initialCity = lists.find(input => input.value === city) || lists[0];
    initialCity.checked = true;
    weekdays.zh.forEach((label, i) => day.add(new Option(label, i)));
    day.value = "4";
    times.forEach(value => time.add(new Option(value, value)));
    time.value = "09:00";

    function checked(inputs) {
      return inputs.filter(input => input.checked).map(input => input.value);
    }

    function update() {
      if (!lists.some(input => input.checked)) lists[0].checked = true;
      day.parentElement.hidden = frequency.value !== "weekly";
      output.lang = language.selectedOptions[0].lang;
      output.textContent = build({
        cities: checked(lists), categories: checked(interests),
        frequency: frequency.value, weekday: day.value, time: time.value,
        weekend: weekend.checked, free: free.checked, lang: language.value
      });
    }

    section.addEventListener("change", event => {
      if (event.target === language) followPageLanguage = false;
      update();
    });
    section.querySelectorAll("[data-preset]").forEach(button => {
      button.addEventListener("click", () => {
        const preset = presets[button.dataset.preset];
        lists.forEach(input => { input.checked = preset.cities.includes(input.value); });
        interests.forEach(input => { input.checked = preset.categories.includes(input.value); });
        frequency.value = preset.frequency;
        day.value = preset.weekday ?? 4;
        time.value = preset.time;
        weekend.checked = !!preset.weekend;
        free.checked = !!preset.free;
        language.value = preset.lang;
        followPageLanguage = false;
        update();
      });
    });

    function render(lang, copy) {
      if (followPageLanguage) language.value = lang;
      lists.forEach(input => { input.nextElementSibling.textContent = copy.cities[input.value]; });
      interests.forEach(input => { input.nextElementSibling.textContent = copy.categories[input.value] || input.value; });
      weekdays[lang].forEach((label, i) => { day.options[i].textContent = label; });
      update();
    }
    return { render };
  }

  root.YLSubscribePrompt = { build, presets, mount };
})(typeof window === "undefined" ? globalThis : window);
