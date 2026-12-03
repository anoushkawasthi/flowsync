# BuildBerry for Chrome

Opens the board in Chrome's side panel, beside your Google Meet call.

- **The button.** In a Meet call, or in the room before it, a small button with the mark sits on the right edge of the page. Press it (or Tab to it and press Enter), and the side panel opens with `<site address>/meet?call=<the call's link>`.
- **The panel** follows when you go to another call, and keeps the board after the call ends. The toolbar button opens it too.
- **The site's address** is set on the options page, which opens after installing. It takes https, or http for an address on this computer such as `http://localhost:8790`.

It asks Chrome only for `sidePanel`, `storage` and `https://meet.google.com/*`. On Meet's page it reads only the address. The only thing it sends is the call's link, cut after the call's code, to the site you set, as `?call=` when the panel loads it.

## Install

```sh
npm ci
npm run package   # makes dist/ and buildberry-chrome-1.0.0.zip
```

In Chrome, open `chrome://extensions`, switch on **Developer mode** at the top right, click **Load unpacked**, and pick the `dist` folder.

## Working on it

```sh
npm run lint && npm run typecheck && npm test && npm run build
BUILDBERRY_PAGE=board npm run build   # shows /board in the panel instead of /meet
```

The names people see come from `contracts/brand.json`; `npm run brand` copies them into `manifest.json`.
