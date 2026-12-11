export const noTelemetryUI = `
[data-testid="cookie-banner"],
[data-testid="tracking-consent-banner"],
[class^="cookieBanner_"],
[class*=" cookieBanner_"],
[class^="trackingConsentBanner_"] {
  display: none !important;
}
`;

export const cleanDiscord = `
nav a[href="/shop"],
nav a[href="/store"],
nav a[href="/quests"],
[data-list-item-id="private-channels-uid___nitro"],
[data-list-item-id="private-channels-uid___shop"],
[data-list-item-id="private-channels-uid___quests"],
[class*="channelTextArea_"] button:is([aria-label="Send a gift"], [aria-label="Envoyer un cadeau"]),
[class^="nitroUpsell_"],
[class*=" nitroUpsell_"],
[class^="giftButton_"],
[class^="questsBar_"] {
  display: none !important;
}
`;
