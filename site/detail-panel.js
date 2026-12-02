/* Yat's List · detail panel + detail-page helpers. Styles: /detail.css (injected here when the page lacks it).

   1. In-page panel on the list pages (/szevents/, /hkevents/, /hackathons/).
      The page defines, before this deferred script runs:
        window.YL_DETAIL = {
          dataset: "sz" | "hk" | "hack",              // also the YLKB dataset name
          kind: "event" | "hackathon",
          scope: "#list, #past",                       // containers whose title links open the panel
          match: href => id | null,                    // on-site detail link -> item id (e.g. /e/<id>/)
          find: id => item | null,                     // item from the data already loaded on the page
          view: item => view,                          // view model in the current language (see below)
          detailUrl: item => "/e/<id>/",               // pushed to the address bar; null = no detail page
          ics: item => void,                           // optional: page's own .ics download (window._ics)
          report: item => void                         // optional: window._report
        };
      and calls YLDetail.dataReady() after its data has loaded (handles ?open=<id>).
      view = { id, title, chips:[], summary, url, source, start, end, allDay, tz, tzKey, deadline,
               venue, district, city, online, hybrid, mapUrl, organizer, fee,       // events
               formatCity, prize, topics:[], agenda:[{time,title,who}] }            // hackathons / agenda
      Clicking a matching title (plain left click) opens the panel: history.pushState(detail URL), Back / Esc / ✕ /
      backdrop close it and restore scroll; focus is trapped, the page scroll locked; re-rendered on YL.onLang.

   2. Standalone pages (/hkevents/e/<id>/, /hackathons/h/<id>/, built by tools/detail_common.py): YLDetail.enhance(root)
      fills the time-dependent status line of every .ydp-art[data-static] and wires its copy / calendar buttons.
      /hkevents/detail.js calls it after each language switch.

   Knowledge-base hook (not implemented yet; another job is building data/kb/):
      window.YLKB.get(dataset, id) may return (or resolve to) an array of sections
        [{ heading: "…", paragraphs: ["…", …] }]   (or { heading, text } with \n-separated paragraphs)
      They are rendered under 简介 as 「官方页内容」. When YLKB is absent or returns nothing, nothing is shown.

   Strings: S below is strict JSON between the markers (tools/detail_common.py reads it for the static pages).
   Values with {n} are counts; an object value is a plural table keyed by Intl.PluralRules categories. */
(function () {
  "use strict";
  var d = document, root = d.documentElement;
  var CSS_HREF = "/detail.css?v=1";
  var S = /*S*/{
"zh":{"event":"活动详情","hackathon":"黑客松详情","close":"关闭","time":"时间","place":"地点","org":"主办","fee":"费用","dl":"报名截止","fmtCity":"形式 / 城市","prize":"奖金","topics":"主题","about":"简介","agenda":"议程","kb":"官方页内容","reg":"去官方页报名 →","open":"打开详情页","copy":"复制链接","copied":"已复制","cal":"加入日历","report":"举报","map":"地图","source":"来源","note":"信息以官方页为准","live":"进行中","ended":"已结束","today":"今天开始","tomorrow":"明天开始","inDays":"{n} 天后","dlToday":"今天截止报名","dlLeft":"报名还剩 {n} 天","dlClosed":"报名已截止","tzSZ":"北京时间","tzHK":"香港时间","online":"线上","tba":"待定","hack":"黑客松","sep":"：","date":"{m}月{d}日 {wd}","dateY":"{y}年{m}月{d}日 {wd}","wd":["周日","周一","周二","周三","周四","周五","周六"],"mon":[],"city":{"深圳":"深圳","香港":"香港","江门":"江门","线上":"线上"}},
"tw":{"event":"活動詳情","hackathon":"黑客松詳情","close":"關閉","time":"時間","place":"地點","org":"主辦","fee":"費用","dl":"報名截止","fmtCity":"形式 / 城市","prize":"獎金","topics":"主題","about":"簡介","agenda":"議程","kb":"官方頁內容","reg":"去官方頁報名 →","open":"打開詳情頁","copy":"複製連結","copied":"已複製","cal":"加入日曆","report":"檢舉","map":"地圖","source":"來源","note":"資訊以官方頁為準","live":"進行中","ended":"已結束","today":"今天開始","tomorrow":"明天開始","inDays":"{n} 天後","dlToday":"今天截止報名","dlLeft":"報名還剩 {n} 天","dlClosed":"報名已截止","tzSZ":"北京時間","tzHK":"香港時間","online":"線上","tba":"待定","hack":"黑客松","sep":"：","date":"{m}月{d}日 {wd}","dateY":"{y}年{m}月{d}日 {wd}","wd":["週日","週一","週二","週三","週四","週五","週六"],"mon":[],"city":{"深圳":"深圳","香港":"香港","江门":"江門","线上":"線上"}},
"en":{"event":"Event details","hackathon":"Hackathon details","close":"Close","time":"When","place":"Where","org":"Organizer","fee":"Admission","dl":"Registration deadline","fmtCity":"Format / city","prize":"Prizes","topics":"Themes","about":"About","agenda":"Agenda","kb":"From the official page","reg":"Register on the official page →","open":"Open detail page","copy":"Copy link","copied":"Copied","cal":"Add to calendar","report":"Report","map":"Map","source":"Source","note":"Check the official page for the latest details","live":"Happening now","ended":"Ended","today":"Starts today","tomorrow":"Starts tomorrow","inDays":{"one":"In {n} day","other":"In {n} days"},"dlToday":"Registration closes today","dlLeft":{"one":"Registration closes in {n} day","other":"Registration closes in {n} days"},"dlClosed":"Registration closed","tzSZ":"China time (UTC+8)","tzHK":"Hong Kong time (UTC+8)","online":"Online","tba":"TBA","hack":"Hackathon","sep":": ","date":"{wd}, {mon} {d}","dateY":"{wd}, {mon} {d}, {y}","wd":["Sun","Mon","Tue","Wed","Thu","Fri","Sat"],"mon":["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"],"city":{"深圳":"Shenzhen","香港":"Hong Kong","江门":"Jiangmen","线上":"Online"}},
"ja":{"event":"イベント詳細","hackathon":"ハッカソン詳細","close":"閉じる","time":"日時","place":"場所","org":"主催","fee":"料金","dl":"申込締切","fmtCity":"形式 / 都市","prize":"賞金","topics":"テーマ","about":"概要","agenda":"プログラム","kb":"公式ページの内容","reg":"公式ページで申し込む →","open":"詳細ページを開く","copy":"リンクをコピー","copied":"コピーしました","cal":"カレンダーに追加","report":"報告","map":"地図","source":"出典","note":"最新情報は公式ページをご確認ください","live":"開催中","ended":"終了","today":"本日開始","tomorrow":"明日開始","inDays":"{n}日後","dlToday":"本日申込締切","dlLeft":"申込締切まであと{n}日","dlClosed":"申込受付終了","tzSZ":"中国時間（UTC+8）","tzHK":"香港時間（UTC+8）","online":"オンライン","tba":"未定","hack":"ハッカソン","sep":"：","date":"{m}月{d}日（{wd}）","dateY":"{y}年{m}月{d}日（{wd}）","wd":["日","月","火","水","木","金","土"],"mon":[],"city":{"深圳":"深セン","香港":"香港","江门":"江門","线上":"オンライン"}},
"ko":{"event":"이벤트 상세","hackathon":"해커톤 상세","close":"닫기","time":"일시","place":"장소","org":"주최","fee":"참가비","dl":"신청 마감","fmtCity":"형식 / 도시","prize":"상금","topics":"주제","about":"소개","agenda":"프로그램","kb":"공식 페이지 내용","reg":"공식 페이지에서 신청 →","open":"상세 페이지 열기","copy":"링크 복사","copied":"복사됨","cal":"캘린더에 추가","report":"신고","map":"지도","source":"출처","note":"최신 정보는 공식 페이지를 확인하세요","live":"진행 중","ended":"종료","today":"오늘 시작","tomorrow":"내일 시작","inDays":"{n}일 후","dlToday":"오늘 신청 마감","dlLeft":"신청 마감까지 {n}일","dlClosed":"신청 마감됨","tzSZ":"중국 시간(UTC+8)","tzHK":"홍콩 시간(UTC+8)","online":"온라인","tba":"미정","hack":"해커톤","sep":": ","date":"{m}월 {d}일 ({wd})","dateY":"{y}년 {m}월 {d}일 ({wd})","wd":["일","월","화","수","목","금","토"],"mon":[],"city":{"深圳":"선전","香港":"홍콩","江门":"장먼","线上":"온라인"}},
"hi":{"event":"इवेंट विवरण","hackathon":"हैकाथॉन विवरण","close":"बंद करें","time":"समय","place":"स्थान","org":"आयोजक","fee":"शुल्क","dl":"रजिस्ट्रेशन की आखिरी तारीख","fmtCity":"फ़ॉर्मेट / शहर","prize":"इनाम","topics":"थीम","about":"परिचय","agenda":"कार्यक्रम","kb":"आधिकारिक पेज से","reg":"आधिकारिक पेज पर रजिस्टर करें →","open":"विवरण पेज खोलें","copy":"लिंक कॉपी करें","copied":"कॉपी हो गया","cal":"कैलेंडर में जोड़ें","report":"रिपोर्ट","map":"नक्शा","source":"स्रोत","note":"ताज़ा जानकारी के लिए आधिकारिक पेज देखें","live":"अभी चल रहा है","ended":"समाप्त","today":"आज शुरू","tomorrow":"कल शुरू","inDays":"{n} दिन में","dlToday":"रजिस्ट्रेशन आज बंद होगा","dlLeft":"रजिस्ट्रेशन {n} दिन में बंद होगा","dlClosed":"रजिस्ट्रेशन बंद","tzSZ":"चीन समय (UTC+8)","tzHK":"हांगकांग समय (UTC+8)","online":"ऑनलाइन","tba":"तय नहीं","hack":"हैकाथॉन","sep":": ","date":"{wd}, {d} {mon}","dateY":"{wd}, {d} {mon} {y}","wd":["रवि","सोम","मंगल","बुध","गुरु","शुक्र","शनि"],"mon":["जनवरी","फ़रवरी","मार्च","अप्रैल","मई","जून","जुलाई","अगस्त","सितंबर","अक्टूबर","नवंबर","दिसंबर"],"city":{"深圳":"शेन्ज़ेन","香港":"हांगकांग","江门":"जियांगमेन","线上":"ऑनलाइन"}},
"ru":{"event":"О событии","hackathon":"О хакатоне","close":"Закрыть","time":"Когда","place":"Где","org":"Организатор","fee":"Стоимость","dl":"Регистрация до","fmtCity":"Формат / город","prize":"Призы","topics":"Темы","about":"Описание","agenda":"Программа","kb":"С официальной страницы","reg":"Регистрация на официальной странице →","open":"Открыть страницу события","copy":"Скопировать ссылку","copied":"Скопировано","cal":"Добавить в календарь","report":"Пожаловаться","map":"Карта","source":"Источник","note":"Актуальные сведения — на официальной странице","live":"Идёт сейчас","ended":"Завершено","today":"Начнётся сегодня","tomorrow":"Начнётся завтра","inDays":{"one":"Через {n} день","few":"Через {n} дня","many":"Через {n} дней","other":"Через {n} дня"},"dlToday":"Регистрация закрывается сегодня","dlLeft":{"one":"Регистрация закроется через {n} день","few":"Регистрация закроется через {n} дня","many":"Регистрация закроется через {n} дней","other":"Регистрация закроется через {n} дня"},"dlClosed":"Регистрация закрыта","tzSZ":"Пекинское время (UTC+8)","tzHK":"Гонконгское время (UTC+8)","online":"Онлайн","tba":"Уточняется","hack":"Хакатон","sep":": ","date":"{wd}, {d} {mon}","dateY":"{wd}, {d} {mon} {y}","wd":["вс","пн","вт","ср","чт","пт","сб"],"mon":["января","февраля","марта","апреля","мая","июня","июля","августа","сентября","октября","ноября","декабря"],"city":{"深圳":"Шэньчжэнь","香港":"Гонконг","江门":"Цзянмэнь","线上":"Онлайн"}}
}/*/S*/;
  var DAY = 864e5;

  function lang() { var l = window.YL && YL.lang; return S[l] ? l : "zh"; }
  function T(k, l) { var t = S[l || lang()] || S.zh; return t[k] !== undefined ? t[k] : S.zh[k]; }
  function N(k, n, l) {
    l = l || lang(); var v = T(k, l);
    if (v && typeof v === "object") { var c = "other"; try { c = new Intl.PluralRules(l === "tw" ? "zh-TW" : l).select(n); } catch (e) {} v = v[c] || v.other; }
    return String(v).replace("{n}", n);
  }
  function esc(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
  var HTML_LANG = { zh: "zh-CN", tw: "zh-TW", en: "en", ja: "ja", ko: "ko", hi: "hi", ru: "ru" };

  /* ---------- dates: wall-clock parts in the event's time zone ---------- */
  var DTF = {};
  function parts(t, tz) {
    tz = tz || "Asia/Shanghai";
    if (!DTF[tz]) DTF[tz] = new Intl.DateTimeFormat("en-GB", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
    var p = {}; DTF[tz].formatToParts(new Date(t)).forEach(function (x) { p[x.type] = x.value; });
    var y = +p.year, m = +p.month, dd = +p.day;
    return { y: y, m: m, d: dd, hm: (p.hour === "24" ? "00" : p.hour) + ":" + p.minute, wd: new Date(Date.UTC(y, m - 1, dd)).getUTCDay(), day: Date.UTC(y, m - 1, dd) / DAY };
  }
  /* date-only values ("2026-12-05") are calendar dates: read them in UTC so the weekday never shifts */
  function isDateOnly(s) { return typeof s === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s); }
  function P(s, tz) { return isDateOnly(s) ? parts(s + "T00:00:00Z", "UTC") : parts(s, tz); }
  function fmtDate(p, l, withYear) {
    var t = S[l] || S.zh;
    return (withYear ? t.dateY : t.date).replace("{y}", p.y).replace("{m}", p.m).replace("{d}", p.d)
      .replace("{wd}", t.wd[p.wd]).replace("{mon}", (t.mon && t.mon[p.m - 1]) || p.m);
  }
  function fmtRange(start, end, tz, l, fixedYear) {
    if (!start) return T("tba", l);
    var a = P(start, tz), b = end ? P(end, tz) : null, cy = new Date().getFullYear();
    var yr = function (p) { return fixedYear || p.y !== cy; };
    var dateOnly = isDateOnly(start);
    var out = fmtDate(a, l, yr(a) || (b && yr(b)));
    if (!dateOnly) out += " " + a.hm;
    if (b && (b.day !== a.day)) out += " – " + fmtDate(b, l, yr(a) || yr(b)) + (dateOnly ? "" : " " + b.hm);
    else if (b && !dateOnly && b.hm !== a.hm) out += "–" + b.hm;
    return out;
  }
  function endMs(v) { var e = v.end || v.start; if (!e) return null; return isDateOnly(e) ? new Date(e + "T23:59:59+08:00").getTime() : new Date(e).getTime(); }
  function startMs(v) { return !v.start ? null : isDateOnly(v.start) ? new Date(v.start + "T00:00:00+08:00").getTime() : new Date(v.start).getTime(); }
  function dlMs(v) { return !v.deadline ? null : isDateOnly(v.deadline) ? new Date(v.deadline + "T23:59:59+08:00").getTime() : new Date(v.deadline).getTime(); }

  /* status line: 进行中 / 今天开始 / N 天后 / 已结束 + registration warning (<= 3 days) or 已截止 */
  function statusHTML(v, l) {
    var now = Date.now(), out = [], s = startMs(v), e = endMs(v), tz = v.tz || "Asia/Shanghai";
    if (s != null && !isNaN(s)) {
      if (e != null && e < now) out.push('<span class="ydp-st ydp-end">' + esc(T("ended", l)) + "</span>");
      else if (s <= now) out.push('<span class="ydp-st">' + esc(T("live", l)) + "</span>");
      else {
        var diff = P(v.start, tz).day - parts(now, tz).day;
        out.push('<span class="ydp-st">' + esc(diff <= 0 ? T("today", l) : diff === 1 ? T("tomorrow", l) : N("inDays", diff, l)) + "</span>");
      }
    }
    var dl = dlMs(v);
    if (dl != null && !isNaN(dl) && !(e != null && e < now)) {
      var dd = Math.ceil((dl - now) / DAY);
      if (dl < now) out.push('<span class="ydp-st ydp-closed">' + esc(T("dlClosed", l)) + "</span>");
      else if (dd <= 3) out.push('<span class="ydp-warn">' + esc(dd <= 0 ? T("dlToday", l) : N("dlLeft", dd, l)) + "</span>");
    }
    return out.join("");
  }

  /* summary: split long text into paragraphs on 。；; and newlines, then regroup so no paragraph is a fragment */
  function paragraphs(text) {
    text = String(text || "").trim(); if (!text) return [];
    // CJK: break after 。；！？; Latin / Cyrillic: only after . ! ? ; followed by a capital, so no paragraph starts lowercase
    var bits = text.replace(/([。；！？])\s*/g, "$1\n").replace(/([.!?;])\s+(?=[A-ZА-ЯЁ0-9"«(])/g, "$1\n").split(/\n+/).map(function (x) { return x.trim(); }).filter(Boolean);
    if (text.length < 140 || bits.length < 2) return text.split(/\n+/).map(function (x) { return x.trim(); }).filter(Boolean);
    var out = [], cur = "";
    bits.forEach(function (b) {
      cur += (cur && !/[\u3000-\u303f\uff00-\uffef]$/.test(cur) ? " " : "") + b;
      if (cur.length >= 70) { out.push(cur); cur = ""; }
    });
    if (cur) { if (out.length && cur.length < 30) out[out.length - 1] += (/[\u3000-\u303f\uff00-\uffef]$/.test(out[out.length - 1]) ? "" : " ") + cur; else out.push(cur); }
    return out.map(function (p) { return p.replace(/；$/, "。").replace(/;$/, "."); });
  }

  /* ---------- .ics for items the page has no generator for (hackathons: all-day) ---------- */
  function icsDownload(o) {
    if (!o.start) return;
    var fmt = function (x) { return x.toISOString().replace(/[-:]/g, "").split(".")[0] + "Z"; };
    var day = function (s) { return s.replace(/-/g, ""); };
    var dtS, dtE;
    if (isDateOnly(o.start)) {
      var endD = new Date((o.end && isDateOnly(o.end) ? o.end : o.start) + "T00:00:00Z"); endD.setUTCDate(endD.getUTCDate() + 1);
      dtS = "DTSTART;VALUE=DATE:" + day(o.start); dtE = "DTEND;VALUE=DATE:" + endD.toISOString().slice(0, 10).replace(/-/g, "");
    } else {
      var st = new Date(o.start), et = o.end ? new Date(o.end) : new Date(st.getTime() + 2 * 3600e3);
      dtS = "DTSTART:" + fmt(st); dtE = "DTEND:" + fmt(et);
    }
    var clean = function (s) { return String(s || "").replace(/\\/g, "\\\\").replace(/\n/g, "\\n").replace(/([,;])/g, "\\$1"); };
    var ical = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Yat's List//NONSGML v1.0//EN", "BEGIN:VEVENT", "UID:" + (o.url || o.title),
      "DTSTAMP:" + fmt(new Date()), dtS, dtE, "SUMMARY:" + clean(o.title), "DESCRIPTION:" + clean((o.desc ? o.desc + "\n\n" : "") + (o.url || "")),
      "LOCATION:" + clean(o.loc), "URL:" + (o.url || ""), "END:VEVENT", "END:VCALENDAR"].join("\r\n");
    var a = d.createElement("a");
    a.href = URL.createObjectURL(new Blob([ical], { type: "text/calendar;charset=utf-8" }));
    a.download = (o.title || "event").replace(/[\\/:*?"<>|]+/g, " ").slice(0, 80) + ".ics";
    d.body.appendChild(a); a.click(); setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }

  function copyText(text, btn, l) {
    var done = function () {
      if (!btn) return; var t0 = btn.getAttribute("data-label") || btn.textContent; btn.setAttribute("data-label", t0);
      btn.textContent = T("copied", l); btn.classList.add("ydp-ok");
      clearTimeout(btn._ydpT); btn._ydpT = setTimeout(function () { btn.textContent = t0; btn.classList.remove("ydp-ok"); }, 1500);
    };
    var fallback = function () {
      var ta = d.createElement("textarea"); ta.value = text; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;top:0;left:0;opacity:0";
      d.body.appendChild(ta); ta.select(); try { d.execCommand("copy"); } catch (e) {} ta.remove(); done();
    };
    if (navigator.clipboard && window.isSecureContext !== false) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
  }
  function abs(u) { try { return new URL(u, location.origin).href; } catch (e) { return u; } }

  /* ---------- article markup (same structure as tools/detail_common.py) ---------- */
  function row(label, html) { return html ? "<dt>" + esc(label) + "</dt><dd>" + html + "</dd>" : ""; }
  function sub(items) { items = items.filter(Boolean); return items.length ? '<span class="ydp-sub">' + items.join('<span class="ydp-dot">·</span>') + "</span>" : ""; }
  function articleHTML(v, cfg, l) {
    var hack = cfg.kind === "hackathon", h = [];
    var chips = (hack ? [T("hack", l)] : []).concat(v.chips || []).filter(function (c, i, a) { return c && a.indexOf(c) === i; });
    if (chips.length) h.push('<ul class="ydp-kicker">' + chips.map(function (c) { return '<li class="ydp-chip">' + esc(c) + "</li>"; }).join("") + "</ul>");
    h.push('<h2 class="ydp-title" id="ydp-title">' + esc(v.title) + "</h2>");
    var st = statusHTML(v, l);
    h.push('<p class="ydp-status"' + (st ? "" : " hidden") + ">" + st + "</p>");
    var calBtn = v.start ? '<button type="button" class="ydp-link" data-ydp-act="ics">' + esc(T("cal", l)) + "</button>" : "";
    var timeSub = sub([v.tzKey && v.start ? esc(T(v.tzKey, l)) : "", calBtn]);
    var f = [];
    f.push(row(T("time", l), esc(fmtRange(v.start, v.end, v.tz, l)) + timeSub));
    if (hack) {
      f.push(row(T("fmtCity", l), esc(v.formatCity)));
      f.push(row(T("prize", l), esc(v.prize)));
      f.push(row(T("dl", l), v.deadline ? esc(fmtRange(v.deadline, null, v.tz, l)) : ""));
      f.push(row(T("topics", l), (v.topics || []).length ? '<span class="ydp-tags">' + v.topics.map(function (t) { return '<span class="ydp-chip">' + esc(t) + "</span>"; }).join("") + "</span>" : ""));
    } else {
      var city = v.city ? ((T("city", l) || {})[v.city] || v.city) : "";
      var placeMain, area = [v.district, city].filter(Boolean).filter(function (x, i, a) { return a.indexOf(x) === i; }).join(" · ");
      if (v.online) { placeMain = esc(T("online", l)) + (v.venue && !/^(线上|線上|online)$/i.test(v.venue) ? " · " + esc(v.venue) : ""); area = ""; }
      else placeMain = (v.hybrid ? esc(T("online", l)) + " + " : "") + esc(v.venue || T("tba", l));
      f.push(row(T("place", l), placeMain + sub([esc(area), v.mapUrl ? '<a href="' + esc(v.mapUrl) + '" target="_blank" rel="noopener">' + esc(T("map", l)) + " ↗</a>" : ""])));
      f.push(row(T("org", l), esc(v.organizer)));
      f.push(row(T("fee", l), esc(v.fee)));
      f.push(row(T("dl", l), v.deadline ? esc(fmtRange(v.deadline, null, v.tz, l)) : ""));
    }
    h.push('<dl class="ydp-facts">' + f.join("") + "</dl>");
    var ps = paragraphs(v.summary);
    if (ps.length) h.push('<section class="ydp-sec"><h3>' + esc(T("about", l)) + "</h3>" + ps.map(function (p) { return "<p>" + esc(p) + "</p>"; }).join("") + "</section>");
    h.push('<div class="ydp-kbslot"></div>');
    if ((v.agenda || []).length) {
      h.push('<section class="ydp-sec"><h3>' + esc(T("agenda", l)) + '</h3><ol class="ydp-agenda">' + v.agenda.map(function (a) {
        return '<li><span class="ydp-at">' + esc(a.time || "") + '</span><span class="ydp-ai">' + esc(a.title || "") + (a.who ? '<span class="ydp-aw">' + esc(a.who) + "</span>" : "") + "</span></li>";
      }).join("") + "</ol></section>");
    }
    var acts = ['<a class="ydp-btn ydp-primary" href="' + esc(v.url) + '" target="_blank" rel="noopener">' + esc(T("reg", l)) + "</a>"];
    if (v.detailUrl) acts.push('<a class="ydp-btn" href="' + esc(v.detailUrl) + '">' + esc(T("open", l)) + "</a>");
    acts.push('<button type="button" class="ydp-btn" data-ydp-act="copy">' + esc(T("copy", l)) + "</button>");
    if (v.start) acts.push('<button type="button" class="ydp-btn" data-ydp-act="ics">' + esc(T("cal", l)) + "</button>");
    acts.push('<button type="button" class="ydp-btn" data-ydp-act="report">' + esc(T("report", l)) + "</button>");
    h.push('<div class="ydp-actions">' + acts.join("") + "</div>");
    h.push('<p class="ydp-foot">' + (v.source ? esc(T("source", l)) + esc(T("sep", l)) + esc(String(v.source).replace(/\s*[（(][^）)]*\d{4}-\d{2}-\d{2}[^）)]*[）)]/g, "").trim()) + " · " : "") + esc(T("note", l)) + "</p>");
    return '<article class="ydp-art" lang="' + (HTML_LANG[l] || l) + '">' + h.join("") + "</article>";
  }

  /* knowledge-base sections (see the header comment) */
  function kbHTML(secs, l) {
    if (!secs || !secs.length) return "";
    var body = secs.map(function (s) {
      var ps = s.paragraphs || String(s.text || "").split(/\n+/);
      return (s.heading ? "<h4>" + esc(s.heading) + "</h4>" : "") + ps.filter(Boolean).map(function (p) { return "<p>" + esc(p) + "</p>"; }).join("");
    }).join("");
    return body ? '<section class="ydp-sec ydp-kb"><h3>' + esc(T("kb", l)) + "</h3>" + body + "</section>" : "";
  }
  function fillKB(slot, dataset, id, l) {
    if (!slot || !window.YLKB || typeof YLKB.get !== "function") return;
    var r; try { r = YLKB.get(dataset, id); } catch (e) { return; }
    var put = function (secs) { if (slot.isConnected) slot.innerHTML = kbHTML(secs, l); };
    if (r && typeof r.then === "function") r.then(put, function () {}); else put(r);
  }

  /* ---------- CSS ---------- */
  var cssReady = new Promise(function (res) {
    var have = d.querySelector('link[rel="stylesheet"][href*="/detail.css"]');
    if (have) { res(); return; }
    var ln = d.createElement("link"); ln.rel = "stylesheet"; ln.href = CSS_HREF;
    ln.onload = ln.onerror = function () { res(); }; setTimeout(res, 2000);
    (d.head || root).appendChild(ln);
  });

  /* ---------- panel ---------- */
  var cfg = window.YL_DETAIL || null, ov = null, sheet, body, hl, xbtn;
  var cur = null, pushed = false, savedY = 0, opener = null, deepDone = false;

  function build() {
    ov = d.createElement("div"); ov.id = "ydp";
    ov.innerHTML = '<div class="ydp-bd" data-ydp-close></div><div class="ydp-sheet" role="dialog" aria-modal="true" aria-labelledby="ydp-title" tabindex="-1">'
      + '<div class="ydp-head"><span class="ydp-hl"></span><button type="button" class="ydp-x" data-ydp-close>✕</button></div><div class="ydp-body"></div></div>';
    d.body.appendChild(ov);
    sheet = ov.querySelector(".ydp-sheet"); body = ov.querySelector(".ydp-body"); hl = ov.querySelector(".ydp-hl"); xbtn = ov.querySelector(".ydp-x");
    ov.addEventListener("click", function (e) {
      if (e.target.closest("[data-ydp-close]")) { e.preventDefault(); requestClose(); return; }
      var b = e.target.closest("[data-ydp-act]"); if (!b || !cur) return;
      var act = b.getAttribute("data-ydp-act");
      if (act === "copy") copyText(abs(cur.v.detailUrl || cur.v.shareUrl || location.href), b);
      else if (act === "ics") { if (cfg.ics) cfg.ics(cur.item); else icsDownload({ title: cur.v.title, start: cur.v.start, end: cur.v.end, url: cur.v.url, desc: cur.v.summary, loc: cur.v.formatCity || cur.v.venue }); }
      else if (act === "report") { if (cfg.report) cfg.report(cur.item); }
    });
    ov.addEventListener("keydown", function (e) {
      if (e.key !== "Tab" || reportOpen()) return;
      var f = [].slice.call(sheet.querySelectorAll('a[href],button:not([disabled]),[tabindex]:not([tabindex="-1"])')).filter(function (x) { return x.offsetParent !== null; });
      if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && (d.activeElement === first || d.activeElement === sheet)) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && d.activeElement === last) { e.preventDefault(); first.focus(); }
    });
  }
  function reportOpen() { var r = d.getElementById("yrep"); return !!(r && r.classList.contains("open")); }
  function isOpen() { return !!ov && ov.classList.contains("open"); }

  function render() {
    if (!cur) return;
    var l = lang();
    var v = cfg.view(cur.item) || {};
    v.detailUrl = cfg.detailUrl ? cfg.detailUrl(cur.item) : null;
    v.shareUrl = location.pathname.replace(/[^/]*$/, "") + "?open=" + encodeURIComponent(cur.id);
    cur.v = v;
    hl.textContent = T(cfg.kind === "hackathon" ? "hackathon" : "event", l);
    xbtn.setAttribute("aria-label", T("close", l)); xbtn.title = T("close", l);
    body.innerHTML = articleHTML(v, cfg, l);
    fillKB(body.querySelector(".ydp-kbslot"), cfg.dataset, cur.id, l);
  }

  function open(id, o) {
    o = o || {};
    if (!cfg) return false;
    var item = cfg.find(id); if (!item) return false;
    if (!ov) build();
    var was = isOpen();
    cur = { id: id, item: item };
    if (!was) { savedY = window.scrollY || root.scrollTop || 0; opener = o.opener || d.activeElement; }
    render();
    body.scrollTop = 0;
    if (!o.fromPop) {
      var url = cur.v.detailUrl || cur.v.shareUrl;
      try { history.pushState({ ydp: id }, "", url); pushed = true; } catch (e) { pushed = false; }
    } else pushed = true;
    cssReady.then(function () {
      if (!cur || cur.id !== id) return;
      root.classList.add("ydp-lock"); ov.classList.add("open");
      requestAnimationFrame(function () { requestAnimationFrame(function () { ov.classList.add("in"); }); });
      try { sheet.focus({ preventScroll: true }); } catch (e) {}
    });
    return true;
  }
  function close() {
    if (!ov) return;
    ov.classList.remove("in", "open"); root.classList.remove("ydp-lock");
    cur = null; pushed = false;
    try { window.scrollTo({ top: savedY, behavior: "instant" }); } catch (e) { window.scrollTo(0, savedY); } /* html has scroll-behavior:smooth */
    if (opener && opener.focus && d.contains(opener)) { try { opener.focus({ preventScroll: true }); } catch (e) {} }
    opener = null;
  }
  /* ✕ / Esc / backdrop: step back through the history entry we pushed (popstate then closes) */
  function requestClose() {
    if (pushed && history.state && history.state.ydp) { history.back(); setTimeout(function () { if (isOpen() && !(history.state && history.state.ydp)) close(); }, 400); }
    else close();
  }

  function onClick(e) {
    if (!cfg || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.target.closest && e.target.closest("a[href]"); if (!a || a.target === "_blank") return;
    if (!a.closest(cfg.scope || "#list")) return;
    var id = cfg.match(a.getAttribute("href")); if (!id) return;
    if (open(id, { opener: a })) e.preventDefault();
  }

  function deepLink() {
    if (deepDone || !cfg) return;
    var id = null; try { id = new URLSearchParams(location.search).get("open"); } catch (e) {}
    if (!id) { deepDone = true; return; }
    if (!cfg.find(id)) return; /* data not loaded yet: dataReady() retries */
    deepDone = true;
    /* drop ?open= from the list URL so Back lands on the plain list, then push the detail URL */
    try { var u = new URL(location.href); u.searchParams.delete("open"); history.replaceState(history.state, "", u.pathname + u.search + u.hash); } catch (e) {}
    open(id);
  }

  /* ---------- standalone pages ---------- */
  function enhance(scope) {
    [].forEach.call((scope || d).querySelectorAll(".ydp-art[data-static]"), function (art) {
      var l = S[art.getAttribute("data-lang")] ? art.getAttribute("data-lang") : lang(), ds = art.dataset;
      var st = art.querySelector(".ydp-status");
      if (st) { var html = statusHTML({ start: ds.start, end: ds.end, deadline: ds.deadline, tz: ds.tz }, l); st.innerHTML = html; st.hidden = !html; }
    });
  }
  d.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest(".ydp-art[data-static] [data-ydp-act]"); if (!b) return;
    var art = b.closest(".ydp-art"), ds = art.dataset, l = S[ds.lang] ? ds.lang : lang(), act = b.getAttribute("data-ydp-act");
    if (act === "copy") copyText(ds.page ? abs(ds.page) : location.href.split("?")[0], b, l);
    else if (act === "ics") icsDownload({ title: ds.title, start: ds.start, end: ds.end, url: ds.url, loc: ds.loc, desc: ds.desc });
  });

  window.YLDetail = {
    open: function (id) { return open(id); }, close: requestClose, enhance: enhance, ics: icsDownload,
    dataReady: function () { deepLink(); if (isOpen()) render(); },
    _S: S
  };

  if (cfg) {
    d.addEventListener("click", onClick);
    window.addEventListener("popstate", function (e) {
      var st = e.state;
      if (st && st.ydp) { if (!isOpen() || !cur || cur.id !== st.ydp) open(st.ydp, { fromPop: true }); }
      else if (isOpen()) close();
    });
    /* capture phase: runs before /report-ui.js closes its modal, so one Esc closes only the topmost layer */
    d.addEventListener("keydown", function (e) { if (e.key === "Escape" && isOpen() && !reportOpen()) { e.preventDefault(); requestClose(); } }, true);
    if (window.YL && YL.onLang) YL.onLang(function () { setTimeout(function () { if (isOpen()) render(); }, 0); });
    deepLink();
  }
  enhance(d);
})();
