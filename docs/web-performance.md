# Web Panel Performance Measurements

Measured against `crewtop.exe --web --demo --no-open --port 8017` (isolated `USERPROFILE`) using Playwright + Microsoft Edge (`channel: 'msedge'`, `headless: true`).

## Environment
- Browser: Microsoft Edge (headless: `true`)

## Cold-Load Time (5 runs, `load` + `#agent-list` visible)
- Runs (ms): `404, 408, 432, 531, 776`
- Median: `432 ms`

## Agent Office (headless Chrome on a 2-core Linux VM, no GPU, 1440x900, 8 s, 8 agents)
- Main thread busy, office closed: `0.1%`
- Main thread busy, office open: `14.3%`

The cold-load runs above were measured while the 3D Scene still existed; it was never loaded at startup.
