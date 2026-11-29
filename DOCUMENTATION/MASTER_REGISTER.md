# Master Register — Tasks, Fixes, Platform Work

Living backlog for the whole platform. Add rows as we discover work; do not try to fill every area up front.

**Last updated:** 2026-11-29 (REG-020 Done)

---

## How to use

1. Add a new row with the next free `ID` (`REG-XXX`).
2. Set **Area** to the system part (or `Platform` if cross-cutting).
3. Keep **Title** short; put detail in **Notes**.
4. Update **Status** when work starts or finishes; leave **Closed** date when done.
5. Prefer many small rows over one mega-item.

### Status
| Value | Meaning |
|-------|---------|
| `Backlog` | Known, not started |
| `Ready` | Clear enough to pick up |
| `Doing` | In progress |
| `Blocked` | Waiting on something |
| `Done` | Finished |
| `Won't` | Explicitly dropped |

### Priority
`P0` critical · `P1` high · `P2` medium · `P3` low / someday

### Type
`Fix` · `Feature` · `Debt` · `Docs` · `Security` · `UX` · `Infra`

### Area (examples — add more as needed)
`Platform` · `Startup` · `Chat` · `Ollama` · `Tools/MCP` · `Voice` · `Personality` · `Memory` · `UI` · `Config` · `Threading` · `Packaging` · `Security` · `Docs`

---

## Register

| ID | Type | Priority | Area | Status | Title | Notes | Opened | Closed |
|----|------|----------|------|--------|-------|-------|--------|--------|
| REG-001 | Fix | P1 | UI | Done | Error dialogs could not be dismissed | Simple `ErrorDialog` only had Copy (ActionRole), no OK. Fixed OK/Esc + close hint. | 2026-11-28 | 2026-11-28 |
| REG-002 | Security | P1 | Personality | Done | Purge unprofessional relationship personalities from git history | Removed flirty/girlfriend/seductress/boyfriend blobs via filter-repo + force-push. Kept `friendly.json`. GitHub PR refs may still hold old SHAs until GC/support purge. | 2026-11-28 | 2026-11-28 |
| REG-003 | Feature | P1 | Tools/MCP | Done | Filesystem list/search/read tools for Ollama context | Native tool calling (not full MCP). Sandboxed roots; enabled by default in `filesystem_tools` config. | 2026-11-28 | 2026-11-28 |
| REG-004 | Feature | P2 | Tools/MCP | Backlog | Full MCP host (stdio/HTTP servers) | Build on tool loop; start was filesystem-only by design. | 2026-11-28 | |
| REG-005 | UX | P2 | Tools/MCP | Backlog | Show tool use in chat UI | Progress emits exist; user-visible “reading X…” / tool result cards not wired. In-chat allow/deny banner for out-of-root paths is done. | 2026-11-28 | |
| REG-012 | Feature | P1 | Tools/MCP | Done | In-chat prompt to allow out-of-root tool paths | Banner (not chat bubble): Allow once / Allow folder / Deny. Folder persists to `filesystem_tools.allowed_roots`. Fixed UI freeze: permission wait pumps Qt events when streaming runs on UI thread. | 2026-11-28 | 2026-11-28 |
| REG-013 | Debt | P1 | Threading | Done | Run chat streaming on worker thread, not UI thread | Idle pool threads now `start()`; start slots are `@Slot` and invoked via `QMetaObject.invokeMethod(QueuedConnection)`. Permission wait uses Event on worker again. | 2026-11-28 | 2026-11-28 |
| REG-014 | Fix | P1 | Chat | Done | Doubled / fragged assistant text on later turns | Pooled worker `chunk_received` re-connected each send without disconnect → N handlers. `_reconnect` replaces prior links. | 2026-11-28 | 2026-11-28 |
| REG-015 | UX | P1 | Chat | Done | Render assistant output as real Markdown | Bubble path skipped formatter; now Markdown→HTML via `markdown` + QTextBrowser, fenced code via Pygments. | 2026-11-28 | 2026-11-28 |
| REG-006 | Config | P2 | Tools/MCP | Backlog | Settings UI for filesystem tools | Toggle, allowed roots, max rounds — config-only today. | 2026-11-28 | |
| REG-007 | Feature | P2 | Personality | Backlog | Implement personality export | Code TODO in `personality_tab.py`. | 2026-11-28 | |
| REG-008 | Feature | P3 | Voice | Backlog | Voice speed control in settings | TODO noted in `voice_settings_dialog.py`. | 2026-11-28 | |
| REG-009 | UX | P2 | Ollama | Backlog | Guide / warn when model lacks tool support | Tiny defaults (e.g. `qwen3:0.6b`) may ignore tools; need capability check or hint. Deeper investigation (REG-016) still depends on a tools-capable model. | 2026-11-28 | |
| REG-016 | Feature | P1 | Tools/MCP | Done | Deeper filesystem investigation (evidence before answer) | Evidence-first tools hint; max_rounds 16; soft nudge if finishing after list/search without read_file; sharper tool schemas; investigating progress text. | 2026-11-28 | 2026-11-28 |
| REG-010 | Security | P3 | Personality | Backlog | Confirm GitHub unreachable objects / PR tips purged | After history rewrite; optional Support request if public exposure matters. | 2026-11-28 | |
| REG-011 | Debt | P1 | Startup | Doing | Lazy / on-demand load non-essential startup work | Slice 1 done: VoiceService deferred; SemanticSearch deferred; Model/Personality/Memory tabs lazy; EQ widgets lazy; non-chat thread pools deferred. Still open: lighter personality profile load, dep-check ML imports, crash-timer timing. | 2026-11-28 | |
| REG-017 | UX | P1 | Voice | Done | Throbber when switching to voice mode (lazy init) | Centered LoadingWave overlay on chat viewport; VoiceService warmed on background thread so dots keep animating; adopt QObjects to UI thread after warmup; hide on Ready/Error; lock mode combo while loading. | 2026-11-29 | 2026-11-29 |
| REG-018 | Feature | P1 | Voice | Done | Wire ui.visualizers into voice-mode EQ host | Fixed scroll-area swap; layered waveform stacks (net/gradient/blue); dispatch set_eq_bars / set_eq_sections / set_band_radii by mode. | 2026-11-29 | 2026-11-29 |
| REG-019 | Feature | P1 | Voice | Done | OpenVoice V1 optional TTS with emotion styles | Local MIT OpenVoice backend; emotion dropdown incl. dynamic (per-sentence VADER+cues); Coqui remains default; checkpoints auto-download on first speak. | 2026-11-29 | 2026-11-29 |
| REG-020 | Fix | P1 | Voice | Done | Speech detection silence / settings bugs | Fixed silence cancel by ambient noise (speech threshold < silence floor); apply settings to RecordingService; emit recording_stopped on auto-stop; add recording timeout. | 2026-11-29 | 2026-11-29 |

---

## Scratch / park here

Quick notes before they become rows:

- 
- 
- 

---

## Changelog

| Date | Change |
|------|--------|
| 2026-11-28 | Created register; seeded from recent work (error dialog, history purge, filesystem tools) and known code TODOs. |
| 2026-11-28 | Added REG-011 — startup lazy / on-demand loading for faster launch. |
| 2026-11-28 | REG-011 slice 1: deferred voice, semantic search, secondary tabs, EQ, audio/voice/monitoring pools. |
| 2026-11-28 | REG-012: in-chat tool permission banner for paths outside allowed roots. |
| 2026-11-28 | REG-013: chat/audio/voice/monitoring starts queued onto real worker QThreads. |
| 2026-11-28 | REG-014: fix fragged/doubled streaming text from duplicate signal connections. |
| 2026-11-28 | REG-015: assistant bubbles render real Markdown (headers/lists/code). |
| 2026-11-28 | REG-016: deeper filesystem investigation — evidence-first loop + soft read nudge. |
| 2026-11-29 | REG-017: voice-mode switch shows loading throbber during lazy VoiceService init. |
| 2026-11-29 | REG-018: voice-mode EQ uses ui.visualizers widgets + waveform stacks. |
| 2026-11-29 | REG-019: OpenVoice V1 optional TTS backend with emotion/style control. |
| 2026-11-29 | REG-020: fix voice speech-detection silence logic + wire recording settings. |
