// Runs in Google Meet's page. It puts one button on the page of a call, and reads only the page's address.
import { brand } from "@buildberry/contracts";
import mark from "../../design/look/marks/buildberry.svg";
import { callLink } from "./core/call";

const STYLE = `
:host { all: initial; }
button {
  position: fixed; right: 0; top: 50%; z-index: 2147483647;
  display: grid; place-items: center; width: 52px; height: 52px; padding: 0;
  border: 0; border-radius: 14px 0 0 14px; background: #211527; cursor: pointer;
  box-shadow: 0 0 0 1.5px #a58fae;
  opacity: 0; transform: translate(12px, -50%);
  transition: opacity 280ms cubic-bezier(.2, .8, .2, 1), transform 280ms cubic-bezier(.2, .8, .2, 1);
}
button.shown { opacity: 1; transform: translate(0, -50%); }
button.leaving { transition: opacity 140ms cubic-bezier(.4, 0, 1, 1); opacity: 0; }
button:active { transform: translate(0, -50%) scale(.97); transition-duration: 120ms; }
button:focus-visible { outline: 3px solid #9db4ff; outline-offset: 2px; }
svg { width: 32px; height: 32px; display: block; }
@media (prefers-reduced-motion: reduce) {
  button, button.shown, button:active { transform: translate(0, -50%); transition: opacity 150ms linear; }
}
`;

const label = `Open ${brand.site.name} beside the call`;
const host = document.createElement("div");
const root = host.attachShadow({ mode: "closed" });
const style = document.createElement("style");
style.textContent = STYLE;
const button = document.createElement("button");
button.type = "button";
button.title = label;
button.setAttribute("aria-label", label);
// The mark is a file of this extension, made at build time, never text from the page.
button.innerHTML = mark;
button.querySelector("svg")?.setAttribute("aria-hidden", "true");
button.addEventListener("click", () => void chrome.runtime.sendMessage({ kind: "open" }));
root.append(style, button);

let shown = false;
let lastCall: string | null = null;

function look(): void {
  const call = callLink(location.href);
  if (call !== null && !shown) show();
  else if (call === null && shown) hide();
  if (call !== null && call !== lastCall && !document.hidden) void chrome.runtime.sendMessage({ kind: "here" });
  lastCall = call;
}

function show(): void {
  shown = true;
  button.classList.remove("leaving");
  if (!host.isConnected) document.documentElement.append(host);
  requestAnimationFrame(() => button.classList.add("shown"));
}

function hide(): void {
  shown = false;
  button.classList.replace("shown", "leaving");
  setTimeout(() => {
    if (!shown) host.remove();
  }, 150);
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden && callLink(location.href) !== null) void chrome.runtime.sendMessage({ kind: "here" });
});
// Meet changes its address without loading a new page.
setInterval(look, 1000);
look();
