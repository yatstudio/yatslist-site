/* Yat's List · shared 「举报」 (report a problem) modal for /szevents/, /hkevents/, /hackathons/ and the detail pages
   /hkevents/e/<id>/, /hackathons/h/<id>/. Self-contained: injects its own CSS (uses the site CSS variables, light/dark).
   Bump ?v= in all these pages (and tools/build_hk_details.py, tools/build_hack_details.py) when you change it.
   API: YLReport.open({ kind: "event" | "hackathon", id, title, url, page }) — url = official page, page = detail page
          (absolute, or a path like "/e/<id>/"; falls back to the current page).
        YLReport.close() · YLReport.label(lang) — the short menu label (举报 / 檢舉 / Report / 報告 / 신고 / रिपोर्ट / Пожаловаться).
   Declarative trigger: any element with data-yl-report (+ data-kind, data-id, data-title, data-url, data-page) opens it.
   Primary action: POST https://submit.yatslist.com/v1/reports (tools/intake_server.py). On a network error or 404/405/5xx
   (endpoint not deployed yet) it falls back to the mailto flow and says so. 「复制举报内容」 always works; the mail subject
   starts with 【举报】 so a mail filter catches it. */
(function () {
  "use strict";
  var d = document, EMAIL = "event.submit@yatslist.com", BASE = "https://yatslist.com", PREFIX = "【举报】", MAX_BODY = 1500;
  var KEYS = ["wrong", "cancel", "link", "dup", "fraud", "other"];
  var L = {
    zh: { menu: "举报", title: "举报问题", reasonLabel: "原因", descLabel: "补充说明（选填）",
      descPh: "请写下正确的信息，或附上证据链接（如官方公告）", send: "用邮件发送", copy: "复制举报内容", copied: "已复制",
      need: "请先选择一个原因", note: "举报会发到 " + EMAIL + "，我们核实官方页面后修正或下架。", close: "关闭",
      r: { wrong: "信息有误（时间/地点/价格）", cancel: "活动已取消或改期", link: "报名链接失效", dup: "重复收录", fraud: "虚假/诈骗/违规内容", other: "其他" },
      b: { item: "条目", reason: "原因", desc: "说明", id: "条目 ID", kind: "类型", page: "页面", url: "官方链接", lang: "浏览器语言", none: "（无）" } },
    tw: { menu: "檢舉", title: "檢舉問題", reasonLabel: "原因", descLabel: "補充說明（選填）",
      descPh: "請寫下正確的資訊，或附上證據連結（如官方公告）", send: "用郵件發送", copy: "複製檢舉內容", copied: "已複製",
      need: "請先選擇一個原因", note: "檢舉會寄到 " + EMAIL + "，我們核實官方頁面後修正或下架。", close: "關閉",
      r: { wrong: "資訊有誤（時間/地點/價格）", cancel: "活動已取消或改期", link: "報名連結失效", dup: "重複收錄", fraud: "虛假/詐騙/違規內容", other: "其他" },
      b: { item: "條目", reason: "原因", desc: "說明", id: "條目 ID", kind: "類型", page: "頁面", url: "官方連結", lang: "瀏覽器語言", none: "（無）" } },
    en: { menu: "Report", title: "Report a problem", reasonLabel: "Reason", descLabel: "Details (optional)",
      descPh: "The correct info, or a link that shows it (e.g. an official notice)", send: "Send by email", copy: "Copy report", copied: "Copied",
      need: "Choose a reason first", note: "Reports go to " + EMAIL + ". We check the official page, then fix or remove the listing.", close: "Close",
      r: { wrong: "Wrong info (time/place/price)", cancel: "Cancelled or rescheduled", link: "Registration link broken", dup: "Duplicate listing", fraud: "Fake, scam or inappropriate", other: "Other" },
      b: { item: "Item", reason: "Reason", desc: "Details", id: "Item ID", kind: "Kind", page: "Page", url: "Official link", lang: "Browser language", none: "(none)" } },
    ja: { menu: "報告", title: "問題を報告", reasonLabel: "理由", descLabel: "補足（任意）",
      descPh: "正しい情報、または根拠となるリンク（公式のお知らせなど）を書いてください", send: "メールで送信", copy: "報告内容をコピー", copied: "コピーしました",
      need: "先に理由を選んでください", note: "報告は " + EMAIL + " に届きます。公式ページを確認し、修正または掲載を取り下げます。", close: "閉じる",
      r: { wrong: "情報の誤り（日時・場所・料金）", cancel: "中止または日程変更", link: "申込リンクが無効", dup: "重複掲載", fraud: "虚偽・詐欺・不適切な内容", other: "その他" },
      b: { item: "項目", reason: "理由", desc: "補足", id: "項目 ID", kind: "種類", page: "ページ", url: "公式リンク", lang: "ブラウザの言語", none: "（なし）" } },
    ko: { menu: "신고", title: "문제 신고", reasonLabel: "사유", descLabel: "추가 설명(선택)",
      descPh: "올바른 정보나 근거 링크(공식 공지 등)를 적어 주세요", send: "이메일로 보내기", copy: "신고 내용 복사", copied: "복사됨",
      need: "먼저 사유를 선택해 주세요", note: "신고는 " + EMAIL + "로 전송됩니다. 공식 페이지를 확인한 뒤 수정하거나 삭제합니다.", close: "닫기",
      r: { wrong: "정보 오류(일시/장소/요금)", cancel: "취소 또는 일정 변경", link: "신청 링크 오류", dup: "중복 등록", fraud: "허위/사기/부적절한 내용", other: "기타" },
      b: { item: "항목", reason: "사유", desc: "설명", id: "항목 ID", kind: "유형", page: "페이지", url: "공식 링크", lang: "브라우저 언어", none: "(없음)" } },
    hi: { menu: "रिपोर्ट", title: "समस्या रिपोर्ट करें", reasonLabel: "कारण", descLabel: "विवरण (वैकल्पिक)",
      descPh: "सही जानकारी लिखें, या उसे दिखाने वाला लिंक जोड़ें (जैसे आधिकारिक सूचना)", send: "ईमेल से भेजें", copy: "रिपोर्ट कॉपी करें", copied: "कॉपी हो गया",
      need: "पहले एक कारण चुनें", note: "रिपोर्ट " + EMAIL + " पर जाती है। हम आधिकारिक पेज जाँचकर लिस्टिंग ठीक करते हैं या हटा देते हैं।", close: "बंद करें",
      r: { wrong: "गलत जानकारी (समय/स्थान/कीमत)", cancel: "रद्द या तारीख बदली", link: "रजिस्ट्रेशन लिंक काम नहीं करता", dup: "दोहराई गई लिस्टिंग", fraud: "नकली, धोखाधड़ी या अनुचित", other: "अन्य" },
      b: { item: "आइटम", reason: "कारण", desc: "विवरण", id: "आइटम ID", kind: "प्रकार", page: "पेज", url: "आधिकारिक लिंक", lang: "ब्राउज़र की भाषा", none: "(कुछ नहीं)" } },
    ru: { menu: "Пожаловаться", title: "Сообщить о проблеме", reasonLabel: "Причина", descLabel: "Подробности (необязательно)",
      descPh: "Укажите верные данные или ссылку, которая их подтверждает (например, официальное объявление)", send: "Отправить по email", copy: "Копировать жалобу", copied: "Скопировано",
      need: "Сначала выберите причину", note: "Жалобы приходят на " + EMAIL + ". Мы проверяем официальную страницу, затем исправляем или удаляем запись.", close: "Закрыть",
      r: { wrong: "Неверные данные (время/место/цена)", cancel: "Отменено или перенесено", link: "Ссылка на регистрацию не работает", dup: "Дубликат", fraud: "Фейк, мошенничество или неприемлемое", other: "Другое" },
      b: { item: "Запись", reason: "Причина", desc: "Подробности", id: "ID записи", kind: "Тип", page: "Страница", url: "Официальная ссылка", lang: "Язык браузера", none: "(нет)" } }
  };
  /* strings for the API flow (POST /v1/reports). One object per language; a missing key falls back to en. */
  var A = {
    zh: { submit: "提交举报", sending: "提交中…", contact: "联系邮箱（选填）", contactNote: "只用于就这条举报联系你，不会公开。",
      note: "举报直接提交给维护者，我们核实官方页面后修正或下架。", ok: "已收到，我们会核实后处理", dup: "你之前已经举报过这一条，我们会一起处理。", done: "完成",
      email: "邮箱格式不对", rate: "提交太频繁了，请稍后再试，或用下面的「复制举报内容」发邮件给我们。",
      fallback: "举报接口暂时不可用，已改为打开邮件。如果没有弹出邮件，请点「复制举报内容」，发到 " + EMAIL + "。", mail: "打开邮件", fail: "提交失败（{code}），请稍后再试，或复制举报内容发邮件。" },
    tw: { submit: "提交檢舉", sending: "提交中…", contact: "聯絡信箱（選填）", contactNote: "只用於就這條檢舉聯絡你，不會公開。",
      note: "檢舉直接提交給維護者，我們核實官方頁面後修正或下架。", ok: "已收到，我們會核實後處理", dup: "你之前已檢舉過這一條，我們會一併處理。", done: "完成",
      email: "信箱格式不對", rate: "提交太頻繁了，請稍後再試，或用下面的「複製檢舉內容」寄信給我們。",
      fallback: "檢舉介面暫時無法使用，已改為打開郵件。如果沒有跳出郵件，請點「複製檢舉內容」，寄到 " + EMAIL + "。", mail: "打開郵件", fail: "提交失敗（{code}），請稍後再試，或複製檢舉內容寄信。" },
    en: { submit: "Send report", sending: "Sending…", contact: "Contact email (optional)", contactNote: "Only used to contact you about this report. Never published.",
      note: "Reports go straight to the maintainers. We check the official page, then fix or remove the listing.", ok: "Received. We'll check it and follow up.", dup: "You already reported this. We'll handle it together.", done: "Done",
      email: "That email address doesn't look right", rate: "Too many reports. Try again later, or use 「Copy report」 below and email it to us.",
      fallback: "The report service isn't available right now, so we opened your email app instead. If nothing opened, use 「Copy report」 and send it to " + EMAIL + ".", mail: "Open email", fail: "Sending failed ({code}). Try again later, or copy the report and email it." },
    ja: { submit: "報告を送信", sending: "送信中…", contact: "連絡先メール（任意）", contactNote: "この報告について連絡するためだけに使い、公開しません。",
      note: "報告は運営者に直接届きます。公式ページを確認し、修正または掲載を取り下げます。", ok: "受け付けました。確認のうえ対応します", dup: "この項目はすでに報告済みです。まとめて対応します。", done: "完了",
      email: "メールアドレスの形式が正しくありません", rate: "送信回数が多すぎます。しばらくしてから再度お試しいただくか、下の「報告内容をコピー」でメールしてください。",
      fallback: "報告の受付が現在利用できないため、メールを開きました。開かない場合は「報告内容をコピー」して " + EMAIL + " に送ってください。", mail: "メールを開く", fail: "送信に失敗しました（{code}）。しばらくしてから再度お試しいただくか、内容をコピーしてメールしてください。" },
    ko: { submit: "신고 제출", sending: "제출 중…", contact: "연락 이메일(선택)", contactNote: "이 신고 건으로 연락할 때만 쓰고, 공개하지 않아요.",
      note: "신고는 운영자에게 바로 전달돼요. 공식 페이지를 확인한 뒤 수정하거나 삭제합니다.", ok: "접수됐어요. 확인 후 처리할게요", dup: "이미 신고한 항목이에요. 함께 처리할게요.", done: "완료",
      email: "이메일 형식이 올바르지 않아요", rate: "신고가 너무 많아요. 잠시 후 다시 시도하거나 아래 「신고 내용 복사」로 이메일을 보내 주세요.",
      fallback: "지금은 신고 접수 서버를 쓸 수 없어 이메일 앱을 열었어요. 열리지 않으면 「신고 내용 복사」 후 " + EMAIL + "로 보내 주세요.", mail: "이메일 열기", fail: "제출에 실패했어요({code}). 잠시 후 다시 시도하거나 내용을 복사해 이메일로 보내 주세요." },
    hi: { submit: "रिपोर्ट भेजें", sending: "भेजा जा रहा है…", contact: "संपर्क ईमेल (वैकल्पिक)", contactNote: "सिर्फ़ इस रिपोर्ट के बारे में आपसे संपर्क के लिए। कभी सार्वजनिक नहीं होगा।",
      note: "रिपोर्ट सीधे मेंटेनर तक जाती है। हम आधिकारिक पेज जाँचकर लिस्टिंग ठीक करते हैं या हटा देते हैं।", ok: "मिल गया। हम जाँच करके कार्रवाई करेंगे", dup: "आप यह पहले ही रिपोर्ट कर चुके हैं। हम इसे साथ में देखेंगे।", done: "हो गया",
      email: "ईमेल पता सही नहीं लगता", rate: "बहुत ज़्यादा रिपोर्ट। थोड़ी देर बाद कोशिश करें, या नीचे 「रिपोर्ट कॉपी करें」 से हमें ईमेल करें।",
      fallback: "रिपोर्ट सेवा अभी उपलब्ध नहीं है, इसलिए ईमेल ऐप खोला गया। अगर कुछ नहीं खुला, तो 「रिपोर्ट कॉपी करें」 दबाकर " + EMAIL + " पर भेजें।", mail: "ईमेल खोलें", fail: "भेजना विफल ({code})। थोड़ी देर बाद कोशिश करें, या रिपोर्ट कॉपी करके ईमेल करें।" },
    ru: { submit: "Отправить жалобу", sending: "Отправка…", contact: "Email для связи (необязательно)", contactNote: "Используем только для связи по этой жалобе. Не публикуется.",
      note: "Жалобы сразу попадают к модераторам. Мы проверяем официальную страницу, затем исправляем или удаляем запись.", ok: "Получено. Мы проверим и примем меры", dup: "Вы уже сообщали об этой записи. Рассмотрим всё вместе.", done: "Готово",
      email: "Похоже, email указан неверно", rate: "Слишком много жалоб. Попробуйте позже или нажмите «Копировать жалобу» ниже и отправьте её нам по email.",
      fallback: "Сервис жалоб сейчас недоступен, поэтому открылось почтовое приложение. Если ничего не открылось, нажмите «Копировать жалобу» и отправьте текст на " + EMAIL + ".", mail: "Открыть почту", fail: "Не удалось отправить ({code}). Попробуйте позже или скопируйте жалобу и отправьте по email." }
  };
  var API = "https://submit.yatslist.com/v1/reports";
  var REASON_API = { wrong: "wrong_info", cancel: "cancelled", link: "broken_link", dup: "duplicate", fraud: "fraud", other: "other" };
  var KINDS = ["event", "hackathon", "talk", "topic"];
  function lang() { var l = window.YL && YL.lang; try { if (typeof LANG === "string" && LANG) l = LANG; } catch (e) {} return L[l] ? l : "zh"; }
  function t() { return L[lang()]; }
  function a(k) { var o = A[lang()] || {}; return o[k] != null ? o[k] : (A.en[k] != null ? A.en[k] : A.zh[k]); }

  /* ---------- CSS ---------- */
  var css = [
    ".yrep-ovl{position:fixed;inset:0;z-index:220;display:none;align-items:flex-start;justify-content:center;padding:clamp(18px,4vw,24px);overflow:auto;background:rgba(0,0,0,.8);backdrop-filter:blur(12px) saturate(120%)}",
    ".yrep-ovl.open{display:flex}",
    ".yrep{position:relative;box-sizing:border-box;width:100%;max-width:560px;max-height:calc(100dvh - 2*clamp(18px,4vw,24px));overflow:auto;overscroll-behavior:contain;margin:auto 0;background:var(--panel);color:var(--ink);border:1px solid var(--border-hover,rgba(255,255,255,.16));border-radius:var(--r-lg,16px);padding:clamp(18px,4vw,24px);box-shadow:var(--shadow-md,0 8px 30px rgba(0,0,0,.4));font-family:var(--font-sans,inherit);line-height:1.6;text-align:left}",
    ".yrep-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:4px}",
    ".yrep-head h3{margin:0;font-size:clamp(1.1rem,2.4vw,1.24rem);font-weight:650;color:var(--ink)}",
    ".yrep-x{flex:0 0 auto;display:inline-flex;align-items:center;justify-content:center;width:40px;height:40px;padding:0;border-radius:10px;border:1px solid var(--border-hover,rgba(255,255,255,.16));background:transparent;color:var(--ink-sec);font-size:18px;line-height:1;cursor:pointer;font-family:inherit}",
    ".yrep-x:hover{color:var(--ink);background:var(--panel-hover)}",
    ".yrep-item{margin:8px 0 14px;padding:10px 14px;border-radius:12px;border:1px solid var(--border,rgba(255,255,255,.08));background:var(--panel-hover);color:var(--ink);font-weight:600;font-size:.95rem;overflow-wrap:anywhere}",
    ".yrep-lab{display:block;margin:12px 0 6px;color:var(--ink-sec);font-size:.86rem;font-weight:600}",
    ".yrep-chips{display:flex;flex-wrap:wrap;gap:8px}",
    ".yrep-chip{min-height:38px;padding:6px 12px;border-radius:999px;border:1px solid var(--border-hover,rgba(255,255,255,.16));background:transparent;color:var(--ink-sec);font:500 .88rem/1.3 var(--font-sans,inherit);cursor:pointer;text-align:left}",
    ".yrep-chip:hover{color:var(--ink);border-color:var(--green)}",
    ".yrep-chip[aria-checked=\"true\"]{background:var(--green);border-color:var(--green);color:var(--bg);font-weight:650}",
    "[data-theme=\"light\"] .yrep-chip[aria-checked=\"true\"]{color:#fff}",
    ".yrep-chips.err .yrep-chip{border-color:#e5534b}",
    ".yrep textarea{display:block;width:100%;box-sizing:border-box;min-height:96px;margin:0;padding:10px 12px;border-radius:12px;border:1px solid var(--border-hover,rgba(255,255,255,.16));background:rgba(0,0,0,.3);color:var(--ink);font:400 .92rem/1.6 var(--font-sans,inherit);resize:vertical}",
    "[data-theme=\"light\"] .yrep textarea{background:rgba(16,42,32,.04);border-color:rgba(16,42,32,.18)}",
    ".yrep textarea:focus{outline:none;border-color:var(--green)}",
    ".yrep-err{margin:8px 0 0;color:#e5534b;font-size:.86rem}",
    ".yrep [hidden]{display:none!important}",
    ".yrep input[type=email]{display:block;width:100%;box-sizing:border-box;min-height:44px;margin:0;padding:10px 12px;border-radius:12px;border:1px solid var(--border-hover,rgba(255,255,255,.16));background:rgba(0,0,0,.3);color:var(--ink);font:400 16px/1.4 var(--font-sans,inherit)}",
    "[data-theme=\"light\"] .yrep input[type=email]{background:rgba(16,42,32,.04);border-color:rgba(16,42,32,.18)}",
    ".yrep input[type=email]:focus{outline:none;border-color:var(--green)}",
    ".yrep input[type=email].bad{border-color:#e5534b}",
    ".yrep-hint{margin:6px 0 0;color:var(--ink-ter,var(--ink-sec));font-size:.8rem;line-height:1.5}",
    ".yrep-send:disabled{opacity:.6;cursor:progress}",
    ".yrep-msg{margin:12px 0 0;padding:10px 12px;border-radius:10px;border:1px solid #e5534b;color:#e5534b;font-size:.88rem;line-height:1.5;overflow-wrap:anywhere}",
    ".yrep-msg.info{border-color:#ffb454;color:var(--ink);background:rgba(255,180,84,.1)}",
    ".yrep-msg a{color:inherit;text-decoration:underline;margin-left:4px}",
    ".yrep-ok{margin:14px 0 0;padding:16px;border-radius:12px;border:1px solid var(--green);background:rgba(46,230,168,.08);color:var(--ink);font-size:1rem;font-weight:650;line-height:1.5;outline:none}",
    ".yrep-ok small{display:block;margin-top:4px;color:var(--ink-sec);font-weight:400;font-size:.86rem}",
    ".yrep-row{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}",
    ".yrep-send,.yrep-copy{flex:1 1 180px;display:inline-flex;align-items:center;justify-content:center;min-height:46px;padding:0 14px;border-radius:12px;font:650 .95rem/1.2 var(--font-sans,inherit);text-decoration:none;cursor:pointer;box-sizing:border-box;text-align:center}",
    ".yrep-send{background:var(--green);border:1px solid var(--green);color:var(--bg)}",
    "[data-theme=\"light\"] .yrep-send{color:#fff}",
    ".yrep-send:hover{filter:brightness(1.08)}",
    ".yrep-copy{background:transparent;border:1px solid var(--border-hover,rgba(255,255,255,.16));color:var(--ink)}",
    ".yrep-copy:hover{border-color:var(--green);color:var(--green)}",
    ".yrep-copy.ok{border-color:var(--green);color:var(--green)}",
    ".yrep-note{margin:12px 0 0;color:var(--ink-ter,var(--ink-sec));font-size:.82rem;line-height:1.5;overflow-wrap:anywhere}",
    ".yrep-x:focus-visible,.yrep-chip:focus-visible,.yrep-send:focus-visible,.yrep-copy:focus-visible{outline:2px solid var(--green);outline-offset:2px}",
    ".cmenu>.yrep-mi{color:var(--ink-sec)}",
    ".cmenu>.yrep-mi:hover{color:var(--green)}",
    ".yrep-foot{margin:32px 0 0;font-size:.85rem}",
    ".yrep-foot a{color:var(--ink-sec);text-decoration:underline;text-underline-offset:3px}",
    ".yrep-foot a:hover{color:var(--green)}",
    "html.yrep-lock,html.yrep-lock body{overflow:hidden}",
    "@media (max-width:820px){",
    " .yrep-ovl.open{align-items:flex-end;padding:0}",
    " .yrep{max-width:100%;max-height:90dvh;margin:0;border-radius:18px 18px 0 0;border-bottom:0;padding:14px 16px calc(16px + env(safe-area-inset-bottom));animation:yrepUp .22s cubic-bezier(.4,0,.2,1)}",
    "}",
    "@keyframes yrepUp{from{transform:translateY(24px);opacity:.6}to{transform:none;opacity:1}}"
  ].join("\n");
  var st = d.createElement("style"); st.id = "yrep-css"; st.textContent = css; (d.head || d.documentElement).appendChild(st);

  /* ---------- report text ---------- */
  var item = null, reason = "", ov = null, opener = null;
  function abs(u, fallback) {
    u = String(u || "").trim();
    if (u.charAt(0) === "/" && u.charAt(1) !== "/") return BASE + u;
    return /^https?:\/\//i.test(u) ? u : (fallback || "");
  }
  function clip(s, n) { s = String(s || ""); return s.length > n ? s.slice(0, n - 1) + "…" : s; }
  function subject() {
    var x = t(), title = clip(item.title || item.id || "", 80);
    return PREFIX + (reason ? x.r[reason] : x.title) + (title ? " · " + title : "");
  }
  function body() {
    var x = t(), b = x.b, desc = String((ov && ov.querySelector("#yrep-desc").value) || "").trim();
    var lines = function (dsc) {
      return [
        b.item + "：" + clip(item.title, 200),
        b.reason + "：" + (reason ? x.r[reason] : b.none),
        b.desc + "：" + (dsc || b.none),
        "",
        b.id + "：" + (item.id || b.none),
        b.kind + "：" + item.kind,
        b.page + "：" + (item.page || b.none),
        b.url + "：" + (item.url || b.none),
        b.lang + "：" + (navigator.language || "") + " (" + lang() + ")"
      ].join("\n");
    };
    var text = lines(desc);
    if (text.length > MAX_BODY) {
      var room = Math.max(0, MAX_BODY - (text.length - desc.length) - 1);
      text = lines(desc.slice(0, room) + "…");
    }
    return text;
  }
  function mailHref() { return "mailto:" + EMAIL + "?subject=" + encodeURIComponent(subject()) + "&body=" + encodeURIComponent(body()); }
  function copyText() { return "To: " + EMAIL + "\nSubject: " + subject() + "\n\n" + body(); }

  /* ---------- copy ---------- */
  function fallbackCopy(text) {
    var ta = d.createElement("textarea"); ta.value = text; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;top:0;left:0;opacity:0";
    ov.appendChild(ta); ta.select(); var ok = false; try { ok = d.execCommand("copy"); } catch (e) {} ov.removeChild(ta); return ok;
  }
  function copy(b) {
    var text = copyText(), done = function () {
      b.classList.add("ok"); b.textContent = "✓ " + t().copied; clearTimeout(b._yrT);
      b._yrT = setTimeout(function () { b.classList.remove("ok"); b.textContent = t().copy; }, 1500);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, function () { if (fallbackCopy(text)) done(); });
    else if (fallbackCopy(text)) done();
  }

  /* ---------- modal ---------- */
  function q(s) { return ov.querySelector(s); }
  function build() {
    ov = d.createElement("div"); ov.className = "yrep-ovl"; ov.id = "yrep";
    ov.innerHTML =
      '<div class="yrep" role="dialog" aria-modal="true" aria-labelledby="yrep-title">' +
      '<div class="yrep-head"><h3 id="yrep-title"></h3><button type="button" class="yrep-x" id="yrep-close">✕</button></div>' +
      '<div class="yrep-item" id="yrep-item"></div>' +
      '<span class="yrep-lab" id="yrep-rlab"></span>' +
      '<div class="yrep-chips" id="yrep-chips" role="radiogroup" aria-labelledby="yrep-rlab">' +
      KEYS.map(function (k) { return '<button type="button" class="yrep-chip" role="radio" aria-checked="false" data-r="' + k + '"></button>'; }).join("") +
      "</div>" +
      '<p class="yrep-err" id="yrep-err" role="alert" hidden></p>' +
      '<label class="yrep-lab" for="yrep-desc" id="yrep-dlab"></label>' +
      '<textarea id="yrep-desc" rows="4" maxlength="1000"></textarea>' +
      '<label class="yrep-lab" for="yrep-contact" id="yrep-clab"></label>' +
      '<input type="email" id="yrep-contact" maxlength="254" autocomplete="email" aria-describedby="yrep-cnote">' +
      '<p class="yrep-hint" id="yrep-cnote"></p>' +
      '<input type="text" id="yrep-website" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-9999px;width:1px;height:1px;opacity:0">' +
      '<p class="yrep-msg" id="yrep-msg" role="alert" hidden></p>' +
      '<div class="yrep-row" id="yrep-row"><button type="button" class="yrep-send" id="yrep-send"></button><button type="button" class="yrep-copy" id="yrep-copy"></button></div>' +
      '<div class="yrep-ok" id="yrep-ok" role="status" tabindex="-1" hidden></div>' +
      '<p class="yrep-note" id="yrep-note"></p>' +
      "</div>";
    d.body.appendChild(ov);
    ov.addEventListener("click", function (e) { if (e.target === ov) close(); });
    q("#yrep-close").addEventListener("click", close);
    q("#yrep-chips").addEventListener("click", function (e) {
      var b = e.target.closest("[data-r]"); if (!b) return;
      reason = b.getAttribute("data-r"); q("#yrep-err").hidden = true; q("#yrep-chips").classList.remove("err"); paint();
    });
    q("#yrep-chips").addEventListener("keydown", function (e) {
      var dir = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
      if (!dir) return; e.preventDefault();
      var i = KEYS.indexOf(reason); i = i < 0 ? (dir > 0 ? 0 : KEYS.length - 1) : (i + dir + KEYS.length) % KEYS.length;
      reason = KEYS[i]; paint(); q('[data-r="' + reason + '"]').focus();
    });
    q("#yrep-send").addEventListener("click", function () { if (need()) send(); });
    q("#yrep-contact").addEventListener("input", function () { this.classList.remove("bad"); if (q("#yrep-msg").getAttribute("data-k") === "email") msg(""); });
    q("#yrep-copy").addEventListener("click", function () { if (need()) copy(this); });
    ov.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); return; }
      if (e.key !== "Tab") return;
      var f = [].filter.call(ov.querySelectorAll("button,a[href],textarea,input"), function (el) { return el.offsetParent !== null && !el.disabled && el.tabIndex >= 0; });
      if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && (d.activeElement === first || !ov.contains(d.activeElement))) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && (d.activeElement === last || !ov.contains(d.activeElement))) { e.preventDefault(); first.focus(); }
    });
    /* Esc pressed while focus is outside the dialog (e.g. right after a mouse click on the page) */
    d.addEventListener("keydown", function (e) { if (e.key === "Escape" && isOpen()) close(); });
  }
  function need() {
    if (reason) return true;
    var er = q("#yrep-err"); er.textContent = t().need; er.hidden = false; q("#yrep-chips").classList.add("err");
    var c = q(".yrep-chip"); if (c) c.focus();
    return false;
  }
  function paint() {
    if (!ov || !item) return;
    var x = t();
    q("#yrep-title").textContent = x.title;
    q("#yrep-close").setAttribute("aria-label", x.close); q("#yrep-close").title = x.close;
    q("#yrep-item").textContent = item.title || item.id || "";
    q("#yrep-rlab").textContent = x.reasonLabel;
    [].forEach.call(ov.querySelectorAll(".yrep-chip"), function (b) {
      var k = b.getAttribute("data-r"), on = k === reason;
      b.textContent = x.r[k]; b.setAttribute("aria-checked", on ? "true" : "false");
      b.tabIndex = on || (!reason && k === KEYS[0]) ? 0 : -1;
    });
    if (!q("#yrep-err").hidden) q("#yrep-err").textContent = x.need;
    q("#yrep-dlab").textContent = x.descLabel;
    q("#yrep-desc").placeholder = x.descPh;
    q("#yrep-clab").textContent = a("contact"); q("#yrep-cnote").textContent = a("contactNote");
    var s = q("#yrep-send"); s.textContent = a(s.disabled ? "sending" : "submit");
    var c = q("#yrep-copy"); if (!c.classList.contains("ok")) c.textContent = x.copy;
    q("#yrep-note").textContent = a("note");
    var m = q("#yrep-msg"); if (!m.hidden && m.getAttribute("data-k")) msg(m.getAttribute("data-k"), m.getAttribute("data-code"));
    var ok = q("#yrep-ok"); if (!ok.hidden) showOk(ok._dup);
  }

  /* ---------- send: POST /v1/reports, mailto fallback when the endpoint is missing or unreachable ---------- */
  var MAIL_RE = /^[^@\s<>"']+@[^@\s<>"']+\.[A-Za-z]{2,24}$/;
  function msg(k, code) {
    var m = q("#yrep-msg");
    if (!k) { m.hidden = true; m.removeAttribute("data-k"); m.innerHTML = ""; return; }
    m.setAttribute("data-k", k); if (code) m.setAttribute("data-code", code); else m.removeAttribute("data-code");
    m.className = "yrep-msg" + (k === "fallback" ? " info" : "");
    var text = String(a(k)).replace("{code}", code || ""), h = text.replace(/[&<>]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]; });
    if (k === "fallback") h += ' <a id="yrep-mail" href="' + mailHref().replace(/"/g, "&quot;") + '">' + a("mail") + "</a>";
    m.innerHTML = h; m.hidden = false;
  }
  function showOk(dup) {
    var ok = q("#yrep-ok"); ok._dup = dup;
    ok.innerHTML = "✅ " + a("ok").replace(/[&<>]/g, "") + (dup ? "<small>" + a("dup").replace(/[&<>]/g, "") + "</small>" : "");
    ok.hidden = false;
  }
  function reportPayload() {
    var desc = String(q("#yrep-desc").value || "").trim().slice(0, 1000);
    var page = /^https:\/\/yatslist\.com\//.test(item.page) ? item.page : BASE + "/";
    return { kind: KINDS.indexOf(item.kind) >= 0 ? item.kind : "event", item_id: item.id, reason: REASON_API[reason] || "other",
      note: desc, page_url: page, contact: String(q("#yrep-contact").value || "").trim(), lang: lang(), website: q("#yrep-website").value };
  }
  function fallbackMail() {
    msg("fallback");
    try { location.href = mailHref(); } catch (e) {}
  }
  function send() {
    var ce = q("#yrep-contact"), cv = String(ce.value || "").trim();
    if (cv && !MAIL_RE.test(cv)) { ce.classList.add("bad"); msg("email"); ce.focus(); return; }
    /* the API only accepts short slug ids; anything else (old or missing ids) goes by email */
    if (!/^[a-z0-9-]{1,32}$/.test(item.id)) return fallbackMail();
    var b = q("#yrep-send"); if (b.disabled) return;
    msg(""); b.disabled = true; b.textContent = a("sending");
    var done = function () { b.disabled = false; b.textContent = a("submit"); };
    var p;
    try { p = fetch(API, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(reportPayload()), credentials: "omit" }); }
    catch (e) { done(); return fallbackMail(); }
    p.then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { s: r.status, j: j || {} }; }); })
      .then(function (res) {
        done();
        if (res.s === 200 && res.j.ok) { q("#yrep-row").hidden = true; showOk(!!res.j.duplicate); try { q("#yrep-ok").focus({ preventScroll: true }); } catch (e) {} return; }
        if (res.s === 404 || res.s === 405 || res.s === 501 || res.s === 502 || res.s === 503 || res.s === 504) return fallbackMail();
        if (res.s === 429) return msg("rate");
        if (res.s === 400 && res.j.error === "invalid_contact") { ce.classList.add("bad"); return msg("email"); }
        msg("fail", String(res.s) + (res.j.error ? " " + String(res.j.error).slice(0, 40) : ""));
      }, function () { done(); fallbackMail(); });
  }
  function isOpen() { return !!ov && ov.classList.contains("open"); }
  function open(o) {
    o = o || {};
    item = {
      kind: KINDS.indexOf(o.kind) >= 0 ? o.kind : "event",
      id: String(o.id || ""),
      title: String(o.title || "").trim(),
      url: abs(o.url),
      page: abs(o.page, location.origin === BASE ? location.href.split("#")[0] : BASE + location.pathname)
    };
    if (!ov) build();
    reason = ""; q("#yrep-desc").value = ""; q("#yrep-err").hidden = true; q("#yrep-chips").classList.remove("err");
    q("#yrep-contact").value = ""; q("#yrep-contact").classList.remove("bad"); q("#yrep-website").value = "";
    msg(""); q("#yrep-ok").hidden = true; q("#yrep-row").hidden = false;
    var sb = q("#yrep-send"); sb.disabled = false;
    var c = q("#yrep-copy"); c.classList.remove("ok"); clearTimeout(c._yrT);
    paint();
    if (!isOpen()) { opener = d.activeElement; d.documentElement.classList.add("yrep-lock"); }
    ov.classList.add("open");
    setTimeout(function () { try { q("#yrep-close").focus({ preventScroll: true }); } catch (e) {} }, 0);
  }
  function close() {
    if (!isOpen()) return;
    ov.classList.remove("open"); d.documentElement.classList.remove("yrep-lock");
    if (opener && opener.focus && d.contains(opener)) { try { opener.focus({ preventScroll: true }); } catch (e) {} }
    opener = null;
  }

  /* declarative trigger: <a href="#" data-yl-report data-kind data-id data-title data-url data-page> */
  d.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("[data-yl-report]"); if (!a) return;
    e.preventDefault();
    open({ kind: a.getAttribute("data-kind"), id: a.getAttribute("data-id"), title: a.getAttribute("data-title"), url: a.getAttribute("data-url"), page: a.getAttribute("data-page") });
  });

  if (window.YL && YL.onLang) YL.onLang(function () { setTimeout(paint, 0); });
  window.YLReport = { open: open, close: close, label: function (l) { return (L[l] || t()).menu; } };
})();
