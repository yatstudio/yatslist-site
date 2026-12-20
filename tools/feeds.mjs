// RSS / ICS builders shared by build_feeds.mjs (site-wide feeds), build_slices.mjs (sz/hk feeds),
// build_views.mjs (all/category/hackathons feeds), and promote_root_events.mjs.
export const publicEvents = (data) => ((data && (data.events || data.hackathons)) || []).filter((e) => e && e.title && e.url && e.visibility !== "agent");

const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const icsEsc = (s) => String(s ?? "").replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\n/g, "\\n");
const safeDate = (t) => {
  if (t !== undefined && t !== null && t !== "") {
    const d = new Date(t);
    if (!Number.isNaN(d.getTime())) return d;
  }
  return new Date();
};
const icsDt = (t) => safeDate(t).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");

export function buildRss(data, events, { title, link, description }) {
  const pubDate = safeDate(data && data.updated_at).toUTCString();
  const items = events.map((e) => {
    const dl = e.registration_deadline || e.deadline;
    const place = e.venue || [e.region, e.city].filter(Boolean).join(" · ");
    const desc = [
      e.start ? "时间：" + e.start : "",
      dl ? "截止：" + dl : "",
      place ? "地点：" + place : "",
      e.prize ? "奖金：" + e.prize : "",
      e.summary || "",
    ].filter(Boolean).join(" ｜ ");
    return `  <item>
    <title>${esc(e.title)}</title>
    <link>${esc(e.url)}</link>
    <guid isPermaLink="false">${esc(e.url)}</guid>
    <pubDate>${pubDate}</pubDate>
    <description>${esc(desc)}</description>
  </item>`;
  }).join("\n");
  return `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>${esc(title)}</title>
  <link>${esc(link)}</link>
  <description>${esc(description)}</description>
  <lastBuildDate>${pubDate}</lastBuildDate>
${items}
</channel></rss>
`;
}

// 每个活动一条；无结束时间默认 +2 小时（黑客松无 start 时回退 registration_deadline / deadline）
export function buildIcs(data, events, { prodid = "-//shenzhen-events//CN" } = {}) {
  const stamp = icsDt(data && data.updated_at);
  const vevents = events.map((e, i) => {
    const ref = e.start || e.registration_deadline || e.deadline;
    if (!ref || Number.isNaN(Date.parse(ref))) return null;
    const start = new Date(ref);
    const end = e.end && !Number.isNaN(Date.parse(e.end)) && Date.parse(e.end) >= start.getTime()
      ? new Date(e.end)
      : new Date(start.getTime() + 2 * 3600e3);
    const uid = Buffer.from(e.url).toString("base64url").slice(0, 24) + i + "@shenzhen-events";
    const loc = [e.district, e.venue].filter(Boolean).join(" ") || [e.region, e.city].filter(Boolean).join(" ") || (e.format || "");
    return ["BEGIN:VEVENT", `UID:${uid}`, `DTSTAMP:${stamp}`, `DTSTART:${icsDt(start)}`, `DTEND:${icsDt(end)}`,
      `SUMMARY:${icsEsc(e.title)}`, `LOCATION:${icsEsc(loc)}`,
      `DESCRIPTION:${icsEsc((e.summary || "") + " 报名：" + e.url)}`, `URL:${e.url}`, "END:VEVENT"].join("\r\n");
  }).filter(Boolean).join("\r\n");
  return ["BEGIN:VCALENDAR", "VERSION:2.0", `PRODID:${prodid}`, "CALSCALE:GREGORIAN", vevents, "END:VCALENDAR", ""].join("\r\n");
}
