(function () {
  const prompts = {
    zh: "请帮我给「Yat's List 香港活动清单」投稿一个活动。先读投稿规范 https://yatslist.com/AGENTS.md ，然后打开官方活动页核对日期、时间、地点、票价，按规范里的「HTTP API」方式提交（city 填「香港」；不需要 GitHub 账号，提交成功会返回一个 sub- 开头的编号）；如果 API 提交失败，就把活动信息发到投稿邮箱 event.submit@yatslist.com 。我要投稿的活动：【在这里填活动名和官方链接】。提交后把结果（成功编号或失败原因）告诉我。",
    tw: "請幫我給「Yat's List 香港活動清單」投稿一個活動。先讀投稿規範 https://yatslist.com/AGENTS.md ，然後打開官方活動頁核對日期、時間、地點、票價，按規範裡的「HTTP API」方式提交（city 填「香港」；不需要 GitHub 帳號，提交成功會返回一個 sub- 開頭的編號）；如果 API 提交失敗，就把活動信息發到投稿郵箱 event.submit@yatslist.com 。我要投稿的活動：【在這裡填活動名和官方連結】。提交後把結果（成功編號或失敗原因）告訴我。",
    en: "Please help me submit an event to “Yat's List — Hong Kong Events”. First read the submission guide at https://yatslist.com/AGENTS.md, then open the official event page to verify the date, time, venue and ticket price. Submit it via the guide's HTTP API method (set city to 香港; no GitHub account needed; a successful submission returns an id starting with “sub-”). If the API submission fails, email the event details to event.submit@yatslist.com instead. The event I want to submit: [event name and official link here]. After submitting, tell me the result (the success id or the reason it failed).",
    ja: "「Yat's List — 香港イベント」へのイベント投稿を手伝ってください。まず投稿ガイド https://yatslist.com/AGENTS.md を読み、次に公式イベントページを開いて日付・時間・会場・チケット料金を確認してください。ガイドにある HTTP API の方法で投稿してください（city は 香港 に設定してください。GitHub アカウントは不要です。投稿に成功すると「sub-」で始まる ID が返されます）。API での投稿に失敗した場合は、イベント情報を event.submit@yatslist.com へメールで送ってください。投稿したいイベント：[ここにイベント名と公式リンクを入力]。投稿後、結果（成功時の ID または失敗の理由）を教えてください。",
    ko: "“Yat's List — 홍콩 이벤트”에 이벤트 하나를 제보하도록 도와주세요. 먼저 https://yatslist.com/AGENTS.md 에 있는 제보 가이드를 읽고, 공식 이벤트 페이지를 열어 날짜, 시간, 장소, 티켓 가격을 확인해 주세요. 가이드의 HTTP API 방식으로 제출해 주세요(city는 香港으로 설정하고, GitHub 계정은 필요 없으며, 제출에 성공하면 “sub-”로 시작하는 id가 반환됩니다). API 제출이 실패하면 이벤트 정보를 event.submit@yatslist.com 으로 이메일로 보내 주세요. 제보할 이벤트: [여기에 이벤트 이름과 공식 링크를 입력]. 제출 후 결과(성공 id 또는 실패 이유)를 알려 주세요.",
    hi: "कृपया «Yat's List — हांगकांग इवेंट्स» पर एक इवेंट सबमिट करने में मेरी मदद करें। पहले https://yatslist.com/AGENTS.md पर दी गई सबमिशन गाइड पढ़ें, फिर इवेंट का आधिकारिक पेज खोलकर तारीख, समय, जगह और टिकट की कीमत जाँच लें। गाइड में बताए गए HTTP API तरीके से इसे सबमिट करें (city को 香港 रखें; GitHub अकाउंट की ज़रूरत नहीं; सफल सबमिशन पर «sub-» से शुरू होने वाला id मिलता है)। अगर API से सबमिशन विफल हो जाए, तो इवेंट की जानकारी event.submit@yatslist.com पर ईमेल कर दें। मैं यह इवेंट सबमिट करना चाहता/चाहती हूँ: [इवेंट का नाम और आधिकारिक लिंक यहाँ]। सबमिट करने के बाद मुझे हिन्दी में नतीजा बताएँ (सफलता का id या विफलता का कारण)।",
    ru: "Помоги мне добавить событие в «Yat's List — События в Гонконге». Сначала прочитай руководство по отправке: https://yatslist.com/AGENTS.md, затем открой официальную страницу события и проверь дату, время, место и цену билетов. Отправь событие через HTTP API, описанный в руководстве (укажи city = 香港; аккаунт GitHub не нужен; при успешной отправке вернётся id, начинающийся с «sub-»). Если отправка через API не удалась, вышли данные о событии на event.submit@yatslist.com. Событие, которое я хочу добавить: [название события и официальная ссылка]. После отправки сообщи мне результат на русском языке (id при успехе или причину ошибки)."
  };
  window.YL_SUBMIT = {
    kind: "event",
    city: "hk",
    labels: {
      zh: "提交活动",
      tw: "提交活動",
      en: "Submit event",
      ja: "イベントを投稿",
      ko: "이벤트 제보",
      hi: "इवेंट जोड़ें",
      ru: "Добавить событие"
    },
    prompt: function (lang) { return prompts[lang] || prompts.zh; }
  };
})();
