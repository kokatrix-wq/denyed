import { enableCopyIds } from "./plugins/copy_ids";
import { enableImageTools } from "./plugins/image_tools";
import { enableMessageUtilities } from "./plugins/message_utilities";
import { setSilentTyping } from "./plugins/silent_typing";
import { cleanDiscord, noTelemetryUI } from "./plugins/visibility";

type ToggleModule = () => () => void;
type Theme = {id: string; css: string};
type Themes = {themes: Theme[]; quickCss: string};
type InitialState = Window & {
  __DENYED_CONFIG__?: unknown;
  __DENYED_THEMES__?: unknown;
};

let initialized = false;

export function initBdCore(): void {
  if (initialized) return;
  initialized = true;

  const active = new Map<string, () => void>();
  const modules = new Map<string, ToggleModule>([
    ["NoTelemetryUI", () => enableStyleModule("NoTelemetryUI", noTelemetryUI)],
    ["CleanDiscord", () => enableStyleModule("CleanDiscord", cleanDiscord)],
    ["ImageTools", enableImageTools],
    ["CopyIds", enableCopyIds],
    ["MessageUtilities", enableMessageUtilities],
  ]);
  const themeStyles = new Map<string, HTMLStyleElement>();
  const quickCss = document.createElement("style");
  quickCss.setAttribute("data-denyed-quick-css", "");
  let latestConfig: unknown;
  let latestThemes: unknown;

  function applyConfig(): void {
    const config = latestConfig as {activeModules?: unknown} | null;
    if (!Array.isArray(config?.activeModules)) return;
    const requested = new Set<unknown>(config.activeModules);
    setSilentTyping(requested.has("SilentTyping"));
    if (!document.body || !document.head) return;
    for (const [id, enable] of modules) {
      if (requested.has(id) && !active.has(id)) {
        active.set(id, enable());
      } else if (!requested.has(id) && active.has(id)) {
        active.get(id)?.();
        active.delete(id);
      }
    }
  }

  function applyThemes(): void {
    const head = document.head;
    const payload = latestThemes as Partial<Themes> | null;
    if (!head || !Array.isArray(payload?.themes) || typeof payload.quickCss !== "string") return;
    const selected = new Map<string, HTMLStyleElement>();
    for (const entry of payload.themes) {
      if (!entry || typeof entry.id !== "string" || typeof entry.css !== "string") continue;
      if (selected.has(entry.id)) continue;
      let style = themeStyles.get(entry.id);
      if (!style) {
        style = document.createElement("style");
        style.setAttribute("data-denyed-theme", entry.id);
        themeStyles.set(entry.id, style);
      }
      if (style.textContent !== entry.css) style.textContent = entry.css;
      selected.set(entry.id, style);
    }
    for (const [id, style] of themeStyles) {
      if (selected.has(id)) continue;
      style.remove();
      themeStyles.delete(id);
    }
    if (quickCss.textContent !== payload.quickCss) quickCss.textContent = payload.quickCss;
    const ordered = [...selected.values()];
    if (payload.quickCss) ordered.push(quickCss);
    else quickCss.remove();
    let following: HTMLStyleElement | null = null;
    for (const style of ordered.reverse()) {
      if (style.parentNode !== head || style.nextElementSibling !== following) {
        head.insertBefore(style, following);
      }
      following = style;
    }
  }

  const initial = window as InitialState;
  latestConfig = initial.__DENYED_CONFIG__;
  latestThemes = initial.__DENYED_THEMES__;
  window.addEventListener("denyed://config", (event) => {
    latestConfig = (event as CustomEvent<unknown>).detail;
    applyConfig();
  });
  window.addEventListener("denyed://themes", (event) => {
    latestThemes = (event as CustomEvent<unknown>).detail;
    applyThemes();
  });
  // Set the typing toggle at document-start, then retry DOM-dependent modules
  // at DOMContentLoaded in case the head or body did not yet exist.
  applyConfig();
  applyThemes();
  document.addEventListener("DOMContentLoaded", () => {
    applyConfig();
    applyThemes();
  }, {once: true});
}

function enableStyleModule(id: string, css: string): () => void {
  const style = document.createElement("style");
  style.setAttribute("data-denyed-module", id);
  style.textContent = css;
  document.head.append(style);
  return () => style.remove();
}
