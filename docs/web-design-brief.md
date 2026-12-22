# Warm night workshop

A calm, dark workbench where small coloured workers tell you what is happening. A glance should answer three questions. Who needs me? What changed? Where can I reply?

## Phase 1 · Panel without 3D

### Layout and type

- Put a static copy of `docs/logo.svg` in the header beside crewtop. Use an empty alt when the wordmark is present. Show compact chips for tokens, estimated cost and **N working**. Count working agents independently of sidebar filters. Show an em dash for unavailable metrics.
- From 768px up, use a 280px scrolling agent sidebar and a flexible centre column. Keep the composer fixed at the bottom of that column. Reserve its measured height so the last message and focused controls remain visible.
- Below 768px, show one column with a fixed bottom bar. **Agents / Feed** ship first. Add **Scene** in phase 2. Selecting an agent opens Feed. Preserve drafts, selection and scroll position across tabs. Keep the composer above the bar, safe area and software keyboard. Use 44 × 44 CSS px minimum touch targets. Wrap chips, long names, URLs and code. Stack wide data rows. No horizontal overflow.
- Retain search, filters, creation, stop/remove, attachments, Manager, usage, quotas, skills, workspace changes, commands and theme controls. Scope these colours to dark mode. Keep the existing Office view, entry point, assets and behaviour unchanged and separate from Scene.
- UI uses `system-ui, "Segoe UI", sans-serif`. Code and figures use `ui-monospace, "Cascadia Code", Consolas, monospace`. No web fonts. Use 12px for metadata, 13px for labels and tools, 15px for messages and inputs, 18px for headings. Line height is 1.5.

### Colour and contrast

Define these CSS properties on the dark theme. Backgrounds are `--bg: #17120f`, `--surface: #211a16` and `--raised: #2b221c`. Use `--border: #3a2e26` only for decorative separators. Give controls that need a visible outline a muted stroke.

Ratios below use WCAG relative luminance, (lighter + 0.05) / (darker + 0.05), rounded to two decimals. Each column is a permitted opaque background. Require 4.5:1 before rounding for all text, including hints, disabled text and hover states.

| CSS variable | Hex | bg | surface | raised |
|---|---|---:|---:|---:|
| `--text` | `#f3e9e1` | 15.54 | 14.34 | 13.02 |
| `--muted` | `#b3a294` | 7.53 | 6.95 | 6.31 |
| `--accent` | `#e08a5f` | 7.05 | 6.51 | 5.91 |
| `--accent-strong` | `#f0a27a` | 8.99 | 8.30 | 7.53 |
| `--working` | `#6fcf97` | 9.78 | 9.03 | 8.19 |
| `--idle` (dot only) | `#8a7d72` | 4.65 | 4.29 | 3.90 |
| `--idle-text` | `#a09286` | 6.15 | 5.68 | 5.16 |
| `--waiting` | `#f2c14e` | 11.08 | 10.22 | 9.28 |
| `--error` | `#ef6b6b` | 6.18 | 5.71 | 5.18 |
| `--agent-1` | `#f59880` | 8.57 | 7.91 | 7.18 |
| `--agent-2` | `#e9b669` | 10.05 | 9.28 | 8.43 |
| `--agent-3` | `#bdd374` | 11.27 | 10.40 | 9.44 |
| `--agent-4` | `#73d3a5` | 10.26 | 9.47 | 8.60 |
| `--agent-5` | `#66cdd8` | 9.99 | 9.22 | 8.37 |
| `--agent-6` | `#90bafa` | 9.37 | 8.65 | 7.85 |
| `--agent-7` | `#baa4ef` | 8.54 | 7.88 | 7.15 |
| `--agent-8` | `#e39acb` | 8.63 | 7.97 | 7.23 |

Use text for body copy, muted for secondary copy and accent-strong for links on dark. Use bg ink on accent buttons (7.05:1), including accent-strong hover (8.99:1). Keep other controls and chips on the three dark backgrounds. Avoid opacity on text. Idle dots retain the requested shade. Use idle-text for the label because the dot colour fails on surface and raised.

Pick the agent variable by FNV-1a, unsigned 32-bit, over the UTF-8 bytes of the exact name, modulo eight plus one. Use that ink on a dark feed name chip and the same colour for the message's left rule. Keep the written name visible even when colours collide. Status has its own separate dot and text.

### States and actions

| State | Presentation and behaviour |
|---|---|
| Working | Green dot and “Working”. One ring on entry, then still. Repaints and reconnect snapshots never restart it. |
| Idle | Still dot and “Idle”. Keep the composer ready. |
| Waiting | Stable-sort waiting rows first without stealing focus. Use a raised card, amber left border, dot and “Needs you”. Show the requested operation and inline **Allow** and **Deny** in both row and feed. Keep actions separate from the row selection button. |
| Decision pending | Disable both copies immediately. Reconcile from authoritative state. On failure show the reason and refresh before enabling a retry. |
| Error | Red dot, “Error” and a one-line reason. Make full details accessible on expansion. Preserve the draft and offer an applicable retry. |
| Stopped | Muted dot and “Stopped”. Respect Show stopped and disable sending. |
| Empty | Offer New agent for an empty workspace, Clear filters for no matches, Select an agent for no selection and a first-message prompt for an empty feed. |
| Loading | Static skeletons in the eventual row and message positions. Mark the region busy and hide placeholders from assistive technology. No looping spinner. |
| Disconnected | Persistent top banner with retry countdown and Retry now. Keep history readable and drafts intact. Disable data entry and mutations until socket and state resync succeed. Never replay decisions. |
| Authentication expired | On 401 stop retries, disable mutations and direct the user to reopen the terminal URL. Never display the token. |
| Request failed | Show a scoped error and retry beside the affected list, page or upload. Retain previously loaded content. |

**Proposed permission contract.** Waiting currently follows a denied operation. The web API has no decision route. Add guarded `POST /api/agents/{name}/permission` with a decision and server-issued waiting ID. Bind it to the worker instance and turn. Reject stale, duplicate, non-waiting and Manager requests. Keep standalone and TUI bridge behaviour consistent.

Allow follows the terminal's single safe NEXT_MODE step and resumes. Show the old and new modes before action because this changes subsequent permissions. Disable Allow with a reason if no safe step exists. Proposed Deny acknowledges the refusal, leaves permissions unchanged and returns the worker to idle without retrying. Publish the result to all clients. Never infer approval from message text.

### Feed, keyboard and motion

- Collapse tool lines into muted keyboard-operable summaries. Render plain content with `textContent` and formatted messages only through the existing escaping and URL-filtering Markdown path. Never insert raw agent, tool, filename or error HTML.
- Measure distance to the bottom **before** each batch. Follow at ≤80px. Otherwise hold the reading position and show **N new**, counting distinct new messages once each. Activating the pill returns to latest and clears it.
- Fetch `GET /api/agents/{name}/feed?limit=100`. On scroll-up add `&before=<oldest-id>` using the exclusive opaque ID, including result suffixes. Deduplicate in-flight pages and IDs. Anchor the first visible row and pixel offset across prepends. Keep at most 300 message nodes, evicting the far end. Preserve a return path via cached newer pages or a fresh latest page. Buffer new arrivals while reading older history.
- Batch socket deltas by message ID. Patch changed nodes once per scheduled frame, retaining the existing 100ms stream coalescing. Use plain text for growing tails and cache completed Markdown. Avoid rebuilding the feed or agent list per token.
- Show a 2px accent focus ring with a dark offset. Preserve skip navigation, dialog focus trapping and restoration, labelled controls and current shortcuts. Support arrow keys and roving focus on tabs. Use polite live regions for status changes and new messages. Announce each message once, suppressing backfill and partial tokens.
- **/** opens Feed and focuses the composer. **j/k** select the next/previous visible agent. **a/d** allow/deny only the selected waiting worker with an enabled action. Ignore modifiers, repeats, IME composition, editable controls and open dialogs. Allow single-key shortcuts to be switched off. Include them in shortcut help.
- Use 150–200ms transitions only. No infinite animation. Under `prefers-reduced-motion: reduce`, disable transitions, rings, smooth scrolling and packet motion. The unchanged legacy Office has its own timer and remains outside the new motion rules.

## Phase 2 · Optional Scene

Default off. Expose a desktop Scene toggle and the mobile Scene tab. Import `static/scene.js` dynamically only on activation. Inside it, dynamically import the local `static/vendor/three.module.min.js` only after checking motion preference and WebGL availability. No preload, CDN or startup dependency. Ship a pinned self-contained build and licence in the wheel.

Place Manager in the centre and workers on a ring, with matching names, hues and status labels. Send one small packet along the relevant link during an actual task dispatch, ending on completion or failure. Use the panel's event data. No independent polling. Offer an accessible text equivalent. Use a static 2D SVG for reduced motion, unavailable WebGL, context loss or renderer failure. If the scene module fails, keep panel controls usable and offer Retry.

Draw static changes on demand. Cap renders at 30fps and pixel ratio at 1.5. No shadows or post-processing. Schedule frames only during a finite packet transition. Pause animation when hidden, switched off or no agent is working. Cancel callbacks and release resources on teardown. Switching Scene off must leave every panel operation available.

## Performance budget and verification

These are acceptance targets for implementation. Record browser version, hardware, viewport and fixture with results.

| Check | Procedure and pass condition |
|---|---|
| Local first load | With the loopback server already running, Office closed and Scene off, use eight agents and 100 initial messages. Disable browser cache and throttling. Run five cold navigations from the token URL. Mark panel-ready after the first painted usable list, feed and connected composer. Measure from navigation start using the Performance timeline. Report median and worst. Each run must be under 1,000ms. Verify zero Scene or Three requests. |
| CPU off/on | In the same foreground browser, record three 30s Performance traces per mode with Scene off and on. Repeat the same idle period and the same scripted dispatch workload for each mode. Report median main-thread busy time divided by elapsed time as a percentage, plus the on/off difference in percentage points. Compare browser task-manager CPU alongside it. Keep Office closed. Require zero recurring animation callbacks at rest, no scene work when off and ≤30 renders/s during dispatch. Repeat hidden and verify rendering stops. |
| Long feed | Replay 1,000 messages including a long streamed reply. Scroll back and return. Inspect DOM counts and Performance traces for ≤300 message nodes, 100-item requests, stable reading position, batched writes and no continuous requestAnimationFrame loop. |

## Task list

Each numbered row is one commit. Run rows in order within each phase. Only rows marked A and B at the same number may run in parallel. Finish both before continuing. Paths below use `S` for `crewtop/web/static`. Test files in each row are part of its write set.

### Compatibility checks for every commit

- **Auth** preserves loopback binding, exact Host and optional Origin checks, constant-time token comparison on `GET /?t=…`, HttpOnly SameSite=Strict `crewtop_auth`, and cookie checks on static assets, API and WebSocket. Keep 401 and 403 behaviour.
- **API** preserves methods, payloads and routes for meta, agents, feed, send, stop, delete, usage, quota, stats, manager/settings/compact, workspace/changes/diff, uploads, fs and skills. Keep `/ws` events, bridge sync, stopped filtering and unpaginated feed compatibility. New fields and routes are additive.
- **DOM** preserves existing JS-bound IDs, including `agent-list`, `chat-feed`, `composer-input`, `jump-latest-btn` and `office-panel`. The explicit HTML assertions in `tests/test_web.py` require literal `src="office.js"`, `href="office.css"` and `id="office-canvas"`. Both assets return 200. JS contains `office-canvas`, CSS contains `pixelated` and API agent colours start with `#`.
- **Static** preserves `tests/test_performance.py` checks for `/app.js` gzip, identity at gzip;q=0, Vary, ETag, Last-Modified, empty conditional 304s and bodyless HEAD. Run existing web and performance suites alongside each row's additions.

### Phase 1 commits

| Part | Files touched | Add tests for | Preserve |
|---|---|---|---|
| 1A · Theme and type | S/app.css, tests/test_web_theme.py | All contrast pairs, focus styles, reduced motion and type scale | DOM, Static |
| 1B · Permission decisions | crewtop/web/server.py, tests/test_web_permissions.py | Both hubs, safe mode step, denial, stale IDs, duplicate actions, bad cookie and origin | Auth, API |
| 2 · Shell and navigation | S/index.html, S/logo.svg, S/app.css, S/app.js, tests/test_web_layout.py | Header metrics, logo serving, keyboard tabs, 320/767/768px widths, touch sizes and composer clearance | DOM, Static, Auth |
| 3 · Agent states and decisions | S/app.js, S/app.css, tests/test_web_states.py | Stable hues, waiting order, mirrored actions, shortcut guards, error text, reconnect, drafts and polite announcements | DOM, API, Auth |
| 4 · Feed window | S/app.js, S/app.css, tests/test_web_feed.py | 80/81px boundary, distinct counts, 100-item cursors, eviction, anchoring, tool disclosure and hostile Markdown as inert text | DOM, API, Static |
| 5 · Panel budget | S/app.js, tests/test_web_budget.py | Ready mark, cold-load timing, node cap and idle frame instrumentation | Static, DOM, Auth |

### Phase 2 commits

| Part | Files touched | Add tests for | Preserve |
|---|---|---|---|
| 1A · Package Three | S/vendor/three.module.min.js, S/vendor/LICENSE.txt, pyproject.toml, tests/test_web_vendor.py | Wheel includes nested assets, authenticated module delivery and no unresolved imports | Auth, Static |
| 1B · Scene renderer | S/scene.js, tests/test_web_scene.py | Stubbed renderer, ring layout, packet lifetime, frame and pixel caps, hidden/idle pause, teardown and SVG fallback | DOM, API |
| 2 · Integrate toggle and measure | S/index.html, S/app.js, S/app.css, tests/test_web_scene_integration.py | Real dynamic import, no off-state downloads, mobile tabs, dispatch events, module failure, CPU comparison and full operation with Scene off | Auth, API, DOM, Static |

Use browser-driven checks for interaction and rendering. Run the renderer against the packaged module after both parallel parts land. Keep hardware-dependent timing reports separate from deterministic unit assertions.
