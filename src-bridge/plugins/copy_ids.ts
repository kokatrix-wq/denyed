const snowflake = "[0-9]{16,22}";
const userItemId = new RegExp(`^(?:members|friends|participants|users)(?:-[^_]+)?___(${snowflake})$`);
const avatarUserId = new RegExp(`^https://cdn\\.discordapp\\.com/(?:guilds/${snowflake}/users/|avatars/)(${snowflake})/`);
const messageId = new RegExp(`^chat-messages-(?:${snowflake}-)?(${snowflake})$`);
const channelPath = new RegExp(`^/channels/(@me|${snowflake})(?:/(${snowflake}))?(?:/(${snowflake}))?/?$`);
const language = () => document.documentElement.lang.toLowerCase().startsWith("fr");

function idsAt(target: Element | null, locationPath: string): Array<[string, string]> {
  const link = target?.closest("a[href]")?.getAttribute("href") ?? "";
  const current = channelPath.exec(locationPath);
  const pointed = channelPath.exec(link) ?? current;
  const guild = pointed?.[1] === "@me" ? undefined : pointed?.[1];
  const channel = pointed?.[2];
  const messageNode = target?.closest('[id^="chat-messages-"]');
  const message = pointed?.[3] ?? messageId.exec(messageNode?.id ?? "")?.[1];
  const author = target?.closest("[data-user-id], [data-author-id]");
  const item = target?.closest("[data-list-item-id]")?.getAttribute("data-list-item-id") ?? "";
  const avatar = target instanceof HTMLImageElement && target.closest('[class*="avatar"]')
    ? target : messageNode?.querySelector<HTMLImageElement>('img[class*="avatar_"]');
  const user = author?.getAttribute("data-user-id") ?? author?.getAttribute("data-author-id") ??
    userItemId.exec(item)?.[1] ?? avatarUserId.exec(avatar?.currentSrc || avatar?.src || "")?.[1];
  const ids: Array<[string, string | undefined]> = [
    [language() ? "Utilisateur" : "User", user ?? undefined],
    [language() ? "Salon" : "Channel", channel],
    [language() ? "Serveur" : "Server", guild],
    ["Message", message],
  ];
  const validId = new RegExp(`^${snowflake}$`);
  return ids.filter((entry): entry is [string, string] => typeof entry[1] === "string" && validId.test(entry[1]));
}

export function enableCopyIds(): () => void {
  const events = new AbortController();
  const options = {signal: events.signal};
  let pointed: Element | null = null;
  let dialog: HTMLDialogElement | undefined;
  document.addEventListener("pointerover", (event) => {
    pointed = event.target instanceof Element ? event.target : null;
  }, options);
  document.addEventListener("pointerleave", () => { pointed = null; }, options);
  document.addEventListener("keydown", (event) => {
    if (!event.isTrusted || !event.ctrlKey || !event.altKey || event.shiftKey || event.code !== "KeyI") return;
    if (event.repeat || dialog?.open) return;
    const focused = document.activeElement;
    const target = focused && focused !== document.body && !focused.closest("[contenteditable]") ? focused :
      pointed?.isConnected ? pointed : null;
    const ids = idsAt(target, window.location.pathname);
    if (!ids.length) return;
    event.preventDefault();
    event.stopPropagation();

    const picker = document.createElement("dialog");
    dialog = picker;
    picker.setAttribute("aria-label", language() ? "Copier un identifiant" : "Copy an ID");
    picker.style.cssText = "background:#24252c;color:#fff;border:1px solid #494b58;border-radius:12px;padding:12px";
    for (const [label, id] of ids) {
      const row = document.createElement("div");
      row.style.margin = "4px";
      const copy = document.createElement("button");
      copy.textContent = `${label} · ${id}`;
      copy.addEventListener("click", async (click) => {
        if (!click.isTrusted) return;
        try {
          await navigator.clipboard.writeText(id);
          picker.close();
        } catch {
          copy.textContent = language() ? `Copie indisponible · ${id}` : `Copy unavailable · ${id}`;
        }
      });
      row.append(copy);
      picker.append(row);
    }
    const close = document.createElement("button");
    close.textContent = language() ? "Fermer" : "Close";
    close.addEventListener("click", () => picker.close());
    picker.append(close);
    picker.addEventListener("close", () => picker.remove(), {once: true});
    document.body.append(picker);
    picker.showModal();
  }, {...options, capture: true});
  return () => {
    events.abort();
    dialog?.remove();
  };
}
