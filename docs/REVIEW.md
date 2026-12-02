# Engineering review of the inherited setup

This is the review that was done on the original local setup (a `web_app.py` + `web_ui.html` studio, a
`local_tts_client.py` CLI and one Kaggle notebook) **before** it was reworked into GolpoGraph Voice Studio.
It lists what was good, what was wrong, how bad it was, and what changed.

## What was already good

- **Smart architecture for a zero budget.** Run an open model on a free Kaggle GPU, tunnel it out, keep a
  light local UI. No paid service anywhere.
- **Standard library only** on the local side: nothing to `pip install`, easy on Windows.
- **Real audio engineering**: sentence-aware chunking for Bengali (`।`), live PCM streaming to the browser while
  the next chunk is still generating, and a click/trailing-burst remover so chunks join cleanly.
- **A UI that is clearly above average**: dark/light theme, mobile layout, keyboard-reachable controls, reduced
  motion support, per-voice previews, drag-and-drop scripts, zero-shot voice cloning dialog.

## Findings

Severity: **High** = security or data-loss risk, **Medium** = real bug or reliability problem,
**Low** = maintainability / polish.

| # | Severity | Finding | What changed |
|---|----------|---------|--------------|
| 1 | High | **The public tunnel had no authentication.** `maya3.server` has no auth ("add authentication before exposing it", per its own model card) and Cloudflare quick-tunnel URLs are only *random*, not secret. Anyone who saw the URL could burn your GPU quota or register voices. | New `golpograph/auth_proxy.py` (stdlib, token-checked, streams responses, forwards only `/health` and `/v1/*`). The notebook generates a random token (or reads a Kaggle Secret), verifies the proxy rejects unauthenticated calls, and only then opens the tunnel. The studio's *Access token* field now has a purpose. |
| 2 | High | **Studio bound to `0.0.0.0` by default.** Anyone on the same Wi-Fi could use the studio, and its `url` field made it an open HTTP proxy (SSRF) for that network. | Binds to `127.0.0.1` by default; phone access is an explicit `--lan` opt-in with a warning. Upstream URLs must be `http(s)`, no embedded credentials, no link-local (cloud metadata) addresses. |
| 3 | High | **No Host/Origin checks.** A web page open in your browser could POST to `http://localhost:7860` (cross-site request / DNS rebinding) and drive the studio. | Unexpected `Host` headers and foreign `Origin` headers are rejected with 403; responses carry a strict CSP, `nosniff` and `no-referrer`. Covered by tests. |
| 4 | Medium | **Tunnel stdout pipe was never drained** after the URL was read. `cloudflared` keeps logging; once the 64 KB pipe buffer fills it blocks and the tunnel silently freezes mid-session. | Tunnel output goes to a log file. |
| 5 | Medium | **Unbounded memory growth.** Every job, cancel flag and the *entire PCM stream buffer* of each job were kept forever. | Finished jobs are pruned (keep 60), only the 3 newest PCM buffers are retained, preview cache is an LRU. |
| 6 | Medium | **UI polling loop could spin forever.** If the studio server restarted, `/api/jobs/<id>` returned 404 and the loop kept polling a non-existent job. | Non-OK poll responses now raise a clear "server restarted, generate again" error. |
| 7 | Medium | **A job could flip from *cancelled* back to *done*** (race between the cancel request and the worker finishing). | Terminal states are final; the worker re-checks cancellation before writing the file. |
| 8 | Medium | **CLI ignored the access token** (`--api-key` did not exist, `clone_voice` and `--health` never sent it) and `--repetition-penalty` was missing although the web UI used it. | Added `--api-key` / `GOLPOGRAPH_API_KEY`, `--repetition-penalty`, friendly errors instead of tracebacks. |
| 9 | Medium | **Cryptic network errors.** Dead tunnels return an HTML 530 page that was shown as raw text. | `explain_http_error` maps 401 / 502 / 503 / 530 to actions ("re-run the last notebook cell and paste the new URL"). A background heartbeat flags *Connection lost* before you hit Generate. |
| 10 | Medium | **Upstream was unpinned** (`git clone` of `main`, then a blind `str.replace` patch). A silent upstream change would break the notebook or no-op the T4 patch without any message. | Upstream commit is pinned (override with `MAYA_REF = "main"`); the patch step warns loudly if its targets vanish; P100 is detected early. |
| 11 | Medium | **History was lost on every reload**, so finished WAVs on disk were invisible in the UI. | Takes are listed from `outputs/` (with a JSON sidecar holding voice, text preview, timings), playable, downloadable and deletable (two-step confirm). Scripts are autosaved as a draft. |
| 12 | Low | **One 5,000-line HTML file** mixing CSS, JS and markup. | Split into `index.html`, `app.css`, `app.js` served from `/static/` (needed anyway for the CSP). |
| 13 | Low | **Language list was 3 of 12**; preview sentences existed for 3. | All 12 Maya2 languages in both dropdowns; preview sentences for all. |
| 14 | Low | **Emotion chips presented undocumented tags as supported.** Upstream documents only `[laughs] [sighs] [whispers] [sad] [excited]`, and calls them best-effort. | Undocumented chips get a dashed border and an "experimental" tooltip. |
| 15 | Low | **No tests, no CI, no licence, no repo hygiene** (`__pycache__`, generated WAVs and personal scripts sat next to the code). | 36 unit/integration tests (a fake Maya engine makes them GPU-free), GitHub Actions on Linux + Windows, `.gitignore`, MIT licence for the wrapper code. |
| 16 | Low | **Python package layout**: modules imported each other by file name and the CLI duplicated helpers. | `golpograph/` package (`client`, `audio`, `text`, `server`, `auth_proxy`, `mock_engine`) with `python -m golpograph`. |

## Known limits (not fixed, by design)

- **The model is not production-grade at long range.** Maya2's emotion tags are best-effort; always listen to a
  take before using it in a video.
- **Quick tunnels are temporary.** The URL changes every session; use a Kaggle Secret for a fixed token.
- **Kaggle's free GPU is rationed** (weekly quota, session length). Plan renders in batches.
- **`localStorage` keeps the endpoint and token** in your browser profile. Fine on a personal PC, not on a shared one.
- **Pure-Python audio clean-up** is fast enough for narration (seconds for minutes of audio) but would not scale to
  hours; NumPy would be the next step if you ever allow third-party dependencies.
- **Voice cloning ethics.** Only clone voices you have permission to use. Maya2 adds no audio watermark.
