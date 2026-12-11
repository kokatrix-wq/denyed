const discordHosts = new Set(["discord.com", "ptb.discord.com", "canary.discord.com"]);
const telemetryRoute = /^(?:\/api(?:\/v[0-9]+)?)?\/(?:science|metrics|track|analytics)(?:\/|$)/;

export function isDiscordOrigin(url: URL): boolean {
  return url.protocol === "https:" && url.port === "" && url.username === "" && url.password === ""
    && discordHosts.has(url.hostname);
}

export function isTelemetryUrl(input: string, base?: string): boolean {
  try {
    const url = new URL(input, base);
    if (url.protocol !== "https:" && url.protocol !== "http:") return false;
    const host = url.hostname.replace(/\.$/, "");
    if (host === "sentry.io" || host.endsWith(".sentry.io") || host === "sentry.discord.tools") {
      return true;
    }
    if (!discordHosts.has(host)) return false;
    return telemetryRoute.test(url.pathname.replace(/%([0-9a-f]{2})/gi, (_, hex: string) =>
      String.fromCharCode(Number.parseInt(hex, 16))));
  } catch {
    return false;
  }
}

interface SuppressedResponse {
  readyState: number;
  complete: boolean;
}

export function installTelemetryBlocker(
  enabled: () => boolean,
  onBlocked: () => void,
  suppressRequest?: (method: string, url: string) => boolean,
): void {
  const classify = (method: string, url: string, base = document.baseURI) => {
    if (enabled() && isTelemetryUrl(url, base)) return "telemetry";
    if (suppressRequest && URL.canParse(url, base) && suppressRequest(method, new URL(url, base).href)) return "other";
    return undefined;
  };
  const fetch = window.fetch;
  window.fetch = async function (input, init) {
    const request = input instanceof Request ? input : undefined;
    const reason = classify(init?.method ?? request?.method ?? "GET", request?.url ?? String(input));
    if (!reason) return fetch.call(window, input, init);
    const signal = init?.signal === undefined ? request?.signal : init.signal;
    signal?.throwIfAborted();
    if (reason === "telemetry") onBlocked();
    return new Response(null, { status: 204 });
  };

  const xhr = XMLHttpRequest.prototype;
  const open = xhr.open;
  const send = xhr.send;
  const abort = xhr.abort;
  const targets = new WeakMap<XMLHttpRequest, { method: string; url: string; base: string; async: boolean }>();
  const suppressed = new WeakMap<XMLHttpRequest, SuppressedResponse>();
  // Use the browser's own XHR object (and its event targets) while supplying an
  // empty success response locally. No body reaches the original send method.
  for (const [key, simulated] of Object.entries({
    readyState: (_request: XMLHttpRequest, state: SuppressedResponse) => state.readyState,
    status: (_request: XMLHttpRequest, state: SuppressedResponse) => state.complete ? 204 : 0,
    statusText: (_request: XMLHttpRequest, state: SuppressedResponse) => state.complete ? "No Content" : "",
    response: (request: XMLHttpRequest, state: SuppressedResponse) =>
      request.responseType === "" || request.responseType === "text"
        ? "" : request.responseType === "arraybuffer" && state.complete ? new ArrayBuffer(0) : null,
  })) {
    const native = Object.getOwnPropertyDescriptor(xhr, key);
    if (!native?.get) continue;
    const get = native.get;
    Object.defineProperty(xhr, key, {
      ...native,
      get(this: XMLHttpRequest) {
        const state = suppressed.get(this);
        return state ? simulated(this, state) : get.call(this);
      },
    });
  }
  xhr.open = function (method: string, url: string | URL, async: boolean = true, user?: string | null, password?: string | null) {
    const target = String(url);
    suppressed.delete(this);
    targets.set(this, { method, url: target, base: document.baseURI, async });
    open.call(this, method, target, async, user, password);
  };
  xhr.send = function (body) {
    const target = targets.get(this);
    if (suppressed.has(this)) throw new DOMException("XHR has already been sent", "InvalidStateError");
    if (this.readyState !== 1 || !target) return send.call(this, body);
    const reason = classify(target.method, target.url, target.base);
    if (!reason) return send.call(this, body);
    if (reason === "telemetry") onBlocked();
    const state = { readyState: 1, complete: false };
    suppressed.set(this, state);
    const finish = () => {
      if (suppressed.get(this) !== state) return;
      state.readyState = 4;
      state.complete = true;
      this.dispatchEvent(new Event("readystatechange"));
      if (target.async && suppressed.get(this) === state) {
        this.dispatchEvent(new ProgressEvent("load"));
        this.dispatchEvent(new ProgressEvent("loadend"));
      }
    };
    if (target.async) {
      this.dispatchEvent(new ProgressEvent("loadstart"));
      setTimeout(finish, 0);
    } else {
      finish();
    }
  };
  xhr.abort = function () {
    const state = suppressed.get(this);
    if (!state) return abort.call(this);
    suppressed.delete(this);
    abort.call(this);
    if (!state.complete) {
      this.dispatchEvent(new Event("readystatechange"));
      this.dispatchEvent(new ProgressEvent("abort"));
      this.dispatchEvent(new ProgressEvent("loadend"));
    }
  };

  if (typeof navigator.sendBeacon === "function") {
    const sendBeacon = navigator.sendBeacon;
    navigator.sendBeacon = function (url, data) {
      const reason = classify("POST", String(url));
      if (!reason) return sendBeacon.call(this, url, data);
      if (reason === "telemetry") onBlocked();
      return true;
    };
  }
}
