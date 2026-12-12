/* Yat's List · shared submit modal + modal shell for /szevents/, /hkevents/, /hackathons/, their detail pages, /talks/ (all languages), /topics/.
   Self-contained: injects its own CSS (hackathons does not load /events.css). Bump ?v= in these pages and tools/detail_common.py when you change it.
   Page setup (inline or /submit-{sz,hk,hackathon}.js with localized labels for [data-yl-submit]):
     window.YL_SUBMIT = { kind: "event" | "hackathon" | "talk" | "topic", city: "sz" | "hk", prompt: function (lang) { return "…"; } };
   API: YLSubmit.open() / YLSubmit.close() — the 「提交活动 / 提交黑客松 / 提交谈话 / 提交专题」 modal (Agent tab + email tab).
        Kinds event / hackathon / topic also get a second 「网页填写」 tab: a form that POSTs to https://submit.yatslist.com
        (/v1/events, /v1/hackathons; topics go to /v1/events with event.kind = "topic"), channel "web". The success view shows
        id + edit_key once; with 「保存在这个浏览器」 ticked it appends {id, edit_key, title, kind, ts} to localStorage "yl_submissions".
        Talks stay Agent / email only (no talk endpoint on the server).
        YLSubmit.copy(text, button) — copy with 「复制 → 已复制」 feedback on the button.
   It also upgrades the page's own subscribe modal (#ovl): mobile bottom sheet, body scroll lock, back button closes it,
   localized ✕ / 复制 / 定制示例 labels. */
(function () {
  "use strict";
  var d = document, EMAIL = "event.submit@yatslist.com";
  var COPY_SVG = '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false"><rect x="9" y="9" width="11" height="11" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M5 15V5a2 2 0 0 1 2-2h8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
  var L = {
    zh: { close: "关闭", copy: "复制", copied: "已复制", tabAgent: "用 Agent 提交", tabMail: "用邮件提交", openMail: "打开邮件",
      lead: "复制下面这段发给你的 Agent，它会帮你整理并提交。", mailNote: "只需官方链接，我们核实后收录。", copyMail: "复制邮箱", ex: "✏️ 定制示例",
      event: { title: "提交活动", note: "把【】里换成活动名和官方链接", subject: "活动投稿", body: "活动名：\n官方链接：\n时间：\n地点：\n" },
      hackathon: { title: "提交黑客松", note: "把【】里换成比赛名和官方链接", subject: "黑客松投稿", body: "比赛名：\n官方链接：\n时间：\n地点：\n" },
      talk: { title: "提交谈话 / 投稿纪要", note: "把【】里换成谈话名称和原始链接", subject: "谈话投稿", body: "谈话名称：\n原始链接：\n日期：\n主持人 / 嘉宾：\n" },
      topic: { title: "提交专题", note: "把【】里换成专题信息", subject: "【专题投稿】", body: "专题名称：\n日期：\n城市：\n官方链接：\n完整日程链接：\n主办方联系方式：\n" },
      hk: "（香港）" },
    tw: { close: "關閉", copy: "複製", copied: "已複製", tabAgent: "用 Agent 提交", tabMail: "用電郵提交", openMail: "打開郵件",
      lead: "複製下面這段發給你的 Agent，它會幫你整理並提交。", mailNote: "只需官方連結，我們核實後收錄。", copyMail: "複製信箱", ex: "✏️ 定製示例",
      event: { title: "提交活動", note: "把【】裡換成活動名和官方連結", subject: "活動投稿", body: "活動名：\n官方連結：\n時間：\n地點：\n" },
      hackathon: { title: "提交黑客松", note: "把【】裡換成比賽名和官方連結", subject: "黑客松投稿", body: "比賽名：\n官方連結：\n時間：\n地點：\n" },
      talk: { title: "提交談話 / 投稿紀要", note: "把【】裡換成談話名稱和原始連結", subject: "談話投稿", body: "談話名稱：\n原始連結：\n日期：\n主持人 / 嘉賓：\n" },
      topic: { title: "提交專題", note: "把【】裡換成專題資訊", subject: "【专题投稿】", body: "專題名稱：\n日期：\n城市：\n官方連結：\n完整日程連結：\n主辦方聯絡方式：\n" },
      hk: "（香港）" },
    en: { close: "Close", copy: "Copy", copied: "Copied", tabAgent: "Via your Agent", tabMail: "By email", openMail: "Open email",
      lead: "Copy this and send it to your Agent. It will check the details and submit for you.", mailNote: "The official link is enough. We verify it before listing.", copyMail: "Copy email address", ex: "✏️ Customization examples",
      event: { title: "Submit an event", note: "Replace the [ ] part with the event name and official link", subject: "Event submission", body: "Event name:\nOfficial link:\nDate & time:\nVenue:\n" },
      hackathon: { title: "Submit a hackathon", note: "Replace the [ ] part with the hackathon name and official link", subject: "Hackathon submission", body: "Hackathon name:\nOfficial link:\nDate & time:\nLocation:\n" },
      talk: { title: "Submit a talk or notes", note: "Replace the [ ] part with the talk title and original link", subject: "Talk submission", body: "Talk title:\nOriginal link:\nDate:\nHost / guests:\n" },
      topic: { title: "Submit a topic", note: "Replace the [ ] parts with the topic details", subject: "【专题投稿】Topic submission", body: "Topic name:\nDates:\nCity:\nOfficial link:\nFull schedule link:\nOrganizer contact:\n" },
      hk: " (Hong Kong)" },
    ja:{close:"閉じる",copy:"コピー",copied:"コピーしました",tabAgent:"Agent で送信",tabMail:"メールで送信",openMail:"メールを開く",lead:"これをコピーして、お使いの Agent に送ってください。内容を確認して、代わりに送信してくれます。",mailNote:"公式リンクだけで大丈夫です。確認したうえで掲載します。",copyMail:"メールアドレスをコピー",ex:"✏️ カスタマイズ例",event:{title:"イベントを投稿",note:"[ ] の部分をイベント名と公式リンクに置き換えてください",subject:"イベント投稿",body:"イベント名：\n公式リンク：\n日時：\n会場：\n"},hackathon:{title:"ハッカソンを投稿",note:"[ ] の部分をハッカソン名と公式リンクに置き換えてください",subject:"ハッカソン投稿",body:"ハッカソン名：\n公式リンク：\n日時：\n開催地：\n"},talk:{title:"トーク・ノートを投稿",note:"[ ] の部分をトークのタイトルと元のリンクに置き換えてください",subject:"トーク投稿",body:"トークのタイトル：\n元のリンク：\n日付：\n司会 / ゲスト：\n"},topic:{title:"特集を投稿",note:"[ ] の部分を特集の詳細に置き換えてください",subject:"【专题投稿】特集投稿",body:"特集名：\n日程：\n都市：\n公式リンク：\n全日程のリンク：\n主催者の連絡先：\n"},hk:"（香港）"},
    ko:{close:"닫기",copy:"복사",copied:"복사됨",tabAgent:"Agent로 제출",tabMail:"이메일로 제출",openMail:"이메일 열기",lead:"아래 내용을 복사해 Agent에게 보내 주세요. Agent가 내용을 확인하고 대신 제출해 드려요.",mailNote:"공식 링크만 있으면 충분해요. 확인한 후 등록해 드려요.",copyMail:"이메일 주소 복사",ex:"✏️ 맞춤 예시",event:{title:"이벤트 제출",note:"[ ] 부분을 이벤트 이름과 공식 링크로 바꿔 주세요",subject:"이벤트 제보",body:"이벤트 이름:\n공식 링크:\n일시:\n장소:\n"},hackathon:{title:"해커톤 제출",note:"[ ] 부분을 해커톤 이름과 공식 링크로 바꿔 주세요",subject:"해커톤 제보",body:"해커톤 이름:\n공식 링크:\n일시:\n장소:\n"},talk:{title:"토크 / 노트 제출",note:"[ ] 부분을 토크 제목과 원본 링크로 바꿔 주세요",subject:"토크 제보",body:"토크 제목:\n원본 링크:\n날짜:\n진행자 / 게스트:\n"},topic:{title:"주제 제출",note:"[ ] 부분을 주제 정보로 바꿔 주세요",subject:"【专题投稿】주제 제보",body:"주제 이름:\n날짜:\n도시:\n공식 링크:\n전체 일정 링크:\n주최 측 연락처:\n"},hk:" (홍콩)"},
    hi:{close:"बंद करें",copy:"कॉपी करें",copied:"कॉपी हो गया",tabAgent:"Agent से भेजें",tabMail:"ईमेल से भेजें",openMail:"ईमेल खोलें",lead:"इसे कॉपी करके अपने Agent को भेजें। वह जानकारी जाँचकर आपकी ओर से सबमिट कर देगा।",mailNote:"सिर्फ़ आधिकारिक लिंक काफ़ी है। हम जाँच करके सूची में जोड़ते हैं।",copyMail:"ईमेल पता कॉपी करें",ex:"✏️ अपने हिसाब से बदलने के उदाहरण",event:{title:"इवेंट सबमिट करें",note:"[ ] वाले हिस्से में इवेंट का नाम और आधिकारिक लिंक डालें",subject:"इवेंट सबमिशन",body:"इवेंट का नाम:\nआधिकारिक लिंक:\nतारीख और समय:\nस्थान:\n"},hackathon:{title:"हैकाथॉन सबमिट करें",note:"[ ] वाले हिस्से में हैकाथॉन का नाम और आधिकारिक लिंक डालें",subject:"हैकाथॉन सबमिशन",body:"हैकाथॉन का नाम:\nआधिकारिक लिंक:\nतारीख और समय:\nस्थान:\n"},talk:{title:"टॉक या नोट्स सबमिट करें",note:"[ ] वाले हिस्से में टॉक का शीर्षक और मूल लिंक डालें",subject:"टॉक सबमिशन",body:"टॉक का शीर्षक:\nमूल लिंक:\nतारीख:\nहोस्ट / मेहमान:\n"},topic:{title:"विषय सबमिट करें",note:"[ ] वाले हिस्सों में विषय की जानकारी डालें",subject:"【专题投稿】विषय सबमिशन",body:"विषय का नाम:\nतारीखें:\nशहर:\nआधिकारिक लिंक:\nपूरे कार्यक्रम का लिंक:\nआयोजक से संपर्क:\n"},hk:" (हांगकांग)"},
    ru:{close:"Закрыть",copy:"Копировать",copied:"Скопировано",tabAgent:"Через Agent",tabMail:"По email",openMail:"Открыть почту",lead:"Скопируйте текст ниже и отправьте своему Agent. Он проверит данные и отправит заявку за вас.",mailNote:"Достаточно официальной ссылки. Мы проверим её перед публикацией.",copyMail:"Копировать адрес",ex:"✏️ Примеры настройки",event:{title:"Добавить событие",note:"Замените часть в [ ] на название события и официальную ссылку",subject:"Заявка на событие",body:"Название события:\nОфициальная ссылка:\nДата и время:\nМесто:\n"},hackathon:{title:"Добавить хакатон",note:"Замените часть в [ ] на название хакатона и официальную ссылку",subject:"Заявка на хакатон",body:"Название хакатона:\nОфициальная ссылка:\nДата и время:\nМесто:\n"},talk:{title:"Добавить выступление или заметки",note:"Замените часть в [ ] на название выступления и исходную ссылку",subject:"Заявка на выступление",body:"Название выступления:\nИсходная ссылка:\nДата:\nВедущий / гости:\n"},topic:{title:"Предложить тему",note:"Замените части в [ ] на данные темы",subject:"【专题投稿】Заявка на тему",body:"Название темы:\nДаты:\nГород:\nОфициальная ссылка:\nСсылка на полную программу:\nКонтакты организатора:\n"},hk:" (Гонконг)"}
  };
  /* 「网页填写」 form strings. One object per language; a missing key falls back to en. To add a language, add a key here and in L. */
  var F = {
    zh: { tab: "网页填写", lead: "直接在这里填写提交，不用注册。带 * 的为必填。",
      title_event: "活动名称", title_hackathon: "黑客松名称", title_topic: "专题名称",
      start: "开始时间", end: "结束时间（选填）", startDate: "开始日期", endDate: "结束日期（选填）", tz: "按{city}当地时间（{tz}）填写",
      city: "城市", venue: "地点", venuePh: "场馆名称或详细地址", url: "官方链接", urlPh: "https://…（主办方的原始页面）",
      organizer: "主办方（选填）", fee: "费用（选填）", feePh: "免费 / ¥99 / 票价见官方页", summary: "简介（选填）", summaryPh: "一两句话：讲什么、谁来讲、适合谁",
      format: "形式", fmtOnline: "线上", fmtOffline: "线下", fmtHybrid: "线上+线下", hcity: "举办城市", hcityPh: "如 深圳 / San Francisco",
      prize: "奖金（选填）", prizePh: "如 总奖金 $10,000", schedule: "完整日程链接（选填）", schedulePh: "议程 / 边会 / 子活动列表的页面",
      email: "联系邮箱（选填）", emailNote: "只用于就这条投稿联系你，不会公开。",
      save: "把编号和 edit_key 保存在这个浏览器", saveNote: "保存在本机（localStorage），以后修改或撤回时用得上。公用电脑请取消勾选。",
      send: "提交", sending: "提交中…",
      e: { required: "请填写这一项", url: "请填 http:// 或 https:// 开头的链接", email: "邮箱格式不对", endBefore: "结束要晚于开始", fix: "请先修改标红的项" },
      err: { rate: "提交太频繁了（每小时最多 10 次）。请过一会儿再试，或改用邮件提交。", net: "网络出错，没有提交成功。请稍后再试，或改用邮件提交。", server: "提交失败（{code}）。请稍后再试，或改用邮件提交。", toMail: "改用邮件提交" },
      ok: { title: "✅ 已收到，等待审核", note: "维护者会打开官方页面核实后收录，一般次日能查到结果。", id: "投稿编号", status: "查看处理进度 ↗", key: "edit_key（修改 / 撤回凭证）",
        warn: "⚠️ edit_key 只显示这一次。服务器只保存它的哈希，遗失后谁都找不回；没有它就不能修改或撤回这条投稿。请现在复制，和投稿编号一起存好。",
        saved: "已把编号和 edit_key 保存在这个浏览器。", notSaved: "没有保存到浏览器，请自己存好 edit_key。", again: "再提交一条" } },
    tw: { tab: "網頁填寫", lead: "直接在這裡填寫提交，不用註冊。帶 * 的為必填。",
      title_event: "活動名稱", title_hackathon: "黑客松名稱", title_topic: "專題名稱",
      start: "開始時間", end: "結束時間（選填）", startDate: "開始日期", endDate: "結束日期（選填）", tz: "按{city}當地時間（{tz}）填寫",
      city: "城市", venue: "地點", venuePh: "場館名稱或詳細地址", url: "官方連結", urlPh: "https://…（主辦方的原始頁面）",
      organizer: "主辦方（選填）", fee: "費用（選填）", feePh: "免費 / HK$99 / 票價見官方頁", summary: "簡介（選填）", summaryPh: "一兩句話：講什麼、誰來講、適合誰",
      format: "形式", fmtOnline: "線上", fmtOffline: "線下", fmtHybrid: "線上+線下", hcity: "舉辦城市", hcityPh: "如 香港 / San Francisco",
      prize: "獎金（選填）", prizePh: "如 總獎金 $10,000", schedule: "完整日程連結（選填）", schedulePh: "議程 / 邊會 / 子活動列表的頁面",
      email: "聯絡信箱（選填）", emailNote: "只用於就這條投稿聯絡你，不會公開。",
      save: "把編號和 edit_key 儲存在這個瀏覽器", saveNote: "儲存在本機（localStorage），日後修改或撤回時用得上。公用電腦請取消勾選。",
      send: "提交", sending: "提交中…",
      e: { required: "請填寫這一項", url: "請填 http:// 或 https:// 開頭的連結", email: "信箱格式不對", endBefore: "結束要晚於開始", fix: "請先修改標紅的項目" },
      err: { rate: "提交太頻繁了（每小時最多 10 次）。請過一會兒再試，或改用電郵提交。", net: "網路出錯，沒有提交成功。請稍後再試，或改用電郵提交。", server: "提交失敗（{code}）。請稍後再試，或改用電郵提交。", toMail: "改用電郵提交" },
      ok: { title: "✅ 已收到，等待審核", note: "維護者會打開官方頁面核實後收錄，一般隔天能查到結果。", id: "投稿編號", status: "查看處理進度 ↗", key: "edit_key（修改 / 撤回憑證）",
        warn: "⚠️ edit_key 只顯示這一次。伺服器只保存它的雜湊，遺失後誰都找不回；沒有它就不能修改或撤回這條投稿。請現在複製，和投稿編號一起存好。",
        saved: "已把編號和 edit_key 儲存在這個瀏覽器。", notSaved: "沒有儲存到瀏覽器，請自己存好 edit_key。", again: "再提交一條" } },
    en: { tab: "Web form", lead: "Fill this in and submit. No account needed. Fields marked * are required.",
      title_event: "Event name", title_hackathon: "Hackathon name", title_topic: "Topic name",
      start: "Starts", end: "Ends (optional)", startDate: "Start date", endDate: "End date (optional)", tz: "Local time in {city} ({tz})",
      city: "City", venue: "Venue", venuePh: "Venue name or full address", url: "Official link", urlPh: "https://… (the organizer's own page)",
      organizer: "Organizer (optional)", fee: "Price (optional)", feePh: "Free / ¥99 / see official page", summary: "Summary (optional)", summaryPh: "One or two sentences: what it is, who speaks, who it's for",
      format: "Format", fmtOnline: "Online", fmtOffline: "In person", fmtHybrid: "Hybrid", hcity: "City", hcityPh: "e.g. Shenzhen / San Francisco",
      prize: "Prize (optional)", prizePh: "e.g. $10,000 in prizes", schedule: "Full schedule link (optional)", schedulePh: "Agenda / side events / sub-event list",
      email: "Contact email (optional)", emailNote: "Only used to contact you about this submission. Never published.",
      save: "Save the ID and edit_key in this browser", saveNote: "Stored on this device (localStorage) so you can edit or withdraw later. Untick on a shared computer.",
      send: "Submit", sending: "Submitting…",
      e: { required: "This field is required", url: "Use a link starting with http:// or https://", email: "That email address doesn't look right", endBefore: "The end must be after the start", fix: "Fix the fields marked in red first" },
      err: { rate: "Too many submissions (limit: 10 per hour). Try again later, or submit by email.", net: "Network error, nothing was sent. Try again later, or submit by email.", server: "Submission failed ({code}). Try again later, or submit by email.", toMail: "Submit by email instead" },
      ok: { title: "✅ Received, waiting for review", note: "We check the official page before listing it. Results are usually ready the next day.", id: "Submission ID", status: "Check status ↗", key: "edit_key (needed to edit or withdraw)",
        warn: "⚠️ The edit_key is shown only once. The server stores only a hash of it, so nobody can recover it. Without it you can't edit or withdraw this submission. Copy it now and keep it with the submission ID.",
        saved: "The ID and edit_key are saved in this browser.", notSaved: "Not saved in this browser. Keep the edit_key somewhere safe.", again: "Submit another" } },
    ja: { tab: "Webフォーム", lead: "ここに入力して送信できます。登録は不要です。* は必須です。",
      title_event: "イベント名", title_hackathon: "ハッカソン名", title_topic: "特集名",
      start: "開始日時", end: "終了日時（任意）", startDate: "開始日", endDate: "終了日（任意）", tz: "{city}の現地時間（{tz}）で入力",
      city: "都市", venue: "会場", venuePh: "会場名または住所", url: "公式リンク", urlPh: "https://…（主催者の公式ページ）",
      organizer: "主催者（任意）", fee: "料金（任意）", feePh: "無料 / ¥99 / 公式ページ参照", summary: "概要（任意）", summaryPh: "1〜2文で：内容、登壇者、対象者",
      format: "形式", fmtOnline: "オンライン", fmtOffline: "オフライン", fmtHybrid: "オンライン+オフライン", hcity: "開催都市", hcityPh: "例：深セン / San Francisco",
      prize: "賞金（任意）", prizePh: "例：賞金総額 $10,000", schedule: "全日程のリンク（任意）", schedulePh: "アジェンダ / サイドイベント / サブイベント一覧",
      email: "連絡先メール（任意）", emailNote: "この投稿について連絡するためだけに使い、公開しません。",
      save: "投稿番号と edit_key をこのブラウザに保存", saveNote: "この端末（localStorage）に保存され、あとで修正・取り下げに使えます。共用パソコンではチェックを外してください。",
      send: "送信", sending: "送信中…",
      e: { required: "入力してください", url: "http:// または https:// で始まるリンクを入力してください", email: "メールアドレスの形式が正しくありません", endBefore: "終了は開始より後にしてください", fix: "赤い項目を先に修正してください" },
      err: { rate: "送信回数が多すぎます（1時間に最大10回）。しばらくしてから再度お試しいただくか、メールで送信してください。", net: "ネットワークエラーで送信できませんでした。しばらくしてから再度お試しいただくか、メールで送信してください。", server: "送信に失敗しました（{code}）。しばらくしてから再度お試しいただくか、メールで送信してください。", toMail: "メールで送信する" },
      ok: { title: "✅ 受け付けました（審査待ち）", note: "公式ページを確認したうえで掲載します。結果は通常翌日にわかります。", id: "投稿番号", status: "進捗を確認 ↗", key: "edit_key（修正・取り下げ用）",
        warn: "⚠️ edit_key は今回だけ表示されます。サーバーはハッシュしか保存しないため、失くすと誰にも復元できません。これがないと投稿の修正も取り下げもできません。今すぐコピーして、投稿番号と一緒に保管してください。",
        saved: "投稿番号と edit_key をこのブラウザに保存しました。", notSaved: "ブラウザには保存していません。edit_key はご自身で保管してください。", again: "もう1件投稿" } },
    ko: { tab: "웹 양식", lead: "여기에 입력해 바로 제출하세요. 가입은 필요 없어요. * 표시는 필수 항목이에요.",
      title_event: "이벤트 이름", title_hackathon: "해커톤 이름", title_topic: "주제 이름",
      start: "시작 일시", end: "종료 일시(선택)", startDate: "시작일", endDate: "종료일(선택)", tz: "{city} 현지 시간({tz}) 기준",
      city: "도시", venue: "장소", venuePh: "장소 이름 또는 상세 주소", url: "공식 링크", urlPh: "https://… (주최 측 공식 페이지)",
      organizer: "주최(선택)", fee: "비용(선택)", feePh: "무료 / ¥99 / 공식 페이지 참고", summary: "소개(선택)", summaryPh: "한두 문장: 무슨 내용인지, 누가 발표하는지, 누구에게 맞는지",
      format: "형식", fmtOnline: "온라인", fmtOffline: "오프라인", fmtHybrid: "온라인+오프라인", hcity: "개최 도시", hcityPh: "예: 선전 / San Francisco",
      prize: "상금(선택)", prizePh: "예: 총상금 $10,000", schedule: "전체 일정 링크(선택)", schedulePh: "아젠다 / 사이드 이벤트 / 하위 행사 목록 페이지",
      email: "연락 이메일(선택)", emailNote: "이 제출 건으로 연락할 때만 쓰고, 공개하지 않아요.",
      save: "제출 번호와 edit_key를 이 브라우저에 저장", saveNote: "이 기기(localStorage)에 저장되어 나중에 수정·철회할 때 쓸 수 있어요. 공용 컴퓨터라면 체크를 해제하세요.",
      send: "제출", sending: "제출 중…",
      e: { required: "이 항목을 입력해 주세요", url: "http:// 또는 https://로 시작하는 링크를 입력해 주세요", email: "이메일 형식이 올바르지 않아요", endBefore: "종료는 시작보다 늦어야 해요", fix: "빨간색으로 표시된 항목을 먼저 고쳐 주세요" },
      err: { rate: "제출이 너무 많아요(시간당 최대 10회). 잠시 후 다시 시도하거나 이메일로 제출해 주세요.", net: "네트워크 오류로 제출되지 않았어요. 잠시 후 다시 시도하거나 이메일로 제출해 주세요.", server: "제출에 실패했어요({code}). 잠시 후 다시 시도하거나 이메일로 제출해 주세요.", toMail: "이메일로 제출하기" },
      ok: { title: "✅ 접수됐어요(검토 대기)", note: "공식 페이지를 확인한 뒤 등록해요. 결과는 보통 다음 날 확인할 수 있어요.", id: "제출 번호", status: "진행 상황 보기 ↗", key: "edit_key(수정·철회용)",
        warn: "⚠️ edit_key는 이번 한 번만 표시돼요. 서버는 해시만 저장하므로 잃어버리면 누구도 복구할 수 없고, 없으면 이 제출을 수정하거나 철회할 수 없어요. 지금 복사해서 제출 번호와 함께 보관하세요.",
        saved: "제출 번호와 edit_key를 이 브라우저에 저장했어요.", notSaved: "브라우저에 저장하지 않았어요. edit_key를 직접 보관하세요.", again: "하나 더 제출" } },
    hi: { tab: "वेब फ़ॉर्म", lead: "यहीं भरकर सबमिट करें। अकाउंट की ज़रूरत नहीं। * वाले फ़ील्ड ज़रूरी हैं।",
      title_event: "इवेंट का नाम", title_hackathon: "हैकाथॉन का नाम", title_topic: "विषय का नाम",
      start: "शुरू", end: "समाप्त (वैकल्पिक)", startDate: "शुरू होने की तारीख", endDate: "समाप्ति की तारीख (वैकल्पिक)", tz: "{city} के स्थानीय समय ({tz}) में भरें",
      city: "शहर", venue: "स्थान", venuePh: "स्थान का नाम या पूरा पता", url: "आधिकारिक लिंक", urlPh: "https://… (आयोजक का अपना पेज)",
      organizer: "आयोजक (वैकल्पिक)", fee: "शुल्क (वैकल्पिक)", feePh: "मुफ़्त / ¥99 / आधिकारिक पेज देखें", summary: "सारांश (वैकल्पिक)", summaryPh: "एक-दो वाक्य: क्या है, कौन बोलेगा, किसके लिए है",
      format: "प्रारूप", fmtOnline: "ऑनलाइन", fmtOffline: "ऑफ़लाइन", fmtHybrid: "हाइब्रिड", hcity: "शहर", hcityPh: "जैसे Shenzhen / San Francisco",
      prize: "इनाम (वैकल्पिक)", prizePh: "जैसे कुल इनाम $10,000", schedule: "पूरे कार्यक्रम का लिंक (वैकल्पिक)", schedulePh: "एजेंडा / साइड इवेंट / उप-इवेंट की सूची",
      email: "संपर्क ईमेल (वैकल्पिक)", emailNote: "सिर्फ़ इस सबमिशन के बारे में आपसे संपर्क के लिए। कभी सार्वजनिक नहीं होगा।",
      save: "ID और edit_key इस ब्राउज़र में सेव करें", saveNote: "इस डिवाइस (localStorage) में सेव होगा, ताकि बाद में बदल या वापस ले सकें। साझा कंप्यूटर पर टिक हटा दें।",
      send: "सबमिट करें", sending: "सबमिट हो रहा है…",
      e: { required: "यह फ़ील्ड ज़रूरी है", url: "http:// या https:// से शुरू होने वाला लिंक डालें", email: "ईमेल पता सही नहीं लगता", endBefore: "समाप्ति शुरुआत के बाद होनी चाहिए", fix: "पहले लाल निशान वाले फ़ील्ड ठीक करें" },
      err: { rate: "बहुत ज़्यादा सबमिशन (हर घंटे अधिकतम 10)। थोड़ी देर बाद कोशिश करें या ईमेल से भेजें।", net: "नेटवर्क त्रुटि, कुछ नहीं भेजा गया। थोड़ी देर बाद कोशिश करें या ईमेल से भेजें।", server: "सबमिशन विफल ({code})। थोड़ी देर बाद कोशिश करें या ईमेल से भेजें।", toMail: "इसके बजाय ईमेल से भेजें" },
      ok: { title: "✅ मिल गया, समीक्षा बाकी है", note: "सूची में जोड़ने से पहले हम आधिकारिक पेज जाँचते हैं। नतीजा आम तौर पर अगले दिन तक आ जाता है।", id: "सबमिशन ID", status: "स्थिति देखें ↗", key: "edit_key (बदलने या वापस लेने के लिए)",
        warn: "⚠️ edit_key सिर्फ़ एक बार दिखाई जाती है। सर्वर सिर्फ़ उसका हैश रखता है, इसलिए कोई उसे वापस नहीं ला सकता। इसके बिना आप यह सबमिशन बदल या वापस नहीं ले सकते। अभी कॉपी करें और सबमिशन ID के साथ रखें।",
        saved: "ID और edit_key इस ब्राउज़र में सेव हो गए।", notSaved: "इस ब्राउज़र में सेव नहीं हुआ। edit_key को सुरक्षित जगह रखें।", again: "एक और सबमिट करें" } },
    ru: { tab: "Веб-форма", lead: "Заполните форму и отправьте. Регистрация не нужна. Поля со * обязательны.",
      title_event: "Название события", title_hackathon: "Название хакатона", title_topic: "Название темы",
      start: "Начало", end: "Окончание (необязательно)", startDate: "Дата начала", endDate: "Дата окончания (необязательно)", tz: "Местное время: {city} ({tz})",
      city: "Город", venue: "Место", venuePh: "Название площадки или полный адрес", url: "Официальная ссылка", urlPh: "https://… (страница самого организатора)",
      organizer: "Организатор (необязательно)", fee: "Стоимость (необязательно)", feePh: "Бесплатно / ¥99 / см. официальную страницу", summary: "Описание (необязательно)", summaryPh: "Одно-два предложения: о чём, кто выступает, для кого",
      format: "Формат", fmtOnline: "Онлайн", fmtOffline: "Офлайн", fmtHybrid: "Гибрид", hcity: "Город", hcityPh: "напр. Shenzhen / San Francisco",
      prize: "Призы (необязательно)", prizePh: "напр. призовой фонд $10 000", schedule: "Ссылка на полную программу (необязательно)", schedulePh: "Программа / сайд-ивенты / список подсобытий",
      email: "Email для связи (необязательно)", emailNote: "Используем только для связи по этой заявке. Не публикуется.",
      save: "Сохранить ID и edit_key в этом браузере", saveNote: "Хранится на этом устройстве (localStorage), чтобы позже изменить или отозвать заявку. На общем компьютере снимите галочку.",
      send: "Отправить", sending: "Отправка…",
      e: { required: "Обязательное поле", url: "Ссылка должна начинаться с http:// или https://", email: "Похоже, email указан неверно", endBefore: "Окончание должно быть позже начала", fix: "Сначала исправьте поля, отмеченные красным" },
      err: { rate: "Слишком много заявок (не более 10 в час). Попробуйте позже или отправьте по email.", net: "Ошибка сети, ничего не отправлено. Попробуйте позже или отправьте по email.", server: "Не удалось отправить ({code}). Попробуйте позже или отправьте по email.", toMail: "Отправить по email" },
      ok: { title: "✅ Получено, ждёт проверки", note: "Перед публикацией мы проверяем официальную страницу. Обычно результат готов на следующий день.", id: "ID заявки", status: "Проверить статус ↗", key: "edit_key (нужен для изменения или отзыва)",
        warn: "⚠️ edit_key показывается только один раз. Сервер хранит лишь его хеш, поэтому восстановить ключ невозможно. Без него нельзя изменить или отозвать заявку. Скопируйте его сейчас и сохраните вместе с ID заявки.",
        saved: "ID и edit_key сохранены в этом браузере.", notSaved: "В браузере не сохранено. Сохраните edit_key в надёжном месте.", again: "Отправить ещё" } }
  };
  function lang() { var l = (typeof window.LANG === "string" && window.LANG) || (window.YL && YL.lang); try { if (typeof LANG === "string") l = LANG; } catch (e) {} return L[l] ? l : "zh"; }
  function cfg() { var c = window.YL_SUBMIT || {}; return { kind: c.kind === "hackathon" || c.kind === "talk" || c.kind === "topic" ? c.kind : "event", city: c.city || "sz", prompt: c.prompt }; }
  function t() { return L[lang()]; }
  /* form string lookup: "e.required" style paths, current language → en → zh */
  function f(path) {
    var get = function (o) { return path.split(".").reduce(function (a, k) { return a && a[k]; }, o); };
    var v = get(F[lang()]); if (v == null) v = get(F.en); if (v == null) v = get(F.zh); return v == null ? "" : v;
  }

  /* ---------- CSS (injected after the page styles, so it wins at equal specificity) ---------- */
  var css = [
    ".yx-close{flex:0 0 auto;display:inline-flex;align-items:center;justify-content:center;width:40px;height:40px;min-height:40px;padding:0;border-radius:10px;border:1px solid var(--border-hover,rgba(255,255,255,.16));background:transparent;color:var(--ink-sec);font-size:18px;line-height:1;cursor:pointer;font-family:inherit}",
    ".yx-close:hover{color:var(--ink);background:var(--panel-hover)}",
    ".yx-close:focus-visible,.yx-copy:focus-visible,.ysub-tab:focus-visible{outline:2px solid var(--green);outline-offset:2px}",
    ".ovl .modal{position:relative;max-height:calc(100dvh - 2*clamp(18px,4vw,24px));overflow:auto;overscroll-behavior:contain}",
    ".ovl .mhead{margin-bottom:4px}",
    ".yx-code{position:relative;margin:12px 0 0}",
    ".yx-copy{position:absolute;top:6px;right:6px;z-index:2;display:inline-flex;align-items:center;gap:6px;min-height:40px;min-width:40px;padding:0 12px;border-radius:9px;border:1px solid var(--border-hover,rgba(255,255,255,.16));background:var(--panel);color:var(--ink);font:600 .86rem/1 var(--font-sans,inherit);cursor:pointer;box-shadow:0 1px 4px rgba(0,0,0,.25)}",
    ".yx-copy:hover{border-color:var(--green);color:var(--green)}",
    ".yx-copy.ok{background:var(--green);border-color:var(--green);color:var(--bg)}",
    ".yx-code pre,.yx-code textarea{display:block;width:100%;margin:0;box-sizing:border-box;padding:54px 14px 14px;border-radius:12px;border:1px solid var(--border-hover,rgba(255,255,255,.16));background:rgba(0,0,0,.3);color:var(--ink);font:400 .86rem/1.65 var(--font-mono,ui-monospace,monospace);white-space:pre-wrap;word-break:break-word;overflow-wrap:anywhere}",
    ".yx-code pre{max-height:45vh;overflow:auto;-webkit-overflow-scrolling:touch}",
    ".ovl .yx-code textarea{min-height:200px;resize:vertical;font-size:.88rem}",
    "[data-theme=\"light\"] .yx-code pre,[data-theme=\"light\"] .ovl .yx-code textarea{background:rgba(16,42,32,.04);border-color:rgba(16,42,32,.18)}",
    "[data-theme=\"light\"] .yx-copy{box-shadow:0 1px 3px rgba(16,42,32,.12)}",
    "[data-theme=\"light\"] .yx-copy.ok{color:#fff}",
    ".ysub-lead{margin:6px 0 12px;color:var(--ink-sec);font-size:.92rem;line-height:1.6}",
    ".ysub-tabs{display:flex;gap:4px;padding:4px;border-radius:12px;background:var(--panel-hover);border:1px solid var(--border,rgba(255,255,255,.08))}",
    ".ysub-tab{flex:1 1 0;min-height:40px;border:0;border-radius:9px;background:transparent;color:var(--ink-sec);font:600 .92rem/1.2 var(--font-sans,inherit);cursor:pointer;padding:0 10px}",
    ".ysub-tab[aria-selected=\"true\"]{background:var(--panel);color:var(--ink);box-shadow:0 1px 4px rgba(0,0,0,.25)}",
    "[data-theme=\"light\"] .ysub-tab[aria-selected=\"true\"]{box-shadow:0 1px 3px rgba(16,42,32,.15)}",
    ".ysub-note{margin:10px 0 0;color:var(--ink-ter,var(--ink-sec));font-size:.84rem;line-height:1.5}",
    ".ysub-mail{position:relative;margin-top:12px;padding:14px 64px 14px 14px;border-radius:12px;border:1px solid var(--border-hover,rgba(255,255,255,.16));background:rgba(0,0,0,.3)}",
    "[data-theme=\"light\"] .ysub-mail{background:rgba(16,42,32,.04);border-color:rgba(16,42,32,.18)}",
    ".ysub-addr{display:block;color:var(--green);font:650 1.06rem/1.4 var(--font-mono,ui-monospace,monospace);text-decoration:none;overflow-wrap:anywhere;min-height:24px}",
    ".ysub-mail .yx-copy{top:50%;transform:translateY(-50%);padding:0;width:44px;justify-content:center}",
    ".ysub-send{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;min-height:48px;margin-top:12px;border-radius:12px;background:var(--green);color:var(--bg);font:650 .98rem/1 var(--font-sans,inherit);text-decoration:none}",
    "[data-theme=\"light\"] .ysub-send{color:#fff}",
    ".ysub-send:hover{filter:brightness(1.08)}",
    ".mexd{margin-top:10px}",
    ".mexd>summary{cursor:pointer;color:var(--ink-sec);font-size:.86rem;min-height:40px;display:flex;align-items:center;list-style:none;width:max-content;max-width:100%}",
    ".mexd>summary::-webkit-details-marker{display:none}",
    ".mexd>summary::after{content:\"▾\";margin-left:6px;transition:transform .15s}",
    ".mexd[open]>summary::after{transform:rotate(180deg)}",
    ".mexd .mex{margin-top:4px}",
    ".ysub [hidden]{display:none!important}",
    ".ysf-lead{margin:12px 0 4px}",
    ".ysf-f{margin-top:12px;min-width:0}",
    ".ysf-f label{display:block;margin:0 0 6px;color:var(--ink-sec);font-size:.86rem;font-weight:600}",
    ".ysf-req{color:#e5534b;font-weight:600}",
    ".ysf-f input,.ysf-f select,.ysf-f textarea{display:block;width:100%;max-width:100%;box-sizing:border-box;min-height:44px;margin:0;padding:10px 12px;border-radius:12px;border:1px solid var(--border-hover,rgba(255,255,255,.16));background:rgba(0,0,0,.3);color:var(--ink);font:400 16px/1.4 var(--font-sans,inherit);color-scheme:dark}",
    ".ysf-f textarea{min-height:84px;resize:vertical;line-height:1.6}",
    "[data-theme=\"light\"] .ysf-f input,[data-theme=\"light\"] .ysf-f select,[data-theme=\"light\"] .ysf-f textarea{background:rgba(16,42,32,.04);border-color:rgba(16,42,32,.18);color-scheme:light}",
    ".ysf-f input:focus,.ysf-f select:focus,.ysf-f textarea:focus{outline:none;border-color:var(--green)}",
    ".ysf-f.bad input,.ysf-f.bad select,.ysf-f.bad textarea{border-color:#e5534b}",
    ".ysf-hint{margin:6px 0 0;color:var(--ink-ter,var(--ink-sec));font-size:.8rem;line-height:1.5}",
    ".ysf-err{margin:6px 0 0;color:#e5534b;font-size:.84rem;line-height:1.4}",
    ".ysf-hp{position:absolute;left:-9999px;top:auto;width:1px;height:1px;overflow:hidden}",
    ".ysf-save{display:flex;gap:10px;align-items:flex-start;margin-top:16px;color:var(--ink);font-size:.9rem;line-height:1.5;cursor:pointer}",
    ".ysf-save input{flex:0 0 auto;width:18px;height:18px;margin:2px 0 0;accent-color:var(--green)}",
    ".ysf-save small{display:block;color:var(--ink-ter,var(--ink-sec));font-size:.8rem}",
    ".ysf-msg{margin:14px 0 0;padding:10px 12px;border-radius:10px;border:1px solid #e5534b;color:#e5534b;font-size:.88rem;line-height:1.5}",
    ".ysf-msg a{color:inherit;text-decoration:underline;margin-left:4px}",
    ".ysf-send{border:0;cursor:pointer;margin-top:14px}",
    ".ysf-send:disabled{opacity:.6;cursor:progress}",
    ".ysf-ok{margin-top:14px;outline:none}",
    ".ysf-ok-t{margin:0;font-size:1.08rem;color:var(--ink)}",
    ".ysf-dl{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline;margin:12px 0 0}",
    ".ysf-dl dt{color:var(--ink-sec);font-size:.86rem}.ysf-dl dd{margin:0}",
    ".ysf-dl code,.ysf-key code{font:650 .98rem/1.4 var(--font-mono,ui-monospace,monospace);color:var(--green);overflow-wrap:anywhere;word-break:break-all}",
    ".ysf-status{display:inline-flex;align-items:center;min-height:40px;margin-top:4px;color:var(--green);font-size:.9rem}",
    ".ysf-keylab{margin:12px 0 0;color:var(--ink);font-weight:650;font-size:.9rem}",
    ".ysf-key{margin-top:6px;border-color:#ffb454;padding-right:96px}",
    ".ysub-mail.ysf-key .yx-copy{width:auto;padding:0 10px;white-space:nowrap}",
    ".ysf-warn{margin:10px 0 0;padding:10px 12px;border-radius:10px;background:rgba(255,180,84,.12);border:1px solid rgba(255,180,84,.5);color:var(--ink);font-size:.86rem;line-height:1.6}",
    ".ysf-again{margin-top:14px;min-height:44px;padding:0 16px;border-radius:12px;border:1px solid var(--border-hover,rgba(255,255,255,.16));background:transparent;color:var(--ink);font:600 .92rem/1 var(--font-sans,inherit);cursor:pointer}",
    ".ysf-again:hover{border-color:var(--green);color:var(--green)}",
    "html.ysub-lock,html.ysub-lock body{overflow:hidden}",
    "html.ysub-lock body{position:fixed;left:0;right:0;width:100%}",
    "@media (max-width:820px){",
    " .ovl.open{align-items:flex-end;padding:0}",
    " .ovl .modal{width:100%;max-width:100%;max-height:90dvh;border-radius:18px 18px 0 0;border-bottom:0;padding:14px 16px calc(16px + env(safe-area-inset-bottom));animation:ysubUp .22s cubic-bezier(.4,0,.2,1)}",
    " .yx-code pre{max-height:none}",
    " .ysub-tab{padding:0 4px;font-size:.84rem}",
    " .ovl .yx-code textarea{min-height:180px}",
    "}",
    "@keyframes ysubUp{from{transform:translateY(24px);opacity:.6}to{transform:none;opacity:1}}"
  ].join("\n");
  var st = d.createElement("style"); st.id = "ysub-css"; st.textContent = css; (d.head || d.documentElement).appendChild(st);

  /* ---------- copy ---------- */
  function setCopyLabel(b, ok) {
    var x = t(), lab = b.getAttribute("data-label") || x.copy;
    b.classList.toggle("ok", !!ok);
    b.innerHTML = COPY_SVG + (b.hasAttribute("data-icon-only") ? "" : "<span>" + (ok ? x.copied : lab) + "</span>");
    b.setAttribute("aria-label", ok ? x.copied : (b.getAttribute("data-aria") || lab));
  }
  function fallbackCopy(text) {
    var ta = d.createElement("textarea"); ta.value = text; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;top:0;left:0;opacity:0";
    d.body.appendChild(ta); ta.select(); var ok = false; try { ok = d.execCommand("copy"); } catch (e) {} d.body.removeChild(ta); return ok;
  }
  function copy(text, b) {
    var done = function () { if (!b) return; setCopyLabel(b, true); clearTimeout(b._yxT); b._yxT = setTimeout(function () { setCopyLabel(b, false); }, 1500); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, function () { if (fallbackCopy(text)) done(); });
    else if (fallbackCopy(text)) done();
  }

  /* ---------- modal shell: scroll lock + back button, shared by both modals ---------- */
  var lockY = 0, lockN = 0;
  function lock() { if (lockN++) return; var h = d.documentElement; lockY = window.scrollY || 0; d.body.style.top = -lockY + "px"; h.classList.add("ysub-lock"); }
  function unlock() { if (!lockN || --lockN) return; var h = d.documentElement; h.classList.remove("ysub-lock"); d.body.style.top = ""; var sb = h.style.scrollBehavior; h.style.scrollBehavior = "auto"; window.scrollTo(0, lockY); h.style.scrollBehavior = sb; }
  /* watch an overlay's "open" class; close(el) must remove it */
  function shell(ovl, close) {
    var on = false, pushed = false, opener = null;
    function sync() {
      var o = ovl.classList.contains("open");
      if (o === on) return; on = o;
      if (o) {
        opener = d.activeElement; lock();
        try { history.pushState({ ysub: ovl.id }, ""); pushed = true; } catch (e) {}
        var f = ovl.querySelector(".yx-close"); if (f) setTimeout(function () { try { f.focus({ preventScroll: true }); } catch (e) {} }, 0);
      } else {
        unlock();
        if (pushed) { pushed = false; try { if (history.state && history.state.ysub === ovl.id) history.back(); } catch (e) {} }
        if (opener && opener.focus) { try { opener.focus({ preventScroll: true }); } catch (e) {} } opener = null;
      }
    }
    new MutationObserver(sync).observe(ovl, { attributes: true, attributeFilter: ["class"] });
    window.addEventListener("popstate", function () { if (pushed && on) { pushed = false; close(); } });
    d.addEventListener("keydown", function (e) { if (e.key === "Escape" && on) close(); });
    sync();
  }

  /* ---------- 「网页填写」 web form → POST submit.yatslist.com ---------- */
  var API = "https://submit.yatslist.com", STORE = "yl_submissions";
  var CITIES = [{ id: "sz", name: "深圳", name_tw: "深圳", name_en: "Shenzhen", tz: "Asia/Shanghai" },
    { id: "hk", name: "香港", name_tw: "香港", name_en: "Hong Kong", tz: "Asia/Hong_Kong" },
    { id: "online", name: "线上", name_tw: "線上", name_en: "Online", tz: "Asia/Shanghai" }];
  var citiesLoaded = false;
  function loadCities() {
    if (citiesLoaded) return;
    citiesLoaded = true;
    try {
      fetch("/cities.json", { credentials: "omit" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
        if (j && Array.isArray(j.cities)) {
          var choices = j.cities.filter(function (city) { return city && city.id && city.id !== "jm" && city.name; });
          if (choices.length) { CITIES = choices; fillCities(); }
        }
      }, function () {});
    } catch (e) {}
  }
  function cityName(c) { var l = lang(); return (l === "tw" && c.name_tw) || (l !== "zh" && l !== "tw" && (c["name_" + l] || c.name_en)) || c.name; }
  function cityById(id) { for (var i = 0; i < CITIES.length; i++) if (CITIES[i].id === id) return CITIES[i]; return null; }
  /* "+08:00" for a time zone at a given local wall time (Intl longOffset, else +08:00) */
  function tzOffset(tz, local) {
    try {
      var dt = new Date(local + (local.length <= 10 ? "T12:00" : "") + ":00Z");
      var p = new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "longOffset" }).formatToParts(dt);
      for (var i = 0; i < p.length; i++) if (p[i].type === "timeZoneName") { var m = /GMT([+-]\d{2}):?(\d{2})?/.exec(p[i].value); if (m) return m[1] + ":" + (m[2] || "00"); if (p[i].value === "GMT") return "+00:00"; }
    } catch (e) {}
    return "+08:00";
  }
  /* field specs per kind. t: input type; req: required; l: label key; ph: placeholder key */
  var FIELDS = {
    event: [
      { k: "title", t: "text", req: 1, l: "title_event", max: 200 },
      { k: "start", t: "datetime-local", req: 1, l: "start", tzHint: 1 },
      { k: "end", t: "datetime-local", l: "end" },
      { k: "city", t: "city", req: 1, l: "city" },
      { k: "venue", t: "text", req: "offline", l: "venue", ph: "venuePh", max: 200 },
      { k: "url", t: "url", req: 1, l: "url", ph: "urlPh", max: 500 },
      { k: "organizer", t: "text", l: "organizer", max: 120 },
      { k: "fee", t: "text", l: "fee", ph: "feePh", max: 80 },
      { k: "summary", t: "textarea", l: "summary", ph: "summaryPh", max: 600 },
      { k: "contact", t: "email", l: "email", note: "emailNote", max: 254 }
    ],
    hackathon: [
      { k: "title", t: "text", req: 1, l: "title_hackathon", max: 200 },
      { k: "start", t: "date", req: 1, l: "startDate" },
      { k: "end", t: "date", l: "endDate" },
      { k: "format", t: "format", req: 1, l: "format" },
      { k: "hcity", t: "text", req: "offline", l: "hcity", ph: "hcityPh", max: 120 },
      { k: "url", t: "url", req: 1, l: "url", ph: "urlPh", max: 500 },
      { k: "prize", t: "text", l: "prize", ph: "prizePh", max: 120 },
      { k: "summary", t: "textarea", l: "summary", ph: "summaryPh", max: 600 },
      { k: "contact", t: "email", l: "email", note: "emailNote", max: 254 }
    ],
    topic: [
      { k: "title", t: "text", req: 1, l: "title_topic", max: 200 },
      { k: "start", t: "date", req: 1, l: "startDate" },
      { k: "end", t: "date", l: "endDate" },
      { k: "city", t: "city", req: 1, l: "city" },
      { k: "url", t: "url", req: 1, l: "url", ph: "urlPh", max: 500 },
      { k: "schedule_url", t: "url", l: "schedule", ph: "schedulePh", max: 500 },
      { k: "organizer", t: "text", l: "organizer", max: 120 },
      { k: "summary", t: "textarea", l: "summary", ph: "summaryPh", max: 600 },
      { k: "contact", t: "email", l: "email", note: "emailNote", max: 254 }
    ]
  };
  function hasForm(kind) { return !!FIELDS[kind]; }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  var formKind = "";
  function fieldHtml(s) {
    var id = "ysf-" + s.k, inp;
    var common = ' id="' + id + '" name="' + s.k + '" aria-describedby="' + id + '-err' + (s.note || s.tzHint ? " " + id + "-note" : "") + '"' + (s.max ? ' maxlength="' + s.max + '"' : "");
    if (s.t === "textarea") inp = "<textarea" + common + ' rows="3"></textarea>';
    else if (s.t === "city") inp = "<select" + common + "></select>";
    else if (s.t === "format") inp = "<select" + common + '><option value="线上" data-l="fmtOnline"></option><option value="线下" data-l="fmtOffline"></option><option value="线上+线下" data-l="fmtHybrid"></option></select>';
    else inp = '<input type="' + (s.t === "url" ? "url" : s.t) + '"' + common + (s.t === "url" ? ' inputmode="url" autocomplete="url"' : s.t === "email" ? ' autocomplete="email"' : ' autocomplete="off"') + ">";
    return '<div class="ysf-f" data-f="' + s.k + '"><label for="' + id + '"><span data-l="' + s.l + '"></span><b class="ysf-req" aria-hidden="true">' + (s.req ? " *" : "") + "</b></label>" + inp +
      (s.note || s.tzHint ? '<p class="ysf-hint" id="' + id + '-note"' + (s.note ? ' data-l="' + s.note + '"' : "") + "></p>" : "") +
      '<p class="ysf-err" id="' + id + '-err" hidden></p></div>';
  }
  function buildForm(kind) {
    var p = ov.querySelector("#ysub-p-web");
    formKind = kind;
    p.innerHTML = '<form class="ysf" id="ysf" novalidate><p class="ysub-lead ysf-lead" data-l="lead"></p>' +
      FIELDS[kind].map(fieldHtml).join("") +
      '<div class="ysf-hp" aria-hidden="true"><label for="ysf-website">Website</label><input type="text" id="ysf-website" name="website" tabindex="-1" autocomplete="off"></div>' +
      '<label class="ysf-save"><input type="checkbox" id="ysf-save" checked><span><span data-l="save"></span><small data-l="saveNote"></small></span></label>' +
      '<p class="ysf-msg" id="ysf-msg" role="alert" hidden></p>' +
      '<button type="submit" class="ysub-send ysf-send" id="ysf-send" data-l="send"></button></form>' +
      '<div class="ysf-ok" id="ysf-ok" hidden tabindex="-1"></div>';
    var form = p.querySelector("#ysf");
    form.addEventListener("submit", function (e) { e.preventDefault(); submitForm(); });
    form.addEventListener("input", function (e) { var w = e.target.closest(".ysf-f"); if (w) setErr(w.getAttribute("data-f"), ""); });
    form.addEventListener("change", function (e) { if (e.target.name === "city" || e.target.name === "format") syncReq(); if (e.target.name === "city") paintTz(); });
    if (p.querySelector("#ysf-city")) {
      fillCities();
      loadCities();
    } else syncReq();
  }
  function fillCities() {
    var sel = ov && ov.querySelector("#ysf-city"); if (!sel) return;
    var cur = sel.value || (cityById(cfg().city) ? cfg().city : CITIES[0].id);
    sel.innerHTML = CITIES.map(function (c) { return '<option value="' + esc(c.id) + '">' + esc(cityName(c)) + "</option>"; }).join("");
    sel.value = cityById(cur) ? cur : CITIES[0].id;
    syncReq(); paintTz();
  }
  function isOnline() {
    var c = ov.querySelector("#ysf-city"), fm = ov.querySelector("#ysf-format");
    return c ? c.value === "online" : fm ? fm.value === "线上" : false;
  }
  function syncReq() {
    if (!ov) return; var on = isOnline();
    (FIELDS[formKind] || []).forEach(function (s) {
      if (s.req !== "offline") return;
      var w = ov.querySelector('[data-f="' + s.k + '"]'); if (!w) return;
      w.querySelector(".ysf-req").textContent = on ? "" : " *";
      if (s.k === "hcity") w.hidden = on;
      if (on) setErr(s.k, "");
    });
  }
  function paintTz() {
    var n = ov && ov.querySelector("#ysf-start-note"); if (!n || formKind !== "event") return;
    var c = cityById((ov.querySelector("#ysf-city") || {}).value) || CITIES[0];
    n.textContent = f("tz").replace("{city}", cityName(c)).replace("{tz}", c.tz || "Asia/Shanghai");
  }
  function paintForm() {
    var p = ov && ov.querySelector("#ysub-p-web"); if (!p || !p.firstChild) return;
    [].forEach.call(p.querySelectorAll("[data-l]"), function (el) { el.textContent = f(el.getAttribute("data-l")); });
    (FIELDS[formKind] || []).forEach(function (s) { var el = p.querySelector("#ysf-" + s.k); if (el && s.ph) el.placeholder = f(s.ph); });
    var sel = p.querySelector("#ysf-city");
    if (sel) [].forEach.call(sel.options, function (o) { var c = cityById(o.value); if (c) o.textContent = cityName(c); });
    [].forEach.call(p.querySelectorAll(".ysf-err[data-e]"), function (el) { el.textContent = f(el.getAttribute("data-e")); });
    var m = p.querySelector("#ysf-msg"); if (m && !m.hidden && m.getAttribute("data-e")) setMsg(m.getAttribute("data-e"), m.getAttribute("data-code"));
    var b = p.querySelector("#ysf-send"); if (b && b.disabled) b.textContent = f("sending");
    paintTz();
    var ok = p.querySelector("#ysf-ok"); if (ok && !ok.hidden && ok._res) renderOk(ok._res, ok._saved);
  }
  function setErr(k, key) {
    var w = ov.querySelector('[data-f="' + k + '"]'); if (!w) return;
    var e = w.querySelector(".ysf-err"), inp = w.querySelector("input,select,textarea");
    if (key) { e.setAttribute("data-e", key); e.textContent = f(key); e.hidden = false; w.classList.add("bad"); inp.setAttribute("aria-invalid", "true"); }
    else { e.removeAttribute("data-e"); e.hidden = true; w.classList.remove("bad"); inp.removeAttribute("aria-invalid"); }
  }
  function setMsg(key, code) {
    var m = ov.querySelector("#ysf-msg");
    if (!key) { m.hidden = true; m.removeAttribute("data-e"); m.innerHTML = ""; return; }
    m.setAttribute("data-e", key); if (code) m.setAttribute("data-code", code); else m.removeAttribute("data-code");
    var mail = key === "e.fix" ? "" : ' <a href="#" class="ysf-tomail">' + esc(f("err.toMail")) + "</a>";
    m.innerHTML = esc(f(key).replace("{code}", code || "")) + mail; m.hidden = false;
    var a = m.querySelector(".ysf-tomail"); if (a) a.addEventListener("click", function (e) { e.preventDefault(); tab = "mail"; paint(); });
  }
  var URL_RE = /^https?:\/\/[^\s/$.?#][^\s]*$/i, MAIL_RE = /^[^@\s<>"']+@[^@\s<>"']+\.[A-Za-z]{2,24}$/;
  function val(k) { var el = ov.querySelector("#ysf-" + k); return el ? String(el.value || "").trim() : ""; }
  function validate() {
    var bad = [], on = isOnline();
    FIELDS[formKind].forEach(function (s) {
      var v = val(s.k), key = "";
      if ((s.req === 1 || (s.req === "offline" && !on)) && !v) key = "e.required";
      else if (v && s.t === "url" && !URL_RE.test(v)) key = "e.url";
      else if (v && s.t === "email" && !MAIL_RE.test(v)) key = "e.email";
      setErr(s.k, key); if (key) bad.push(s.k);
    });
    var st = val("start"), en = val("end");
    if (st && en && (en < st || (formKind === "event" && en === st))) { setErr("end", "e.endBefore"); bad.push("end"); }
    return bad;
  }
  function urlValue(key) {
    return val(key).replace(/^https?:/i, function (scheme) { return scheme.toLowerCase(); });
  }
  function buildPayload() {
    var kind = formKind, x = {}, on = isOnline(), payload = { channel: "web", website: ov.querySelector("#ysf-website").value };
    var put = function (k, v) { if (v) x[k] = v; };
    put("title", val("title")); put("url", urlValue("url")); put("summary", val("summary"));
    if (kind === "event") {
      var c = cityById(val("city")) || CITIES[0], tz = c.tz || "Asia/Shanghai";
      put("start", val("start") ? val("start") + ":00" + tzOffset(tz, val("start")) : "");
      put("end", val("end") ? val("end") + ":00" + tzOffset(tz, val("end")) : "");
      x.city = c.name; x.city_id = c.id; put("venue", val("venue")); put("organizer", val("organizer")); put("fee", val("fee"));
      if (c.id === "online") x.format = "线上";
    } else if (kind === "hackathon") {
      put("start", val("start")); put("end", val("end"));
      x.format = val("format"); x.city = on ? "线上" : val("hcity"); if (on) x.region = "线上";
      put("prize", val("prize"));
    } else {
      var tc = cityById(val("city")) || CITIES[0];
      x.kind = "topic"; put("start", val("start")); put("end", val("end")); x.city = tc.name; x.city_id = tc.id;
      put("schedule_url", urlValue("schedule_url")); put("organizer", val("organizer"));
    }
    /* contact email stays at the top level: GET /v1/<kind>/<id> is public and only echoes the event/hackathon object */
    if (val("contact")) payload.contact_email = val("contact");
    payload.lang = lang();
    payload[kind === "hackathon" ? "hackathon" : "event"] = x;
    return payload;
  }
  function endpoint() { return API + (formKind === "hackathon" ? "/v1/hackathons" : "/v1/events"); }
  function submitForm() {
    setMsg("");
    var bad = validate();
    if (bad.length) { setMsg("e.fix"); var el = ov.querySelector("#ysf-" + bad[0]); if (el) try { el.focus(); } catch (e) {} return; }
    var b = ov.querySelector("#ysf-send"); if (b.disabled) return;
    b.disabled = true; b.textContent = f("sending");
    var payload = buildPayload(), title = (payload.event || payload.hackathon).title;
    var reset = function () { b.disabled = false; b.textContent = f("send"); };
    fetch(endpoint(), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload), credentials: "omit" })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { s: r.status, j: j || {} }; }); })
      .then(function (res) {
        reset();
        if ((res.s === 202 || res.s === 200) && res.j.id) return success(res.j, title);
        if (res.s === 429) return setMsg("err.rate");
        if (res.s === 400 && res.j.error === "missing_fields" && Array.isArray(res.j.fields)) { res.j.fields.forEach(function (k) { setErr(k, "e.required"); }); return setMsg("e.fix"); }
        if (res.s === 400 && res.j.error === "invalid_url") { setErr("url", "e.url"); return setMsg("e.fix"); }
        setMsg("err.server", String(res.s) + (res.j.error ? " " + String(res.j.error).slice(0, 40) : ""));
      }, function () { reset(); setMsg("err.net"); });
  }
  function readStore() { try { var a = JSON.parse(localStorage.getItem(STORE) || "[]"); return Array.isArray(a) ? a : []; } catch (e) { return []; } }
  function success(j, title) {
    var saved = false;
    if (ov.querySelector("#ysf-save").checked && j.edit_key) {
      try { var a = readStore(); a.push({ id: j.id, edit_key: j.edit_key, title: title, kind: formKind, ts: new Date().toISOString() }); localStorage.setItem(STORE, JSON.stringify(a.slice(-200))); saved = true; } catch (e) {}
    }
    ov.querySelector("#ysf").hidden = true;
    renderOk(j, saved);
    var ok = ov.querySelector("#ysf-ok"); ok.hidden = false; try { ok.focus({ preventScroll: true }); } catch (e) {}
    var m = ov.querySelector(".modal"); if (m) m.scrollTop = 0;
  }
  function renderOk(j, saved) {
    var ok = ov.querySelector("#ysf-ok"); ok._res = j; ok._saved = saved;
    var link = /^https:\/\//.test(j.preview_url || "") ? j.preview_url : /^https:\/\//.test(j.status_url || "") ? j.status_url : "";
    ok.innerHTML = '<h4 class="ysf-ok-t">' + esc(f("ok.title")) + "</h4><p class=\"ysub-note\">" + esc(f("ok.note")) + "</p>" +
      '<dl class="ysf-dl"><dt>' + esc(f("ok.id")) + '</dt><dd><code id="ysf-ok-id">' + esc(j.id) + "</code></dd></dl>" +
      (link ? '<a class="ysf-status" href="' + esc(link) + '" target="_blank" rel="noopener">' + esc(f("ok.status")) + "</a>" : "") +
      (j.edit_key ? '<p class="ysf-keylab">' + esc(f("ok.key")) + '</p><div class="ysub-mail ysf-key"><code id="ysf-ok-key">' + esc(j.edit_key) + '</code><button type="button" class="yx-copy" id="ysf-copy-key"></button></div>' +
        '<p class="ysf-warn">' + esc(f("ok.warn")) + "</p>" : "") +
      '<p class="ysub-note">' + esc(f(saved ? "ok.saved" : "ok.notSaved")) + "</p>" +
      '<button type="button" class="ysf-again" id="ysf-again">' + esc(f("ok.again")) + "</button>";
    var cb = ok.querySelector("#ysf-copy-key");
    if (cb) { setCopyLabel(cb, false); cb.addEventListener("click", function () { copy(j.id + "\nedit_key: " + j.edit_key, this); }); }
    ok.querySelector("#ysf-again").addEventListener("click", function () { buildForm(formKind); paintForm(); });
  }

  /* ---------- submit modal ---------- */
  var TAB_ORDER = ["agent", "web", "mail"];
  var ov = null, tab = TAB_ORDER[0];
  function tabs() {
    var showWeb = hasForm(cfg().kind);
    return TAB_ORDER.filter(function (name) { return showWeb || name !== "web"; });
  }
  function mailHref() {
    var c = cfg(), x = t(), k = x[c.kind], subj = k.subject + (c.kind === "event" && c.city === "hk" ? x.hk : "");
    return "mailto:" + EMAIL + "?subject=" + encodeURIComponent(subj) + "&body=" + encodeURIComponent(k.body);
  }
  function build() {
    ov = d.createElement("div"); ov.className = "ovl ysub-ovl"; ov.id = "ysub";
    ov.innerHTML =
      '<div class="modal ysub" role="dialog" aria-modal="true" aria-labelledby="ysub-title">' +
      '<div class="mhead"><h3 id="ysub-title"></h3><button type="button" class="yx-close" id="ysub-close">✕</button></div>' +
      '<p class="ysub-lead" id="ysub-lead"></p>' +
      '<div class="ysub-tabs" role="tablist">' + TAB_ORDER.map(function (name) {
        return '<button type="button" class="ysub-tab" role="tab" id="ysub-tab-' + name + '" aria-controls="ysub-p-' + name + '" data-t="' + name + '"></button>';
      }).join("") + '</div>' +
      '<div class="ysub-pane" role="tabpanel" id="ysub-p-agent" aria-labelledby="ysub-tab-agent"><div class="yx-code"><button type="button" class="yx-copy" id="ysub-copy"></button><pre id="ysub-prompt" tabindex="0"></pre></div><p class="ysub-note" id="ysub-note"></p></div>' +
      '<div class="ysub-pane" role="tabpanel" id="ysub-p-web" aria-labelledby="ysub-tab-web" hidden></div>' +
      '<div class="ysub-pane" role="tabpanel" id="ysub-p-mail" aria-labelledby="ysub-tab-mail" hidden><div class="ysub-mail"><a class="ysub-addr" id="ysub-addr"></a><button type="button" class="yx-copy" id="ysub-copy-mail" data-icon-only></button></div><a class="ysub-send" id="ysub-send"></a><p class="ysub-note" id="ysub-mail-note"></p></div>' +
      "</div>";
    d.body.appendChild(ov);
    ov.addEventListener("click", function (e) { if (e.target === ov) close(); });
    ov.querySelector("#ysub-close").addEventListener("click", close);
    ov.querySelector(".ysub-tabs").addEventListener("click", function (e) { var b = e.target.closest("[data-t]"); if (b) { tab = b.getAttribute("data-t"); paint(); } });
    ov.querySelector(".ysub-tabs").addEventListener("keydown", function (e) {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      var ts = tabs(), i = ts.indexOf(tab); i = (i + (e.key === "ArrowRight" ? 1 : -1) + ts.length) % ts.length;
      tab = ts[i]; paint(); var b = ov.querySelector('[data-t="' + tab + '"]'); if (b) b.focus();
    });
    ov.querySelector("#ysub-copy").addEventListener("click", function () { copy(ov.querySelector("#ysub-prompt").textContent, this); });
    ov.querySelector("#ysub-copy-mail").addEventListener("click", function () { copy(EMAIL, this); });
    shell(ov, close);
  }
  function paint() {
    if (!ov) return;
    var c = cfg(), x = t(), k = x[c.kind], l = lang();
    var q = function (s) { return ov.querySelector(s); };
    q("#ysub-title").textContent = k.title;
    q("#ysub-close").setAttribute("aria-label", x.close); q("#ysub-close").title = x.close;
    var ts = tabs(); if (ts.indexOf(tab) < 0) tab = ts[0];
    q("#ysub-lead").textContent = x.lead; q("#ysub-lead").hidden = tab !== "agent";
    q("#ysub-tab-agent").textContent = x.tabAgent; q("#ysub-tab-web").textContent = f("tab"); q("#ysub-tab-mail").textContent = x.tabMail;
    q("#ysub-tab-web").hidden = ts.indexOf("web") < 0;
    TAB_ORDER.forEach(function (n) {
      var b = q("#ysub-tab-" + n), p = q("#ysub-p-" + n), sel = tab === n;
      b.setAttribute("aria-selected", sel ? "true" : "false"); b.tabIndex = sel ? 0 : -1; p.hidden = !sel;
    });
    if (tab === "web") {
      if (formKind !== c.kind) buildForm(c.kind);
      paintForm();
    }
    q("#ysub-prompt").textContent = typeof c.prompt === "function" ? (c.prompt(l) || "") : "";
    q("#ysub-note").textContent = k.note;
    var cp = q("#ysub-copy"); if (!cp.classList.contains("ok")) setCopyLabel(cp, false);
    var cm = q("#ysub-copy-mail"); cm.setAttribute("data-aria", x.copyMail); cm.title = x.copyMail; if (!cm.classList.contains("ok")) setCopyLabel(cm, false);
    var href = mailHref(), a = q("#ysub-addr"); a.textContent = EMAIL; a.href = href;
    var s = q("#ysub-send"); s.href = href; s.textContent = "✉️ " + x.openMail;
    q("#ysub-mail-note").textContent = x.mailNote;
  }
  function open() { if (!ov) build(); tab = tabs()[0]; paint(); var pre = ov.querySelector("#ysub-prompt"); pre.scrollTop = 0; ov.classList.add("open"); }
  function close() { if (ov) ov.classList.remove("open"); }

  /* ---------- subscribe modal (#ovl, markup owned by the page) ---------- */
  var sub = d.getElementById("ovl");
  function paintSub() {
    if (!sub) return; var x = t();
    var cl = d.getElementById("mclose1"); if (cl) { cl.textContent = "✕"; cl.setAttribute("aria-label", x.close); cl.title = x.close; }
    var cp = d.getElementById("mcopy"); if (cp && !cp.classList.contains("ok")) setCopyLabel(cp, false);
    var ex = d.getElementById("mex-sum"); if (ex) ex.textContent = x.ex;
  }
  if (sub) shell(sub, function () { if (typeof window.closeModal === "function") window.closeModal(); else sub.classList.remove("open"); });
  paintSub();

  if (window.YL && YL.onLang) YL.onLang(function () { setTimeout(function () { paint(); paintSub(); }, 0); });
  window.YLSubmit = { open: open, close: close, copy: copy, paint: function () { paint(); paintSub(); } };
  var labels = (window.YL_SUBMIT || {}).labels;
  if (labels) {
    var buttons = d.querySelectorAll("[data-yl-submit]");
    function labelButtons(language) {
      buttons.forEach(function (button) { button.textContent = labels[language] || labels.zh; });
    }
    labelButtons(lang());
    if (window.YL && YL.onLang) YL.onLang(labelButtons);
    buttons.forEach(function (button) {
      button.addEventListener("click", function () { window.YLSubmit.open(); });
      button.hidden = false;
    });
  }
})();
