// The options page: the site's address.
import { brand } from "@buildberry/contracts";
import { checkAddress } from "./core/address";

const form = document.querySelector("form") as HTMLFormElement;
const input = document.querySelector("input") as HTMLInputElement;
const status = document.querySelector("#status") as HTMLElement;

document.title = brand.chrome_extension.name;
(document.querySelector("h1") as HTMLElement).textContent = brand.chrome_extension.name;
(document.querySelector("label") as HTMLElement).textContent = `Address of ${brand.site.name}`;

void chrome.storage.local.get("address").then(({ address }) => {
  if (typeof address === "string") input.value = address;
});

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const checked = checkAddress(input.value);
  if (!checked.ok) {
    status.textContent = checked.problem;
    status.className = "problem";
    input.setAttribute("aria-invalid", "true");
    return;
  }
  input.value = checked.address;
  input.removeAttribute("aria-invalid");
  void chrome.storage.local.set({ address: checked.address }).then(() => {
    status.textContent = "Saved. Open the panel beside a call to see the board.";
    status.className = "";
  });
});
