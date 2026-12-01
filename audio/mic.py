"""Microphone input utilities for Windows 10/11.

Uses sounddevice (which ships its own PortAudio binary on Windows, avoiding
PyAudio C++ compilation problems) and handles sample-rate fallback if a laptop
microphone refuses 16000 Hz natively.
"""

from __future__ import annotations

import logging
import math
import queue
import statistics
import time
from array import array
from dataclasses import dataclass
from typing import Any

from core.config import JarvisConfig

# 100 ms per chunk at 16 kHz gives fast wake-word latency with very low overhead.
DEFAULT_CHUNK_MS = 100


@dataclass
class InputDeviceInfo:
    """Metadata for an available Windows audio input device."""

    index: int
    name: str
    max_input_channels: int
    default_samplerate: int
    is_default: bool


def compute_rms(pcm_bytes: bytes) -> float:
    """Compute root-mean-square loudness of 16-bit signed mono PCM audio."""
    if len(pcm_bytes) < 2:
        return 0.0
    samples = array("h")
    samples.frombytes(pcm_bytes)
    if not samples:
        return 0.0
    mean_square = sum(sample * sample for sample in samples) / len(samples)
    return math.sqrt(mean_square)


def downsample_pcm(pcm_bytes: bytes, src_rate: int, dst_rate: int = 16000) -> bytes:
    """Resample 16-bit mono PCM audio to dst_rate using linear interpolation."""
    if src_rate == dst_rate or len(pcm_bytes) < 2:
        return pcm_bytes

    src = array("h")
    src.frombytes(pcm_bytes)
    n = len(src)
    if n < 2:
        return pcm_bytes

    out_len = max(1, int(n * dst_rate / src_rate))
    step = src_rate / dst_rate
    dst = array("h")

    for i in range(out_len):
        pos = i * step
        idx = int(pos)
        if idx >= n - 1:
            dst.append(src[-1])
        else:
            frac = pos - idx
            value = src[idx] + frac * (src[idx + 1] - src[idx])
            dst.append(max(-32768, min(32767, int(round(value)))))

    return dst.tobytes()


def _import_sounddevice() -> Any:
    try:
        import sounddevice as sd
        return sd
    except ImportError as exc:
        raise ImportError(
            "The 'sounddevice' package is not installed. Run: pip install -r requirements.txt"
        ) from exc


def list_input_devices() -> list[InputDeviceInfo]:
    """Return all available audio input (microphone) devices."""
    sd = _import_sounddevice()
    devices = sd.query_devices()
    # sounddevice.default.device is an _InputOutputPair (indexable, not a list/tuple).
    raw_default = sd.default.device
    try:
        default_in = raw_default[0]
    except (TypeError, IndexError):
        default_in = raw_default

    result: list[InputDeviceInfo] = []
    for idx, dev in enumerate(devices):
        if int(dev.get("max_input_channels", 0)) > 0:
            result.append(
                InputDeviceInfo(
                    index=idx,
                    name=str(dev.get("name", f"Device {idx}")),
                    max_input_channels=int(dev["max_input_channels"]),
                    default_samplerate=int(round(float(dev.get("default_samplerate", 16000)))),
                    is_default=(idx == default_in),
                )
            )
    return result


class MicrophoneStream:
    """Context manager streaming 16 kHz mono int16 PCM chunks from a microphone."""

    def __init__(
        self,
        device: int | str | None = None,
        target_rate: int = 16000,
        chunk_ms: int = DEFAULT_CHUNK_MS,
        logger: logging.Logger | None = None,
    ) -> None:
        self.device = device
        self.target_rate = target_rate
        self.chunk_ms = chunk_ms
        self.logger = logger

        self.native_rate = target_rate
        self._queue: queue.Queue[bytes] = queue.Queue(maxsize=120)
        self._stream: Any = None
        self._sd: Any = None

    def _resolve_device_rate(self) -> int | None:
        try:
            dev_info = self._sd.query_devices(self.device, kind="input")
            return int(round(float(dev_info.get("default_samplerate", 44100))))
        except Exception:
            return None

    def _callback(self, indata: Any, frames: int, time_info: Any, status: Any) -> None:
        # Never do heavy work inside the audio callback; just copy bytes to the queue.
        if status and self.logger:
            self.logger.debug("Audio input status: %s", status)
        chunk = bytes(indata)
        try:
            self._queue.put_nowait(chunk)
        except queue.Full:
            # Drop oldest chunk if consumer fell behind so audio stays live.
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(chunk)
            except (queue.Empty, queue.Full):
                pass

    def start(self) -> None:
        """Open the microphone input stream, falling back to native rate if needed."""
        self._sd = _import_sounddevice()
        candidates = [self.target_rate, self._resolve_device_rate(), 48000, 44100]
        rates_to_try = list(dict.fromkeys(r for r in candidates if r))

        last_error: Exception | None = None
        for rate in rates_to_try:
            blocksize = max(160, int(rate * self.chunk_ms / 1000))
            try:
                self._stream = self._sd.RawInputStream(
                    samplerate=rate,
                    blocksize=blocksize,
                    device=self.device,
                    channels=1,
                    dtype="int16",
                    callback=self._callback,
                )
                self._stream.start()
                self.native_rate = rate
                if rate != self.target_rate and self.logger:
                    self.logger.info(
                        "Mic opened at %d Hz and will resample to %d Hz.",
                        rate,
                        self.target_rate,
                    )
                return
            except Exception as exc:
                last_error = exc
                if self._stream is not None:
                    self._stream.close()
                    self._stream = None

        raise RuntimeError(
            f"Unable to open microphone (device={self.device!r}): {last_error}"
        )

    def stop(self) -> None:
        """Stop and close the microphone stream."""
        if self._stream is not None:
            try:
                self._stream.stop()
            finally:
                self._stream.close()
                self._stream = None
        self.drain()

    def __enter__(self) -> MicrophoneStream:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()

    def read_chunk(self, timeout: float = 0.5) -> bytes | None:
        """Read one audio chunk (resampled to target_rate if needed)."""
        try:
            raw = self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

        if self.native_rate != self.target_rate:
            return downsample_pcm(raw, self.native_rate, self.target_rate)
        return raw

    def drain(self) -> None:
        """Discard any buffered audio chunks (for example right after a beep)."""
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break


def calibrate_ambient_noise(
    mic: MicrophoneStream,
    duration_sec: float = 0.8,
    sensitivity: float = 1.6,
    min_rms: int = 45,
) -> float:
    """Measure room noise at startup and return a speech detection RMS threshold."""
    chunks_needed = max(3, int(duration_sec * 1000 / mic.chunk_ms))
    rms_values: list[float] = []

    for _ in range(chunks_needed):
        chunk = mic.read_chunk(timeout=0.5)
        if chunk:
            rms_values.append(compute_rms(chunk))

    if not rms_values:
        return float(min_rms)

    # Median ignores a brief bump or click during startup calibration.
    noise_floor = statistics.median(rms_values)
    # Keep threshold sensible even in noisy rooms or quiet headset mics.
    return max(float(min_rms), min(600.0, noise_floor * sensitivity))


def run_mic_check(config: JarvisConfig) -> int:
    """Interactive Windows mic test: lists devices and measures live mic levels."""
    print("=== Jarvis Microphone Check ===")
    try:
        devices = list_input_devices()
    except Exception as exc:
        print(f"FAIL: Could not query audio devices: {exc}")
        return 1

    if not devices:
        print("No input microphones found!")
        print("Check Windows Settings -> Privacy & security -> Microphone.")
        return 1

    print("\nAvailable input devices:")
    for dev in devices:
        tag = " [DEFAULT]" if dev.is_default else ""
        print(
            f"  [{dev.index}] {dev.name} "
            f"(channels={dev.max_input_channels}, rate={dev.default_samplerate} Hz){tag}"
        )

    print(f"\nTesting configured mic_device={config.mic_device!r}...")
    try:
        with MicrophoneStream(
            device=config.mic_device,
            target_rate=config.sample_rate,
        ) as mic:
            print(f"Stream opened cleanly (native rate: {mic.native_rate} Hz).")
            print("Speak normally for 2.5 seconds to test audio levels...\n")

            samples_rms: list[float] = []
            end_time = time.monotonic() + 2.5
            while time.monotonic() < end_time:
                chunk = mic.read_chunk(timeout=0.4)
                if not chunk:
                    continue
                rms = compute_rms(chunk)
                samples_rms.append(rms)
                bars = min(30, int(rms / 120))
                print(f"\rLevel: [{'#' * bars}{'-' * (30 - bars)}] RMS={int(rms):4d}", end="", flush=True)

            print("\n")
            if not samples_rms:
                print("FAIL: No audio chunks received from microphone.")
                return 1

            peak = max(samples_rms)
            avg = sum(samples_rms) / len(samples_rms)
            print(f"Average RMS: {avg:.0f} | Peak RMS: {peak:.0f}")

            if peak < 40:
                print(
                    "WARNING: Signal is near zero. Check that your mic is not "
                    "hardware-muted and Windows Microphone access is enabled."
                )
                return 1

            print("PASS: Microphone is working properly.")
            return 0
    except Exception as exc:
        print(f"FAIL: Could not read from microphone: {exc}")
        print("Tip: Set 'mic_device' in config.json to one of the device numbers above.")
        return 1
