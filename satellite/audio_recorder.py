"""Audio recorder: captures a station's FM audio during its broadcasts.

Collects raw PCM from the AudioTee and, when a broadcast ends, encodes its
part to OGG/Opus in the spool folder and queues it for the aggregator,
which transcribes it. feed() is called from the AudioTee thread, start/stop
from the station's redsea reader thread.

A station can have a traffic announcement and an emergency broadcast at
the same time (TA and PTY Alarm overlap, in either order). They share one
recording: each event owns it from where it started, and stop(event_id)
saves that event's part only, so neither cuts the other's audio short.
"""

import io
import logging
import subprocess
import threading
import time
from pathlib import Path

import event_store

log = logging.getLogger("rds-guard")

# The longest recording; an Opus clip of this length stays well under the
# aggregator's 8 MiB limit
MAX_RECORDING_SEC = 1200


class AudioRecorder:
    """Records one station's audio during its broadcasts."""

    SAMPLE_RATE = 171_000   # Hz (the channelizer's PCM rate)
    SAMPLE_WIDTH = 2        # bytes (signed 16-bit)
    CHANNELS = 1

    MIN_DURATION_SEC = 10   # shorter recordings are discarded

    def __init__(self, spool_dir, max_duration_sec=600, clock=None, background=True):
        self._dir = Path(spool_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._max_duration_sec = min(max_duration_sec, MAX_RECORDING_SEC)
        self._clock = clock or time.time       # tests pass their own
        self._background = background          # tests save synchronously
        self._lock = threading.Lock()
        self._buffer = None
        self._started_at = None                # when the shared buffer began
        self._owners = {}                      # event_id -> (byte offset, start time)

    @property
    def is_recording(self):
        return bool(self._owners)

    def start(self, event_id):
        """Begin recording for an event. A recording already going on (the
        station's other event) goes on; this event owns it from here."""
        with self._lock:
            if event_id in self._owners:
                return
            now = self._clock()
            if not self._owners:
                self._buffer = io.BytesIO()
                self._started_at = now
            else:
                log.info("Recording for event %d shares the station's recording "
                         "with event(s) %s", event_id,
                         ", ".join(str(e) for e in self._owners))
            self._owners[event_id] = (self._buffer.tell(), now)
            log.info("Recording started for event %d", event_id)

    def feed(self, chunk):
        """Append a PCM chunk (AudioTee thread)."""
        with self._lock:
            if not self._owners or self._buffer is None:
                return
            if self._clock() - self._started_at > self._max_duration_sec:
                log.warning("Recording hit max duration (%ds), finalizing",
                            self._max_duration_sec)
                for event_id in list(self._owners):
                    self._finish(event_id, keep=True)
                return
            self._buffer.write(chunk)

    def stop(self, event_id):
        """Stop recording for an event and save its part. True if a
        recording will be saved."""
        with self._lock:
            if event_id not in self._owners:
                return False
            return self._finish(event_id, keep=True)

    def discard(self, event_id):
        """Stop recording for an event that turned out not to be one (too
        short) without saving anything."""
        with self._lock:
            if event_id in self._owners:
                self._finish(event_id, keep=False)

    def _finish(self, event_id, keep):
        """Must hold self._lock."""
        offset, started = self._owners.pop(event_id)
        raw_pcm = b""
        if keep:
            with self._buffer.getbuffer() as view:
                raw_pcm = bytes(view[offset:])
        if not self._owners:
            self._buffer = None
            self._started_at = None
        if not keep:
            log.info("Recording for event %d discarded", event_id)
            return False
        elapsed = self._clock() - started
        if elapsed < self.MIN_DURATION_SEC or not raw_pcm:
            log.info("Recording too short (%.1fs), discarding", elapsed)
            return False
        log.info("Recording stopped for event %d (%.1fs, %d bytes)",
                 event_id, elapsed, len(raw_pcm))
        if self._background:
            threading.Thread(target=self._save, args=(event_id, raw_pcm),
                             daemon=True).start()
        else:
            self._save(event_id, raw_pcm)
        return True

    def _save(self, event_id, raw_pcm):
        try:
            name = f"{event_id}.ogg"
            encode_ogg(raw_pcm, self._dir / name, self.SAMPLE_RATE)
            event_store.update_event_audio(event_id, name)
            log.info("Audio saved for event %d: %s", event_id, name)
        except Exception:
            log.exception("Failed to save audio for event %d", event_id)


def encode_ogg(raw_pcm, output_path, sample_rate):
    """Raw FM multiplex PCM -> speech-band OGG/Opus via ffmpeg."""
    tmp = Path(str(output_path) + ".tmp")
    cmd = [
        "ffmpeg", "-y", "-f", "s16le", "-ar", str(sample_rate), "-ac", "1",
        "-i", "pipe:0",
        # Undo the 50 µs pre-emphasis used in Europe and keep the speech
        # band, dropping hum and the 19 kHz pilot before downsampling
        "-af", "aemphasis=type=50fm:mode=reproduction,highpass=f=80,lowpass=f=7000",
        "-ar", "16000", "-c:a", "libopus", "-b:a", "48k", "-f", "ogg", str(tmp),
    ]
    proc = subprocess.run(cmd, input=raw_pcm, capture_output=True, timeout=120)
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg failed (rc={proc.returncode}): "
                           f"{proc.stderr.decode('utf-8', 'replace')[:500]}")
    tmp.replace(output_path)
