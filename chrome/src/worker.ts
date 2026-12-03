// Opens the side panel, and remembers which call it's for.
import { callLink } from "./core/call";

chrome.runtime.onInstalled.addListener(({ reason }) => {
  if (reason === chrome.runtime.OnInstalledReason.INSTALL) void chrome.runtime.openOptionsPage();
});

// The toolbar button opens the panel too, also when Meet isn't open.
void chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });

chrome.runtime.onMessage.addListener((message: unknown, sender) => {
  // The call comes from the address of the tab that sent the message, never from the message.
  const call = sender.tab?.url ? callLink(sender.tab.url) : null;
  if (!sender.tab || call === null) return;
  if (isKind(message, "open")) {
    // Chrome allows this only right away, while the press is still going on.
    void chrome.sidePanel.open({ windowId: sender.tab.windowId });
    void chrome.storage.session.set({ call });
  } else if (isKind(message, "here")) {
    // Another call came to the front: the panel follows it, if it's open.
    void chrome.storage.session.get("call").then((now) => {
      if (now.call !== undefined && now.call !== call) void chrome.storage.session.set({ call });
    });
  }
});

function isKind(message: unknown, kind: string): boolean {
  return typeof message === "object" && message !== null && (message as { kind?: unknown }).kind === kind;
}
