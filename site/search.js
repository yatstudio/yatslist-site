/* Yat's List · multi-word search helper for event listings.
   Splits multi-word queries, prioritizes AND matching (with bilingual/synonym
   expansion and basic English singularization), and degrades to highest-overlap
   OR matching only when AND produces zero results. Preserves direct substring
   matching for Chinese and mixed-script queries (e.g. "AI见未来"). */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.YLSearch = api;
  if (typeof window !== "undefined") window.YLSearch = api;
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : this), function () {
  "use strict";

  var SYNONYM_GROUPS = [
    ["shenzhen", "深圳"],
    ["hong kong", "hongkong", "香港"],
    ["christmas", "xmas", "圣诞", "聖誕"],
    ["party", "派对", "派對"],
    ["founder", "founders", "创始人", "創始人", "创业者", "創業者"],
    ["startup", "startups", "创业", "創業", "初创", "初創"],
    ["ai", "人工智能"],
    ["hackathon", "hackathons", "黑客松"],
    ["hardware", "硬件", "硬體"],
    ["tech", "technology", "科技", "技术", "技術"],
    ["web3", "crypto", "加密", "区块链", "區塊鏈"],
    ["crossborder", "cross-border", "跨境", "出海"],
    ["online", "线上", "線上"],
    ["free", "免费", "免費"],
    ["meetup", "meetups", "聚会", "聚會", "沙龙", "沙龍"],
    ["nanshan", "南山"],
    ["futian", "福田"],
    ["baoan", "bao'an", "宝安", "寶安"],
    ["luohu", "罗湖", "羅湖"],
    ["longhua", "龙华", "龍華"],
    ["longgang", "龙岗", "龍崗"],
    ["qianhai", "前海"],
    ["shekou", "蛇口"],
    ["guangming", "光明"],
    ["pingshan", "坪山"],
    ["yantian", "盐田", "鹽田"]
  ];

  // One-way aliases (e.g. typing "sz" expands to Shenzhen, without making "深圳" match random "sz" substrings)
  var ONE_WAY = {
    sz: ["shenzhen", "深圳"],
    hk: ["hong kong", "hongkong", "香港"],
    llm: ["大模型", "ai"],
    agent: ["智能体", "智能體"],
    agents: ["agent", "智能体", "智能體"]
  };

  var SYN_MAP = Object.create(null);
  for (var i = 0; i < SYNONYM_GROUPS.length; i++) {
    var grp = SYNONYM_GROUPS[i];
    for (var j = 0; j < grp.length; j++) {
      var k = grp[j];
      if (!SYN_MAP[k]) SYN_MAP[k] = [];
      for (var m = 0; m < grp.length; m++) {
        if (SYN_MAP[k].indexOf(grp[m]) < 0) SYN_MAP[k].push(grp[m]);
      }
    }
  }

  function norm(s) {
    var str = String(s || "");
    if (typeof str.normalize === "function") str = str.normalize("NFKC");
    return str.trim().toLowerCase();
  }

  function tokenize(raw) {
    var q = norm(raw);
    if (!q) return [];
    return q.split(/[\s/·|,，、;；+&]+/).filter(Boolean);
  }

  // Split mixed CJK + ASCII tokens (e.g. "深圳ai" -> ["深圳", "ai"]) as secondary fallback
  function splitMixed(tokens) {
    var out = [];
    for (var i = 0; i < tokens.length; i++) {
      var parts = tokens[i].match(/[\u3400-\u9fff\uf900-\ufaff]+|[a-z0-9._'-]+|[^\s]/g);
      if (parts && parts.length > 1) {
        for (var j = 0; j < parts.length; j++) out.push(parts[j]);
      } else {
        out.push(tokens[i]);
      }
    }
    return out;
  }

  function singularize(word) {
    if (!/^[a-z]{4,}$/.test(word)) return "";
    if (word.endsWith("ies") && word.length >= 5) return word.slice(0, -3) + "y";
    if (/(?:sh|ch|x|z|ss)es$/.test(word) && word.length >= 5) return word.slice(0, -2);
    if (word.endsWith("s") && !word.endsWith("ss")) return word.slice(0, -1);
    return "";
  }

  function variantsOf(token) {
    var list = [token];
    var add = function (v) { if (v && list.indexOf(v) < 0) list.push(v); };
    var sing = singularize(token);
    if (sing) add(sing);
    var bases = sing ? [token, sing] : [token];
    for (var i = 0; i < bases.length; i++) {
      var b = bases[i];
      var syns = SYN_MAP[b];
      if (syns) for (var j = 0; j < syns.length; j++) add(syns[j]);
      var ow = ONE_WAY[b];
      if (ow) for (var k = 0; k < ow.length; k++) add(ow[k]);
    }
    return list;
  }

  function eventText(e) {
    if (!e || typeof e !== "object") return "";
    var parts = [
      e.id, e.title, e.title_zh, e.title_tw, e.title_en, e.title_ja, e.title_ko, e.title_hi, e.title_ru,
      e.venue, e.venue_zh, e.venue_tw, e.venue_en, e.venue_ja, e.venue_ko, e.venue_hi, e.venue_ru,
      e.district, e.district_zh, e.district_tw, e.district_en,
      e.city, e.city_zh, e.city_tw, e.city_en, e.city_id,
      e.organizer, e.organizer_zh, e.organizer_tw, e.organizer_en, e.organizer_ja, e.organizer_ko, e.organizer_hi, e.organizer_ru,
      e.summary, e.summary_zh, e.summary_tw, e.summary_en, e.summary_ja, e.summary_ko, e.summary_hi, e.summary_ru,
      e.format, Array.isArray(e.categories) ? e.categories.join(" ") : "", Array.isArray(e.topics) ? e.topics.join(" ") : ""
    ];
    return norm(parts.filter(Boolean).join(" "));
  }

  function matchToken(text, variants) {
    for (var i = 0; i < variants.length; i++) {
      if (text.indexOf(variants[i]) >= 0) return true;
    }
    return false;
  }

  function filter(items, rawQuery, textFn) {
    var tokens = tokenize(rawQuery);
    if (!tokens.length) return items.slice();
    var getText = typeof textFn === "function" ? textFn : eventText;
    var indexed = items.map(function (item) { return { item: item, text: norm(getText(item)) }; });

    // Tier 1: AND across all tokens (each token matches directly or via singular/bilingual synonym)
    var tokenVars = tokens.map(variantsOf);
    var andHits = [];
    for (var i = 0; i < indexed.length; i++) {
      var ok = true;
      for (var t = 0; t < tokenVars.length; t++) {
        if (!matchToken(indexed[i].text, tokenVars[t])) { ok = false; break; }
      }
      if (ok) andHits.push(indexed[i].item);
    }
    if (andHits.length) return andHits;

    // Tier 2: if a mixed CJK+ASCII token (e.g. "深圳AI") had no AND hit, split CJK/ASCII boundaries and retry AND
    var splitTokens = splitMixed(tokens);
    if (splitTokens.length > tokens.length) {
      var splitVars = splitTokens.map(variantsOf);
      var splitHits = [];
      for (var s = 0; s < indexed.length; s++) {
        var sok = true;
        for (var st = 0; st < splitVars.length; st++) {
          if (!matchToken(indexed[s].text, splitVars[st])) { sok = false; break; }
        }
        if (sok) splitHits.push(indexed[s].item);
      }
      if (splitHits.length) return splitHits;
      tokens = splitTokens;
      tokenVars = splitVars;
    }

    // Tier 3: AND yielded 0 results on a multi-word query -> degrade to OR (preferring highest token overlap)
    if (tokens.length > 1) {
      var best = 0;
      var scored = [];
      for (var r = 0; r < indexed.length; r++) {
        var hits = 0;
        for (var tv = 0; tv < tokenVars.length; tv++) {
          if (matchToken(indexed[r].text, tokenVars[tv])) hits++;
        }
        if (hits > 0) {
          if (hits > best) best = hits;
          scored.push({ item: indexed[r].item, hits: hits });
        }
      }
      if (best > 0) {
        var out = [];
        for (var k = 0; k < scored.length; k++) {
          if (scored[k].hits === best) out.push(scored[k].item);
        }
        return out;
      }
    }

    return [];
  }

  return {
    tokenize: tokenize,
    variantsOf: variantsOf,
    eventText: eventText,
    filter: filter
  };
});
