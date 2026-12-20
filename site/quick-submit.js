/* Stage 1: only enable on loopback. The existing structured form serves public pages. */
(function () {
  if (!["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) return;
  const messages = {
    zh: {
      hint: "链接、文字或图片任选一项。仅供本地预览，内容留在本机。",
      url: "活动链接", details: "活动详情", paste: "粘贴活动介绍、群消息或时间地点…",
      upload: "选择或拖入图片", remove: "移除图片", limit: "最多 6 张，每张 ≤ 5 MB",
      note: "备注（选填）", send: "预览投稿", missing: "请填写活动链接、粘贴详情或添加图片。",
      invalid: "请选择有效的 JPEG、PNG 或 WebP 图片。", size: "每张图片需小于或等于 5 MB。", count: "最多可选 6 张图片。",
      title: "投稿预览", status: "查看处理进度（演示）", demo: "本地校验通过。正式提交后，Agent 会整理资料并送审。",
      back: "返回修改", again: "再提交一条", photos: "图片"
    },
    tw: {
      hint: "連結、文字或圖片任選一項。僅供本機預覽，內容留在本機。",
      url: "活動連結", details: "活動詳情", paste: "貼上活動介紹、群組訊息或時間地點…",
      upload: "選擇或拖入圖片", remove: "移除圖片", limit: "最多 6 張，每張 ≤ 5 MB",
      note: "備註（選填）", send: "預覽投稿", missing: "請填寫活動連結、貼上詳情或加入圖片。",
      invalid: "請選擇有效的 JPEG、PNG 或 WebP 圖片。", size: "每張圖片需小於或等於 5 MB。", count: "最多可選 6 張圖片。",
      title: "投稿預覽", status: "查看處理進度（示範）", demo: "本機驗證通過。正式提交後，Agent 會整理資料並送審。",
      back: "返回修改", again: "再提交一條", photos: "圖片"
    },
    en: {
      hint: "Add a link, text or image. This preview stays on your device.",
      url: "Event link", details: "Event details", paste: "Paste a description, chat message or time and place…",
      upload: "Choose or drop images", remove: "Remove image", limit: "Up to 6 images, 5 MB each",
      note: "Note (optional)", send: "Preview submission", missing: "Add a link, text or image to continue.",
      invalid: "Choose a valid JPEG, PNG or WebP image.", size: "Each image must be 5 MB or smaller.", count: "Choose up to 6 images.",
      title: "Submission preview", status: "View progress (demo)", demo: "Validated locally. After submission, an Agent will organize the details for review.",
      back: "Edit", again: "Start another", photos: "Images"
    }
  };
  const style = document.createElement("style");
  style.textContent = `
    .yq-hint{color:var(--ink-sec);font-size:.86rem;line-height:1.5;margin:12px 0 0}
    .yq-drop{width:100%;padding:10px 6px;margin:8px 0 0;background:transparent;border:1px dashed var(--border-hover);border-radius:10px;color:var(--green);cursor:pointer;font:600 .88rem/1.5 var(--font-sans)}
    .yq-drop span{display:block;color:var(--ink-sec);font-size:.78rem;font-weight:400}
    .yq-drop:hover,.yq-drop.drag{border-color:var(--green);background:var(--panel-hover)}
    .yq-images{display:flex;flex-wrap:wrap;gap:8px}
    .yq-images button{position:relative;margin-top:10px;padding:0;background:none;border:0;cursor:pointer}
    .yq-images img{display:block;width:68px;height:68px;object-fit:cover;border-radius:8px}
    .yq-images button:after{content:"×";position:absolute;right:0;top:0;border-radius:50%;width:24px;line-height:24px;background:#13201eda;color:white;font-size:18px}
    .yq-result{overflow-wrap:anywhere;white-space:pre-wrap;line-height:1.6}
    .yq-result summary{color:var(--green);cursor:pointer;padding:10px 0}
    .yq-result button{margin-right:10px}
    .yq-form .ysf-err:empty{display:none}
    .yq-form .ysf-f input,.yq-form .ysf-f textarea{font-size:16px}
  `;
  document.head.append(style);

  const images = [];
  let text, form, result, error, thumbnails, previewId;
  function refreshImages() {
    thumbnails.replaceChildren();
    images.forEach(({ file, src }) => {
      const button = document.createElement("button");
      button.type = "button";
      button.title = text.remove + " " + file.name;
      button.setAttribute("aria-label", button.title);
      const image = new Image();
      image.alt = file.name;
      image.src = src;
      image.onerror = () => {
        if (images.some(entry => entry.src === src)) {
          removeImage(src);
          error.textContent = text.invalid;
        }
      };
      button.append(image);
      button.onclick = () => removeImage(src);
      thumbnails.append(button);
    });
  }
  function removeImage(src) {
    const index = images.findIndex(entry => entry.src === src);
    if (index < 0) return;
    URL.revokeObjectURL(src);
    images.splice(index, 1);
    error.textContent = "";
    refreshImages();
  }
  function selectFiles(files) {
    error.textContent = "";
    if (files.length + images.length > 6) return error.textContent = text.count;
    for (const file of files) {
      if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || !file.size) return error.textContent = text.invalid;
      if (file.size > 5 * 1024 * 1024) return error.textContent = text.size;
    }
    for (const file of files) images.push({file, src: URL.createObjectURL(file)});
    refreshImages();
  }
  function validLink(value) {
    if (!/^https?:\/\/[^/\s]/i.test(value) || /\s/.test(value)) return false;
    try { return Boolean(new URL(value).hostname); } catch { return false; }
  }

  // Proposed POST /v1/web/raw multipart fields. The preview consumes this locally.
  function payload() {
    const data = new FormData(form);
    for (const [name, value] of [...data]) data.set(name, value.trim());
    const config = window.YL_SUBMIT;
    data.set("kind", config.kind);
    data.set("city", config.city || "");
    data.set("lang", window.YL.lang);
    for (const image of images) data.append("images[]", image.file);
    return data;
  }
  function preview(event) {
    event.preventDefault();
    if (Array.from(thumbnails.querySelectorAll("img")).some(img => !img.complete || !img.naturalWidth)) {
      error.textContent = text.invalid;
      return;
    }
    const data = payload();
    const url = data.get("url");
    const email = data.get("contact_email");
    let field = form.elements.url;
    error.textContent = "";
    if (url && !validLink(url)) error.textContent = text.urlError;
    else if (!url && !data.get("details_text") && !images.length) error.textContent = text.missing;
    else if (email && (form.elements.contact_email.validity.typeMismatch || !/@[^@]+\.[^@.]+$/.test(email))) {
      field = form.elements.contact_email;
      error.textContent = text.emailError;
    }
    if (error.textContent) {
      field.focus();
      error.scrollIntoView({block: "nearest"});
      return;
    }
    previewId = "sub-demo-" + Date.now().toString(36);
    showResult(data);
    result.focus();
  }
  function showResult(data) {
    form.hidden = true;
    result.hidden = false;
    result.innerHTML = `<h4 class="ysf-ok-t">${text.title} · ${previewId}</h4><p></p><details><summary>${text.status}</summary>${text.demo}</details><button type="button" class="ysf-again">${text.back}</button><button type="button" class="ysf-again">${text.again}</button>`;
    const values = ["url", "details_text", "note", "contact_email"].map(name => data.get(name));
    if (images.length) values.push(text.photos + " · " + images.map(entry => entry.file.name).join(", "));
    result.querySelector("p").textContent = values.filter(Boolean).join("\n");
    const [back, again] = result.querySelectorAll("button");
    back.onclick = () => {
      result.hidden = true;
      result.replaceChildren();
      form.hidden = false;
      form.elements.url.focus();
    };
    again.onclick = () => {
      form.reset();
      for (const entry of images) URL.revokeObjectURL(entry.src);
      images.length = 0;
      refreshImages();
      back.click();
    };
  }
  function mount(pane) {
    pane.innerHTML = `<form class="yq-form" novalidate>
      <p class="yq-hint" data-quick="hint"></p>
      <div class="ysf-f"><label for="yq-url" data-quick="url"></label><input type="url" name="url" id="yq-url" placeholder="https://…" autocomplete="url"></div>
      <div class="ysf-f"><label for="yq-details" data-quick="details"></label><textarea id="yq-details" name="details_text" rows="2"></textarea></div>
      <input type="file" hidden multiple accept="image/jpeg,image/png,image/webp">
      <button type="button" class="yq-drop"><b data-quick="upload"></b><span>JPEG / PNG / WebP · <small data-quick="limit"></small></span></button>
      <div class="yq-images"></div>
      <div class="ysf-f"><label for="yq-note" data-quick="note"></label><input id="yq-note" name="note"></div>
      <div class="ysf-f"><label for="yq-email" data-quick="email"></label><input type="email" id="yq-email" name="contact_email" autocomplete="email" aria-describedby="yq-privacy"></div>
      <p class="ysf-hint" id="yq-privacy" data-quick="privacy"></p>
      <p class="ysf-err" role="alert"></p>
      <button type="submit" class="ysub-send ysf-send" data-quick="send"></button>
    </form><div class="ysf-ok yq-result" tabindex="-1" hidden></div>`;
    form = pane.querySelector("form");
    result = pane.querySelector(".yq-result");
    error = form.querySelector(".ysf-err");
    thumbnails = form.querySelector(".yq-images");
    const picker = form.querySelector("input[type=file]");
    const drop = form.querySelector(".yq-drop");
    drop.onclick = () => picker.click();
    picker.onchange = () => { selectFiles(picker.files); picker.value = ""; };
    drop.ondragover = event => { event.preventDefault(); drop.classList.add("drag"); };
    drop.ondragleave = () => drop.classList.remove("drag");
    drop.ondrop = event => {
      event.preventDefault();
      drop.classList.remove("drag");
      selectFiles(event.dataTransfer.files);
    };
    form.oninput = () => { error.textContent = ""; };
    form.onsubmit = preview;
  }
  window.YLQuickSubmit = {
    paint(pane, lang, f) {
      text = {...(messages[lang] || messages.en), email: f("email"), privacy: f("emailNote"), urlError: f("e.url"), emailError: f("e.email")};
      if (!form) mount(pane);
      for (const element of form.querySelectorAll("[data-quick]")) element.textContent = text[element.dataset.quick];
      form.elements.details_text.placeholder = text.paste;
      refreshImages();
      if (!result.hidden) showResult(payload());
    }
  };
})();
