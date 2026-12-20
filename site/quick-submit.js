/* Yat's List · web submission: link and/or pasted text, posted for real to
   https://submit.yatslist.com/v1/web/events (or /v1/web/hackathons) with event.raw = true.
   Images are intentionally not accepted here (intake has no upload endpoint); the hint
   points poster submissions to the email tab instead of pretending to accept them. */
(function () {
  const API = "https://submit.yatslist.com";
  const messages = {
    zh: {
      hint: "贴上官方链接或文字介绍即可投稿。要附海报，请选「用邮件提交」。",
      url: "官方链接", details: "文字介绍",
      paste: "粘贴活动介绍、群消息或时间地点…",
      note: "备注（选填）", send: "提交", sending: "提交中…",
      missing: "请填写官方链接，或粘贴文字介绍。",
      again: "再提交一条"
    },
    tw: {
      hint: "貼上官方連結或文字介紹即可投稿。要附海報，請選「用電郵提交」。",
      url: "官方連結", details: "文字介紹",
      paste: "貼上活動介紹、群組訊息或時間地點…",
      note: "備註（選填）", send: "提交", sending: "提交中…",
      missing: "請填寫官方連結，或貼上文字介紹。",
      again: "再提交一條"
    },
    en: {
      hint: "Paste an official link or a description. To attach a poster, choose “By email”.",
      url: "Official link", details: "Description",
      paste: "Paste a description, chat message or time and place…",
      note: "Note (optional)", send: "Submit", sending: "Submitting…",
      missing: "Add a link or a description.",
      again: "Submit another"
    }
  };
  const style = document.createElement("style");
  style.textContent = `
    .yq-hint{color:var(--ink-sec);font-size:.86rem;line-height:1.5;margin:12px 0 0}
    .yq-result{overflow-wrap:anywhere;white-space:pre-wrap;line-height:1.6}
    .yq-form .ysf-err:empty{display:none}
    .yq-form .ysf-f input,.yq-form .ysf-f textarea{font-size:16px}
  `;
  document.head.append(style);

  let text, form, result, error;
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
    const selector = document.getElementById("submit-kind");
    if (selector) selector.disabled = true;
    button.disabled = true;
    button.textContent = text.sending;
    const body = JSON.stringify(buildPayload());
    if (form.lastBody !== body) {
      form.lastBody = body;
      form.retryId = crypto.randomUUID();
    }
    const reset = () => {
      if (selector) selector.disabled = false;
      button.disabled = false;
      button.textContent = text.send;
    };
    const target = endpoint();
    fetch(target + "/ticket", { method: "POST", credentials: "omit", redirect: "error" })
      .then(r => {
        if (!r.ok) return r;
        return r.json().then(data => fetch(target, {
          method: "POST", credentials: "omit", redirect: "error", body,
          headers: { "Content-Type": "application/json", "X-Form-Ticket": data.ticket, "Idempotency-Key": form.retryId }
        }));
      })
      .then(r => r.json().catch(() => ({})).then(j => ({ s: r.status, j: j || {} })))
      .then(({ s, j }) => {
        reset();
        if ((s === 202 || s === 200) && j.id) { form.lastBody = null; showResult(j); return; }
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
    </form><div class="ysf-ok yq-result" tabindex="-1" hidden></div>`;
  }
  function bind(pane) {
    form = pane.querySelector("form");
    result = pane.querySelector(".yq-result");
    error = form.querySelector(".ysf-err");
    form.oninput = () => { error.textContent = ""; };
    form.onsubmit = submit;
  }
  window.YLQuickSubmit = {
    paint(pane, lang, f) {
      text = {
        ...(messages[lang] || messages.en),
        email: f("email"), privacy: f("emailNote"),
        urlError: f("e.url"), emailError: f("e.email"),
        rateError: f("err.rate"), netError: f("err.net"), serverError: f("err.server"),
        okTitle: f("ok.title"), okNote: f("ok.note"), okId: f("ok.id"),
        okStatus: f("ok.status"), okKey: f("ok.key"), okWarn: f("ok.warn")
      };
      if (!pane.querySelector("form")) mount(pane);
      if (!form || !pane.contains(form)) bind(pane);
      for (const element of form.querySelectorAll("[data-quick]")) element.textContent = text[element.dataset.quick];
      const submitButton = form.querySelector(".ysf-send");
      if (submitButton.disabled) submitButton.textContent = text.sending;
      form.elements.details_text.placeholder = text.paste;
    }
  };
})();
