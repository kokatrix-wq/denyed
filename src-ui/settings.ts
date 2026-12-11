export {};

type Theme = {
  id: string;
  name: string;
  author: string;
  version: string;
  description: string;
};
type Config = {
  version: number;
  channel: string;
  startWithWindows: boolean;
  closeToTray: boolean;
  portable: boolean;
  gpu: boolean;
  rpc: boolean;
  voiceMode: string;
  hotkeys: { ptt: string; ptm: string; mute: string; deafen: string };
  releaseDelayMs: number;
  antiTelemetry: boolean;
  activeThemes: string[];
  quickCss: string;
  activeModules: string[];
  overlay: {
    enabled: boolean;
    locked: boolean;
    opacity: number;
    scale: number;
  };
};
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
const $ = <T extends HTMLElement>(id: string) =>
  document.getElementById(id) as T;
const isExtension = (id: string) => id.startsWith("plugins:");
const tauri = window.__TAURI__;
const saveState = $<HTMLElement>("save-state");
const overlayPanel = $<HTMLElement>("overlay-section");
$<HTMLElement>("panel-general").append(overlayPanel);
const tabIds = ["general", "voice", "themes", "modules", "privacy"];
function selectTab(name: string, focus = false) {
  for (const id of tabIds) {
    const tab = $<HTMLButtonElement>(`tab-${id}`);
    const selected = id === name;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    $<HTMLElement>(`panel-${id}`).hidden = !selected;
  }
  if (focus) $<HTMLButtonElement>(`tab-${name}`).focus();
}
for (const [index, id] of tabIds.entries()) {
  const tab = $<HTMLButtonElement>(`tab-${id}`);
  tab.addEventListener("click", () => selectTab(id));
  tab.addEventListener("keydown", (event) => {
    let next = index;
    if (event.key === "ArrowDown" || event.key === "ArrowRight")
      next = (index + 1) % tabIds.length;
    else if (event.key === "ArrowUp" || event.key === "ArrowLeft")
      next = (index - 1 + tabIds.length) % tabIds.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabIds.length - 1;
    else return;
    event.preventDefault();
    selectTab(tabIds[next], true);
  });
}
const moduleInfo: Record<string, [string, string]> = {
  NoTelemetryUI: [
    "Anti-télémétrie",
    "Masque les éléments de télémétrie de l’interface.",
  ],
  CleanDiscord: ["Discord épuré", "Réduit les éléments visuels superflus."],
  ImageTools: [
    "Outils image",
    "Alt+clic sur une image ou un avatar CDN pour zoomer, ouvrir ou télécharger.",
  ],
  SilentTyping: ["Saisie silencieuse", "Masque l’indicateur de saisie."],
  CopyIds: [
    "Copier les identifiants",
    "Ctrl+Alt+I près d’un message, membre ou salon pour choisir un ID.",
  ],
  MessageUtilities: [
    "Outils de message",
    "Ajoute des actions contextuelles aux messages.",
  ],
};
let config: Config;
let installedThemes: Theme[] = [];
let saveTimer = 0;
let loading = true;
let revision = 0;
let saving = false;
function message(text: string, error = false) {
  saveState.textContent = text;
  saveState.classList.toggle("error", error);
}
function scheduleSave() {
  revision++;
  message("Modifications en attente…");
  window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(() => void save(), 350);
}
function fill(c: Config) {
  config = structuredClone(c);
  $<HTMLSelectElement>("channel").value = c.channel;
  $<HTMLSelectElement>("voiceMode").value = c.voiceMode;
  for (const id of [
    "startWithWindows",
    "closeToTray",
    "portable",
    "gpu",
    "rpc",
    "antiTelemetry",
  ])
    $<HTMLInputElement>(id).checked = Boolean(c[id as keyof Config]);
  for (const key of ["ptt", "ptm", "mute", "deafen"] as const)
    $<HTMLInputElement>(`hotkey-${key}`).value = c.hotkeys[key];
  $<HTMLInputElement>("releaseDelayMs").value = String(c.releaseDelayMs);
  $<HTMLOutputElement>("release-output").value = `${c.releaseDelayMs} ms`;
  $<HTMLTextAreaElement>("quickCss").value = c.quickCss;
  $<HTMLInputElement>("overlay-enabled").checked = c.overlay.enabled;
  $<HTMLInputElement>("overlay-locked").checked = c.overlay.locked;
  $<HTMLInputElement>("overlay-opacity").value = String(c.overlay.opacity);
  $<HTMLOutputElement>("opacity-output").value =
    `${Math.round(c.overlay.opacity * 100)} %`;
  $<HTMLInputElement>("overlay-scale").value = String(c.overlay.scale);
  $<HTMLOutputElement>("scale-output").value =
    `${Math.round(c.overlay.scale * 100)} %`;
  renderModules();
  if (installedThemes.length) renderThemes(installedThemes);
}
function renderModules() {
  const root = $("modules-list");
  root.replaceChildren();
  for (const [id, [title, description]] of Object.entries(moduleInfo)) {
    const row = document.createElement("label");
    row.className = "module-card";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = config.activeModules.includes(id);
    input.addEventListener("change", () => {
      config.activeModules = input.checked
        ? [...new Set([...config.activeModules, id])]
        : config.activeModules.filter((x) => x !== id);
      scheduleSave();
    });
    const meta = document.createElement("span");
    meta.className = "module-meta";
    const name = document.createElement("b");
    name.textContent = title;
    const detail = document.createElement("small");
    detail.textContent = description;
    meta.append(name, detail);
    row.append(input, meta);
    root.append(row);
  }
}
function readForm() {
  config.channel = $<HTMLSelectElement>("channel").value;
  config.voiceMode = $<HTMLSelectElement>("voiceMode").value;
  for (const id of [
    "startWithWindows",
    "closeToTray",
    "portable",
    "gpu",
    "rpc",
    "antiTelemetry",
  ] as const)
    (config as unknown as Record<string, unknown>)[id] =
      $<HTMLInputElement>(id).checked;
  for (const key of ["ptt", "ptm", "mute", "deafen"] as const)
    config.hotkeys[key] = $<HTMLInputElement>(`hotkey-${key}`).value.trim();
  config.releaseDelayMs = Number($<HTMLInputElement>("releaseDelayMs").value);
  config.quickCss = $<HTMLTextAreaElement>("quickCss").value;
  config.overlay.enabled = $<HTMLInputElement>("overlay-enabled").checked;
  config.overlay.locked = $<HTMLInputElement>("overlay-locked").checked;
  config.overlay.opacity = Number($<HTMLInputElement>("overlay-opacity").value);
  config.overlay.scale = Number($<HTMLInputElement>("overlay-scale").value);
}
async function save() {
  if (!tauri) return;
  readForm();
  const values = Object.values(config.hotkeys);
  if (values.some((value) => !value)) {
    message("Choisissez une touche pour chaque raccourci.", true);
    return;
  }
  if (new Set(values).size !== values.length) {
    message("Chaque raccourci doit être unique.", true);
    return;
  }
  const sentRevision = revision;
  saving = true;
  message("Enregistrement…");
  try {
    await tauri.core.invoke("set_config", { config: structuredClone(config) });
    if (revision === sentRevision) message("Enregistré");
  } catch (error) {
    message(`Échec de l’enregistrement : ${String(error)}`, true);
  } finally {
    saving = false;
    if (revision !== sentRevision) scheduleSave();
  }
}
function textElement(tag: string, text: string, className?: string) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (className) el.className = className;
  return el;
}
function setActiveTheme(selectedId: string) {
  const activeExtensions = config.activeThemes.filter(isExtension);
  config.activeThemes = selectedId
    ? [selectedId, ...activeExtensions]
    : activeExtensions;
  scheduleSave();
}
function buildThemeCard(
  inputType: "radio" | "checkbox",
  title: string,
  details: string[],
  checked: boolean,
  onChange: (checked: boolean) => void,
  value?: string,
) {
  const row = document.createElement("label");
  row.className = "theme-card";
  const input = document.createElement("input");
  input.type = inputType;
  if (inputType === "radio") {
    input.name = "active-theme";
    if (value !== undefined) input.value = value;
  }
  input.checked = checked;
  input.addEventListener("change", () => onChange(input.checked));
  const meta = document.createElement("span");
  meta.className = "theme-meta";
  meta.append(
    textElement("b", title),
    ...(details.length ? [textElement("small", details.join(" · "))] : []),
  );
  row.append(input, meta);
  return row;
}
function renderThemes(themes: Theme[]) {
  const colorThemes = themes.filter((theme) => !isExtension(theme.id));
  const extensions = themes.filter((theme) => isExtension(theme.id));
  const installedIds = new Set(colorThemes.map((theme) => theme.id));
  const activeThemeId =
    config.activeThemes.find(
      (id) => !isExtension(id) && installedIds.has(id),
    ) ?? "";

  const themesRoot = $("themes-list");
  themesRoot.replaceChildren();
  themesRoot.append(
    buildThemeCard(
      "radio",
      "Aucun thème (Discord par défaut)",
      ["Apparence d’origine de Discord"],
      activeThemeId === "",
      (checked) => {
        if (checked) setActiveTheme("");
      },
      "",
    ),
  );
  for (const theme of colorThemes) {
    const details = [
      theme.author,
      theme.version ? `v${theme.version}` : "",
      theme.description,
    ].filter((part) => part.trim().length > 0);
    themesRoot.append(
      buildThemeCard(
        "radio",
        theme.name,
        details,
        activeThemeId === theme.id,
        (checked) => {
          if (checked) setActiveTheme(theme.id);
        },
        theme.id,
      ),
    );
  }

  const extensionsRoot = $("extensions-list");
  extensionsRoot.replaceChildren();
  if (!extensions.length) {
    extensionsRoot.append(
      textElement("p", "Aucune extension CSS installée.", "muted"),
    );
    return;
  }
  for (const ext of extensions) {
    const details = [
      ext.author,
      ext.version ? `v${ext.version}` : "",
      ext.description,
    ].filter((part) => part.trim().length > 0);
    extensionsRoot.append(
      buildThemeCard(
        "checkbox",
        ext.name,
        details,
        config.activeThemes.includes(ext.id),
        (checked) => {
          config.activeThemes = checked
            ? [...new Set([...config.activeThemes, ext.id])]
            : config.activeThemes.filter((id) => id !== ext.id);
          scheduleSave();
        },
      ),
    );
  }
}
async function loadThemes() {
  try {
    installedThemes = await tauri!.core.invoke<Theme[]>("list_themes");
    renderThemes(installedThemes);
  } catch (error) {
    $("themes-list").textContent =
      `Impossible de charger les thèmes : ${String(error)}`;
  }
}
async function loadStats() {
  try {
    $("blocked-count").textContent =
      `${(await tauri!.core.invoke<{ blocked: number }>("get_privacy_stats")).blocked} requêtes bloquées`;
    await tauri!.event.listen<{ blocked: number }>(
      "denyed://privacy",
      (e) =>
        ($("blocked-count").textContent =
          `${e.payload.blocked} requêtes bloquées`),
    );
  } catch {
    $("blocked-count").textContent = "Statistiques indisponibles";
  }
}
async function init() {
  if (!tauri) {
    message("API Tauri indisponible", true);
    return;
  }
  try {
    config = await tauri.core.invoke<Config>("get_config");
    fill(config);
    loading = false;
    await Promise.all([loadThemes(), loadStats()]);
    await tauri.event.listen<Config>("denyed://config", (e) => {
      if (saving || revision > 0) return;
      loading = true;
      fill(e.payload);
      loading = false;
    });
    message("Paramètres chargés");
  } catch (error) {
    loading = false;
    message(`Chargement impossible : ${String(error)}`, true);
  }
}
for (const id of [
  "channel",
  "voiceMode",
  "startWithWindows",
  "closeToTray",
  "portable",
  "gpu",
  "rpc",
  "antiTelemetry",
  "releaseDelayMs",
  "overlay-enabled",
  "overlay-locked",
  "overlay-opacity",
  "overlay-scale",
]) {
  document.getElementById(id)!.addEventListener("change", () => {
    if (!loading) scheduleSave();
  });
}
for (const id of ["releaseDelayMs", "overlay-opacity", "overlay-scale"])
  $<HTMLInputElement>(id).addEventListener("input", () => {
    const value = Number($<HTMLInputElement>(id).value);
    const output =
      id === "releaseDelayMs"
        ? "release-output"
        : id === "overlay-opacity"
          ? "opacity-output"
          : "scale-output";
    $<HTMLOutputElement>(output).value =
      id === "releaseDelayMs" ? `${value} ms` : `${Math.round(value * 100)} %`;
  });
$<HTMLTextAreaElement>("quickCss").addEventListener("input", scheduleSave);
for (const key of ["ptt", "ptm", "mute", "deafen"]) {
  const field = $<HTMLInputElement>(`hotkey-${key}`);
  field.addEventListener("keydown", (event) => {
    if (event.key === "Tab" || event.key === "Shift") return;
    event.preventDefault();
    event.stopPropagation();
    if (event.key === "Escape") {
      field.blur();
      return;
    }
    if (event.code === "Backspace" || event.code === "Delete") {
      field.value = "";
      message("Raccourci effacé : choisissez une touche.", true);
      return;
    }
    if (event.code) {
      field.value = event.code;
      scheduleSave();
    }
  });
  field.addEventListener("pointerdown", (event) => {
    if (event.button === 3 || event.button === 4) {
      event.preventDefault();
      field.value = `Mouse${event.button + 1}`;
      scheduleSave();
    }
  });
  field.title = "Cliquez puis appuyez sur une touche ou un bouton souris";
}
$<HTMLButtonElement>("clear-logs").addEventListener("click", async () => {
  try {
    await tauri?.core.invoke("clear_logs");
    message("Journaux effacés");
  } catch (error) {
    message(`Échec : ${String(error)}`, true);
  }
});
$<HTMLButtonElement>("open-themes").addEventListener(
  "click",
  () =>
    void tauri?.core
      .invoke("open_themes_folder")
      .catch((error) => message(String(error), true)),
);
$<HTMLButtonElement>("reload-themes").addEventListener("click", async () => {
  try {
    await tauri?.core.invoke("reload_themes");
    await loadThemes();
    message("Thèmes rechargés");
  } catch (error) {
    message(String(error), true);
  }
});
void init();
