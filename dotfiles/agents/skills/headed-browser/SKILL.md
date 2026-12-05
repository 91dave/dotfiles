---
name: headed-browser
description: >
  Open a visible, agent-controlled Chromium window with Playwright so the user can log in
  (SSO, EZproxy, MFA) while the agent captures console errors, network traffic and page
  state, then reuses the saved session headless for further probing. Use when debugging a
  live web page behind authentication, when the user says "I'll log in for you", "open a
  browser", "can you see the page", or when console or network evidence from a real browser
  is needed rather than curl.
---

Drive a real browser against the page under investigation without the user sharing
credentials. The agent cannot use the user's own browser; it launches its own and the user
logs in there.

## Approach

1. **Check the display.** A headed window needs a GUI display (`DISPLAY` or
   `WAYLAND_DISPLAY` set; under WSL, WSLg provides one). Without one, fall back to headless
   and ask the user for test credentials instead.
2. **Use the shared Playwright install** at `~/.local/lib/playwright` (package in
   `node_modules`, Chromium in `browsers`). Do not install Playwright in the project or
   download browsers again. Keep scripts in a scratchpad folder and link the shared
   packages into it, then run each script with the browsers path set:

   ```bash
   ln -sfn ~/.local/lib/playwright/node_modules <scratch>/node_modules
   PLAYWRIGHT_BROWSERS_PATH=~/.local/lib/playwright/browsers node <scratch>/capture.mjs
   ```

   If `~/.local/lib/playwright` is missing, ask the user to run the dotfiles `install.sh`.
3. **Write a capture script** and run it in the background so it stays open:
   - `chromium.launchPersistentContext(<scratchpad>/profile, { headless: false })` keeps
     cookies across relaunches.
   - Attach listeners to every page for `console`, `pageerror`, `requestfailed`,
     `framenavigated` and `response` (filter responses to relevant hosts plus any status
     of 400 or above, and keep headers such as CORS, CSP, `x-frame-options`, `set-cookie`
     and `location`).
   - Write one JSON object per line to a log file in the scratchpad.
   - Stay open until the window closes.
4. **Hand over to the user.** Tell them the window is open and to log in and get the page
   into the state of interest, then say when done. Never ask for passwords in chat.
5. **Read the evidence** by filtering the log with `rg` for errors, failed requests and
   non-2xx responses rather than reading it whole.
6. **Save the session for headless reuse.** Once logged in, write
   `context.storageState({ path: 'state.json' })`. Later scripts launch headless with
   `storageState` and need no further login, until the session expires.
7. **Probe headless** with short single-purpose scripts: screenshot frames, click
   elements, or call APIs from inside a frame with `frame.evaluate(() => fetch(...))` so
   requests carry that frame's origin and cookies. Look at screenshots with the image
   reader.

## Tips

- Pages inside iframes: find the frame with `page.frames().find(f => f.url().includes(...))`
  and wait for it in a loop; the iframe can take a while to appear after login.
- If the session is lost, relaunch headed and ask the user to log in again rather than
  automating the login. Only script the login form if the user supplies test credentials,
  and pass them through environment variables, never in the script or chat.
- Download bundles and HTML with curl into a separate scratchpad folder to search client
  code (for example, for custom headers the app sends) without driving the browser.
- Kill background browser processes when finished.
