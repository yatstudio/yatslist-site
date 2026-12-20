/* Yat's List: list counts + "new today" from /stats.json.
   Fills <div class="ylstat" data-list="..."> and adds a count badge to the 黑客松 menu link
   and the homepage hackathon banner (<a class="hackhero">).
   City cards: <a class="hackhero cityhero" data-city="sz|hk"> link the other city's page with its count
   (sz: lists.events, hk: lists.hkevents).
   Optional data-week="N" on .ylstat (set by the page from its own data: events starting in the next 7 days) adds
   "本周 N 场" after the stats.json figures; the page calls YLStats.render() after setting it. */
(function () {
  var U = {
    zh: { events: "场活动在列", hk: "场香港活动在列", hkevents: "场活动在列", hackathons: "场黑客松正在报名", talks: "场谈话", vps: "个套餐", xlist: "位", expat: "场活动", remote: "个岗位", nomadlist: "座城市", notes: "篇笔记",
      today: "今日新增", last: "最近新增", week: "近 7 天", upcoming: function (n) { return "本周 " + n + " 场"; }, none: "今日暂无新增",
      hackTitle: "全球黑客松", hackSub: function (n) { return n + " 场正在报名，每天核实更新"; }, makerTitle: "创客嘉年华", makerSub: "展商名录、展位图与工作坊", go: "去看 →",
      chtfTitle: "高交会专题", chtfSub: "11月26–28日 · 深圳国际会展中心（宝安）· 4 场同期活动 + 1,529 家展商展位查询",
      szTitle: "深圳活动", szSub: "AI、创业、科技、跨境活动，每天核实更新", hkTitle: "香港活动", hkSub: "香港全量活动，多语言，按行政区筛选" },
    tw: { events: "場活動在列", hk: "場香港活動在列", hkevents: "場活動在列", hackathons: "場黑客松正在報名", talks: "場談話", vps: "個套餐", xlist: "位", expat: "場活動", remote: "個崗位", nomadlist: "座城市", notes: "篇筆記",
      today: "今日新增", last: "最近新增", week: "近 7 天", upcoming: function (n) { return "本週 " + n + " 場"; }, none: "今日暫無新增",
      hackTitle: "全球黑客松", hackSub: function (n) { return n + " 場正在報名，每天核實更新"; }, makerTitle: "創客嘉年華", makerSub: "展商名錄、展位圖與工作坊", go: "去看 →",
      chtfTitle: "高交會專題", chtfSub: "11月26–28日 · 深圳國際會展中心（寶安）· 4 場同期活動 + 1,529 家展商展位查詢",
      szTitle: "深圳活動", szSub: "AI、創業、科技、跨境活動，每天核實更新", hkTitle: "香港活動", hkSub: "香港全量活動，多語言，按行政區篩選" },
    en: { events: "events listed", hk: "Hong Kong events listed", hkevents: "events listed", hackathons: "hackathons open", talks: "talks", vps: "plans", xlist: "people", expat: "events", remote: "jobs", nomadlist: "cities", notes: "notes",
      today: "New today", last: "Last added", week: "Last 7 days", upcoming: function (n) { return n + " this week"; }, none: "Nothing new yet today",
      hackTitle: "Global hackathons", hackSub: function (n) { return n + " open for registration, verified daily"; }, makerTitle: "Maker Faire", makerSub: "Exhibitors, booth map and workshops", go: "Browse →",
      chtfTitle: "CHTF 2026 topic", chtfSub: "Nov 26–28 · Shenzhen World Exhibition & Convention Center · 4 events + 1,529 exhibitors with booth lookup",
      szTitle: "Shenzhen events", szSub: "AI, startup, tech and cross-border events, verified daily", hkTitle: "Hong Kong events", hkSub: "All Hong Kong events, multilingual, by district" },
    ja:{events:"件のイベントを掲載中",hk:"件の香港イベントを掲載中",hkevents:"件のイベントを掲載中",hackathons:"件のハッカソンが募集中",talks:"件のトーク",vps:"件のプラン",xlist:"人",expat:"件のイベント",remote:"件の求人",nomadlist:"都市",notes:"件のノート",today:"本日の新着",last:"最近の追加",week:"過去7日間",upcoming:function (n) { return "今週 " + n + " 件"; },none:"本日の新着はまだありません",hackTitle:"世界のハッカソン",hackSub:function (n) { return n + " 件が受付中・毎日確認して更新"; },makerTitle:"Maker Faire",makerSub:"出展者一覧・会場マップ・ワークショップ",go:"見る →",chtfTitle:"CHTF 2026 特集",chtfSub:"11月26～28日 · 深セン国際会展中心（宝安）· 同時開催イベント4件 + 出展者1,529社のブース検索",szTitle:"深センのイベント",szSub:"AI・スタートアップ・テック・越境ECのイベントを毎日確認して更新",hkTitle:"香港のイベント",hkSub: "香港の全イベント・多言語・地区別"},
    ko:{events:"개 이벤트 등록됨",hk:"개 홍콩 이벤트 등록됨",hkevents:"개 이벤트 등록됨",hackathons:"개 해커톤 접수 중",talks:"개 토크",vps:"개 요금제",xlist:"명",expat:"개 이벤트",remote:"개 채용 공고",nomadlist:"개 도시",notes:"개 노트",today:"오늘 추가됨",last:"최근 추가됨",week:"최근 7일",upcoming:function (n) { return "이번 주 " + n + "개"; },none:"오늘은 아직 새로 추가된 항목이 없어요",hackTitle:"글로벌 해커톤",hackSub:function (n) { return n + "개 신청 접수 중, 매일 확인·업데이트"; },makerTitle:"Maker Faire",makerSub:"참가업체 목록, 부스 지도와 워크숍",go:"보러 가기 →",chtfTitle:"CHTF 2026 특집",chtfSub:"11월 26–28일 · 선전 국제컨벤션전시센터 · 동시 개최 이벤트 4개 + 참가업체 1,529곳 부스 검색",szTitle:"선전 이벤트",szSub:"AI, 스타트업, 테크, 크로스보더 이벤트를 매일 확인해 업데이트해요",hkTitle:"홍콩 이벤트",hkSub: "홍콩 전체 이벤트, 다국어, 지역별"},
    hi:{events:"इवेंट सूची में",hk:"हांगकांग इवेंट सूची में",hkevents:"इवेंट सूची में",hackathons:"हैकाथॉन में रजिस्ट्रेशन खुला",talks:"टॉक",vps:"प्लान",xlist:"लोग",expat:"इवेंट",remote:"नौकरियाँ",nomadlist:"शहर",notes:"नोट्स",today:"आज नए",last:"हाल में जोड़े",week:"पिछले 7 दिन",upcoming:function (n) { return "इस हफ़्ते " + n; },none:"आज अभी कुछ नया नहीं",hackTitle:"दुनिया भर के हैकाथॉन",hackSub:function (n) { return n + " में रजिस्ट्रेशन खुला, रोज़ जाँच कर अपडेट"; },makerTitle:"Maker Faire",makerSub:"प्रदर्शकों की सूची, बूथ का नक्शा और कार्यशालाएँ",go:"देखें →",chtfTitle:"CHTF 2026 विशेष",chtfSub:"26–28 नवंबर · शेन्ज़ेन वर्ल्ड एग्ज़िबिशन एंड कन्वेंशन सेंटर · 4 इवेंट + 1,529 प्रदर्शकों के बूथ खोजें",szTitle:"शेन्ज़ेन के इवेंट",szSub:"AI, स्टार्टअप, टेक और क्रॉस-बॉर्डर इवेंट, रोज़ जाँच कर अपडेट",hkTitle:"हांगकांग के इवेंट",hkSub: "हांगकांग के सभी इवेंट, कई भाषाओं में, ज़िले के अनुसार"},
    ru:{events:function (n) { return ru(n, "событие", "события", "событий") + " в списке"; },hk:function (n) { return ru(n, "событие", "события", "событий") + " в Гонконге"; },hkevents:function (n) { return ru(n, "событие", "события", "событий") + " в списке"; },hackathons:function (n) { return ru(n, "хакатон открыт", "хакатона открыты", "хакатонов открыты") + " для регистрации"; },talks:function (n) { return ru(n, "выступление", "выступления", "выступлений"); },vps:function (n) { return ru(n, "тариф", "тарифа", "тарифов"); },xlist:function (n) { return ru(n, "человек", "человека", "человек"); },expat:function (n) { return ru(n, "событие", "события", "событий"); },remote:function (n) { return ru(n, "вакансия", "вакансии", "вакансий"); },nomadlist:function (n) { return ru(n, "город", "города", "городов"); },notes:function (n) { return ru(n, "заметка", "заметки", "заметок"); },today:"Новое сегодня",last:"Недавно добавлено",week:"За 7 дней",upcoming:function (n) { return "На этой неделе: " + n; },none:"Сегодня пока ничего нового",hackTitle:"Хакатоны по всему миру",hackSub:function (n) { return "Открыта регистрация: " + n + ", проверяем каждый день"; },makerTitle:"Maker Faire",makerSub:"Список экспонентов, схема стендов и мастер-классы",go:"Смотреть →",chtfTitle:"CHTF 2026: спецраздел",chtfSub:"26–28 ноября · Shenzhen World Exhibition & Convention Center · 4 события + поиск стендов 1529 экспонентов",szTitle:"События в Шэньчжэне",szSub:"AI, стартапы, технологии и трансграничная торговля, проверяем каждый день",hkTitle:"События в Гонконге",hkSub: "Все события Гонконга, на разных языках, по районам"}
  };
  /* Russian plural after a number: 1 событие, 2–4 события, 5+ and 11–14 событий */
  function ru(n, one, few, many) { var a = Math.abs(n) % 100, b = a % 10; return a > 10 && a < 20 ? many : b === 1 ? one : b >= 2 && b <= 4 ? few : many; }
  function lab(v, n) { return typeof v === "function" ? v(n) : v || ""; }
  function lang() { var l = window.YL && YL.lang; if (!l) try { l = localStorage.getItem("szLang"); } catch (e) {} return U[l] ? l : "zh"; }
  function md(d, L) { var m = +d.slice(5, 7), dd = +d.slice(8, 10); return L === "en" ? ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][m - 1] + " " + dd : L === "ko" ? m + "월 " + dd + "일" : L === "hi" || L === "ru" ? new Date(Date.UTC(2000, m - 1, dd)).toLocaleDateString(L === "hi" ? "hi-IN" : "ru-RU", { month: "short", day: "numeric", timeZone: "UTC" }) : m + "月" + dd + "日"; }
  // .ylstat is styled only here (one copy for every page). The row wraps between items; an item wider than the row breaks inside itself.
  var css = ".ylstat{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 14px;margin:10px 0 0;max-width:100%;min-width:0;font-size:.88rem;color:var(--ink-sec,#8b98a5);font-variant-numeric:tabular-nums}" +
    ".ylstat>span{min-width:0;max-width:100%;overflow-wrap:anywhere}.ylstat .up{flex-wrap:wrap}" +
    ".ylstat:empty{display:none}.ylstat .n{font-size:1.5rem;font-weight:800;color:var(--ink,#e6edf3);letter-spacing:-.01em;margin-right:4px}" +
    ".ylstat .up{display:inline-flex;align-items:baseline;gap:4px;color:var(--green,#2ee6a8);font-weight:700;background:rgba(46,230,168,.10);border:1px solid rgba(46,230,168,.35);border-radius:999px;padding:1px 10px}" +
    ".ylstat .up b{font-size:1rem}.ylstat .up.quiet{color:var(--ink-sec,#8b98a5);background:none;border-color:var(--border,rgba(255,255,255,.08));font-weight:600}" +
    ".ylstat .wk{color:var(--ink-ter,#6a737d)}.ylstat .wk-up{color:var(--ink-sec,#8b98a5)}" +
    ".navbadge{display:inline-block;margin-left:5px;padding:0 6px;border-radius:999px;background:var(--green,#2ee6a8);color:#06281c;font-size:.7rem;font-weight:800;line-height:1.55;vertical-align:1px;font-variant-numeric:tabular-nums}" +
    ".hackhero{display:flex;align-items:center;gap:14px;margin:0 0 14px;padding:14px 18px;border-radius:14px;text-decoration:none;color:var(--ink,#e6edf3);background:linear-gradient(90deg,rgba(46,230,168,.16),rgba(46,230,168,.04));border:1px solid rgba(46,230,168,.45)}" +
    ".hackhero:hover{border-color:var(--green,#2ee6a8)}.hackhero .hn{font-size:2rem;font-weight:800;color:var(--green,#2ee6a8);line-height:1;font-variant-numeric:tabular-nums}" +
    ".hackhero .ht{flex:1;min-width:0}.hackhero .ht b{display:block;font-size:1rem}.hackhero .ht span{display:block;font-size:.84rem;color:var(--ink-sec,#8b98a5)}" +
    ".hackhero .hup{color:var(--green,#2ee6a8);font-weight:700}.hackhero .hgo{flex:0 0 auto;font-weight:700;color:var(--green,#2ee6a8);white-space:nowrap}" +
    "[data-theme=light] .ylstat .up{background:rgba(10,125,85,.07)}[data-theme=light] .navbadge{color:#fff}" +
    "[data-theme=light] .hackhero{background:linear-gradient(90deg,rgba(10,125,85,.10),rgba(10,125,85,.02))}" +
    ".hackhero:empty{display:none}" +
    "@media (max-width:820px){.ylstat{gap:4px 10px;font-size:.84rem}}" +
    "@media (max-width:640px){.ylstat .n{font-size:1.3rem}.hackhero{padding:12px 14px;gap:12px}.hackhero .hn{font-size:1.6rem}.hackhero .hgo{display:none}}";
  var st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
  var S = null;
  function expirePromos(today) {
    document.querySelectorAll(".promos [data-end], a.hackhero[data-end], a.chtfhero").forEach(function (promo) {
      var end = promo.getAttribute("data-end");
      if (end === null) end = "2026-11-28"; // Legacy CHTF banners predate data-end.
      if (/^\d{4}-\d{2}-\d{2}$/.test(end) && today > end) promo.style.display = "none";
    });
    document.querySelectorAll(".promos").forEach(function (group) {
      var allHidden = Array.from(group.children).every(function (child) {
        return child.hidden || child.style.display === "none";
      });
      if (allHidden) group.style.display = "none";
    });
  }
  function render() {
    var today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
    expirePromos(today);
    var L = lang(), T = U[L];
    var maker = S && S.lists && S.lists.makerfaire;
    var makerCard = document.querySelector("a.makerfairehero");
    if (makerCard) {
      var count = maker && Number.isSafeInteger(maker.total) && maker.total > 0 ? '<span class="hn">' + maker.total + '</span>' : "";
      makerCard.innerHTML = count + '<span class="ht"><b>' + T.makerTitle + "</b><span>" + T.makerSub + '</span></span><span class="hgo">' + T.go + "</span>";
    }
    if (!S) return;
    // stats.json is rebuilt on each data push; after midnight (Shanghai) yesterday's "new today" no longer counts
    var stale = S.today !== today;
    document.querySelectorAll(".ylstat[data-list]").forEach(function (el) {
      var s = S.lists[el.getAttribute("data-list")]; if (!s) return;
      if (el.hasAttribute("data-compact")) {
        var total = L === "zh" ? "共 " + s.total + " 场" : L === "tw" ? "共 " + s.total + " 場" :
          L === "en" ? s.total + (s.total === 1 ? " event" : " events") : s.total + " " + lab(T[el.getAttribute("data-list")], s.total);
        var week = el.getAttribute("data-week");
        el.textContent = total + (week === null ? "" : " · " + T.upcoming(+week));
        return;
      }
      if (stale) s = Object.assign({}, s, { new_today: 0 });
      var h = '<span><span class="n">' + s.total + "</span>" + lab(T[el.getAttribute("data-list")], s.total) + "</span>";
      if (s.new_today) h += '<span class="up">' + T.today + " <b>+" + s.new_today + "</b></span>";
      else if (s.last_new_day) h += '<span class="up quiet">' + T.last + " +" + s.last_new_count + " · " + md(s.last_new_day, L) + "</span>";
      if (s.new_7d && s.new_7d !== s.new_today) h += '<span class="wk">' + T.week + " +" + s.new_7d + "</span>";
      var wk = el.getAttribute("data-week");
      if (wk !== null && wk !== "" && !isNaN(+wk)) h += '<span class="wk wk-up">' + T.upcoming(+wk) + "</span>";
      el.innerHTML = h;
    });
    var hk = S.lists.hackathons; if (hk && stale) hk = Object.assign({}, hk, { new_today: 0 });
    if (hk) {
      document.querySelectorAll("a.hackhero:not(.chtfhero):not(.cityhero):not(.makerfairehero)").forEach(function (a) {
        a.innerHTML = '<span class="hn">' + hk.total + '</span><span class="ht"><b>' + T.hackTitle + "</b><span>" + T.hackSub(hk.total) +
          (hk.new_today ? ' · <span class="hup">' + T.today + " +" + hk.new_today + "</span>" : "") + '</span></span><span class="hgo">' + T.go + "</span>";
      });
    }
    // city cards: the other city's list and its size
    document.querySelectorAll("a.cityhero[data-city]").forEach(function (a) {
      var c = a.getAttribute("data-city"), s = S.lists[c === "hk" ? "hkevents" : "events"];
      if (!s || !(c === "hk" || c === "sz")) return;
      a.innerHTML = '<span class="hn">' + s.total + '</span><span class="ht"><b>' + T[c + "Title"] + "</b><span>" + T[c + "Sub"] + '</span></span><span class="hgo">' + T.go + "</span>";
    });
    document.querySelectorAll("a.chtfhero").forEach(function (a) {
      if (a.style.display === "none") return;
      a.innerHTML = '<span class="hn">1529</span><span class="ht"><b>' + T.chtfTitle + "</b><span>" + T.chtfSub + '</span></span><span class="hgo">' + T.go + "</span>";
    });
  }
  window.YLStats = { render: render };
  render();
  fetch("/stats.json").then(function (r) { return r.json(); }).then(function (j) { S = j; render(); }).catch(function () {});
  // re-render after a language switch (pages set szLang, then re-render their own text)
  document.addEventListener("click", function (e) { if (e.target.closest && e.target.closest("[data-setlang]")) setTimeout(render, 0); });
  document.addEventListener("yl:lang", function () { setTimeout(render, 0); });
  document.addEventListener("change", function (e) { if (e.target.classList && e.target.classList.contains("langsel")) setTimeout(render, 0); });
})();
