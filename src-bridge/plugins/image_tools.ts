const mediaHosts = new Set(["cdn.discordapp.com", "media.discordapp.net"]);

function mediaUrl(image: HTMLImageElement): URL | null {
  const url = URL.parse(image.currentSrc || image.src);
  if (!url || url.protocol !== "https:" || url.port || url.username || url.password) return null;
  return mediaHosts.has(url.hostname) ? url : null;
}

export function enableImageTools(): () => void {
  const events = new AbortController();
  let dialog: HTMLDialogElement | undefined;

  function show(url: URL, source: HTMLImageElement): void {
    if (dialog?.open) return;
    const french = document.documentElement.lang.toLowerCase().startsWith("fr");
    const viewer = document.createElement("dialog");
    dialog = viewer;
    viewer.setAttribute("aria-label", french ? "Aperçu de l’image" : "Image preview");
    viewer.style.cssText = "background:#191a20;color:#fff;border:1px solid #494b58;border-radius:12px;padding:12px";
    const toolbar = document.createElement("div");
    toolbar.style.cssText = "display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:10px";
    const viewport = document.createElement("div");
    viewport.style.cssText = "overflow:auto;max-width:85vw;max-height:75vh";
    const image = document.createElement("img");
    image.alt = source.alt;
    image.referrerPolicy = "no-referrer";
    image.src = url.href;
    image.style.cssText = "display:block;width:100%;max-width:none;transition:width 120ms ease";
    viewport.style.width = `min(85vw, ${Math.max(source.naturalWidth, source.width, 120)}px)`;
    viewport.append(image);

    const zoom = document.createElement("input");
    zoom.type = "range";
    zoom.min = "100";
    zoom.max = "400";
    zoom.step = "10";
    zoom.value = "100";
    zoom.setAttribute("aria-label", "Zoom");
    zoom.addEventListener("input", () => { image.style.width = `${zoom.value}%`; });
    const open = document.createElement("a");
    open.textContent = french ? "Ouvrir" : "Open";
    open.href = url.href;
    open.target = "_blank";
    open.rel = "noopener noreferrer";
    open.style.color = "#9dbeff";
    const download = document.createElement("button");
    download.textContent = french ? "Télécharger" : "Download";
    const pending = new AbortController();
    download.addEventListener("click", async (event) => {
      if (!event.isTrusted || download.disabled) return;
      download.disabled = true;
      try {
        const response = await fetch(url.href, {
          credentials: "omit",
          redirect: "error",
          referrerPolicy: "no-referrer",
          signal: pending.signal,
        });
        if (!response.ok) throw new Error("Image unavailable");
        const blob = URL.createObjectURL(await response.blob());
        const name = url.pathname.split("/").pop();
        const link = document.createElement("a");
        link.download = name || "discord-image";
        link.href = blob;
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(blob), 1000);
      } catch {
        download.textContent = french ? "Réessayer" : "Retry";
      } finally {
        download.disabled = false;
      }
    });
    const close = document.createElement("button");
    close.textContent = french ? "Fermer" : "Close";
    close.addEventListener("click", () => viewer.close());
    viewer.addEventListener("close", () => {
      pending.abort();
      viewer.remove();
    }, {once: true});
    toolbar.append(zoom, open, download, close);
    viewer.append(toolbar, viewport);
    document.body.append(viewer);
    viewer.showModal();
  }

  document.addEventListener("click", (event) => {
    if (!event.isTrusted || !event.altKey || !(event.target instanceof HTMLImageElement)) return;
    const url = mediaUrl(event.target);
    if (!url) return;
    event.preventDefault();
    event.stopPropagation();
    show(url, event.target);
  }, {capture: true, signal: events.signal});

  return () => {
    events.abort();
    if (dialog?.open) dialog.close();
  };
}
