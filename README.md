# J.A.R.V.I.S. — Offline-First Windows Voice Assistant & Futuristic HUD

A 100% free, offline-first personal assistant for Windows 10/11 with a futuristic tactical HUD (`index.html`), low-CPU `"Jarvis"` wake word (`vosk`), offline speech-to-text, natural-language intent matching, Windows SAPI voice replies, and modular desktop actions.

**Live Web HUD (GitHub Pages):** [https://aaaaasadi.github.io/jarvis-assistant/](https://aaaaasadi.github.io/jarvis-assistant/)

## Architecture
`Wake word ("Jarvis")` -> `Speech-to-Text (Vosk + optional Google fallback)` -> `Brain (natural rules + fuzzy + optional Ollama)` -> `Action Executor (whitelisted commands)` -> `Voice Reply + Futuristic HUD`

- `index.html`, `web/styles.css`, `web/app.js` — Futuristic J.A.R.V.I.S. Web HUD (works standalone in browser AND connects to local Windows Bridge).
- `core/` — Config loader (`config.json`), UTF-8 logger (`data/jarvis.log`), decorator command registry, safe dispatcher, state machine.
- `audio/` — Windows mic capture & resampling (`sounddevice`), `"Jarvis"` wake word (`vosk`), offline STT + optional Google fallback, offline TTS (`pyttsx3` + Windows SAPI fallback).
- `brain/` — Natural filler stripping, number/duration parsing, fuzzy matching (`rapidfuzz`), optional local Ollama JSON classifier (`llm_enabled: false` by default).
- `actions/` — `apps.py`, `web.py`, `system.py`, `input.py`, `files.py`, `info.py`, `productivity.py`.
- `ui/web_hud.py` — Local HTTP bridge (`127.0.0.1:8765`) linking the futuristic HUD to Windows OS controls.

## Setup (Windows 10/11, Python 3.12+)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py --setup-model
```

## Run Commands
- **Futuristic Web HUD + Windows Bridge:** `python main.py --ui` (opens `http://127.0.0.1:8765`)
- **Voice Mode (wake word + TTS + HUD bridge):** `python main.py`
- **Text Debug Mode (no mic needed):** `python main.py --text`
- **Check Windows Microphone:** `python main.py --check-mic`
- **Run Unit Tests:** `python -m unittest discover -s tests -v`

## How to Add a New Command
Add one decorated function to any file in `actions/`:
```python
from core.registry import ActionResult, register_command

@register_command(
    name="say_motto",
    category="Info",
    description="Speak Jarvis motto.",
    triggers=["what is your motto"],
)
def handle_motto(**_kwargs) -> ActionResult:
    return ActionResult("Always online, always ready.")
```

## Windows Notes & Troubleshooting
- **Browser vs Windows Bridge:** Opening the GitHub Pages URL runs safely in Browser Mode (web search, YouTube, Wikipedia, weather, math, timers, notes, to-dos, browser mic/TTS). Start `python main.py --ui` on your laptop to enable full Windows desktop control (apps, volume, brightness, screenshots, files, offline Vosk mic).
- **Bluetooth & Airplane Mode:** Windows blocks unprivileged desktop apps from toggling radios silently, so Jarvis opens the corresponding Windows Settings page directly instead of faking a toggle.
- **No mic audio in `--check-mic`:** Check **Windows Settings -> Privacy & security -> Microphone** and set `"mic_device"` in `config.json` if you want a specific microphone index.
