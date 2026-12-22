# Web Panel Performance Measurements

Measured against `crewtop.exe --web --demo --no-open --port 8017` (isolated `USERPROFILE`) using Playwright + Microsoft Edge (`channel: 'msedge'`, `headless: true`).

## Environment
- Browser: Microsoft Edge (headless: `true`)
- WebGL renderer: `ANGLE (NVIDIA, NVIDIA GeForce RTX 4060 Laptop GPU (0x000028A0) Direct3D11 vs_5_0 ps_5_0, D3D11)` (GPU-accelerated)

## Cold-Load Time (5 runs, `load` + `#agent-list` visible)
- Runs (ms): `404, 408, 432, 531, 776`
- Median: `432 ms`

## Browser CPU Over 20s (% of 1 core, summed `msedge` processes)
- Scene closed: `0.5%`
- Scene open (all idle): `0.8%`
- Scene open (tab hidden): `1.6%`
- Scene open (agent working): not measured (fresh `--demo` starts with no active working agent)
