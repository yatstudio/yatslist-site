const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { createInterface } = require("node:readline");
const { mkdtempSync, readFileSync, readdirSync, rmSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { runInNewContext } = require("node:vm");

const root = join(__dirname, "../..");
const intake = "https://submit.yatslist.com";
const site = "https://yatslist.com";

function handler(folder) {
  const child = spawn("python3", ["-u", "-c", `
import io, json, sys
from http.client import HTTPResponse
from types import SimpleNamespace
from tools.intake_server import Handler
for line in sys.stdin:
    request = json.loads(line)
    body = (request.get("body") or "").encode()
    headers = {key.lower(): value for key, value in request["headers"].items()}
    headers.update({"connection": "close", "content-length": str(len(body))})
    lines = [request["method"] + " " + request["path"] + " HTTP/1.1"]
    lines.extend(key + ": " + value for key, value in headers.items())
    raw = ("\\r\\n".join(lines) + "\\r\\n\\r\\n").encode() + body
    output = io.BytesIO()
    client = SimpleNamespace(makefile=lambda *args: io.BytesIO(raw), sendall=output.write)
    Handler(client, ("127.0.0.1", 12345), None)
    response = HTTPResponse(SimpleNamespace(makefile=lambda *args: io.BytesIO(output.getvalue())))
    response.begin()
    data = response.read().decode()
    print(json.dumps(dict(status=response.status, headers=dict(response.headers), body=data)))
`], { cwd: root, env: { ...process.env, INTAKE_DIR: folder, INTAKE_REQUIRE_TICKET: "1" },
      stdio: ["pipe", "pipe", "inherit"] });
  const responses = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  return {
    close() { child.stdin.end(); },
    async handle(request) {
      child.stdin.write(JSON.stringify({ path: new URL(request.url()).pathname, method: request.method(),
        body: request.postData(), headers: await request.allHeaders() }) + "\n");
      const response = await responses.next();
      assert.ok(!response.done, "Intake stopped before sending a response");
      return JSON.parse(response.value);
    }
  };
}

async function exercise(browser, server, kind) {
  const page = await browser.newPage({ serviceWorkers: "block" });
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.name));
  await page.route("**/*", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin === intake && (url.pathname === "/xlist" || url.pathname.startsWith("/v1/web/"))) {
      return route.fulfill(await server.handle(request));
    }
    if (url.origin === site && url.pathname === "/submit/") {
      return route.fulfill({ path: join(root, "site/_src/pages/submit/index.html") });
    }
    if (url.origin === site && ["/shell.js", "/submit-page.js", "/quick-submit.js", "/submit-ui.js"].includes(url.pathname)) {
      return route.fulfill({ path: join(root, "site", url.pathname) });
    }
    if (url.href === site + "/") {
      return route.fulfill({ contentType: "text/html", body: "<!doctype html><html><body></body></html>" });
    }
    if (url.href === site + "/cities.json") return route.fulfill({ json: [] });
    return route.abort();
  });
  if (kind === "xlist") {
    await page.goto(intake + "/xlist");
    await page.fill("#handle", "example");
    await page.locator("#cats input").first().check();
    await page.check("#consent");
    await page.click("#btn");
    await page.waitForSelector("#okOverlay.show");
  } else if (kind === "submit-page") {
    await page.context().grantPermissions(["clipboard-read", "clipboard-write"], { origin: site });
    await page.goto(site + "/submit/?kind=event&city=hk&lang=zh");
    const types = await page.locator("#submit-kind option").evaluateAll(options => options.map(option => option.value));
    assert.deepEqual(types, ["sz", "hk", "hackathon", "topic"]);
    assert.deepEqual(await page.locator(".ysub-tab:visible").allTextContents(), ["用 Agent 提交", "网页提交", "用邮件提交"]);
    assert.equal(await page.getAttribute("#ysub-tab-agent", "aria-selected"), "true");
    const standard = await page.inputValue("#ysub-prompt");
    assert.match(standard, /香港活动/);
    const custom = standard + "\nhttps://example.org/custom";
    await page.click("#prompt-custom");
    await page.fill("#ysub-prompt", custom);
    await page.click("#ysub-copy");
    await page.waitForSelector("#ysub-copy.ok");
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), custom);
    await page.click("#prompt-standard");
    assert.equal(await page.inputValue("#ysub-prompt"), standard);
    assert.equal(await page.innerText("#ysub-copy"), "复制提示词");
    await page.click("#prompt-custom");
    assert.equal(await page.inputValue("#ysub-prompt"), custom);
    await page.click("#ysub-tab-web");
    assert.equal(await page.locator("#ysub-p-web form").count(), 1);
    assert.equal(await page.getByText("详细填写", { exact: false }).count(), 0);
    await page.fill("#yq-url", "https://example.org/hk");
    await page.click(".yq-form .ysf-send");
    await page.waitForSelector(".yq-result .ysf-dl code");
  } else {
    await page.goto(site);
    await page.evaluate(kind => { window.YL_SUBMIT = { kind }; }, kind);
    await page.addScriptTag({ path: join(root, "site/submit-ui.js") });
    await page.evaluate(() => window.YLSubmit.open());
    await page.click("#ysub-tab-web");
    await page.fill("#ysf-title", "Example");
    await page.fill("#ysf-start", kind === "event" ? "2027-01-04T18:00" : "2027-01-04");
    if (kind === "event") await page.fill("#ysf-venue", "Hall");
    await page.fill("#ysf-url", "https://example.org/");
    await page.fill("#ysf-contact", "private@example.org");
    await page.click("#ysf-send");
    await page.waitForSelector("#ysf-ok-key");
    assert.ok(await page.evaluate(() => document.querySelector("#ysf-ok-key").textContent.startsWith("yle_")));
  }
  assert.deepEqual(errors, []);
  assert.equal(await page.evaluate(() => localStorage.length + sessionStorage.length), 0);
  assert.deepEqual(await page.context().cookies(), []);
  await page.close();
  console.log(`${kind} passed`);
}

async function exerciseDom(server, kind) {
  const { parseHTML } = require("linkedom");
  const origin = kind === "xlist" ? intake : site;
  async function fetch(url, options = {}) {
    if (url === "/cities.json") return Response.json({});
    const result = await server.handle({
      url: () => new URL(url, origin).href, method: () => options.method || "GET",
      postData: () => options.body, allHeaders: () => ({ Origin: origin, ...options.headers })
    });
    return new Response(result.body, { status: result.status });
  }
  const markup = kind === "xlist" ? await (await fetch("/xlist")).text() : "<html><head></head><body></body></html>";
  const { document, Event, MutationObserver, HTMLSelectElement } = parseHTML(markup);
  const select = selector => document.querySelector(selector);
  const window = { YL_SUBMIT: { kind }, addEventListener() {} };
  const context = { window, document, MutationObserver, fetch, crypto, setTimeout };
  if (kind === "xlist") {
    runInNewContext(select("script").textContent, context);
    select("#handle").value = "example";
    select("#cats input").setAttribute("checked", "");
    select("#consent").checked = true;
    select("#f").dispatchEvent(new Event("submit"));
  } else {
    Object.defineProperty(HTMLSelectElement.prototype, "value", { configurable: true, writable: true, value: "" });
    runInNewContext(readFileSync(join(root, "site/submit-ui.js"), "utf8"), context);
    window.YLSubmit.open();
    select("#ysub-tab-web").click();
    select("#ysf-title").value = "Example";
    select("#ysf-start").value = kind === "event" ? "2027-01-04T18:00" : "2027-01-04";
    if (kind === "event") select("#ysf-venue").value = "Hall";
    if (kind === "hackathon") select("#ysf-format").value = "线上";
    select("#ysf-url").value = "https://example.org/";
    select("#ysf-contact").value = "private@example.org";
    select("#ysf").dispatchEvent(new Event("submit"));
  }
  const complete = () => kind === "xlist" ? select("#okId").textContent.startsWith("x-")
    : select("#ysf-ok-key")?.textContent.startsWith("yle_");
  for (let attempt = 0; attempt < 100 && !complete(); attempt++) {
    await new Promise(resolve => setTimeout(resolve, 20));
  }
  assert.ok(complete(), `${kind} failed`);
  console.log(`${kind} DOM passed`);
}

async function main() {
  const folder = mkdtempSync(join(tmpdir(), "intake-browser-"));
  const server = handler(folder);
  let browser;
  try {
    if (!process.argv.includes("--dom")) {
      browser = await require("playwright").chromium.launch({ channel: "chrome", headless: true });
    }
    for (const kind of ["event", "topic", "hackathon", "xlist"]) {
      if (browser) await exercise(browser, server, kind);
      else await exerciseDom(server, kind);
    }
    assert.deepEqual(readdirSync(folder).sort(), ["hackathons.jsonl", "submissions.jsonl", "xlist.jsonl"]);
    const rows = readdirSync(folder).flatMap(path => readFileSync(join(folder, path), "utf8").trim().split("\n"));
    assert.equal(rows.length, 4);
    assert.ok(rows.every(row => JSON.parse(row).agent_id === null && !/yl[ekt]_/.test(row)));
    if (browser) {
      await exercise(browser, server, "submit-page");
      const events = readFileSync(join(folder, "submissions.jsonl"), "utf8").trim().split("\n");
      const record = JSON.parse(events.at(-1));
      assert.equal(record.agent_id, null);
      assert.equal(record.payload.event.raw, true);
      assert.equal(record.payload.event.city_id, "hk");
    }
    console.log("Anonymous submissions passed");
  } finally {
    if (browser) await browser.close();
    server.close();
    rmSync(folder, { recursive: true, force: true });
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
