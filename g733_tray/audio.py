"""Audio output devices (PulseAudio/PipeWire via pactl): list them and set the default."""
import json
import logging
import subprocess

from PyQt6.QtCore import QProcess, QTimer

log = logging.getLogger("g733.audio")
TIMEOUT_MS = 5000


def parse_sinks(output):
    """Parses `pactl -f json list sinks`. Result: list of (name, description)."""
    try:
        return [(s["name"], s.get("description") or s["name"]) for s in json.loads(output)]
    except (ValueError, TypeError, KeyError):
        return []


def list_sinks():
    try:
        out = subprocess.run(["pactl", "-f", "json", "list", "sinks"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    return parse_sinks(out)


def set_default_sink(name, parent=None):
    """Makes `name` the default output; runs in the background, failures only end up in the log."""
    proc = QProcess(parent)

    def done(code, _status):
        if code:
            error = bytes(proc.readAllStandardError()).decode(errors="replace").strip()
            log.warning("Switching audio output to %s failed: %s", name, error)
        proc.deleteLater()

    def failed(error):
        if error == QProcess.ProcessError.FailedToStart:
            log.warning("Switching audio output failed: pactl not found")
            proc.deleteLater()

    proc.finished.connect(done)
    proc.errorOccurred.connect(failed)
    timeout = QTimer(proc)  # child of the process: gone together with it
    timeout.setSingleShot(True)
    timeout.timeout.connect(proc.kill)
    timeout.start(TIMEOUT_MS)
    log.info("Audio output -> %s", name)
    proc.start("pactl", ["set-default-sink", name])
