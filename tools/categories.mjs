// Topic views: fixed map from stable slug -> the `categories` values it covers. Slugs are public URLs
// (/categories/<slug>/events.json), so never rename one; add new slugs instead. An event shows up in every slug
// whose values it has. Values not listed here (在线Space, 自媒体) are in no topic view.
export const CATEGORY_VIEWS = [
  { slug: "ai", categories: ["AI"], name: "AI", name_tw: "AI", name_en: "AI", name_ja: "AI", name_ko: "AI", name_hi: "AI", name_ru: "ИИ" },
  { slug: "web3", categories: ["Web3", "加密"], name: "Web3·加密", name_tw: "Web3·加密", name_en: "Web3 & Crypto", name_ja: "Web3・暗号資産", name_ko: "Web3·크립토", name_hi: "Web3 और क्रिप्टो", name_ru: "Web3 и криптовалюты" },
  { slug: "startup", categories: ["创业"], name: "创业", name_tw: "創業", name_en: "Startups", name_ja: "スタートアップ", name_ko: "스타트업", name_hi: "स्टार्टअप", name_ru: "Стартапы" },
  { slug: "crossborder", categories: ["跨境"], name: "跨境", name_tw: "跨境", name_en: "Cross-border", name_ja: "越境ビジネス", name_ko: "크로스보더", name_hi: "क्रॉस-बॉर्डर व्यापार", name_ru: "Трансграничный бизнес" },
  { slug: "tech", categories: ["技术", "科技", "硬件"], name: "科技·技术·硬件", name_tw: "科技·技術·硬體", name_en: "Tech & Hardware", name_ja: "テック・ハードウェア", name_ko: "테크·하드웨어", name_hi: "टेक और हार्डवेयर", name_ru: "Технологии и железо" },
  { slug: "hackathon", categories: ["黑客松"], name: "黑客松", name_tw: "黑客松", name_en: "Hackathons", name_ja: "ハッカソン", name_ko: "해커톤", name_hi: "हैकाथॉन", name_ru: "Хакатоны" },
  { slug: "finance", categories: ["金融"], name: "金融", name_tw: "金融", name_en: "Finance", name_ja: "金融", name_ko: "금융", name_hi: "वित्त", name_ru: "Финансы" },
  { slug: "education", categories: ["教育"], name: "教育", name_tw: "教育", name_en: "Education", name_ja: "教育", name_ko: "교육", name_hi: "शिक्षा", name_ru: "Образование" },
  { slug: "arts", categories: ["艺文", "展览", "音乐"], name: "艺文·展览·音乐", name_tw: "藝文·展覽·音樂", name_en: "Arts, Exhibitions & Music", name_ja: "アート・展示・音楽", name_ko: "문화예술·전시·음악", name_hi: "कला, प्रदर्शनी और संगीत", name_ru: "Искусство, выставки и музыка" },
  { slug: "food", categories: ["美食"], name: "美食", name_tw: "美食", name_en: "Food & Drink", name_ja: "グルメ", name_ko: "음식", name_hi: "खान-पान", name_ru: "Еда и напитки" },
  { slug: "lifestyle", categories: ["生活", "社交", "运动", "亲子"], name: "生活·社交·运动·亲子", name_tw: "生活·社交·運動·親子", name_en: "Lifestyle, Social, Sports & Family", name_ja: "ライフスタイル・交流・スポーツ・親子", name_ko: "라이프스타일·소셜·스포츠·가족", name_hi: "जीवनशैली, सामाजिक, खेल और परिवार", name_ru: "Образ жизни, общение, спорт и семья" },
  { slug: "performance", categories: ["演出"], name: "演出", name_tw: "演出", name_en: "Performances", name_ja: "公演", name_ko: "공연", name_hi: "प्रदर्शन", name_ru: "Выступления" },
  { slug: "culture", categories: ["文化", "语言角"], name: "文化·语言角", name_tw: "文化·語言角", name_en: "Culture & Language Exchange", name_ja: "文化・言語交流", name_ko: "문화·언어교류", name_hi: "संस्कृति और भाषा विनिमय", name_ru: "Культура и языковой обмен" },
  { slug: "sports", categories: ["体育", "运动"], name: "体育·运动", name_tw: "體育·運動", name_en: "Sports", name_ja: "スポーツ", name_ko: "스포츠", name_hi: "खेल", name_ru: "Спорт" },
  { slug: "nightlife", categories: ["夜生活"], name: "夜生活", name_tw: "夜生活", name_en: "Nightlife", name_ja: "ナイトライフ", name_ko: "나이트라이프", name_hi: "नाइटलाइफ़", name_ru: "Ночная жизнь" },
  { slug: "health", categories: ["健康"], name: "健康", name_tw: "健康", name_en: "Health & Wellness", name_ja: "健康", name_ko: "건강", name_hi: "स्वास्थ्य", name_ru: "Здоровье" },
];
