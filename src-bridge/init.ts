import { initBdCore } from "./bd_core";
import { shouldSuppressTyping } from "./plugins/silent_typing";
import { installTelemetryBlocker, isDiscordOrigin } from "./telemetry_blocker";
import { installVoiceBridge } from "./voice_bridge";

type BridgeWindow = Window & {
  __DENYED_CONFIG__?: { antiTelemetry?: unknown; voiceMode?: unknown; rpc?: unknown };
  __DENYED_STATUS__?: { documentId: string; blocked: number; muted: boolean; deafened: boolean };
};

const page = window as BridgeWindow;
if (window.top === window && isDiscordOrigin(new URL(location.href)) && !page.__DENYED_STATUS__) {
  const initialConfig = page.__DENYED_CONFIG__ ?? {};
  const documentId = crypto.randomUUID();
  let antiTelemetry = initialConfig.antiTelemetry !== false;
  let blocked = 0;
  installTelemetryBlocker(
    () => antiTelemetry,
    () => { blocked = Math.min(0xFFFF_FFFF, blocked + 1); },
    shouldSuppressTyping,
  );
  window.addEventListener("denyed://config", event => {
    const { detail } = event as CustomEvent<NonNullable<BridgeWindow["__DENYED_CONFIG__"]>>;
    if (typeof detail?.antiTelemetry === "boolean") antiTelemetry = detail.antiTelemetry;
  });
  const readVoice = installVoiceBridge(initialConfig);
  Object.defineProperty(page, "__DENYED_STATUS__", {
    get: () => ({ documentId, blocked, ...readVoice() }),
  });
  initBdCore();
}
