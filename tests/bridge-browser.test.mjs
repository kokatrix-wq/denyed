import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

let browser;

before(async () => {

  const executablePath = [
    process.env.DENYED_TEST_BROWSER,
    path.join(process.env["ProgramFiles(x86)"] || "", "Microsoft/Edge/Application/msedge.exe"),
    path.join(process.env.ProgramFiles || "", "Google/Chrome/Application/chrome.exe"),
    chromium.executablePath()
  ].find(p => p && existsSync(p));
  assert.ok(executablePath, "Set DENYED_TEST_BROWSER to an installed Chromium executable");
  browser = await chromium.launch({ executablePath, args: ["--use-fake-device-for-media-stream"] });
});
after(async () => { await browser?.close(); });

async function fixture(t, origin) {
  const bridge = await readFile(new URL("../dist/bridge.js", import.meta.url), "utf8");
  const page = await browser.newPage({ serviceWorkers: "block" });
  t.after(() => page.close());
  const requests = [];
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    requests.push(url.pathname);
    return route.fulfill({ contentType: "text/html", body: "<!doctype html><title>Fixture</title>" });
  });
  const defaults = {
    version: 1, channel: "stable", antiTelemetry: true, activeModules: [], activeThemes: [],
    quickCss: "", voiceMode: "free"
  };
  await page.addInitScript({ content: "window.__DENYED_CONFIG__=" + JSON.stringify(defaults) +
    ";window.__DENYED_THEMES__={themes:[],quickCss:''};\n" + bridge });
  await page.goto(origin + "/app");
  return { page, requests };
}

test("unrelated origins receive the original fetch behavior", async t => {
  const { page, requests } = await fixture(t, "https://discord.com.example");
  await page.evaluate(() => fetch("/api/v9/science", { method: "POST" }));
  assert.ok(requests.includes("/api/v9/science"));
  assert.equal(await page.evaluate(() => typeof window.__DENYED_STATUS__), "undefined");
});

test("Discord telemetry stays in the renderer while ordinary API requests reach the network", async t => {
  const { page, requests } = await fixture(t, "https://discord.com");
  await page.evaluate(async () => {
    await fetch("/api/v9/science", { method: "POST" });
    await fetch("/api/v10/metrics", { method: "POST" });
    await fetch("/api/v10/channels/1/messages");
  });
  assert.ok(!requests.includes("/api/v9/science"));
  assert.ok(!requests.includes("/api/v10/metrics"));
  assert.ok(requests.includes("/api/v10/channels/1/messages"));
  assert.ok(await page.evaluate(() => window.__DENYED_STATUS__.blocked >= 2));
});

test("a theme can be applied and removed on the same document", async t => {
  const { page } = await fixture(t, "https://ptb.discord.com");
  async function apply(themes) {
    await page.evaluate(themes => window.dispatchEvent(new CustomEvent("denyed://themes", {
      detail: { themes, quickCss: "" }
    })), themes);
  }
  await apply([{ id: "fixture.css", css: ":root { --fixture: applied }" }]);
  assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement)
    .getPropertyValue("--fixture").trim()), "applied");
  await apply([]);
  assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement)
    .getPropertyValue("--fixture").trim()), "");
});

test("XHR and beacon report completion locally, including Sentry subdomains", async t => {
  const { page, requests } = await fixture(t, "https://canary.discord.com");
  const result = await page.evaluate(async () => {
    const status = await new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/v10/science");
      xhr.onload = () => resolve(xhr.status);
      xhr.onerror = reject;
      xhr.send("{}");
    });
    return [status, navigator.sendBeacon("https://example.ingest.sentry.io/api/1/envelope", "{}")];
  });
  assert.deepEqual(result, [204, true]);
  await page.waitForLoadState("networkidle");
  assert.ok(!requests.includes("/api/v10/science"));
  assert.ok(!requests.includes("/api/1/envelope"));
});

test("settings load offline and persist the selected Discord channel", async t => {
  const page = await browser.newPage();
  t.after(() => page.close());
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const remote = [];
  await page.route("**/*", async route => {
    const url = new URL(route.request().url());
    const filename = url.pathname.slice(1);
    if (url.hostname !== "settings.test" || !["settings.html", "settings.js", "styles.css"].includes(filename)) {
      remote.push(url.hostname);
      return route.abort();
    }
    const ext = filename.split(".").at(-1);
    return route.fulfill({
      contentType: { html: "text/html", js: "application/javascript", css: "text/css" }[ext],
      body: await readFile(new URL("../dist/" + filename, import.meta.url))
    });
  });
  await page.addInitScript(() => {
    const config = {
      version: 1, channel: "stable", startWithWindows: false, closeToTray: true, portable: false,
      gpu: true, rpc: false, voiceMode: "free", releaseDelayMs: 150, antiTelemetry: true,
      activeModules: [], activeThemes: [], quickCss: "",
      hotkeys: { ptt: "Mouse4", ptm: "Mouse5", mute: "F9", deafen: "F10" },
      overlay: { enabled: false, locked: true, opacity: 0.85, scale: 1 }
    };
    window.__TAURI__ = {
      core: { async invoke(command, args) {
        if (command === "get_config") return structuredClone(config);
        if (command === "get_privacy_stats") return { blocked: 13 };
        if (command === "list_themes") return [];
        if (command === "set_config") window.savedConfig = structuredClone(args.config);
      }},
      event: { async listen() { return () => {}; } }
    };
  });
  await page.goto("https://settings.test/settings.html");
  await page.waitForFunction(() => document.getElementById("blocked-count")?.textContent.includes("13"));
  await page.locator("#channel").selectOption("ptb");
  await page.waitForFunction(() => window.savedConfig?.channel === "ptb");
  assert.deepEqual(errors, []);
  assert.deepEqual(remote, []);
});

test("PTT gates only the Discord microphone and preserves an existing mute", async t => {
  const { page } = await fixture(t, "https://discord.com");
  await page.context().grantPermissions(["microphone"], { origin: "https://discord.com" });
  const result = await page.evaluate(async () => {
    const event = (name, detail) => window.dispatchEvent(new CustomEvent("denyed://" + name, { detail }));
    event("config", { ...window.__DENYED_CONFIG__, voiceMode: "ptt" });
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const [mic] = stream.getAudioTracks();
    const clone = mic.clone();
    const record = () => [mic.enabled, clone.enabled];
    const states = [record()];
    event("ptt-state", { mode: "ptt", active: true });
    states.push(record());
    mic.enabled = false;
    event("ptt-state", { mode: "ptt", active: false });
    states.push(record());
    event("ptt-state", { mode: "ptt", active: true });
    states.push(record());
    mic.stop();
    clone.stop();
    return states;
  });
  assert.deepEqual(result, [[false, false], [true, true], [false, false], [false, true]]);
});

test("PTM follows mode changes and gates cloned microphone streams without changing unrelated audio", async t => {
  const { page } = await fixture(t, "https://discord.com");
  await page.context().grantPermissions(["microphone"], { origin: "https://discord.com" });
  const states = await page.evaluate(async () => {
    const config = voiceMode => window.dispatchEvent(new CustomEvent("denyed://config", {
      detail: { ...window.__DENYED_CONFIG__, voiceMode }
    }));
    const hold = (mode, active) => window.dispatchEvent(new CustomEvent("denyed://ptt-state", {
      detail: { mode, active }
    }));
    config("ptm");
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const [mic] = stream.getAudioTracks();
    const [cloned] = stream.clone().getAudioTracks();
    const audio = new AudioContext();
    const [unrelated] = audio.createMediaStreamDestination().stream.getAudioTracks();
    try {
      const state = () => [mic.enabled, cloned.enabled, unrelated.enabled, window.__DENYED_STATUS__.muted];
      const recorded = [state()];
      hold("ptm", true);
      recorded.push(state());
      config("ptm");
      recorded.push(state());
      hold("ptt", false);
      recorded.push(state());
      hold("ptm", false);
      recorded.push(state());
      hold("ptm", true);
      config("free");
      recorded.push(state());
      return recorded;
    } finally {
      for (const track of [mic, cloned, unrelated]) track.stop();
      await audio.close();
    }
  });
  assert.deepEqual(states, [
    [true, true, true, false],
    [false, false, true, true],
    [false, false, true, true],
    [false, false, true, true],
    [true, true, true, false],
    [true, true, true, false],
  ]);
});

test("global mute and deafen fall back to Discord controls and publish their state", async t => {
  const { page } = await fixture(t, "https://discord.com");
  const states = await page.evaluate(() => {
    const controls = [["Mute microphone", "Unmute microphone"], ["Deafen", "Undeafen"]];
    for (const [off, on] of controls) {
      const button = document.createElement("button");
      button.setAttribute("aria-label", off);
      button.addEventListener("click", () => {
        button.setAttribute("aria-label", button.getAttribute("aria-label") === off ? on : off);
      });
      document.body.append(button);
    }
    const state = () => {
      const { muted, deafened } = window.__DENYED_STATUS__;
      return [muted, deafened];
    };
    const states = [state()];
    for (const name of ["toggle-mute", "toggle-deafen", "toggle-mute", "toggle-deafen"]) {
      window.dispatchEvent(new CustomEvent("denyed://" + name));
      states.push(state());
    }
    return states;
  });
  assert.deepEqual(states, [[false, false], [true, false], [true, true], [true, true], [false, false]]);
});

test("telemetry count is per document and URL matching preserves lookalike endpoints", async t => {
  const { page, requests } = await fixture(t, "https://discord.com");
  const first = await page.evaluate(async () => {
    const blocked = await fetch("/api/v10/%73cience");
    const ordinary = await fetch("/api/v10/science-fiction?redirect=https://sentry.io");
    return [blocked.status, ordinary.status, window.__DENYED_STATUS__];
  });
  assert.deepEqual(first.slice(0, 2), [204, 200]);
  assert.equal(first[2].blocked, 1);
  assert.ok(requests.includes("/api/v10/science-fiction"));
  assert.ok(!requests.includes("/api/v10/%73cience"));
  await page.reload();
  const second = await page.evaluate(() => window.__DENYED_STATUS__);
  assert.equal(second.blocked, 0);
  assert.notEqual(first[2].documentId, second.documentId);
});

test("theme updates preserve extension order and Quick CSS takes precedence", async t => {
  const { page } = await fixture(t, "https://discord.com");
  const themes = [
    { id: "shared.css", css: ":root { --fixture: theme }" },
    { id: "plugins:shared.css", css: ":root { --fixture: plugin }" }
  ];
  const apply = (themes, quickCss) => page.evaluate(detail => {
    window.dispatchEvent(new CustomEvent("denyed://themes", { detail }));
    return getComputedStyle(document.documentElement).getPropertyValue("--fixture").trim();
  }, { themes, quickCss });
  assert.equal(await apply(themes, ":root { --fixture: quick }"), "quick");
  assert.equal(await apply(themes, ""), "plugin");
  assert.equal(await apply([...themes].reverse(), ""), "theme");
  assert.equal(await apply([], ""), "");
  assert.equal(await page.locator("style[data-denyed-theme], style[data-denyed-quick-css]").count(), 0);
});

test("DOM modules restore native content and clean up their controls when disabled", async t => {
  const { page, requests } = await fixture(t, "https://discord.com");
  await page.evaluate(() => {
    document.body.innerHTML = `
      <nav><a href="/shop">Shop</a></nav>
      <aside data-testid="cookie-banner">Consent</aside>
      <p id="message-content-100"><a href="https://unvisited.test/page?private=1">Link</a></p>
      <time datetime="2026-01-01T10:20:30Z" title="Original">January 1</time>
      <div contenteditable="true" role="textbox" data-slate-editor="true">hello</div>`;
    window.dispatchEvent(new CustomEvent("denyed://config", { detail: {
      ...window.__DENYED_CONFIG__,
      activeModules: ["CleanDiscord", "NoTelemetryUI", "MessageUtilities"]
    }}));
  });
  assert.equal(await page.getByText("Shop").isVisible(), false);
  assert.equal(await page.getByText("Consent").isVisible(), false);
  await page.getByRole("link", { name: "Link" }).hover();
  assert.equal(await page.getByRole("link", { name: "Link" }).getAttribute("title"), "https://unvisited.test/page");
  await page.locator("time").hover();
  assert.notEqual(await page.locator("time").getAttribute("title"), "Original");
  await page.getByRole("textbox").fill("hello, world");
  const counter = page.locator("[data-denyed-character-count]");
  await page.getByText("12 chars", { exact: true }).waitFor();

  await page.evaluate(() => window.dispatchEvent(new CustomEvent("denyed://config", {
    detail: { ...window.__DENYED_CONFIG__, activeModules: [] }
  })));
  assert.equal(await counter.count(), 0);
  assert.equal(await page.locator("time").getAttribute("title"), "Original");
  assert.equal(await page.getByRole("link", { name: "Link" }).getAttribute("title"), null);
  assert.ok(await page.getByText("Shop").isVisible());
  assert.ok(await page.getByText("Consent").isVisible());
  assert.ok(!requests.some(path => path === "/page"));
});

test("CopyIds offers message context and ImageTools downloads a Discord CDN image on request", async t => {
  const { page } = await fixture(t, "https://discord.com");
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"], { origin: "https://discord.com" });
  const image = "https://cdn.discordapp.com/attachments/1/2/example.png";
  await page.route(image, route => route.fulfill({
    contentType: "image/png",
    headers: { "access-control-allow-origin": "*" },
    body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a+QAAAABJRU5ErkJggg==", "base64")
  }));
  await page.evaluate(image => {
    history.replaceState(null, "", "/channels/111111111111111111/222222222222222222");
    const message = document.createElement("article");
    message.id = "chat-messages-222222222222222222-333333333333333333";
    message.dataset.authorId = "444444444444444444";
    const picture = document.createElement("img");
    picture.src = image;
    picture.alt = "Discord attachment";
    picture.width = picture.height = 32;
    message.append(picture);
    document.body.append(message);
    window.dispatchEvent(new CustomEvent("denyed://config", { detail: {
      ...window.__DENYED_CONFIG__, activeModules: ["CopyIds", "ImageTools"]
    }}));
  }, image);

  const picture = page.getByRole("img", { name: "Discord attachment" });
  await picture.hover();
  await page.keyboard.press("Control+Alt+i");
  const copy = page.getByRole("dialog", { name: "Copy an ID" });
  await copy.getByRole("button", { name: "Message · 333333333333333333" }).click();
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), "333333333333333333");
  await copy.waitFor({ state: "detached" });

  await picture.click({ modifiers: ["Alt"] });
  const viewer = page.getByRole("dialog", { name: "Image preview" });
  const download = page.waitForEvent("download");
  await viewer.getByRole("button", { name: "Download" }).click();
  assert.equal((await download).suggestedFilename(), "example.png");
  await viewer.getByRole("button", { name: "Close" }).click();
  await viewer.waitFor({ state: "detached" });
});

test("SilentTyping toggles POST typing for fetch and XHR while leaving the privacy counter alone", async t => {
  const { page, requests } = await fixture(t, "https://discord.com");
  const typing = "/api/v10/channels/1/typing";
  const result = await page.evaluate(async typing => {
    const config = activeModules => window.dispatchEvent(new CustomEvent("denyed://config", {
      detail: { ...window.__DENYED_CONFIG__, activeModules }
    }));
    config(["SilentTyping"]);
    const blockedFetch = await fetch(new Request(typing, { method: "POST" }));
    const blockedXhr = await new Promise((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open("POST", typing);
      request.onload = () => resolve(request.status);
      request.onerror = () => reject(new Error("XHR error"));
      request.send();
    });
    const ordinary = await fetch("/api/v10/channels/1/messages", { method: "POST" });
    config([]);
    const unblocked = await fetch(typing, { method: "POST" });
    return [blockedFetch.status, blockedXhr, ordinary.status, unblocked.status, window.__DENYED_STATUS__.blocked];
  }, typing);
  assert.deepEqual(result, [204, 204, 200, 200, 0]);
  assert.equal(requests.filter(path => path === typing).length, 1);
});

test("SilentTyping is opt-in and its switch is independent of telemetry", async t => {
  const { page, requests } = await fixture(t, "https://discord.com");
  const typing = "/api/v10/channels/123456789012345678/typing";
  const send = () => page.evaluate(url => fetch(url, { method: "POST" }).then(r => r.status), typing);
  const count = () => requests.filter(path => path === typing).length;
  async function configure(modules, antiTelemetry) {
    await page.evaluate(([activeModules, antiTelemetry]) => {
      window.dispatchEvent(new CustomEvent("denyed://config", {
        detail: { ...window.__DENYED_CONFIG__, activeModules, antiTelemetry }
      }));
    }, [modules, antiTelemetry]);
  }
  await send();
  assert.equal(count(), 1);
  await configure(["SilentTyping"], false);
  await send();
  assert.equal(count(), 1);
  await page.evaluate(() => fetch("/api/v10/science", { method: "POST" }));
  assert.ok(requests.includes("/api/v10/science"));
  await configure([], true);
  await send();
  assert.equal(count(), 2);
});

test("settings enforce single theme selection and keep CSS extensions separate and stackable", async t => {
  const page = await browser.newPage();
  t.after(() => page.close());
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.route("**/*", async route => {
    const url = new URL(route.request().url());
    const filename = url.pathname.slice(1);
    if (url.hostname !== "settings.test" || !["settings.html", "settings.js", "styles.css"].includes(filename)) {
      return route.abort();
    }
    const ext = filename.split(".").at(-1);
    return route.fulfill({
      contentType: { html: "text/html", js: "application/javascript", css: "text/css" }[ext],
      body: await readFile(new URL("../dist/" + filename, import.meta.url))
    });
  });
  await page.addInitScript(() => {
    const config = {
      version: 1, channel: "stable", startWithWindows: false, closeToTray: true, portable: false,
      gpu: true, rpc: false, voiceMode: "free", releaseDelayMs: 150, antiTelemetry: true,
      activeModules: [], activeThemes: [], quickCss: "",
      hotkeys: { ptt: "Mouse4", ptm: "Mouse5", mute: "F9", deafen: "F10" },
      overlay: { enabled: false, locked: true, opacity: 0.85, scale: 1 }
    };
    window.__TAURI__ = {
      core: { async invoke(command, args) {
        if (command === "get_config") return structuredClone(config);
        if (command === "get_privacy_stats") return { blocked: 0 };
        if (command === "list_themes") return [
          { id: "koka.theme.css", name: "kOka", author: "kOka", version: "1.0.0", description: "Theme kOka" },
          { id: "minuit.theme.css", name: "Minuit", author: "DENYED", version: "1.0.0", description: "Theme Minuit" },
          { id: "plugins:mouvement-reduit.css", name: "Mouvement r?duit", author: "DENYED", version: "1.0.0", description: "R?duit les animations" }
        ];
        if (command === "set_config") window.savedConfig = structuredClone(args.config);
      }},
      event: { async listen() { return () => {}; } }
    };
  });
  await page.goto("https://settings.test/settings.html");
  await page.locator("#tab-themes").click();
  await page.locator("#themes-list input[type='radio']").first().waitFor();
  assert.equal(await page.locator("#themes-list input[type='radio']").count(), 3);
  assert.equal(await page.locator("#extensions-list input[type='checkbox']").count(), 1);

  await page.locator("#themes-list input[value='koka.theme.css']").check();
  await page.locator("#extensions-list input[type='checkbox']").check();
  await page.waitForFunction(() => window.savedConfig?.activeThemes?.includes("plugins:mouvement-reduit.css"));
  let saved = await page.evaluate(() => window.savedConfig.activeThemes);
  assert.deepEqual(saved, ["koka.theme.css", "plugins:mouvement-reduit.css"]);

  await page.locator("#themes-list input[value='minuit.theme.css']").check();
  await page.waitForFunction(() => window.savedConfig?.activeThemes?.includes("minuit.theme.css"));
  saved = await page.evaluate(() => window.savedConfig.activeThemes);
  assert.deepEqual(saved, ["minuit.theme.css", "plugins:mouvement-reduit.css"]);
  assert.deepEqual(errors, []);
});
