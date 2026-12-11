export {};
type Config = {
  voiceMode: string;
  rpc: boolean;
  overlay: {
    enabled: boolean;
    locked: boolean;
    opacity: number;
    scale: number;
  };
};
type VoiceState = { muted: boolean; deafened: boolean };
declare global {
  interface Window {
    __TAURI__?: {
      core: {
        invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T>;
      };
      event: {
        listen<T>(
          name: string,
          cb: (event: { payload: T }) => void,
        ): Promise<() => void>;
      };
    };
  }
}
const tauri = window.__TAURI__;
const card = document.getElementById("overlay-card")!;
const status = document.getElementById("voice-status")!;
const statusText = document.getElementById("status-text")!;
const mute = document.getElementById("mute-button") as HTMLButtonElement;
const deafen = document.getElementById("deafen-button") as HTMLButtonElement;
const ptt = document.getElementById("ptt-indicator")!;
let voice: VoiceState = { muted: false, deafened: false };
let mode = "free";
function render() {
  mute.setAttribute("aria-pressed", String(voice.muted));
  deafen.setAttribute("aria-pressed", String(voice.deafened));
  status.classList.toggle("is-muted", voice.muted);
  statusText.textContent = voice.deafened
    ? "Son coupé"
    : voice.muted
      ? "Micro coupé"
      : "Voix active";
}
mute.addEventListener("click", () => void tauri?.core.invoke("toggle_mute"));
deafen.addEventListener(
  "click",
  () => void tauri?.core.invoke("toggle_deafen"),
);
async function init() {
  if (!tauri) {
    statusText.textContent = "API Tauri indisponible";
    return;
  }
  try {
    const c = await tauri.core.invoke<Config>("get_config");
    mode = c.voiceMode;
    $("voice-mode").textContent =
      mode === "ptt"
        ? "PUSH TO TALK"
        : mode === "ptm"
          ? "PUSH TO MUTE"
          : "VOIX";
    card.style.opacity = String(c.overlay.opacity);
    card.style.transform = `scale(${c.overlay.scale})`;
    card.classList.toggle("locked", c.overlay.locked);
    ptt.hidden = mode === "free";
    voice = await tauri.core.invoke<VoiceState>("get_voice_state");
    render();
    await tauri.event.listen<VoiceState>("denyed://voice-state", (e) => {
      voice = e.payload;
      render();
    });
    await tauri.event.listen<{ active: boolean; mode: "ptt" | "ptm" }>(
      "denyed://ptt-state",
      (e) => {
        ptt.classList.toggle("active", e.payload.active);
        statusText.textContent = e.payload.active
          ? "Raccourci actif"
          : voice.muted
            ? "Micro coupé"
            : "Voix active";
      },
    );
    await tauri.event.listen<Config>("denyed://config", (e) => {
      mode = e.payload.voiceMode;
      card.style.opacity = String(e.payload.overlay.opacity);
      card.style.transform = `scale(${e.payload.overlay.scale})`;
      card.classList.toggle("locked", e.payload.overlay.locked);
      ptt.hidden = mode === "free";
    });
  } catch (e) {
    statusText.textContent = `Erreur: ${String(e)}`;
  }
}
function $(id: string) {
  return document.getElementById(id)!;
}
void init();
