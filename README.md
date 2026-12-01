# Jarvis — Offline-First Windows Voice Assistant

A beginner-friendly, 100% free, offline-first voice assistant for Windows 10/11 built incrementally in stages.

## Current Stage: Stage 1
- Project config (`config.json`) & rotating logger (`data/jarvis.log`)
- Windows microphone check & ambient noise calibration (`audio/mic.py`)
- Low-CPU offline wake word `"Jarvis"` (`audio/wake_word.py`)
- Offline Vosk speech-to-text with optional free Google fallback (`audio/stt.py`)
- Text-input debug mode (`--text`) to test without a microphone

## Setup (Windows 10/11, Python 3.12+)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Download the free ~40 MB offline Vosk English model (only needed once):
```powershell
python main.py --setup-model
```

## Run Commands
- **Check your microphone:** `python main.py --check-mic`
- **Text debug mode (no mic needed):** `python main.py --text`
- **Voice mode (wake word + STT):** `python main.py`
- **Run Stage 1 tests:** `python -m unittest discover -s tests`

## Windows Microphone Troubleshooting
1. **No audio / RMS stays near 0 in `--check-mic`:**
   Open **Windows Settings -> Privacy & security -> Microphone** and ensure *Microphone access* and *Let desktop apps access your microphone* are **On**.
2. **Wrong mic selected (e.g., webcam mic instead of headset):**
   Run `python main.py --check-mic`, find your headset index (for example `2`), and set `"mic_device": 2` in `config.json`.
3. **Why `sounddevice` instead of `PyAudio`?**
   `PyAudio` frequently fails to compile on Windows without Visual C++ Build Tools. `sounddevice` ships its own PortAudio binary wheel and works out of the box.
4. **Too sensitive / picks up fan noise:**
   Increase `"mic_sensitivity"` (for example `2.2`) or `"min_speech_rms"` (for example `350`) in `config.json`.
