(function () {
  const prompts = {
    zh: "请帮我给「Yat's List 黑客松清单」投稿一场黑客松。先读投稿规范 https://yatslist.com/AGENTS.md 里「黑客松投稿」一节，然后打开官方页核对报名截止时间、举办地区、形式（线下 / 线上 / 线上+线下）和奖金，再按规范把比赛名称、官方链接和核对到的信息 POST 到 https://submit.yatslist.com/v1/hackathons 提交（不需要 GitHub 账号）。提交成功后，把回执里的编号 id 和 edit_token / edit_key 存好，并把状态查询链接告诉我。我要投稿的比赛：【在这里填比赛名和官方链接】。",
    tw: "請幫我給「Yat's List 黑客松清單」投稿一場黑客松。先讀投稿規範 https://yatslist.com/AGENTS.md 裡「黑客松投稿」一節，然後打開官方頁核對報名截止時間、舉辦地區、形式（線下 / 線上 / 線上+線下）和獎金，再按規範把比賽名稱、官方鏈接和核對到的信息 POST 到 https://submit.yatslist.com/v1/hackathons 提交（不需要 GitHub 帳號）。提交成功後，把回執裡的編號 id 和 edit_token / edit_key 存好，並把狀態查詢鏈接告訴我。我要投稿的比賽：【在這裡填比賽名和官方鏈接】。",
    en: "Please help me submit a hackathon to “Yat's List — Hackathons”. First read the “Hackathon submissions” section of the guide at https://yatslist.com/AGENTS.md, then open the official page to verify the registration deadline, region, format (in-person / online / hybrid) and prize. Then POST the contest name, official link and the verified details to https://submit.yatslist.com/v1/hackathons as described in the guide (no GitHub account needed). After submitting, save the returned id and edit_token / edit_key, and tell me the status link. The hackathon I want to submit: [hackathon name and official link here].",
    ja: "「Yat's List — ハッカソン」へのハッカソン投稿を手伝ってください。まず https://yatslist.com/AGENTS.md のガイドにある「ハッカソンの投稿」セクションを読み、次に公式ページを開いて、応募締切、開催地域、形式（オフライン / オンライン / ハイブリッド）、賞金を確認してください。その後、ガイドの説明に従って、コンテスト名、公式リンク、確認した情報を https://submit.yatslist.com/v1/hackathons に POST してください（GitHub アカウントは不要です）。投稿後は、返された id と edit_token / edit_key を保存し、ステータス確認用のリンクを教えてください。投稿したいハッカソン：[ここにハッカソン名と公式リンクを入力]。",
    ko: "“Yat's List — Hackathons”에 해커톤을 제출하는 것을 도와주세요. 먼저 https://yatslist.com/AGENTS.md 가이드의 “Hackathon submissions” 섹션을 읽은 다음, 공식 페이지를 열어 참가 신청 마감일, 개최 지역, 진행 방식(오프라인 / 온라인 / 하이브리드)과 상금을 확인해 주세요. 그런 다음 가이드에 안내된 대로 대회 이름, 공식 링크, 확인한 정보를 https://submit.yatslist.com/v1/hackathons 에 POST로 제출해 주세요(GitHub 계정은 필요 없습니다). 제출이 완료되면 반환된 id와 edit_token / edit_key를 저장하고, 상태 확인 링크를 알려 주세요. 제출하려는 해커톤: [여기에 해커톤 이름과 공식 링크를 입력하세요].",
    hi: "कृपया “Yat's List — हैकाथॉन” में एक हैकाथॉन सबमिट करने में मेरी मदद करें। पहले https://yatslist.com/AGENTS.md पर दी गई गाइड का “हैकाथॉन सबमिशन” सेक्शन पढ़ें, फिर आधिकारिक पेज खोलकर रजिस्ट्रेशन की अंतिम तिथि, क्षेत्र, फ़ॉर्मेट (ऑफ़लाइन / ऑनलाइन / हाइब्रिड) और पुरस्कार की पुष्टि करें। इसके बाद गाइड में बताए तरीके से प्रतियोगिता का नाम, आधिकारिक लिंक और पुष्टि किए गए विवरण https://submit.yatslist.com/v1/hackathons पर POST करें (GitHub अकाउंट की ज़रूरत नहीं)। सबमिट करने के बाद लौटाए गए id और edit_token / edit_key सहेज लें, और मुझे स्टेटस लिंक बताएं। मैं जो हैकाथॉन सबमिट करना चाहता/चाहती हूं: [हैकाथॉन का नाम और आधिकारिक लिंक यहां लिखें]।",
    ru: "Помоги мне добавить хакатон в «Yat's List — Хакатоны». Сначала прочитай раздел «Hackathon submissions» в руководстве https://yatslist.com/AGENTS.md, затем открой официальную страницу и проверь дедлайн регистрации, регион, формат (офлайн / онлайн / гибрид) и призовой фонд. После этого отправь POST-запросом название конкурса, официальную ссылку и проверенные данные на https://submit.yatslist.com/v1/hackathons, как описано в руководстве (аккаунт GitHub не нужен). После отправки сохрани полученные id и edit_token / edit_key и пришли мне ссылку на статус. Отвечай на русском. Хакатон, который я хочу добавить: [название хакатона и официальная ссылка]."
  };
  window.YL_SUBMIT = {
    kind: "hackathon",
    labels: {
      zh: "提交黑客松",
      tw: "提交黑客松",
      en: "Submit a hackathon",
      ja: "ハッカソンを投稿",
      ko: "해커톤 제보",
      hi: "हैकाथॉन जोड़ें",
      ru: "Добавить хакатон"
    },
    prompt: function (lang) { return prompts[lang] || prompts.zh; }
  };
})();
