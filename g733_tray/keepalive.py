"""Keeps the headset awake: it powers itself off after ~10 min without audio.

Every CHECK_INTERVAL_S the actual signal level of the headset sink is measured (`parec` on its monitor): an open but
silent stream (e.g. a call nobody speaks in) does not count as audio. If there was no signal for idle_min minutes,
a short, practically inaudible tone is played.
"""
import array
import logging
import math
import os
import subprocess
import struct
import tempfile
import time
import wave
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QTimer

log = logging.getLogger("g733.keepalive")

CHECK_INTERVAL_S = 30
DEFAULT_IDLE_MIN = 7     # must stay below the ~10 min after which the headset switches itself off
SAMPLE_MS = 600          # length of the level measurement
PEAK_THRESHOLD = 40      # of 32767; anything above is real audio
TIMEOUT_MS = 5000
TONE_HZ = 19000          # at the edge of human hearing; in a first test the G733 did not count it as activity
SINK_HINTS = ("g733",)    # lower-case parts of the sink name; the device name from the config is added


def find_headset_sink(output, hints=SINK_HINTS):
    """Parses `pactl list sinks short`. Result: (sink name, state) of the headset or None."""
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[1].startswith("alsa_output") and any(h in parts[1].lower() for h in hints):
            return parts[1], parts[-1].strip()
    return None


def make_tone(path, freq=TONE_HZ, seconds=2.0, volume=0.2, rate=48000):
    """Writes a short, practically inaudible sine tone with fade in/out (no clicks)."""
    count = int(rate * seconds)
    fade = int(rate * 0.2)
    frames = bytearray()
    for i in range(count):
        gain = min(1.0, i / fade, (count - i) / fade)
        sample = int(32767 * volume * gain * math.sin(2 * math.pi * freq * i / rate))
        frames += struct.pack("<hh", sample, sample)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(bytes(frames))


def play_test(freq, volume_percent, seconds, hints=SINK_HINTS):
    """Plays the tone once with the given values (settings dialog). False if no headset sink was found."""
    try:
        out = subprocess.run(["pactl", "list", "sinks", "short"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    sink = find_headset_sink(out, tuple(h.lower() for h in hints))
    if sink is None:
        return False
    path = Path(tempfile.gettempdir()) / f"g733-tray-test-{os.getuid()}.wav"
    make_tone(path, freq, seconds, volume_percent / 100)
    subprocess.Popen(["paplay", f"--device={sink[0]}", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


class KeepAlive(QObject):
    def __init__(self, idle_min=DEFAULT_IDLE_MIN, hints=SINK_HINTS, parent=None):
        super().__init__(parent)
        self.idle_min = idle_min
        self.tone_hz, self.tone_volume, self.tone_seconds = TONE_HZ, 20, 2  # volume in percent
        self.hints = tuple(h.lower() for h in hints)
        self._busy = False
        self._last_audio = time.monotonic()
        self._tone = None
        self._tone_made = None
        self._timer = QTimer(self)
        self._timer.setInterval(CHECK_INTERVAL_S * 1000)
        self._timer.timeout.connect(self.check)

    def start(self):
        if not self._timer.isActive():
            log.info("Keep awake on: tone after %d min of silence", self.idle_min)
        self._last_audio = time.monotonic()  # the idle period starts now
        self._timer.start()

    def stop(self):
        if self._timer.isActive():
            log.info("Keep awake off")
        self._timer.stop()

    def check(self):
        if self._busy:
            return
        self._busy = True
        proc = QProcess(self)
        proc.finished.connect(lambda *_: self._checked(proc))
        proc.errorOccurred.connect(lambda *_: self._checked(proc))
        QTimer.singleShot(TIMEOUT_MS, proc.kill)
        proc.start("pactl", ["list", "sinks", "short"])

    def _checked(self, proc):
        if not self._busy:
            return
        self._busy = False
        output = bytes(proc.readAllStandardOutput()).decode(errors="replace")
        proc.deleteLater()
        sink = find_headset_sink(output, self.hints)
        if sink is None:
            log.debug("Keep awake: no headset sink found")
            return  # no sink (PulseAudio/PipeWire missing, or headset not an audio device)
        self._measure(sink[0])

    def _measure(self, sink):
        """Records the sink's monitor briefly and looks at the peak level."""
        proc = QProcess(self)
        proc.finished.connect(lambda *_: self._measured(proc, sink))
        proc.errorOccurred.connect(lambda *_: self._measured(proc, sink))
        QTimer.singleShot(SAMPLE_MS, proc.terminate)
        QTimer.singleShot(TIMEOUT_MS, proc.kill)
        self._busy = True
        proc.start("parec", ["-d", f"{sink}.monitor", "--raw", "--format=s16le", "--channels=1", "--rate=8000",
                             "--latency-msec=50"])

    def _measured(self, proc, sink):
        if not self._busy:
            return
        self._busy = False
        samples = array.array("h")
        data = bytes(proc.readAllStandardOutput())
        samples.frombytes(data[: len(data) // 2 * 2])
        proc.deleteLater()
        peak = max((abs(x) for x in samples), default=0)
        now = time.monotonic()
        log.debug("Keep awake: peak %d, silent for %d s", peak, now - self._last_audio)
        if peak > PEAK_THRESHOLD:
            self._last_audio = now
        elif now - self._last_audio >= self.idle_min * 60:
            self._play(sink)
            self._last_audio = now

    def _play(self, sink):
        if self._tone is None:
            self._tone = Path(tempfile.gettempdir()) / f"g733-tray-keepalive-{id(self)}.wav"
        if self._tone_made != (self.tone_hz, self.tone_volume, self.tone_seconds):  # regenerate after a change
            make_tone(self._tone, self.tone_hz, self.tone_seconds, self.tone_volume / 100)
            self._tone_made = (self.tone_hz, self.tone_volume, self.tone_seconds)
        log.info("Headset idle, playing keep-alive tone on %s", sink)
        proc = QProcess(self)
        proc.finished.connect(proc.deleteLater)
        proc.errorOccurred.connect(lambda *_: log.warning("paplay failed"))
        proc.start("paplay", [f"--device={sink}", str(self._tone)])
