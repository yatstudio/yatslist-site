/* Detail pages (/hkevents/e/<id>/, /hackathons/h/<id>/): one <template id="<lang>"> per language; show the one for YL.lang
   (?lang= or the saved szLang, resolved by /shell.js). A language without a template falls back to en, then to the page's
   default content. After each switch, /detail-panel.js (YLDetail.enhance) fills the status line and wires copy / calendar. */
var DETAIL_HTML_LANG = { tw: 'zh-HK', zh: 'zh-CN', en: 'en', ja: 'ja', ko: 'ko', hi: 'hi', ru: 'ru' };
function renderLanguage(lang) {
  const template = document.getElementById(lang) || document.getElementById('en');
  const main = document.querySelector('main');
  if (template && main) {
    main.replaceChildren(template.content.cloneNode(true));
    document.documentElement.lang = DETAIL_HTML_LANG[template.id] || template.id;
  }
  if (window.YLDetail && main) YLDetail.enhance(main);
}
if (window.YL) {
  renderLanguage(YL.lang);
  YL.onLang(renderLanguage);
}
