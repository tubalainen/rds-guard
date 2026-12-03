"""Delivery safety on the aggregator: a broadcast whose node died mid-way
ends (alert, TA off) instead of staying open for ever, and a push that
failed because MQTT was down is sent again, once."""

import time
import uuid

import pytest

from aggregator import config, notifier, pipeline, store


class FakeMqtt:
    def __init__(self, connected=True):
        self.connected = connected
        self.messages = []

    def publish(self, topic, payload, qos=1, retain=False):
        if not self.connected:
            return False
        self.messages.append((topic, payload))
        return True

    def topics(self):
        return [m[0] for m in self.messages]


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def ev(start, end=None, state=None, rev=1, type_="traffic"):
    state = state or ("end" if end is not None else "start")
    return {"rev": rev, "type": type_, "state": state, "pi": "0xE824",
            "station_ps": "P4 Värml", "long_ps": None, "frequency": "103.5M",
            "prog_type": None, "radiotext": ["Olycka på E18"],
            "started_at": _iso(start), "ended_at": _iso(end) if end else None,
            "duration_sec": int(end - start) if end else None,
            "sent_at": _iso(end or start), "receiver": "0"}


@pytest.fixture
def nodes(agg_store):
    notifier.init()
    a, _ = agg_store.create_node("Kalle")
    b, _ = agg_store.create_node("Lisa")
    return a, b


def put(node, uid, body):
    return store.upsert_event(node["id"], uid, body, config.MATCH_WINDOW_SEC,
                              config.BROADCAST_END_GRACE_SEC)


def seen(node, epoch):
    conn = store._conn()
    conn.execute("UPDATE nodes SET last_seen_at = ? WHERE id = ?", (_iso(epoch), node["id"]))
    conn.commit()


SILENT = config.BROADCAST_NODE_SILENT_SEC


# -- a node that died mid-broadcast ------------------------------------------

def test_a_broadcast_of_a_node_gone_silent_ends(agg_store, nodes):
    a, _ = nodes
    now = time.time()
    start = now - SILENT - 300
    mqtt = FakeMqtt()
    p = pipeline.Pipeline(mqtt=mqtt)
    uid = str(uuid.uuid4())
    _, prev, row = put(a, uid, ev(start))
    p.on_event(row, prev)

    seen(a, now - SILENT + 60)                  # not silent long enough yet
    p.sweep(now=now)
    assert store.get_event(uid)["state"] != "end"

    seen(a, start + 200)                        # last heard 200 s in
    p.sweep(now=now)
    row = store.get_event(uid)
    assert row["state"] == "end"
    assert row["ended_at"] == _iso(start + 200) and row["duration_sec"] == 200
    ta = [m[1]["active"] for m in mqtt.messages if m[0].endswith("traffic/ta")]
    assert ta == [True, False]

    # No recording comes: the alert goes out once it has waited for one
    p.sweep(now=now + config.ALERT_AUDIO_WAIT_SEC + 5)
    assert mqtt.topics().count("alert") == 1


def test_the_end_the_node_sends_later_is_the_real_one(agg_store, nodes):
    a, _ = nodes
    now = time.time()
    start = now - SILENT - 300
    uid = str(uuid.uuid4())
    put(a, uid, ev(start))
    seen(a, start + 30)
    p = pipeline.Pipeline(mqtt=FakeMqtt())
    p.sweep(now=now)
    assert store.get_event(uid)["ended_at"] == _iso(start + 30)

    put(a, uid, ev(start, start + 95, rev=2))   # back: its satellite's own end
    row = store.get_event(uid)
    assert row["state"] == "end" and row["ended_at"] == _iso(start + 95)


def test_a_broadcast_another_node_still_hears_stays_open(agg_store, nodes):
    a, b = nodes
    now = time.time()
    start = now - SILENT - 300
    put(a, str(uuid.uuid4()), ev(start))
    uid_b = str(uuid.uuid4())
    put(b, uid_b, ev(start + 3))
    seen(a, start + 30)                         # Kalle died
    seen(b, now - 5)                            # Lisa is fine
    pipeline.Pipeline(mqtt=FakeMqtt()).sweep(now=now)
    events = store._conn().execute("SELECT state FROM events").fetchall()
    assert [e[0] for e in events] == ["start"]


# -- a push that failed ------------------------------------------------------

def test_a_vma_push_that_failed_is_sent_once_mqtt_is_back(agg_store, nodes, monkeypatch):
    a, _ = nodes
    monkeypatch.setattr(notifier, "dispatch_async",
                        lambda row, pub: notifier.dispatch(row, pub))
    mqtt = FakeMqtt(connected=False)            # the broker is reconnecting
    p = pipeline.Pipeline(mqtt=mqtt)
    uid = str(uuid.uuid4())
    now = time.time()
    _, prev, row = put(a, uid, ev(now - 20, state="active", type_="emergency"))
    p.on_event(row, prev)
    assert [n["status"] for n in store.notify_for_events([uid])[uid]] == ["failed"]
    assert not store.has_notification(uid)

    p.sweep(now=now)                            # still down: nothing tried
    assert mqtt.topics() == []
    mqtt.connected = True
    p.sweep(now=now)
    p.sweep(now=now)
    assert mqtt.topics().count("notify/vma") == 1
    assert store.has_notification(uid)

    # It ends: the alert goes out, the push is not sent a second time
    _, prev, row = put(a, uid, ev(now - 20, now - 5, rev=2, type_="emergency"))
    p.on_event(row, prev)
    p.sweep(now=now + config.ALERT_AUDIO_WAIT_SEC + 5)
    assert mqtt.topics().count("notify/vma") == 1
    assert "alert" in mqtt.topics()


def test_a_failed_push_is_given_up_when_too_late(agg_store, nodes):
    a, _ = nodes
    uid = str(uuid.uuid4())
    now = time.time()
    end = now - config.ALERT_MAX_DELAY_MIN * 60 - 60
    put(a, uid, ev(end - 60, end))
    [rule] = [r for r in store.list_rules() if r["topic"] == "trafik"]
    store.log_notification(uid, store.NOTIFY_FAILED, rule=rule, topic="notify/trafik")
    sent = []
    assert notifier.retry_failed(lambda t, p: sent.append(t) or True, now) == []
    assert sent == []
    assert [n["status"] for n in store.notify_for_events([uid])[uid]] == ["failed", "expired"]
    assert store.failed_pushes() == []          # not looked at again
