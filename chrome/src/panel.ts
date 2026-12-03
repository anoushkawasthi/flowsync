// The side panel: the site's page in a frame, or one line on what to do.
import { brand } from "@buildberry/contracts";
import { frameAddress } from "./core/address";

const WAIT_MS = 4000;

const frame = document.querySelector("iframe") as HTMLIFrameElement;
const note = document.querySelector("#note") as HTMLElement;
const line = document.querySelector("#line") as HTMLElement;
const action = document.querySelector("#action") as HTMLButtonElement;
let onAction: () => void = () => undefined;
action.addEventListener("click", () => onAction());

function say(text: string, button?: { label: string; run: () => void }): void {
  frame.hidden = true;
  frame.removeAttribute("src");
  note.hidden = false;
  line.textContent = text;
  action.hidden = !button;
  if (button) {
    action.textContent = button.label;
    onAction = button.run;
  }
}

/** Whether the site answers at all within a few seconds. Nothing of the answer is read. */
async function answers(address: string): Promise<boolean> {
  try {
    await fetch(`${address}/`, { mode: "no-cors", cache: "no-store", signal: AbortSignal.timeout(WAIT_MS) });
    return true;
  } catch {
    return false;
  }
}

let showing = 0;

async function show(): Promise<void> {
  const turn = ++showing;
  const { address } = await chrome.storage.local.get("address");
  const { call } = await chrome.storage.session.get("call");
  if (typeof address !== "string" || address === "") {
    say(`Set the address of ${brand.site.name} to see the board here.`, {
      label: "Set the address",
      run: () => void chrome.runtime.openOptionsPage(),
    });
    return;
  }
  if (typeof call !== "string") {
    say(`Join a Google Meet call, then press the ${brand.product.name} button on its right.`);
    return;
  }
  const src = frameAddress(address, call, PANEL_PAGE);
  if (!frame.hidden && frame.src === src) return;
  if (!(await answers(address))) {
    if (turn === showing) say(`Can't reach ${brand.site.name} at ${address}.`, { label: "Try again", run: show });
    return;
  }
  if (turn !== showing) return;
  note.hidden = true;
  frame.hidden = false;
  frame.src = src;
}

document.title = brand.site.name;
frame.title = brand.site.name;
chrome.storage.onChanged.addListener((changes) => {
  if ("address" in changes || "call" in changes) void show();
});
void show();
