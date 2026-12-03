"""Aggregator configuration from environment variables."""

import os


def _drop_env_comments():
    """Docker Compose reads `KEY=        # a comment` in .env as the value
    "# a comment" (only a comment after a value, `KEY=x  # …`, is cut off).
    Older .env.example files had such lines, so NODE_NAME, TRANSCRIPTION_MODEL
    and others got the comment as their value. A value that is only a
    comment ("#" then a space) is taken as empty. Returns the keys."""
    import re
    found = []
    for key, value in list(os.environ.items()):
        if re.match(r"\s*#(\s|$)", value):
            os.environ[key] = ""
            found.append(key)
    return sorted(found)


# Before anything reads the environment
ENV_COMMENTS_DROPPED = _drop_env_comments()


def _bool(val):
    return str(val).lower() in ("1", "true", "yes", "on")


def _int(val, default):
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


BUILD_VERSION = os.environ.get("BUILD_VERSION", "dev")

# --- Network ---
# Ingest API for satellites: the port your HTTPS reverse proxy or tunnel
# forwards to. It serves /api/v1/ingest/ and nothing else.
INGEST_PORT = _int(os.environ.get("INGEST_PORT"), 8081)
# Web UI + read API + node admin. LAN only — never expose it to the internet.
WEB_PORT = _int(os.environ.get("WEB_PORT"), 8080)
# Public address satellites use (shown in the setup snippet for new nodes)
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")
# Address of this web UI on your network, e.g. http://192.168.1.5:8080.
# Optional: when set, push messages carry a link to the event and its audio.
WEB_UI_URL = os.environ.get("WEB_UI_URL", "").strip().rstrip("/")
# Push notification rules check days and times in this time zone
NOTIFY_TIMEZONE = os.environ.get("NOTIFY_TIMEZONE", "Europe/Stockholm")

# Password for the admin pages in the web UI (push rules). Empty = admin off.
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

# --- Storage ---
DATA_DIR = os.environ.get("DATA_DIR", "/data")
DB_PATH = os.environ.get("DB_PATH", os.path.join(DATA_DIR, "aggregator.db"))
AUDIO_DIR = os.environ.get("AUDIO_DIR", os.path.join(DATA_DIR, "audio"))
EVENT_RETENTION_DAYS = _int(os.environ.get("EVENT_RETENTION_DAYS"), 90)
# The container starts as root, gives DATA_DIR to this user and then runs as
# it (see privileges.py). Set them to your own uid/gid to own the files.
RUN_UID = max(0, _int(os.environ.get("PUID"), 10001))
RUN_GID = max(0, _int(os.environ.get("PGID"), 10001))

# --- Ingest limits ---
MAX_JSON_BYTES = 64 * 1024
MAX_AUDIO_BYTES = 8 * 1024 * 1024
# Per-node request budget (token bucket): sustained rate and burst
INGEST_RATE_PER_MIN = max(1, _int(os.environ.get("INGEST_RATE_PER_MIN"), 120))
INGEST_BURST = max(1, _int(os.environ.get("INGEST_BURST"), 60))

# --- One broadcast heard by several nodes or receivers ---
# Receptions of the same type and PI whose starts (on the aggregator's clock)
# are this close, or that start while the broadcast is on, are one broadcast
MATCH_WINDOW_SEC = max(0, _int(os.environ.get("MATCH_WINDOW_SEC"), 30))
# After the first recording of a broadcast arrives, wait this long for the
# others before choosing the longest to transcribe (no wait with one)
BEST_AUDIO_WAIT_SEC = max(0, _int(os.environ.get("BEST_AUDIO_WAIT_SEC"), 10))
# A broadcast ends this long after one of its receptions ended, even if
# another node went silent before reporting its end
BROADCAST_END_GRACE_SEC = max(10, _int(os.environ.get("BROADCAST_END_GRACE_SEC"), 120))
# A broadcast still open only because its nodes went silent (died mid-
# broadcast) ends once none of them has been heard from for this long
BROADCAST_NODE_SILENT_SEC = max(60, _int(os.environ.get("BROADCAST_NODE_SILENT_SEC"), 600))

# --- Joining (protocol 2) ---
# The same secret on a satellite (JOIN_KEY) approves its join at once, e.g.
# both containers in one docker-compose.yml. Empty: every new satellite waits
# for approval under Admin -> Noder (or 'python3 -m aggregator.nodes approve').
JOIN_KEY = os.environ.get("JOIN_KEY", "").strip()
# Join requests per client address (and in total) per minute
JOIN_RATE_PER_MIN = max(1, _int(os.environ.get("JOIN_RATE_PER_MIN"), 12))
JOIN_MAX_PENDING = max(1, _int(os.environ.get("JOIN_MAX_PENDING"), 20))
JOIN_PENDING_HOURS = max(1, _int(os.environ.get("JOIN_PENDING_HOURS"), 24))
# Reverse proxies whose X-Forwarded-For names the client (comma-separated
# addresses). Empty: the address the request came from.
TRUSTED_PROXIES = {a.strip() for a in os.environ.get("TRUSTED_PROXIES", "").split(",")
                   if a.strip()}

# A node counts as offline when no heartbeat arrived for this long
NODE_OFFLINE_SEC = max(30, _int(os.environ.get("NODE_OFFLINE_SEC"), 120))

# --- Alerts ---
# After an event has ended, wait this long for its audio before alerting
ALERT_AUDIO_WAIT_SEC = _int(os.environ.get("ALERT_AUDIO_WAIT_SEC"), 90)
# After the audio has arrived, wait this long for the transcription
ALERT_TRANSCRIPTION_WAIT_SEC = _int(
    os.environ.get("ALERT_TRANSCRIPTION_WAIT_SEC"), 300)
# Events that ended longer ago than this (e.g. delivered late after a
# satellite outage) are stored but not alerted on MQTT
ALERT_MAX_DELAY_MIN = _int(os.environ.get("ALERT_MAX_DELAY_MIN"), 60)

# --- MQTT (optional) ---
MQTT_ENABLED = _bool(os.environ.get("MQTT_ENABLED", "false"))
MQTT_HOST = os.environ.get("MQTT_HOST", "")
MQTT_PORT = _int(os.environ.get("MQTT_PORT"), 1883)
MQTT_USER = os.environ.get("MQTT_USER", "")
MQTT_PASSWORD = os.environ.get("MQTT_PASSWORD", "")
# AGGREGATOR_MQTT_TOPIC_PREFIX: for a .env shared with a satellite
# (docker-compose.yml), where MQTT_TOPIC_PREFIX is the satellite's
MQTT_TOPIC_PREFIX = (os.environ.get("AGGREGATOR_MQTT_TOPIC_PREFIX", "").strip()
                     or os.environ.get("MQTT_TOPIC_PREFIX", "rds-aggregator"))
MQTT_CLIENT_ID = os.environ.get("MQTT_CLIENT_ID", "rds-guard-aggregator")

# --- Transcription (same settings as the satellite) ---
TRANSCRIPTION_ENGINE = os.environ.get("TRANSCRIPTION_ENGINE", "elevenlabs")
TRANSCRIPTION_LANGUAGE = os.environ.get("TRANSCRIPTION_LANGUAGE", "sv")
# Empty = automatic: for Swedish the KB-Whisper small "strict" model bundled
# in the Docker image (else KBLab/kb-whisper-small from the hub), else "small".
# Any faster-whisper size (tiny … large-v3, large-v3-turbo) or a Hugging Face
# CTranslate2 repo id (e.g. KBLab/kb-whisper-medium) works.
TRANSCRIPTION_MODEL = os.environ.get("TRANSCRIPTION_MODEL", "").strip()
TRANSCRIPTION_DEVICE = os.environ.get("TRANSCRIPTION_DEVICE", "cpu")
# Optional vocabulary hint (place names, road numbers) given to Whisper
TRANSCRIPTION_PROMPT = os.environ.get("TRANSCRIPTION_PROMPT", "").strip()
TRANSCRIPTION_BEAM_SIZE = _int(os.environ.get("TRANSCRIPTION_BEAM_SIZE"), 5)
# 0 = let CTranslate2 decide
TRANSCRIPTION_CPU_THREADS = _int(os.environ.get("TRANSCRIPTION_CPU_THREADS"), 0)
WHISPER_REMOTE_URL = os.environ.get("WHISPER_REMOTE_URL", "")
WHISPER_REMOTE_TIMEOUT = _int(os.environ.get("WHISPER_REMOTE_TIMEOUT"), 120)

# ElevenLabs Scribe (only used when TRANSCRIPTION_ENGINE=elevenlabs)
ELEVENLABS_API_KEY = os.environ.get("ELEVENLABS_API_KEY", "").strip()
ELEVENLABS_MODEL = os.environ.get("ELEVENLABS_MODEL", "scribe_v3").strip()
# Comma-separated words the model should listen for (road numbers, places)
ELEVENLABS_KEYTERMS = os.environ.get("ELEVENLABS_KEYTERMS", "")
ELEVENLABS_TIMEOUT = _int(os.environ.get("ELEVENLABS_TIMEOUT"), 60)
# What to do when the API fails: "local" = transcribe with faster-whisper
# instead (model loaded on first use), "none" = mark the clip as failed
# --- Map: geolocation of traffic messages (same settings as the satellite) ---
# "claude" (rules as fallback; runs as "rules" without ANTHROPIC_API_KEY),
# "rules" (local, free) or "none". Each satellite's NODE_LOCATION tells
# where its messages are from.
GEO_ENGINE = os.environ.get("GEO_ENGINE", "claude").strip().lower()
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5").strip()
CLAUDE_TIMEOUT = _int(os.environ.get("CLAUDE_TIMEOUT"), 60)
TRANSCRIPTION_PLACE_NAMES = _bool(
    os.environ.get("TRANSCRIPTION_PLACE_NAMES", "true"))

# --- Trafikverket (optional): exact places and updates for traffic incidents ---
# A free key from Trafikverket's open API (data.trafikverket.se). Empty = off.
TRAFIKVERKET_API_KEY = os.environ.get("TRAFIKVERKET_API_KEY", "").strip()
# Deviations within this many km of the receiver(s) are kept
TRAFIKVERKET_RADIUS_KM = max(10, min(500, _int(
    os.environ.get("TRAFIKVERKET_RADIUS_KM"), 150)))
# Seconds between polls (only changes are fetched)
TRAFIKVERKET_POLL_SEC = max(30, _int(os.environ.get("TRAFIKVERKET_POLL_SEC"), 60))

TRANSCRIPTION_FALLBACK = os.environ.get(
    "TRANSCRIPTION_FALLBACK", "local").strip().lower()
