"""A traffic announcement and an emergency broadcast on the same station at
the same time (TA and PTY Alarm overlap, in either order): each gets its own
recording, and neither cuts the other's short. Also: the RadioText list
stays within the uplink protocol, and an event a crash left open ends when
the satellite was last alive."""

import json

import pytest

import audio_recorder
import rds_guard as rg
import uplink as up
from aggregator import ingest

PI = "0xE824"


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clips(monkeypatch):
    """encode_ogg replaced: {file name: PCM bytes} instead of ffmpeg."""
    saved = {}

    def fake_encode(raw_pcm, output_path, sample_rate):
        saved[output_path.name] = raw_pcm
        output_path.write_bytes(b"OggS")

    monkeypatch.setattr(audio_recorder, "encode_ogg", fake_encode)
    return saved


@pytest.fixture
def station(store, tmp_path, clips):
    store.enable_outbox()
    clock = Clock()
    rec = audio_recorder.AudioRecorder(tmp_path / "spool", max_duration_sec=600,
                                       clock=clock, background=False)
    st = rg.Station("tak", "103.5M", recorder=rec)
    st.clock, st.rec = clock, rec
    return st


def at(st, second, **fields):
    """Groups at second s (RDS timestamp and the recorder's clock agree)."""
    st.clock.t = 1_000_000.0 + second
    ts = f"2026-12-03T10:{second // 60:02d}:{second % 60:02d}"
    for _ in range(rg.TA_CONFIRM_GROUPS if ("ta" in fields or "prog_type" in fields) else 1):
        rg.process_group(st, {"pi": PI, "timestamp": ts, **fields})


def audio(st, seconds):
    """seconds of 'audio': one byte per second, so a clip's length says
    which seconds it holds."""
    for _ in range(seconds):
        st.rec.feed(b"a")


def events(store):
    rows, _ = store.query_events()
    return {r["type"]: r for r in rows}


def test_ta_then_alarm_each_get_their_whole_recording(store, station, clips):
    at(station, 0, ta=False, prog_type="News")
    at(station, 10, ta=True, prog_type="News")         # traffic starts
    audio(station, 20)
    at(station, 30, ta=True, prog_type="Alarm")        # VMA starts
    audio(station, 20)
    at(station, 50, ta=False, prog_type="Alarm")       # traffic ends
    audio(station, 40)
    at(station, 90, ta=False, prog_type="News")        # VMA ends

    ev = events(store)
    assert ev["traffic"]["state"] == "end" and ev["emergency"]["state"] == "end"
    assert len(clips[f"{ev['traffic']['id']}.ogg"]) == 40     # 10 → 50
    assert len(clips[f"{ev['emergency']['id']}.ogg"]) == 60   # 30 → 90
    assert ev["emergency"]["audio_path"] and ev["traffic"]["audio_path"]
    assert not station.rec.is_recording


def test_alarm_then_ta_each_get_their_whole_recording(store, station, clips):
    at(station, 0, ta=False, prog_type="News")
    at(station, 10, ta=False, prog_type="Alarm")       # VMA starts
    audio(station, 20)
    at(station, 30, ta=True, prog_type="Alarm")        # traffic starts
    audio(station, 30)
    at(station, 60, ta=False, prog_type="Alarm")       # traffic ends
    audio(station, 30)
    at(station, 90, ta=False, prog_type="News")        # VMA ends

    ev = events(store)
    assert len(clips[f"{ev['emergency']['id']}.ogg"]) == 80   # 10 → 90
    assert len(clips[f"{ev['traffic']['id']}.ogg"]) == 30     # 30 → 60


def test_a_short_ta_inside_a_vma_leaves_its_recording_alone(store, station, clips):
    at(station, 0, ta=False, prog_type="News")
    at(station, 10, ta=False, prog_type="Alarm")
    audio(station, 20)
    at(station, 30, ta=True, prog_type="Alarm")
    audio(station, 5)
    at(station, 35, ta=False, prog_type="Alarm")       # 5 s: not an announcement
    audio(station, 25)
    at(station, 60, ta=False, prog_type="News")

    ev = events(store)
    assert "traffic" not in ev                         # deleted as noise
    assert list(clips) == [f"{ev['emergency']['id']}.ogg"]   # no stray file
    assert len(clips[f"{ev['emergency']['id']}.ogg"]) == 50


def test_a_single_broadcast_still_records_as_before(store, station, clips):
    at(station, 0, ta=False)
    at(station, 10, ta=True)
    audio(station, 30)
    at(station, 40, ta=False)
    [ev] = store.query_events()[0]
    assert len(clips[f"{ev['id']}.ogg"]) == 30
    assert not station.rec.is_recording


# -- RadioText ---------------------------------------------------------------

def test_alternating_radiotexts_are_kept_once(store, station):
    at(station, 0, ta=False)
    at(station, 10, ta=True)
    for s in range(11, 40):
        at(station, s, group="2A", radiotext="Olycka E18" if s % 2 else "P4 Örebro")
    at(station, 40, ta=False)
    [ev] = store.query_events()[0]
    assert json.loads(ev["radiotext"]) == ["Olycka E18", "P4 Örebro"]


def test_more_radiotexts_than_the_protocol_takes_keep_the_latest(store, station, caplog):
    at(station, 0, ta=False)
    at(station, 10, ta=True)
    for i in range(60):
        at(station, 11 + i, group="2A", radiotext=f"Text {i}")
    at(station, 100, ta=False)
    [ev] = store.query_events()[0]
    rt = json.loads(ev["radiotext"])
    assert len(rt) == rg.MAX_RADIOTEXT == 50
    assert rt[0] == "Text 10" and rt[-1] == "Text 59"
    assert sum("keeping the latest" in r.message for r in caplog.records) == 1


def test_the_payload_is_always_within_the_protocol():
    """Whatever the satellite stored, the aggregator accepts the snapshot:
    a refused end would leave the broadcast open there."""
    row = {"type": "traffic", "state": "end", "pi": "0xE824" + "X" * 20,
           "station_ps": "P" * 100, "frequency": "103.5M" * 5,
           "radiotext": json.dumps([f"{i} " + "x" * 200 for i in range(80)]),
           "data": json.dumps({"prog_type": "y" * 100,
                               "station": {"long_ps": "z" * 100}}),
           "started_at": "2026-12-01T10:00:00", "ended_at": "2026-12-03T10:00:00",
           "duration_sec": 172800}
    body = up.build_event_payload(row, 7)
    ev = ingest.validate_event(body)                   # raises on 422
    assert len(ev["radiotext"]) == 50
    assert ev["radiotext"][-1].startswith("79 ")
    assert ev["duration_sec"] == 86400


# -- an event a crash left open ---------------------------------------------

def test_an_event_left_open_ends_when_the_satellite_was_last_alive(store):
    store.enable_outbox()
    event_id = store.insert_event("traffic", "warning", "start", PI, {},
                                  started_at="2026-12-03T10:00:00")
    store.set_setting(store.ALIVE_KEY, "2026-12-03T10:02:30")
    assert store.close_stale_events() == 1
    ev = store.get_event(event_id)
    assert ev["state"] == "end"
    assert ev["ended_at"] == "2026-12-03T10:02:30"
    assert ev["duration_sec"] == 150


def test_without_a_known_alive_time_it_ends_now(store):
    store.enable_outbox()
    event_id = store.insert_event("traffic", "warning", "start", PI, {},
                                  started_at="2020-01-01T10:00:00")
    store.set_setting(store.ALIVE_KEY, "2020-01-01T09:00:00")   # before its start
    store.close_stale_events()
    ev = store.get_event(event_id)
    assert ev["ended_at"] > "2020-01-01T10:00:00"
    assert ev["duration_sec"] is not None
