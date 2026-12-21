# Freefall Assessment

**Status of Freefall work: not started.**

This document records the owner's binding decisions (21 December 2026), compares Skydive and Freefall against Maxse's privacy and platform guarantees, and outlines a four-phase assessment plan without copying, importing, or vendoring any Freefall code.

## Decisions D1 to D3

- **D1.** The base is GitHub `main` at `eff34bb` (`Release 0.2.0`). Nothing from any other copy is merged in.
- **D2.** Screen frames and voice audio may only go to local model servers: an Ollama server on a loopback address, or an OpenAI-compatible server bound to `127.0.0.1` or `::1`. No cloud provider receives screen frames. The `0.2.1` pass only records D2; it implements nothing for it.
- **D3.** This pass is assessment-only for the Freefall work. Do not copy, import, or vendor any Freefall code.

## What Skydive is

- Announced **14 December 2026** for macOS; Windows support added **18 December 2026**.
- Operates via continuous screen and voice streaming.
- Pressing **Escape twice** stops execution; moving the mouse takes control back.
- OpenAI does not save screen images or audio, but keeps transcripts and action records when a safety check flags something.

## What Freefall is

- Licensed under **MIT**, version **v0.3.0**.
- Roughly **30,000 lines of Python** and **38,000 lines of Swift**, with **226 test files**.
- macOS-primary with **Windows and Linux in preview**.

## Blocker table

| Area | Gap / Blocker vs. Maxse 0.2.x | Constraint / Decision |
| --- | --- | --- |
| Disk writes | Maxse writes zero user data, logs, configs, or caches to disk (only installers and opt-in login items write outside install folders). Any frame buffer, audio buffer, or transcript cache must stay strictly in RAM. | Non-negotiable rule in [AGENTS.md](../AGENTS.md) and [PRIVACY.md](../PRIVACY.md). |
| Privacy | Continuous screen/voice streaming increases accidental capture of secrets and third-party transcript retention when flagged. | Must remain opt-in, RAM-only, and never sent to cloud endpoints (D2). |
| Platform | Freefall relies heavily on ~38k lines of Swift with Windows/Linux in preview, whereas Maxse targets macOS and native Windows 11 equally in pure Python. | Maintain native parity without requiring Swift toolchains on Windows. |
| Vision | Continuous screen capture triggers macOS Screen Recording permissions and cannot see elevated UAC windows on Windows without elevation. | Screenshots are not implemented in `0.2.x`; any future vision loop needs explicit framing and kill switches. |
| Dependencies | Large multimodal audio/vision stacks add heavy transitive native dependencies and increase supply-chain surface. | Keep core `pyproject.toml` minimal; gate optional capabilities behind extras and `pip-audit`. |
| License | Freefall is MIT; compatible with Apache-2.0 attribution if studied, but no source may be copied or vendored. | Decision D3: zero Freefall code copied, imported, or vendored. |
| Cloud models | Cloud model APIs (`anthropic`, remote `openai-compatible`) cannot receive screen frames or voice audio under Maxse's privacy rules. | Decision D2: screen frames and voice audio may only go to loopback Ollama or `127.0.0.1` / `::1` OpenAI-compatible servers. |

## Four-phase plan (not started)

1. **Phase 1 — Loopback vision/audio policy gate (not started):** Enforce D2 in settings and provider routing so screen frames and voice audio are rejected unless the active provider is Ollama on loopback or an OpenAI-compatible endpoint bound to `127.0.0.1` or `::1`.
2. **Phase 2 — Opt-in ephemeral frame capture (not started):** Design RAM-only, user-triggered or tightly scoped screen capture with explicit Screen Recording documentation, sensitive-window warnings, and immediate memory zeroing/discarding after the turn.
3. **Phase 3 — Local voice & hardware interrupt loop (not started):** Add local-only voice streaming and double-Escape / mouse-takeover kill-switch controls wired into `CancelToken`.
4. **Phase 4 — Cross-platform parity & privacy verification (not started):** Implement native Windows 11 and macOS backends, extend `tests/privacy/test_no_user_data_on_disk.py` to cover frame/audio turns, and verify all CI gates.
