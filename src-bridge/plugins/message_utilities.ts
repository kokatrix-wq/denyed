const composerSelector = '[data-slate-editor="true"][contenteditable="true"][role="textbox"]';
const tooltipSelector = 'time[datetime], [id^="message-content-"] a[href], a[class*="embedTitle_"][href]';
const previousTitle = "data-denyed-previous-title";
const hadTitle = "data-denyed-had-title";

export function enableMessageUtilities(): () => void {
  const events = new AbortController();
  const options = {signal: events.signal};
  const french = document.documentElement.lang.toLowerCase().startsWith("fr");
  const formatter = new Intl.DateTimeFormat(french ? "fr" : undefined, {
    dateStyle: "long",
    timeStyle: "long",
  });
  const count = document.createElement("span");
  count.setAttribute("data-denyed-character-count", "");
  count.setAttribute("aria-label", french ? "Caractères saisis" : "Characters typed");
  count.style.cssText = "display:block;text-align:end;pointer-events:none;color:var(--text-muted);font-size:11px";
  let editor: HTMLElement | null = null;
  let pending: number | undefined;

  function update(): void {
    pending = undefined;
    const focused = document.activeElement?.closest<HTMLElement>(composerSelector);
    if (focused || !editor?.isConnected) {
      editor = focused ?? document.querySelector<HTMLElement>(composerSelector);
    }
    if (!editor) {
      count.remove();
      return;
    }
    if (count.previousElementSibling !== editor) editor.after(count);
    const total = editor.innerText.replace(/\u200b/g, "").replace(/\n$/, "").length;
    const label = `${total} ${french ? "car." : "chars"}`;
    if (count.textContent !== label) count.textContent = label;
  }

  function schedule(): void {
    if (pending === undefined) pending = window.setTimeout(update, 100);
  }

  function annotate(event: Event): void {
    const element = event.target instanceof Element ? event.target.closest(tooltipSelector) : null;
    if (!element || element.hasAttribute(previousTitle)) return;
    let detail: string;
    if (element instanceof HTMLTimeElement) {
      const time = new Date(element.dateTime);
      if (Number.isNaN(time.getTime())) return;
      detail = formatter.format(time);
    } else if (element instanceof HTMLAnchorElement) {
      const url = URL.parse(element.href);
      if (!url || !["http:", "https:"].includes(url.protocol)) return;
      detail = `${url.origin}${url.pathname}`;
    } else {
      return;
    }
    const original = element.getAttribute("title");
    element.setAttribute(previousTitle, original ?? "");
    if (original !== null) element.setAttribute(hadTitle, "");
    element.setAttribute("title", detail);
  }

  // Discord replaces its editor on navigation. Observe structure only and
  // skip unrelated mutations while the current composer remains attached.
  const observer = new MutationObserver((records) => {
    if (!editor?.isConnected || !count.isConnected ||
        records.some((record) => editor?.contains(record.target))) schedule();
  });
  observer.observe(document.body, {subtree: true, childList: true});
  document.addEventListener("input", (event) => {
    if (event.target instanceof Element && event.target.closest(composerSelector)) schedule();
  }, options);
  document.addEventListener("pointerover", annotate, options);
  document.addEventListener("focusin", (event) => {
    annotate(event);
    if (event.target instanceof Element && event.target.closest(composerSelector)) schedule();
  }, options);
  update();

  return () => {
    events.abort();
    observer.disconnect();
    window.clearTimeout(pending);
    count.remove();
    for (const element of document.querySelectorAll(`[${previousTitle}]`)) {
      if (element.hasAttribute(hadTitle)) element.setAttribute("title", element.getAttribute(previousTitle) ?? "");
      else element.removeAttribute("title");
      element.removeAttribute(previousTitle);
      element.removeAttribute(hadTitle);
    }
  };
}
