/* Yat's List · quick web submission (简版): link and/or pasted text, posted for real to
   https://submit.yatslist.com/v1/web/events (or /v1/web/hackathons) with event.raw = true.
   The structured form in submit-ui.js stays available via the 「详细填写」 toggle.
   Images are intentionally not accepted here (intake has no upload endpoint); the hint
   points poster submissions to the email tab instead of pretending to accept them. */
(function () {
  const API = "https://submit.yatslist.com";
  const messages = {
    zh: {
      hint: "丢一个活动链接，或粘贴活动介绍，任选一项即可提交，不用注册。海报图片请改用「用邮件提交」发给我们。",
      url: "活动链接", details: "活动详情",
      paste: "粘贴活动介绍、群消息或时间地点…",
      note: "备注（选填）", send: "提交", sending: "提交中…",
      missing: "请填写活动链接，或粘贴活动详情。",
      detailed: "详细填写（名称 / 时间 / 地点…）",
      again: "再提交一条"
    },
    tw: {
      hint: "貼一個活動連結，或貼上活動介紹，任選一項即可提交，不用註冊。海報圖片請改用「用電郵提交」寄給我們。",
      url: "活動連結", details: "活動詳情",
      paste: "貼上活動介紹、群組訊息或時間地點…",
      note: "備註（選填）", send: "提交", sending: "提交中…",
      missing: "請填寫活動連結，或貼上活動詳情。",
      detailed: "詳細填寫（名稱 / 時間 / 地點…）",
      again: "再提交一條"
    },
    en: {
      hint: "Drop an event link or paste the event details — either one is enough, no sign-up needed. For poster images, please use the email tab instead.",
      url: "Event link", details: "Event details",
      paste: "Paste a description, chat message or time and place…",
      note: "Note (optional)", send: "Submit", sending: "Submitting…",
      missing: "Add an event link or paste the event details.",
      detailed: "Detailed form (title / time / venue…)",
      again: "Submit another"
    }
  };
  const style = document.createElement("style");
  style.textContent = `
    .yq-hint{color:var(--ink-sec);font-size:.86rem;line-height:1.5;margin:12px 0 0}
    .yq-result{overflow-wrap:anywhere;white-space:pre-wrap;line-height:1.6}
    .yq-form .ysf-err:empty{display:none}
    .yq-form .ysf-f input,.yq-form .ysf-f textarea{font-size:16px}
    .yq-toggle{display:block;margin:14px auto 0;background:none;border:0;color:var(--green);cursor:pointer;font:600 .88rem/1.5 var(--font-sans);text-decoration:underline}
  `;
  document.head.append(style);

  let text, form, result, error, showDetailed = null, retryId = null, lastBody = null;
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  }
  function validLink(value) {
    if (!/^https?:\/\/[^/\s]/i.test(value) || /\s/.test(value)) return false;
    try { return Boolean(new URL(value).hostname); } catch { return false; }
  }
  function buildPayload() {
    const config = window.YL_SUBMIT || {};
    const url = form.elements.url.value.trim();
    const details = form.elements.details_text.value.trim();
    const note = form.elements.note.value.trim();
    const email = form.elements.contact_email.value.trim();
    const item = { raw: true };
    if (url) item.url = url.replace(/^https?:/i, s => s.toLowerCase());
    if (details) { item.details_text = details; item.summary = details; }
    if (note) {
      item.note = note;
      item.summary = (item.summary ? item.summary + "\n\n" : "") + "备注：" + note;
    }
    if (config.kind !== "hackathon") {
      item.city_id = config.city || "sz";
      item.city = item.city_id === "hk" ? "香港" : "深圳";
      if (config.kind === "topic") item.kind = "topic";
    }
    const payload = { channel: "web", website: form.elements.website.value, lang: window.YL ? window.YL.lang : "zh" };
    if (email) payload.contact_email = email;
    payload[config.kind === "hackathon" ? "hackathon" : "event"] = item;
    return payload;
  }
  function endpoint() {
    const config = window.YL_SUBMIT || {};
    return API + (config.kind === "hackathon" ? "/v1/web/hackathons" : "/v1/web/events");
  }
  function fail(message) {
    error.textContent = message;
    error.scrollIntoView({ block: "nearest" });
  }
  function submit(event) {
    event.preventDefault();
    const url = form.elements.url.value.trim();
    const details = form.elements.details_text.value.trim();
    const email = form.elements.contact_email.value.trim();
    error.textContent = "";
    if (url && !validLink(url)) { fail(text.urlError); form.elements.url.focus(); return; }
    if (!url && !details) { fail(text.missing); form.elements.url.focus(); return; }
    if (email && (form.elements.contact_email.validity.typeMismatch || !/@[^@]+\.[^@.]+$/.test(email))) {
      fail(text.emailError); form.elements.contact_email.focus(); return;
    }
    const button = form.querySelector(".ysf-send");
    if (button.disabled) return;
    button.disabled = true;
    button.textContent = text.sending;
    const body = JSON.stringify(buildPayload());
    if (lastBody !== body) { lastBody = body; retryId = crypto.randomUUID(); }
    const reset = () => { button.disabled = false; button.textContent = text.send; };
    const target = endpoint();
    fetch(target + "/ticket", { method: "POST", credentials: "omit", redirect: "error" })
      .then(r => {
        if (!r.ok) return r;
        return r.json().then(data => fetch(target, {
          method: "POST", credentials: "omit", redirect: "error", body,
          headers: { "Content-Type": "application/json", "X-Form-Ticket": data.ticket, "Idempotency-Key": retryId }
        }));
      })
      .then(r => r.json().catch(() => ({})).then(j => ({ s: r.status, j: j || {} })))
      .then(({ s, j }) => {
        reset();
        if ((s === 202 || s === 200) && j.id) { lastBody = null; showResult(j); return; }
        if (s === 429) return fail(text.rateError);
        if (s === 400 && j.error === "invalid_url") { fail(text.urlError); form.elements.url.focus(); return; }
        fail(text.serverError.replace("{code}", String(s) + (j.error ? " " + String(j.error).slice(0, 40) : "")));
      }, () => { reset(); fail(text.netError); });
  }
  function showResult(j) {
    form.hidden = true;
    result.hidden = false;
    const link = /^https:\/\//.test(j.preview_url || "") ? j.preview_url
      : /^https:\/\//.test(j.status_url || "") ? j.status_url : "";
    result.innerHTML =
      `<h4 class="ysf-ok-t">${esc(text.okTitle)}</h4><p class="ysub-note">${esc(text.okNote)}</p>` +
      `<dl class="ysf-dl"><dt>${esc(text.okId)}</dt><dd><code>${esc(j.id)}</code></dd></dl>` +
      (link ? `<a class="ysf-status" href="${esc(link)}" target="_blank" rel="noopener">${esc(text.okStatus)}</a>` : "") +
      (j.edit_token
        ? `<p class="ysf-keylab">${esc(text.okKey)}</p><div class="ysub-mail ysf-key"><code>${esc(j.edit_token)}</code></div>` +
          `<p class="ysf-warn">${esc(text.okWarn)}</p>`
        : "") +
      `<button type="button" class="ysf-again">${esc(text.again)}</button>`;
    result.querySelector(".ysf-again").onclick = () => {
      form.reset();
      result.hidden = true;
      result.replaceChildren();
      form.hidden = false;
      form.elements.url.focus();
    };
    result.focus();
  }
  function mount(pane) {
    pane.innerHTML = `<form class="yq-form" novalidate>
      <p class="yq-hint" data-quick="hint"></p>
      <div class="ysf-f"><label for="yq-url" data-quick="url"></label><input type="url" name="url" id="yq-url" placeholder="https://…" autocomplete="url" maxlength="500"></div>
      <div class="ysf-f"><label for="yq-details" data-quick="details"></label><textarea id="yq-details" name="details_text" rows="3" maxlength="6000"></textarea></div>
      <div class="ysf-f"><label for="yq-note" data-quick="note"></label><input id="yq-note" name="note" maxlength="500"></div>
      <div class="ysf-f"><label for="yq-email" data-quick="email"></label><input type="email" id="yq-email" name="contact_email" autocomplete="email" maxlength="254" aria-describedby="yq-privacy"></div>
      <p class="ysf-hint" id="yq-privacy" data-quick="privacy"></p>
      <div class="ysf-hp" aria-hidden="true"><label for="yq-website">Website</label><input type="text" id="yq-website" name="website" tabindex="-1" autocomplete="off"></div>
      <p class="ysf-err" role="alert"></p>
      <button type="submit" class="ysub-send ysf-send" data-quick="send"></button>
      <button type="button" class="yq-toggle" data-quick="detailed"></button>
    </form><div class="ysf-ok yq-result" tabindex="-1" hidden></div>`;
    form = pane.querySelector("form");
    result = pane.querySelector(".yq-result");
    error = form.querySelector(".ysf-err");
    form.querySelector(".yq-toggle").onclick = () => { if (showDetailed) showDetailed(); };
    form.oninput = () => { error.textContent = ""; };
    form.onsubmit = submit;
  }
  window.YLQuickSubmit = {
    paint(pane, lang, f, onDetailed) {
      text = {
        ...(messages[lang] || messages.en),
        email: f("email"), privacy: f("emailNote"),
        urlError: f("e.url"), emailError: f("e.email"),
        rateError: f("err.rate"), netError: f("err.net"), serverError: f("err.server"),
        okTitle: f("ok.title"), okNote: f("ok.note"), okId: f("ok.id"),
        okStatus: f("ok.status"), okKey: f("ok.key"), okWarn: f("ok.warn")
      };
      showDetailed = onDetailed || null;
      if (!form || !pane.contains(form)) {
        const draft = form ? ["url", "details_text", "note", "contact_email"].map(n => form.elements[n].value) : null;
        mount(pane);
        if (draft) ["url", "details_text", "note", "contact_email"].forEach((n, i) => { form.elements[n].value = draft[i]; });
      }
      for (const element of form.querySelectorAll("[data-quick]")) element.textContent = text[element.dataset.quick];
      form.elements.details_text.placeholder = text.paste;
      form.querySelector(".yq-toggle").hidden = !showDetailed;
    }
  };
})();
