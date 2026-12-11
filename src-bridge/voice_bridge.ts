type VoiceMode = "free" | "ptt" | "ptm";
type VoiceState = { muted: boolean; deafened: boolean };
type Config = { voiceMode?: unknown; rpc?: unknown };

export class VoiceGate {
  private mode: VoiceMode;
  private held = false;

  constructor(mode: unknown) {
    this.mode = mode === "ptt" || mode === "ptm" ? mode : "free";
  }

  setMode(mode: unknown): boolean {
    const next = mode === "ptt" || mode === "ptm" ? mode : "free";
    if (this.mode === next) return false;
    this.mode = next;
    this.held = false;
    return true;
  }

  setHeld(payload: unknown): boolean {
    if (this.mode === "free" || !payload || typeof payload !== "object"
      || !("mode" in payload) || payload.mode !== this.mode
      || !("active" in payload) || typeof payload.active !== "boolean"
      || payload.active === this.held) return false;
    this.held = payload.active;
    return true;
  }

  get muted(): boolean {
    return this.mode === "ptt" ? !this.held : this.mode === "ptm" && this.held;
  }
}

function installMicrophoneGate(gate: VoiceGate): { update(): void; isMuted(): boolean } {
  const mediaDevices = navigator.mediaDevices;
  const track = window.MediaStreamTrack?.prototype;
  const enabled = track && Object.getOwnPropertyDescriptor(track, "enabled");
  if (!mediaDevices || !track || !enabled?.get || !enabled.set || !enabled.configurable) {
    return { update() {}, isMuted: () => false };
  }
  const getEnabled = enabled.get;
  const setEnabled = enabled.set;
  // Only tracks originating from getUserMedia (and their clones) enter the
  // gate. Display capture and remote audio have their own untouched tracks.
  const requestedState = new WeakMap<MediaStreamTrack, boolean>();
  const microphones = new Set<WeakRef<MediaStreamTrack>>();
  const update = () => {
    for (const ref of microphones) {
      const source = ref.deref();
      if (!source || source.readyState === "ended") microphones.delete(ref);
      else setEnabled.call(source, requestedState.get(source) === true && !gate.muted);
    }
  };
  const trackMicrophone = (source: MediaStreamTrack, requested: boolean) => {
    if (source.readyState === "ended") return;
    const ref = new WeakRef(source);
    microphones.add(ref);
    requestedState.set(source, requested);
    source.addEventListener("ended", () => microphones.delete(ref), { once: true });
    setEnabled.call(source, requested && !gate.muted);
  };
  Object.defineProperty(track, "enabled", {
    ...enabled,
    set(this: MediaStreamTrack, value: boolean) {
      if (requestedState.has(this)) {
        requestedState.set(this, Boolean(value));
        setEnabled.call(this, Boolean(value) && !gate.muted);
      } else {
        setEnabled.call(this, value);
      }
    },
  });
  const clone = track.clone;
  track.clone = function () {
    const result = clone.call(this);
    const requested = requestedState.get(this);
    if (requested !== undefined) trackMicrophone(result, requested);
    return result;
  };
  const streamClone = MediaStream.prototype.clone;
  MediaStream.prototype.clone = function () {
    const sources = this.getTracks();
    if (!sources.some(source => requestedState.has(source))) return streamClone.call(this);
    // Native stream.clone() bypasses the JavaScript track.clone() wrapper.
    return new MediaStream(sources.map(source => source.clone()));
  };
  const getUserMedia = mediaDevices.getUserMedia;
  mediaDevices.getUserMedia = async function (constraints) {
    const stream = await getUserMedia.call(this, constraints);
    update();
    for (const source of stream.getAudioTracks()) trackMicrophone(source, getEnabled.call(source));
    return stream;
  };
  return {
    update,
    isMuted: () => {
      if (!gate.muted) return false;
      for (const ref of microphones) {
        if (ref.deref()?.readyState === "live") return true;
      }
      return false;
    },
  };
}

type Module = Record<string, unknown>;
type WebpackCache = Record<string, { exports?: unknown } | undefined>;
type WebpackRequire = { c?: WebpackCache };
type ModuleKind = "actions" | "state" | "dispatcher";

function discordModules() {
  let cache: WebpackCache | undefined;
  const found: Partial<Record<ModuleKind, Module>> = {};
  const nextScan = { actions: 0, state: 0, dispatcher: 0 };
  let stateScanDelay = 1000;
  const has = (module: Module, ...keys: string[]) => keys.every(key => typeof module[key] === "function");
  return (kind: ModuleKind) => {
    const now = performance.now();
    if (!found[kind] && now >= nextScan[kind]) {
      nextScan[kind] = now + (kind === "state" ? stateScanDelay : 1800);
      if (kind === "state") stateScanDelay = Math.min(60_000, stateScanDelay * 2);
      try {
        const chunks = (window as Window & { webpackChunkdiscord_app?: unknown[] }).webpackChunkdiscord_app;
        if (!cache && chunks && chunks.push !== Array.prototype.push) {
          chunks.push([[crypto.randomUUID()], {}, ({ c }: WebpackRequire) => { cache = c; }]);
        }
        for (const item of Object.values(cache ?? {})) {
          const exported = item?.exports;
          if (!exported || typeof exported !== "object") continue;
          const module = exported as Module;
          const inspect = (value: unknown) => {
            if (!value || typeof value !== "object" || value === window) return;
            const candidate = value as Module;
            if (has(candidate, "toggleSelfMute", "toggleSelfDeaf")) found.actions ??= candidate;
            if (has(candidate, "isSelfMute", "isSelfDeaf", "getInputDeviceId")) found.state ??= candidate;
            if (has(candidate, "dispatch", "subscribe", "unsubscribe", "wait")) found.dispatcher ??= candidate;
          };
          try {
            inspect(module);
            for (const key of Object.keys(module).slice(0, 64)) inspect(module[key]);
          } catch {
            // Some lazy exports throw until Discord initializes them.
          }
          if (found[kind]) break;
        }
      } catch {
        // Discord builds can change their module loader.
      }
    }
    return found[kind];
  };
}

const voiceLabels = {
  mute: /^(?:mute(?: microphone)?|unmute(?: microphone)?|(?:couper|réactiver) (?:le )?micro(?:phone)?)(?:\s*\(.+\))?$/i,
  deafen: /^(?:deafen|undeafen|(?:désactiver|réactiver) (?:le )?son)(?:\s*\(.+\))?$/i,
};

function button(kind: keyof typeof voiceLabels): HTMLButtonElement | undefined {
  return Array.from(document.querySelectorAll<HTMLButtonElement>("button[aria-label]"))
    .find(control => voiceLabels[kind].test(control.getAttribute("aria-label") ?? "") && !control.disabled);
}

function pressed(kind: keyof typeof voiceLabels): boolean {
  const control = button(kind);
  const label = control?.getAttribute("aria-label") ?? "";
  return /^(?:unmute|undeafen|réactiver)\b/i.test(label) || control?.getAttribute("aria-pressed") === "true";
}

function call(module: Module | undefined, method: string, ...args: unknown[]): unknown {
  if (typeof module?.[method] !== "function") return undefined;
  return (module[method] as (...args: unknown[]) => unknown).apply(module, args);
}

export function installVoiceBridge(config: Config): () => VoiceState {
  const gate = new VoiceGate(config.voiceMode);
  const microphone = installMicrophoneGate(gate);
  const modules = discordModules();
  let rpcEnabled = config.rpc === true;
  let pendingActivity: Module | null | undefined;
  let activityRetry: ReturnType<typeof setTimeout> | undefined;

  const relayActivity = (remaining = 10) => {
    clearTimeout(activityRetry);
    if (pendingActivity === undefined) return;
    const dispatcher = modules("dispatcher");
    if (!dispatcher) {
      if (remaining > 0) activityRetry = setTimeout(() => relayActivity(remaining - 1), 2000);
      return;
    }
    const activity = pendingActivity;
    pendingActivity = undefined;
    try {
      const result = call(dispatcher, "dispatch", { type: "LOCAL_ACTIVITY_UPDATE", socketId: "DENYED", activity });
      void Promise.resolve(result).catch(() => undefined);
    } catch {
      // Discord can remove or change this internal action independently.
    }
  };
  window.addEventListener("denyed://activity", event => {
    if (!rpcEnabled) return;
    const value = (event as CustomEvent<unknown>).detail;
    if (value === null) pendingActivity = null;
    else if (value && typeof value === "object") {
      const activity = value as Module;
      if (typeof activity.application_id !== "string" || !/^\d{17,20}$/.test(activity.application_id)
        || ![0, 2, 3, 5].includes(activity.type as number)) return;
      const { application_id, type, name, details, state, timestamps, assets, instance } = activity;
      pendingActivity = { application_id, type, name, details, state, timestamps, assets, instance };
    } else return;
    relayActivity();
  });

  window.addEventListener("denyed://config", event => {
    const next = (event as CustomEvent<Config>).detail;
    if (!next || typeof next !== "object") return;
    if (gate.setMode(next.voiceMode)) microphone.update();
    if (rpcEnabled && next.rpc !== true) {
      pendingActivity = null;
      relayActivity();
    }
    rpcEnabled = next.rpc === true;
  });
  window.addEventListener("denyed://ptt-state", event => {
    if (gate.setHeld((event as CustomEvent<unknown>).detail)) microphone.update();
  });
  const toggle = (kind: keyof typeof voiceLabels, method: string) => {
    const actions = modules("actions");
    try {
      if (actions) {
        void Promise.resolve(call(actions, method)).catch(() => undefined);
        return;
      }
    } catch {
      // Fall back to the Discord button if the internal action is unavailable.
    }
    button(kind)?.click();
  };
  window.addEventListener("denyed://toggle-mute", () => toggle("mute", "toggleSelfMute"));
  window.addEventListener("denyed://toggle-deafen", () => toggle("deafen", "toggleSelfDeaf"));

  return () => {
    const state = modules("state");
    const read = (method: string, kind: keyof typeof voiceLabels) => {
      try {
        const value = call(state, method);
        if (typeof value === "boolean") return value;
      } catch {
        // A Discord hot update can invalidate store internals.
      }
      return pressed(kind);
    };
    const deafened = read("isSelfDeaf", "deafen");
    const muted = deafened || microphone.isMuted() || read("isSelfMute", "mute");
    return { muted, deafened };
  };
}
