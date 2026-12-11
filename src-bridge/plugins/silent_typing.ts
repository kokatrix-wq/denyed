let enabled = false;

export function setSilentTyping(active: boolean): void {
  enabled = active;
}

export function shouldSuppressTyping(method: string, target: string): boolean {
  if (!enabled || method.toUpperCase() !== "POST") return false;
  const url = URL.parse(target, document.baseURI);
  return url?.origin === window.location.origin &&
    /^\/api(?:\/v\d+)?\/channels\/\d+\/typing\/?$/.test(url.pathname);
}
