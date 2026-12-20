/* Yat's List · shared site shell (topbar, language select, theme toggle).
   Usage, placed where the topbar goes (synchronous, not defer):
     <div id="yl-topbar" data-active="tglist"></div><script src="/shell.js?v=6"></script>
   Placeholder attributes:
     data-active     nav key to highlight: szevents hackathons topics talks tglist xlist vps nomadlist btc quant altruists remote
     data-label      extra highlighted item for pages outside the nav (data-label-tw / -en / -ja / -ko / -hi / -ru optional; ja/ko/hi/ru fall back to en)
     data-i18n="none"  page body is not translated: hide the language select, show the topbar in data-lang (default zh)
     data-lang       fixed page language (e.g. talks/en/)
     data-lang-default  language when there is no ?lang= and no stored szLang (e.g. "tw" on /hk/); not stored
     data-lang-base  with data-lang: switching language navigates to base (zh), base+"tw/", base+"en/", base+"ja/", base+"ko/", base+"hi/", base+"ru/"
     data-themes="dark"  page has no light CSS: hide the theme toggle and always render dark
     data-agent      href for the "Agent" link (default "#agentbox" when the page has #agentbox)
   Child elements of the placeholder (e.g. a page's submit button) are moved into the nav, before the prefs.
   API: window.YL = { lang, theme, setLang(l), setTheme(t), onLang(cb), onTheme(cb) }
     onLang(cb(lang)) / onTheme(cb(mode, resolved)) fire on changes only, not on registration.
     The same changes are dispatched on document as CustomEvents "yl:lang" / "yl:theme" (detail: {lang} / {theme, resolved}).
   Storage: localStorage "szLang" (zh / tw / en / ja / ko / hi / ru, ?lang= overrides for the visit) and "szTheme" (auto / light / dark). */
(function () {
  "use strict";
  var d = document, root = d.documentElement;
  var ph = d.getElementById("yl-topbar");
  if (!ph || window.YL) return;
  var cfg = ph.dataset;

  var S = {
    zh: { tagline: "找活动,交给你的 Agent", menu: "☰ 菜单", agent: "Agent", events: "活动", hack: "黑客松", topics: "专题", talks: "Talks", lists: "清单",
      submit: "投稿", dev: "开发者",
      ftAbout: "关于我们", ftPolicy: "投稿规则 Policy", ftContact: "联系方式", ftCommunity: "社群", ftSub: "订阅说明",
      ftRss: "RSS", ftIcs: "日历 .ics", ftStatus: "状态", ftDisclaimer: "活动信息以主办方官方页为准", ftSisters: "姊妹站",
      tglist: "TG 清单", xlist: "X List", vps: "VPS", nomadlist: "NomadList", btc: "BTC", quant: "量化", altruists: "利他主义者", remote: "远程工作",
      lang: "语言", themeLabel: "主题", theme: { auto: "自动", light: "浅色", dark: "深色" } },
    tw: { tagline: "找活動,交給你的 Agent", menu: "☰ 選單", agent: "Agent", events: "活動", hack: "黑客松", topics: "專題", talks: "Talks", lists: "清單",
      submit: "投稿", dev: "開發者",
      ftAbout: "關於我們", ftPolicy: "投稿規則 Policy", ftContact: "聯絡方式", ftCommunity: "社群", ftSub: "訂閱說明",
      ftRss: "RSS", ftIcs: "日曆 .ics", ftStatus: "狀態", ftDisclaimer: "活動資訊以主辦方官方頁為準", ftSisters: "姊妹站",
      tglist: "TG 清單", xlist: "X List", vps: "VPS", nomadlist: "NomadList", btc: "BTC", quant: "量化", altruists: "利他主義者", remote: "遠端工作",
      lang: "語言", themeLabel: "主題", theme: { auto: "自動", light: "淺色", dark: "深色" } },
    en: { tagline: "Let your Agent find events", menu: "☰ Menu", agent: "Agent", events: "Events", hack: "Hackathons", topics: "Topics", talks: "Talks", lists: "Lists",
      submit: "Submit", dev: "Developers",
      ftAbout: "About", ftPolicy: "Submission Policy", ftContact: "Contact", ftCommunity: "Community", ftSub: "Subscribe",
      ftRss: "RSS", ftIcs: "Calendar .ics", ftStatus: "Status", ftDisclaimer: "Refer to official organizer pages for final details", ftSisters: "Sister sites",
      tglist: "TG List", xlist: "X List", vps: "VPS", nomadlist: "NomadList", btc: "BTC", quant: "Quant", altruists: "The Altruists", remote: "Remote jobs",
      lang: "Language", themeLabel: "Theme", theme: { auto: "Auto", light: "Light", dark: "Dark" } },
    ja: { tagline: "イベント探しは Agent にお任せ", menu: "☰ メニュー", agent: "Agent", events: "イベント", hack: "ハッカソン", topics: "特集", talks: "Talks", lists: "リスト",
      submit: "投稿", dev: "開発者",
      ftAbout: "概要", ftPolicy: "投稿ルール Policy", ftContact: "連絡先", ftCommunity: "コミュニティ", ftSub: "購読ガイド",
      ftRss: "RSS", ftIcs: "カレンダー .ics", ftStatus: "ステータス", ftDisclaimer: "最新情報は主催者公式ページでご確認ください", ftSisters: "姉妹サイト",
      tglist: "TG リスト", xlist: "X List", vps: "VPS", nomadlist: "NomadList", btc: "BTC", quant: "クオンツ", altruists: "The Altruists", remote: "リモート求人",
      lang: "言語", themeLabel: "テーマ", theme: { auto: "自動", light: "ライト", dark: "ダーク" } },
    ko: { tagline: "이벤트 찾기는 Agent에게 맡기세요", menu: "☰ 메뉴", agent: "Agent", events: "이벤트", hack: "해커톤", topics: "특집", talks: "Talks", lists: "리스트",
      submit: "제출", dev: "개발자",
      ftAbout: "소개", ftPolicy: "제출 정책 Policy", ftContact: "연락처", ftCommunity: "커뮤니티", ftSub: "구독 안내",
      ftRss: "RSS", ftIcs: "캘린더 .ics", ftStatus: "상태", ftDisclaimer: "최종 정보는 주최 측 공식 페이지를 기준으로 합니다", ftSisters: "자매 사이트",
      tglist: "TG 리스트", xlist: "X List", vps: "VPS", nomadlist: "NomadList", btc: "BTC", quant: "퀀트", altruists: "The Altruists", remote: "원격 근무",
      lang: "언어", themeLabel: "테마", theme: { auto: "자동", light: "라이트", dark: "다크" } },
    hi: { tagline: "इवेंट ढूँढना अपने Agent को सौंपें", menu: "☰ मेनू", agent: "Agent", events: "इवेंट", hack: "हैकाथॉन", topics: "विषय", talks: "Talks", lists: "सूचियाँ",
      submit: "सबमिट", dev: "डेवलपर्स",
      ftAbout: "परिचय", ftPolicy: "सबमिशन नीति Policy", ftContact: "संपर्क", ftCommunity: "समुदाय", ftSub: "सब्सक्राइब",
      ftRss: "RSS", ftIcs: "कैलेंडर .ics", ftStatus: "स्थिति", ftDisclaimer: "अंतिम विवरण के लिए आयोजक के आधिकारिक पेज देखें", ftSisters: "सहयोगी साइटें",
      tglist: "TG सूची", xlist: "X List", vps: "VPS", nomadlist: "NomadList", btc: "BTC", quant: "क्वांट", altruists: "The Altruists", remote: "रिमोट नौकरियाँ",
      lang: "भाषा", themeLabel: "थीम", theme: { auto: "ऑटो", light: "लाइट", dark: "डार्क" } },
    ru: { tagline: "Поручите поиск событий своему Agent", menu: "☰ Меню", agent: "Agent", events: "События", hack: "Хакатоны", topics: "Темы", talks: "Talks", lists: "Списки",
      submit: "Отправить", dev: "Разработчикам",
      ftAbout: "О проекте", ftPolicy: "Правила Policy", ftContact: "Контакты", ftCommunity: "Сообщество", ftSub: "Подписка",
      ftRss: "RSS", ftIcs: "Календарь .ics", ftStatus: "Статус", ftDisclaimer: "Актуальные детали уточняйте на официальной странице организатора", ftSisters: "Родственные сайты",
      tglist: "TG-список", xlist: "X List", vps: "VPS", nomadlist: "NomadList", btc: "BTC", quant: "Квант", altruists: "The Altruists", remote: "Удалённая работа",
      lang: "Язык", themeLabel: "Тема", theme: { auto: "Авто", light: "Светлая", dark: "Тёмная" } }
  };
  var MAIN = [
    ["hackathons", "/hackathons/", "hack"],
    ["topics", "/topics/", "topics"],
    ["submit", "/submit/", "submit"],
    ["developers", "/agentic-access/", "dev"]
  ];
  /* Footer Row 1 (sister sites): config slot reserved; stays unrendered while empty.
     Populate later as [{ name: "...", url: "https://..." }]. */
  var SISTER_SITES = [];
  /* Talks is hidden from the nav for now (2026-12-02); the /talks/ pages stay online. To show it again, add
     ["talks", "/talks/", "talks"] back to MAIN. */
  var LISTS = [["tglist", "/tglist/"], ["xlist", "/xlist/"], ["vps", "/vps/"], ["nomadlist", "/nomadlist/"], ["btc", "/btc/"],
    ["quant", "/quant/"], ["altruists", "/altruists/"], ["remote", "/remote/"]];

  /* ---------- language: ?lang= > localStorage szLang > browser language ---------- */
  var I18N = cfg.i18n !== "none", FIXED = cfg.lang || "", BASE = cfg.langBase || "", DEF = cfg.langDefault || "";
  var LANGS = ["zh", "tw", "en", "ja", "ko", "hi", "ru"];
  function norm(l) { return LANGS.indexOf(l) > 0 ? l : "zh"; }
  function detect() {
    var l = "", q = null;
    try { q = new URLSearchParams(location.search).get("lang"); } catch (e) {}
    try { l = q || localStorage.getItem("szLang") || ""; } catch (e) { l = q || ""; }
    if (!l && DEF) l = DEF;
    if (!l) { var nl = ((navigator.language || "zh-CN") + "").toLowerCase(); l = (nl === "zh-tw" || nl === "zh-hk" || nl === "zh-mo" || nl.indexOf("zh-hant") === 0) ? "tw" : nl.indexOf("zh") === 0 ? "zh" : nl.indexOf("ja") === 0 ? "ja" : nl.indexOf("ko") === 0 ? "ko" : nl.indexOf("hi") === 0 ? "hi" : nl.indexOf("ru") === 0 ? "ru" : "en"; }
    return norm(l);
  }
  var LANG = FIXED ? norm(FIXED) : I18N ? detect() : "zh";

  /* ---------- theme: auto / light / dark ---------- */
  var DARK_ONLY = cfg.themes === "dark";
  var THEME = "auto";
  try { THEME = localStorage.getItem("szTheme") || "auto"; } catch (e) {}
  if (THEME !== "light" && THEME !== "dark") THEME = "auto";
  var mq = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : { matches: true };
  function resolved() { return DARK_ONLY ? "dark" : THEME === "dark" ? "dark" : THEME === "light" ? "light" : (mq.matches ? "dark" : "light"); }

  /* ---------- CSS (injected once; scoped to #yl-topbar.topbar so page rules can't override it) ---------- */
  var P = "#yl-topbar.topbar";
  var css = [
    ":root{--yl-page-width:880px;--yl-gutter:24px}",
    "@media (max-width:820px){:root{--yl-gutter:16px}}",
    "#yl-topbar.topbar>.wrap,#site-footer.yl-footer>.wrap,body>.human-section>.wrap,body>main.yl-about,body>main.note,body.ydp-page>main,body>main.wrap{" +
      "box-sizing:border-box;width:100%;max-width:var(--yl-page-width);margin-inline:auto;padding-inline:var(--yl-gutter)}",
    P + "{--yl-bar:var(--bar-bg,rgba(13,18,24,.95));--yl-panel:var(--panel,#10151b);--yl-hover:var(--panel-hover,#161d26);--yl-ink:var(--ink,#e6edf3);--yl-ink2:var(--ink-sec,#8b98a5);--yl-ink3:var(--ink-ter,#6a737d);--yl-green:var(--green,#2ee6a8);--yl-border:var(--border,rgba(255,255,255,.08));--yl-border-h:var(--border-hover,rgba(255,255,255,.16));" +
      "--yl-sans:var(--font-sans,-apple-system,BlinkMacSystemFont,\"PingFang SC\",\"Hiragino Sans GB\",\"Microsoft YaHei\",\"Source Han Sans SC\",sans-serif);--yl-mono:var(--font-mono,ui-monospace,\"SF Mono\",Consolas,\"Courier New\",monospace);" +
      "position:sticky;top:0;z-index:100;background:var(--yl-bar);backdrop-filter:blur(16px) saturate(160%);-webkit-backdrop-filter:blur(16px) saturate(160%);border-bottom:1px solid var(--yl-border);padding:12px 0;margin:0;font-family:var(--yl-sans);font-size:16px;line-height:1.65;letter-spacing:.01em;color:var(--yl-ink);text-align:left}",
    ":root[data-theme=\"light\"] " + P + "{--yl-bar:var(--bar-bg,rgba(246,248,247,.92));--yl-panel:var(--panel,#ffffff);--yl-hover:var(--panel-hover,#edf2f0);--yl-ink:var(--ink,#15211c);--yl-ink2:var(--ink-sec,#42534b);--yl-ink3:var(--ink-ter,#67766e);--yl-green:var(--green,#0a7d55);--yl-border:var(--border,rgba(16,42,32,.13));--yl-border-h:var(--border-hover,rgba(16,42,32,.26))}",
    P + " *," + P + " *::before," + P + " *::after{box-sizing:border-box}",
    P + " [hidden]{display:none!important}",
    P + " .wrap{position:relative;padding-block:0;display:flex;flex-direction:column;gap:8px;align-items:stretch}",
    P + " a," + P + " a:hover{text-decoration:none}",
    P + " .yl-hd-row1{display:flex;align-items:center;justify-content:space-between;gap:12px}",
    P + " .yl-hd-brand{display:flex;align-items:center;gap:4px 16px;flex-wrap:wrap;min-width:0}",
    P + " .topbar-brand{display:flex;align-items:center;gap:10px}",
    P + " .brandicon{width:clamp(24px,4vw,28px);height:clamp(24px,4vw,28px);flex:none;display:block}",
    P + " .brandmark{font-family:var(--yl-mono);font-weight:700;font-size:clamp(1.05rem,3vw,1.3rem);color:var(--yl-ink);white-space:nowrap;line-height:1.25}",
    P + " .brandmark .cur{color:var(--yl-green)}",
    P + " .yl-hd-tagline{white-space:nowrap;font-size:.88rem;color:var(--yl-ink2);font-weight:400;line-height:1.4}",
    P + " .yl-hd-prefs{display:inline-flex;align-items:center;gap:8px;flex-wrap:wrap;margin-left:auto}",
    P + " .yl-lang-group{display:inline-flex;align-items:center;gap:3px;flex-wrap:wrap;font-size:.8rem;color:var(--yl-ink3);line-height:1.3}",
    P + " .yl-lang-btn{min-height:32px;min-width:26px;appearance:none;-webkit-appearance:none;background:none;border:0;margin:0;padding:2px 3px;color:var(--yl-ink2);font-family:inherit;font-size:.8rem;font-weight:500;line-height:1.3;cursor:pointer;white-space:nowrap}",
    P + " .yl-lang-btn:hover," + P + " .yl-lang-btn:focus-visible{color:var(--yl-ink)}",
    P + " .yl-lang-btn.on{color:var(--yl-green);font-weight:700}",
    P + " .yl-lang-slash{color:var(--yl-ink3);user-select:none;font-size:.78rem}",
    P + " .yl-langsel-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0;padding:0;margin:0}",
    P + " .yl-ph-slot{display:none!important}",
    P + " .yl-sep{color:var(--yl-ink3);user-select:none;font-size:.85rem}",
    P + " .topbar-nav.yl-hd-nav{display:flex;gap:4px 14px;align-items:center;justify-content:flex-start;flex-wrap:wrap;margin:0;padding:0;overflow:visible;width:auto}",
    P + " .topbar-nav.yl-hd-nav a," + P + " .yl-dd-btn{color:var(--yl-ink2);font-size:clamp(.86rem,2vw,.92rem);font-weight:500;transition:color .2s ease;white-space:nowrap}",
    P + " .topbar-nav.yl-hd-nav a:hover," + P + " .topbar-nav.yl-hd-nav a.nav-on," + P + " .yl-dd-btn:hover," + P + " .yl-dd-btn.nav-on{color:var(--yl-green)}",
    P + " .topbar-nav.yl-hd-nav a.nav-on{font-weight:600}",
    P + " .topbar-nav.yl-hd-nav a[data-yl=\"submit\"]{color:var(--yl-green);border:1px solid var(--green,var(--yl-green));border-radius:6px;padding:2px 12px;font-weight:600;line-height:1.45}",
    P + " .topbar-nav.yl-hd-nav a[data-yl=\"submit\"]:hover{background:rgba(46,230,168,.1)}",
    ":root[data-theme=\"light\"] " + P + " .topbar-nav.yl-hd-nav a[data-yl=\"submit\"]:hover{background:rgba(10,125,85,.08)}",
    P + " .yl-dd{position:relative;display:inline-flex;align-items:center}",
    P + " .yl-dd-btn{appearance:none;-webkit-appearance:none;background:none;border:0;margin:0;padding:0;font-family:inherit;line-height:inherit;cursor:pointer;display:inline-flex;align-items:center;gap:5px}",
    P + " .yl-dd-head{display:none}",
    P + " .yl-dd-menu{display:none;position:absolute;top:calc(100% + 12px);left:-14px;z-index:140;flex-direction:column;gap:2px;min-width:180px;padding:8px;background:var(--yl-panel);border:1px solid var(--yl-border);border-radius:12px;box-shadow:0 14px 40px rgba(0,0,0,.35)}",
    P + " .yl-dd.open .yl-dd-menu{display:flex}",
    P + " .yl-dd-menu a{display:block;padding:7px 12px;border-radius:8px}",
    P + " .yl-dd-menu a:hover{background:var(--yl-hover)}",
    P + " .prefs{display:inline-flex;align-items:center;gap:8px;flex-wrap:wrap}",
    P + " .langsel option{background:var(--yl-panel);color:var(--yl-ink)}",
    P + " .themecyc{min-height:28px;appearance:none;-webkit-appearance:none;display:inline-flex;align-items:center;justify-content:center;width:auto;height:auto;margin:0;padding:2px 6px;background:none;border:1px solid var(--yl-border);border-radius:4px;color:var(--yl-ink2);font-family:inherit;font-size:.76rem;line-height:1.3;cursor:pointer;white-space:nowrap}",
    P + " .themecyc:hover," + P + " .themecyc:focus-visible{color:var(--yl-ink);border-color:var(--yl-border-h)}",
    P + " #mnav-btn{display:none!important}",
    P + " #mnav-panel{display:contents}",
    "@media (min-width:880px){" +
      P + " .wrap{flex-direction:row;justify-content:space-between;align-items:center;min-height:38px;flex-wrap:wrap;gap:8px 14px}" +
      P + " .yl-hd-row1{display:contents}" +
      P + " .prefs.yl-hd-prefs{order:3;margin-left:auto}" +
      P + " .yl-hd-brand{margin-right:auto}" +
      P + ":has(.yl-hd-tagline:lang(en)) .yl-hd-tagline{font-size:.81rem}" +
      P + ":has(.yl-hd-tagline:lang(en)) .topbar-nav.yl-hd-nav{gap:10px}" +
      P + ":has(.yl-hd-tagline:lang(en)) .topbar-nav.yl-hd-nav a{font-size:.84rem}" +
      P + ":has(.yl-hd-tagline:lang(en)) .yl-hd-brand{column-gap:10px}" +
      P + ":has(.yl-hd-tagline:lang(en)) .yl-lang-group{gap:0}" +
      P + " .topbar-nav.yl-hd-nav{gap:4px 16px}" +
      P + " .topbar-nav.yl-hd-nav>.yl-sep{display:none}" +
    "}",
    "@media (max-width:620px){" +
      P + "{padding:8px 0}" +
      P + " .wrap{gap:6px}" +
      P + " .yl-hd-row1{display:grid;grid-template-columns:auto 1fr;gap:1px 4px;align-items:center}" +
      P + " .yl-hd-brand{display:contents}" +
      P + " .topbar-brand{min-height:32px}" +
      P + " .yl-hd-tagline{grid-row:2;grid-column:1/-1;font-size:.8rem;white-space:normal;text-wrap:balance}" +
      P + " .prefs.yl-hd-prefs{gap:4px;justify-content:flex-end;max-width:100%}" +
      P + " .yl-lang-group{gap:0;justify-content:flex-end}" +
      P + " .yl-lang-btn{min-width:29px;padding:4px}" +
      P + " .themecyc{min-height:32px}" +
      P + " .topbar-nav.yl-hd-nav{gap:4px 8px;justify-content:space-between}" +
      P + " .topbar-nav.yl-hd-nav a{font-size:.9rem;display:inline-flex;align-items:center;min-height:36px}" +
      P + " .topbar-nav.yl-hd-nav a[data-yl=\"submit\"]{min-height:32px;padding:2px 12px}" +
      P + " .topbar-nav.yl-hd-nav>.yl-sep{display:none}" +
    "}",
    "@media (max-width:360px){" +
      P + " .yl-lang-btn{min-width:24px;padding:2px}" +
      P + " .topbar-nav.yl-hd-nav a{font-size:.8rem}" +
      P + " .topbar-nav.yl-hd-nav a[data-yl=\"submit\"]{padding-inline:8px}" +
    "}",
    "#site-footer.yl-footer{--yl-ink:var(--ink,#e6edf3);--yl-ink2:var(--ink-sec,#8b98a5);--yl-ink3:var(--ink-ter,#6a737d);--yl-green:var(--green,#2ee6a8);--yl-border:var(--border,rgba(255,255,255,.08));" +
      "--yl-sans:var(--font-sans,-apple-system,BlinkMacSystemFont,\"PingFang SC\",\"Hiragino Sans GB\",\"Microsoft YaHei\",\"Source Han Sans SC\",sans-serif);" +
      "background:var(--bg,#0d1218);border-top:1px solid var(--yl-border);padding:24px 0 32px;margin:40px 0 0;font-family:var(--yl-sans);font-size:.84rem;line-height:1.75;color:var(--yl-ink2);text-align:left}",
    ":root[data-theme=\"light\"] #site-footer.yl-footer{--yl-ink:var(--ink,#15211c);--yl-ink2:var(--ink-sec,#42534b);--yl-ink3:var(--ink-ter,#67766e);--yl-green:var(--green,#0a7d55);--yl-border:var(--border,rgba(16,42,32,.13));background:var(--bg,#f6f8f7)}",
    "#site-footer.yl-footer *,#site-footer.yl-footer *::before,#site-footer.yl-footer *::after{box-sizing:border-box}",
    "#site-footer.yl-footer .wrap{padding-block:0;display:flex;flex-direction:column;gap:8px;text-align:left}",
    "#site-footer.yl-footer .yl-ft-row{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 7px;margin:0;padding:0}",
    "#site-footer.yl-footer .yl-ft-row a{color:var(--yl-ink2);text-decoration:none;white-space:nowrap}",
    "#site-footer.yl-footer .yl-ft-row a:hover,#site-footer.yl-footer .yl-ft-row a:focus-visible{color:var(--yl-green);text-decoration:underline}",
    "#site-footer.yl-footer .yl-sep{color:var(--yl-ink3);user-select:none;font-size:.82rem}",
    "#site-footer.yl-footer .yl-ft-attr{color:var(--yl-ink3);font-size:.8rem;margin-top:4px}",
    "@media (max-width:620px){" +
      "#site-footer.yl-footer{padding:16px 0 max(20px,env(safe-area-inset-bottom));margin-top:24px}" +
      "#site-footer.yl-footer .yl-ft-row{gap:0 16px}" +
      "#site-footer.yl-footer .yl-sep{display:none}" +
      "#site-footer.yl-footer .yl-ft-row a{display:inline-flex;align-items:center;min-height:36px}" +
      "#site-footer.yl-footer .yl-ft-attr{flex-direction:column;align-items:flex-start;color:var(--yl-ink2)}" +
      "#site-footer.yl-footer .yl-ft-machine{padding-top:8px;border-top:1px solid var(--yl-border)}" +
      ".yl-list-links .yl-inline-guide,.yl-list-links .yl-inline-submit{display:inline-flex;align-items:center;min-height:40px}" +
    "}",
    ".yl-about{padding-block:clamp(28px,5vw,48px) 24px;color:var(--ink,#e6edf3);font-family:var(--font-sans,-apple-system,BlinkMacSystemFont,\"PingFang SC\",\"Hiragino Sans GB\",\"Microsoft YaHei\",\"Source Han Sans SC\",sans-serif);line-height:1.75;text-align:left}",
    ".yl-about h1{margin:0 0 12px;font-size:clamp(1.5rem,4vw,2rem);font-weight:700;line-height:1.25;color:var(--ink,#e6edf3)}",
    ".yl-about .yl-about-lead{margin:0 0 28px;font-size:1.02rem;color:var(--ink-sec,#8b98a5)}",
    ".yl-about section{margin:0 0 28px;padding-top:20px;border-top:1px solid var(--border,rgba(255,255,255,.08))}",
    ".yl-about h2{margin:0 0 10px;font-size:1.08rem;font-weight:600;color:var(--ink,#e6edf3)}",
    ".yl-about p,.yl-about li{margin:0 0 8px;color:var(--ink-sec,#8b98a5);font-size:.95rem}",
    ".yl-about ul{margin:0;padding-left:20px}",
    ".yl-about a{color:var(--green,#2ee6a8);text-decoration:none}",
    ".yl-about a:hover,.yl-about a:focus-visible{text-decoration:underline}",
    ".yl-about-slot{margin:10px 0 4px;padding:10px 14px;border:1px dashed var(--border,rgba(255,255,255,.16));font-family:var(--font-mono,ui-monospace,\"SF Mono\",Consolas,\"Courier New\",monospace);font-size:.84rem;color:var(--ink-ter,#6a737d)}",
    ":root[data-theme=\"light\"] .yl-about-slot{border-color:var(--border,rgba(16,42,32,.2))}",
    ".yl-sub-toc{margin:0 0 20px;font-size:.9rem;color:var(--ink-sec,#8b98a5)}",
    ".yl-sub-item{margin:14px 0 18px}",
    ".yl-sub-item summary{cursor:pointer;font-weight:600;color:var(--green);padding:8px 0}",
    ".yl-sub-page details.yl-sub-item{border-top:1px solid var(--border);margin:0}",
    ".yl-sub-page details[open]{padding-bottom:12px}",
    ".yl-sub-item h3{margin:0 0 6px;font-size:.98rem;font-weight:600;color:var(--ink,#e6edf3)}",
    ".yl-sub-item ol{margin:0 0 8px;padding-left:20px;color:var(--ink-sec,#8b98a5);font-size:.9rem}",
    ".yl-sub-pre{margin:0 0 8px;padding:12px 14px;border:1px solid var(--border,rgba(255,255,255,.1));border-radius:6px;background:var(--cmd-bg,rgba(0,0,0,.2));color:var(--ink,#e6edf3);font-family:var(--font-mono,ui-monospace,\"SF Mono\",Consolas,monospace);font-size:.83rem;line-height:1.6;white-space:pre-wrap;word-break:break-word}",
    ".yl-sub-copy{appearance:none;-webkit-appearance:none;background:none;border:1px solid var(--border-hover,rgba(255,255,255,.2));border-radius:4px;color:var(--green,#2ee6a8);font-family:inherit;font-size:.82rem;font-weight:600;padding:4px 12px;cursor:pointer}",
    ".yl-sub-copy:hover{border-color:var(--green,#2ee6a8)}",
    ".yl-loadmore-wrap{margin:18px 0 8px;text-align:center}",
    ".yl-loadmore-btn{appearance:none;-webkit-appearance:none;background:var(--panel,#10151b);border:1px solid var(--border-hover,rgba(255,255,255,.18));border-radius:999px;color:var(--ink,#e6edf3);font-family:inherit;font-size:.88rem;font-weight:600;padding:9px 22px;cursor:pointer}",
    ".yl-loadmore-btn:hover{border-color:var(--green,#2ee6a8);color:var(--green,#2ee6a8)}",
    ".yl-loadmore-done{margin:16px 0 8px;text-align:center;font-size:.82rem;color:var(--ink-ter,#6a737d)}",
    ".yl-nudge{margin:16px 0;padding:12px 16px;background:var(--panel,#10151b);border:1px solid var(--green,#2ee6a8);border-radius:10px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:.88rem;color:var(--ink,#e6edf3)}",
    ".yl-nudge-txt{flex:1 1 240px;line-height:1.55}",
    ".yl-nudge-acts{display:inline-flex;align-items:center;gap:10px;flex-wrap:wrap}",
    ".yl-nudge-go{appearance:none;-webkit-appearance:none;background:var(--green,#2ee6a8);color:#06251a;border:0;border-radius:999px;font-family:inherit;font-size:.82rem;font-weight:700;padding:6px 14px;cursor:pointer;white-space:nowrap}",
    ":root[data-theme=\"light\"] .yl-nudge-go{color:#fff}",
    ".yl-nudge-link{color:var(--green,#2ee6a8);font-size:.82rem;font-weight:600;text-decoration:none;white-space:nowrap}",
    ".yl-nudge-link:hover{text-decoration:underline}",
    ".yl-nudge-x{appearance:none;-webkit-appearance:none;background:none;border:0;color:var(--ink-ter,#6a737d);font-size:1.12rem;cursor:pointer;min-width:32px;min-height:32px;line-height:1}",
    ".yl-nudge-x:hover{color:var(--ink,#e6edf3)}",
    ".yl-list-links{display:flex;align-items:center;gap:14px;margin:6px 0 0;font-size:.84rem}",
    ".yl-inline-guide{color:var(--ink-sec);text-decoration:none}",
    ".yl-inline-guide:hover{color:var(--green);text-decoration:underline}",
    ".yl-sub-page section{scroll-margin-top:155px;overflow-wrap:anywhere}",
    ".dlist .yl-nudge{margin:10px}",
    ".yl-inline-submit{padding:6px 0;border:0;background:none;cursor:pointer;font:inherit;color:var(--green,#2ee6a8);font-weight:600;font-size:.84rem;text-decoration:none;margin-left:auto;white-space:nowrap}",
    ".ydp-submit a.nav-submit{display:inline-flex;align-items:center;text-decoration:none;color:var(--green);border-color:var(--green)}",
    ".yl-inline-submit:hover{text-decoration:underline}"
  ].join("\n");
  if (!d.getElementById("yl-shell-css")) {
    var st = d.createElement("style"); st.id = "yl-shell-css"; st.textContent = css;
    (d.head || root).appendChild(st);
  }

  /* ---------- markup ---------- */
  /* Extra navigation includes the Agent link and the list menu. */
  var SHOW_EXTRAS = false;
  var ACTIVE = cfg.active || "";
  var DEV_KEYS = ["developers", "agentic-access", "skills", "problems"];
  var EXTRA_LANGS = ["ja", "ko", "hi", "ru"];
  var LANG_BTNS_BASE = [["zh", "简"], ["tw", "繁"], ["en", "EN"]];
  var LANG_BTNS_EXTRA = [["ja", "日本語"], ["ko", "한국어"], ["hi", "हिन्दी"], ["ru", "Русский"]];
  function isNavActive(key) { return key === "developers" ? DEV_KEYS.indexOf(ACTIVE) >= 0 : key === ACTIVE; }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;" }[c]; }); }
  function link(key, href, label) {
    var on = isNavActive(key);
    return "<a href=\"" + href + "\" data-yl=\"" + label + "\"" + (on ? " class=\"nav-on\" aria-current=\"page\"" : "") + ">" + esc(S[LANG][label]) + "</a>";
  }
  function sep() { return "<span class=\"yl-sep\" aria-hidden=\"true\">·</span>"; }
  function langBtnsHtml() {
    var items = (BASE || EXTRA_LANGS.indexOf(LANG) >= 0) ? LANG_BTNS_BASE.concat(LANG_BTNS_EXTRA) : LANG_BTNS_BASE;
    return items.map(function (it) {
      var on = it[0] === LANG;
      return "<button type=\"button\" class=\"yl-lang-btn" + (on ? " on" : "") + "\" data-yl-lang=\"" + it[0] + "\" aria-pressed=\"" + (on ? "true" : "false") + "\">" + esc(it[1]) + "</button>";
    }).join("<span class=\"yl-lang-slash\" aria-hidden=\"true\">/</span>");
  }
  var listOn = LISTS.some(function (x) { return x[0] === ACTIVE; });
  var html =
    "<div class=\"topbar\" id=\"yl-topbar\">" +
    "<div class=\"wrap\">" +
    "<div class=\"yl-hd-row1\">" +
    "<div class=\"yl-hd-brand\">" +
    "<a class=\"topbar-brand\" href=\"/\" aria-label=\"Yat's List\"><svg class=\"brandicon\" viewBox=\"0 0 256 256\" fill=\"none\" aria-hidden=\"true\"><rect x=\"10\" y=\"10\" width=\"236\" height=\"236\" rx=\"56\" fill=\"var(--yl-panel)\" stroke=\"var(--yl-green)\" stroke-opacity=\"0.3\" stroke-width=\"10\"/><path d=\"M58 80 L106 128 L58 176\" stroke=\"var(--yl-green)\" stroke-width=\"24\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><rect x=\"130\" y=\"76\" width=\"68\" height=\"22\" rx=\"11\" fill=\"var(--yl-ink)\"/><rect x=\"142\" y=\"117\" width=\"44\" height=\"22\" rx=\"11\" fill=\"var(--yl-ink2)\"/><rect x=\"130\" y=\"158\" width=\"68\" height=\"22\" rx=\"11\" fill=\"var(--yl-green)\"/></svg><span class=\"brandmark\">yat's list<span class=\"cur\">_</span></span></a>" +
    "<span class=\"yl-hd-tagline\" data-yl=\"tagline\">" + esc(S[LANG].tagline) + "</span>" +
    "</div>" +
    "<span class=\"prefs yl-hd-prefs\">" +
    "<span class=\"yl-lang-group\" role=\"group\" aria-label=\"" + esc(S[LANG].lang) + "\"" + (I18N ? "" : " hidden") + ">" + langBtnsHtml() + "</span>" +
    "<select class=\"langsel yl-langsel-sr\" id=\"langsel\" aria-label=\"Language\"" + (I18N ? "" : " hidden") + "><option value=\"zh\">简体</option><option value=\"tw\">繁體</option><option value=\"en\">EN</option><option value=\"ja\">日本語</option><option value=\"ko\">한국어</option><option value=\"hi\">हिन्दी</option><option value=\"ru\">Русский</option></select>" +
    "<button type=\"button\" class=\"themecyc\" id=\"themecyc\" aria-label=\"Theme\"" + (DARK_ONLY ? " hidden" : "") + ">" + esc(S[LANG].theme[THEME]) + "</button>" +
    "</span>" +
    "</div>" +
    "<button id=\"mnav-btn\" type=\"button\" aria-expanded=\"false\" aria-haspopup=\"true\" data-yl=\"menu\" hidden>" + esc(S[LANG].menu) + "</button>" +
    "<div id=\"mnav-panel\"><nav class=\"topbar-nav yl-hd-nav\" aria-label=\"Main\">" +
    (cfg.label && SHOW_EXTRAS ? "<a href=\"" + esc(location.pathname) + "\" class=\"nav-on yl-label\" aria-current=\"page\">" + esc(cfg.label) + "</a>" : "") +
    MAIN.map(function (x) { return link(x[0], x[1], x[2]); }).join(sep()) +
    "<span class=\"yl-dd\"" + (SHOW_EXTRAS ? "" : " hidden") + "><button type=\"button\" class=\"yl-dd-btn" + (listOn ? " nav-on" : "") + "\" aria-expanded=\"false\" aria-haspopup=\"true\"><span data-yl=\"lists\">" + esc(S[LANG].lists) + "</span></button>" +
    "<span class=\"yl-dd-head\" data-yl=\"lists\" aria-hidden=\"true\">" + esc(S[LANG].lists) + "</span>" +
    "<span class=\"yl-dd-menu\">" + LISTS.map(function (x) { return link(x[0], x[1], x[0]); }).join("") + "</span></span>" +
    "</nav></div>" +
    "<span class=\"yl-ph-slot\" hidden></span>" +
    "</div>" +
    "</div>";
  var tmp = d.createElement("div"); tmp.innerHTML = html;
  var bar = tmp.firstChild, nav = bar.querySelector(".topbar-nav"), prefs = bar.querySelector(".prefs"), phSlot = bar.querySelector(".yl-ph-slot");
  while (ph.firstElementChild) phSlot.appendChild(ph.firstElementChild);
  ph.parentNode.replaceChild(bar, ph);

  var $ = function (s) { return bar.querySelector(s); };
  var sel = $("#langsel"), cyc = $("#themecyc"), mbtn = $("#mnav-btn"), panel = $("#mnav-panel"), dd = $(".yl-dd"), ddb = $(".yl-dd-btn"), lgGroup = $(".yl-lang-group");
  var ft = null;
  sel.value = LANG;

  function labelText() { return LANG === "tw" ? (cfg.labelTw || cfg.label) : LANG === "zh" ? cfg.label : (cfg["label" + LANG.charAt(0).toUpperCase() + LANG.slice(1)] || cfg.labelEn || cfg.label); }
  function syncLangBtns() {
    if (!lgGroup) return;
    lgGroup.setAttribute("aria-label", S[LANG].lang);
    Array.prototype.forEach.call(lgGroup.querySelectorAll(".yl-lang-btn"), function (b) {
      var on = b.getAttribute("data-yl-lang") === LANG;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }
  function syncLabels() {
    var t = S[LANG];
    Array.prototype.forEach.call(bar.querySelectorAll("[data-yl]"), function (el) { el.textContent = t[el.getAttribute("data-yl")]; });
    if (ft) Array.prototype.forEach.call(ft.querySelectorAll("[data-yl]"), function (el) { el.textContent = t[el.getAttribute("data-yl")]; });
    var talksLink = $('a[data-yl="talks"]'); if (talksLink) talksLink.href = "/talks/" + (LANG === "zh" ? "" : LANG + "/");
    var lb = $(".yl-label"); if (lb) lb.textContent = labelText();
    sel.value = LANG; sel.setAttribute("aria-label", t.lang);
    $(".yl-hd-tagline").lang = ({zh: "zh-CN", tw: "zh-TW"})[LANG] || LANG;
    syncLangBtns();
    syncThemeBtn();
  }
  function syncThemeBtn() {
    var t = S[LANG], label = t.themeLabel + ": " + t.theme[THEME];
    cyc.textContent = t.theme[THEME]; cyc.title = label; cyc.setAttribute("aria-label", label);
  }
  function applyTheme() {
    var r = resolved();
    root.setAttribute("data-theme", r); root.setAttribute("data-theme-mode", THEME);
    d.querySelectorAll('meta[name="theme-color"]').forEach(function (meta) {
      meta.content = r === "light" ? "#f6f8f7" : "#0d1218";
    });
    var icon = d.querySelector('link[rel~="icon"]');
    if (!icon) {
      icon = d.createElement("link");
      icon.rel = "icon";
      icon.type = "image/svg+xml";
      d.head.appendChild(icon);
    }
    icon.href = r === "light" ? "/logo-icon-light.svg" : "/logo-icon.svg";
    syncThemeBtn();
    return r;
  }

  /* ---------- API ---------- */
  var langCbs = [], themeCbs = [];
  function fire(list, args, name, detail) {
    list.slice().forEach(function (cb) { try { cb.apply(null, args); } catch (e) { setTimeout(function () { throw e; }); } });
    try { d.dispatchEvent(new CustomEvent(name, { detail: detail })); } catch (e) {}
  }
  var YL = window.YL = {
    lang: LANG,
    theme: THEME,
    setLang: function (l) {
      l = norm(l);
      try { localStorage.setItem("szLang", l); } catch (e) {}
      if (FIXED && BASE) { if (l !== LANG) location.href = BASE + (l === "zh" ? "" : l + "/") + location.hash; return; }
      if (!I18N || l === LANG) { sel.value = LANG; return; }
      LANG = YL.lang = l;
      syncLabels();
      fire(langCbs, [l], "yl:lang", { lang: l });
    },
    setTheme: function (t) {
      THEME = YL.theme = (t === "light" || t === "dark") ? t : "auto";
      try { localStorage.setItem("szTheme", THEME); } catch (e) {}
      var r = applyTheme();
      fire(themeCbs, [THEME, r], "yl:theme", { theme: THEME, resolved: r });
    },
    onLang: function (cb) { if (typeof cb === "function") langCbs.push(cb); },
    onTheme: function (cb) { if (typeof cb === "function") themeCbs.push(cb); }
  };

  /* ---------- behaviour ---------- */
  sel.addEventListener("change", function () { YL.setLang(sel.value); });
  if (lgGroup) lgGroup.addEventListener("click", function (e) {
    var b = e.target.closest("[data-yl-lang]");
    if (b) YL.setLang(b.getAttribute("data-yl-lang"));
  });
  // Every submission entry point uses the current section and language.
  var subNav = $('a[data-yl="submit"]');
  var kinds = { hackathons: "hackathon", topics: "topic" };
  function submitUrl(kind, city) {
    var params = new URLSearchParams();
    kind = kind || kinds[ACTIVE] || "event";
    params.set("kind", kind);
    if (kind === "event") params.set("city", city || (ACTIVE === "hkevents" ? "hk" : "sz"));
    params.set("lang", LANG);
    return "/submit/?" + params;
  }
  YL.submitUrl = submitUrl;
  function updateSubmitLinks() {
    var url = submitUrl();
    subNav.href = url;
    d.querySelectorAll("a.yl-inline-submit, a[data-yl-submit], [data-a-html=howSubmit] a:first-of-type").forEach(function (link) {
      link.href = url;
    });
  }
  if (ACTIVE !== "submit") {
    updateSubmitLinks();
    d.addEventListener("DOMContentLoaded", updateSubmitLinks);
    YL.onLang(function () { queueMicrotask(updateSubmitLinks); });
    var legacyPage = /^\/(szevents|hkevents|hackathons|topics|talks|e)\//.test(location.pathname);
    if (legacyPage && (new URLSearchParams(location.search).get("submit") === "1" || location.hash === "#submit")) {
      location.replace(submitUrl());
    }
  }
  cyc.addEventListener("click", function () { var o = ["auto", "light", "dark"]; YL.setTheme(o[(o.indexOf(THEME) + 1) % 3]); });
  if (mq.addEventListener) mq.addEventListener("change", function () {
    if (THEME === "auto" && !DARK_ONLY) { var r = applyTheme(); fire(themeCbs, [THEME, r], "yl:theme", { theme: THEME, resolved: r }); }
  });

  function closeDd() { dd.classList.remove("open"); ddb.setAttribute("aria-expanded", "false"); }
  function closePanel() { panel.classList.remove("open"); mbtn.setAttribute("aria-expanded", "false"); }
  ddb.addEventListener("click", function (e) { e.stopPropagation(); ddb.setAttribute("aria-expanded", dd.classList.toggle("open") ? "true" : "false"); });
  mbtn.addEventListener("click", function (e) { e.stopPropagation(); mbtn.setAttribute("aria-expanded", panel.classList.toggle("open") ? "true" : "false"); });
  panel.addEventListener("click", function (e) { if (e.target.closest("a") || e.target.closest(".nav-submit")) { closePanel(); closeDd(); } });
  d.addEventListener("click", function (e) {
    if (!dd.contains(e.target)) closeDd();
    if (!panel.contains(e.target) && e.target !== mbtn) closePanel();
  });
  d.addEventListener("keydown", function (e) { if (e.key === "Escape") { if (dd.classList.contains("open")) { closeDd(); ddb.focus(); } closePanel(); } });

  /* "Agent" link: first nav item when the page has an agent box */
  function addAgent() {
    var href = cfg.agent || (d.getElementById("agentbox") ? "#agentbox" : "");
    if (!SHOW_EXTRAS || !href || $(".yl-agent")) return;
    var a = d.createElement("a"); a.href = href; a.className = "yl-agent"; a.setAttribute("data-yl", "agent"); a.textContent = S[LANG].agent;
    nav.insertBefore(a, nav.firstChild);
  }
  /* Unified footer: Row 1 (sister sites) reserved via SISTER_SITES and unrendered while empty;
     Rows 2-4 rendered on every page (site links, machine-readable feeds, disclaimer). */
  function mountFooter() {
    if (!d.body) return;
    var path = location.pathname || "/";
    var isHk = ACTIVE === "hkevents" || path.indexOf("/hkevents/") === 0;
    var isHack = ACTIVE === "hackathons" || path.indexOf("/hackathons/") === 0;
    var rssHref = isHk ? "/hk/feed.xml" : isHack ? "/hackathons/feed.xml" : "/sz/feed.xml";
    var icsHref = isHk ? "/hk/events.ics" : isHack ? "/hackathons/events.ics" : "/sz/events.ics";
    var subHref = isHk ? "/subscribe/#hk" : isHack ? "/subscribe/#hackathons" : "/subscribe/";
    var t = S[LANG];
    var sistersHtml = SISTER_SITES.length
      ? "<div class=\"yl-ft-row yl-ft-sisters\">" + SISTER_SITES.map(function (s) {
          return "<a href=\"" + esc(s.url) + "\">" + esc(s.name) + "</a>";
        }).join(sep()) + "</div>"
      : "";
    var ftHtml =
      "<div class=\"wrap\">" +
      sistersHtml +
      "<div class=\"yl-ft-row yl-ft-site\">" +
      "<a href=\"/about/\" data-yl=\"ftAbout\">" + esc(t.ftAbout) + "</a>" + sep() +
      "<a href=\"/policy/\" data-yl=\"ftPolicy\">" + esc(t.ftPolicy) + "</a>" + sep() +
      "<a href=\"/about/#contact\" data-yl=\"ftContact\">" + esc(t.ftContact) + "</a>" + sep() +
      "<a href=\"/about/#community\" data-yl=\"ftCommunity\">" + esc(t.ftCommunity) + "</a>" + sep() +
      "<a href=\"" + subHref + "\" data-yl=\"ftSub\">" + esc(t.ftSub) + "</a>" +
      "</div>" +
      "<div class=\"yl-ft-row yl-ft-machine\">" +
      "<a href=\"/index.json\">index.json</a>" + sep() +
      "<a href=\"/llms.txt\">llms.txt</a>" + sep() +
      "<a href=\"/AGENTS.md\">AGENTS.md</a>" + sep() +
      "<a href=\"" + rssHref + "\" data-yl=\"ftRss\">" + esc(t.ftRss) + "</a>" + sep() +
      "<a href=\"" + icsHref + "\" data-yl=\"ftIcs\">" + esc(t.ftIcs) + "</a>" + sep() +
      "<a href=\"/status/\" data-yl=\"ftStatus\">" + esc(t.ftStatus) + "</a>" +
      "</div>" +
      "<div class=\"yl-ft-row yl-ft-attr\">" +
      "<span data-yl=\"ftDisclaimer\">" + esc(t.ftDisclaimer) + "</span>" +
      "</div>" +
      "</div>";
    ft = d.getElementById("site-footer") || d.querySelector("footer.sitefoot");
    if (!ft) {
      ft = d.createElement("footer");
      ft.id = "site-footer";
      ft.className = "sitefoot";
      d.body.appendChild(ft);
    } else if (!ft.id) {
      ft.id = "site-footer";
    }
    ft.classList.add("sitefoot", "yl-footer");
    ft.innerHTML = ftHtml;
    Array.prototype.forEach.call(d.querySelectorAll("p.yl-source"), function (el) {
      if (!ft.contains(el) && el.parentNode) el.parentNode.removeChild(el);
    });
  }
  if (d.readyState === "loading") d.addEventListener("DOMContentLoaded", function () { addAgent(); mountFooter(); });
  else { addAgent(); mountFooter(); }

  syncLabels();
  applyTheme();
})();
