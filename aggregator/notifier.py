"""Push notifications on the aggregator.

Same rules as on the satellite (notify_rules.py), checked for events from
every node. A traffic announcement is pushed when its alert goes out (after
the transcription or its timeout); an emergency as soon as the start of the
broadcast arrives. Messages go to <MQTT_TOPIC_PREFIX>/notify/<rule topic>.
"""

import logging
import threading
import time

from . import notify_rules
from . import trafikverket

from . import config, store

log = logging.getLogger("rds-aggregator")

_zone = None


def zone():
    global _zone
    if _zone is None:
        _zone = notify_rules.get_zone(config.NOTIFY_TIMEZONE) or False
    return _zone or None


def init():
    defaults = [notify_rules.validate(r) for r in notify_rules.DEFAULT_RULES]
    if store.seed_rules_once(defaults):
        log.info("Created default push rules: %s",
                 ", ".join(r["name"] for r in defaults))


def _status(result):
    if result is None:
        return store.NOTIFY_MQTT_OFF
    return store.NOTIFY_SENT if result else store.NOTIFY_FAILED


def dispatch(row, publish):
    """Check the rules for one event row; publish(topic, payload) -> bool|None."""
    uid = row["event_uid"]
    matched = [r for r in store.list_rules()
               if notify_rules.matches(r, row, zone())]
    if not matched:
        store.log_notification(uid, store.NOTIFY_NO_MATCH)
        return []
    audio = f"/api/v1/audio/{uid}.ogg" if row.get("audio_path") else None
    statuses = []
    for rule in matched:
        payload = notify_rules.build_payload(row, rule, uid, config.WEB_UI_URL,
                                             audio)
        topic = f"notify/{rule['topic']}"
        status = _status(publish(topic, payload))
        store.log_notification(uid, status, rule=rule, topic=topic,
                               title=payload["title"])
        statuses.append(status)
        log.info("Push '%s' for %s from %s: %s", rule["name"],
                 row.get("station_name") or row.get("pi"), row.get("node_name"),
                 status)
    return statuses


# A failed VMA push is tried again while the VMA goes on and this long after
VMA_RETRY_MIN = 30


def _worth_retrying(row, now):
    """Still worth a push: an emergency while it goes on and VMA_RETRY_MIN
    after, a traffic announcement within ALERT_MAX_DELAY_MIN of its end."""
    if row["state"] in store.ACTIVE_STATES:
        return True
    ended = store._epoch(row.get("ended_at")) or store._epoch(row.get("end_received_at"))
    if ended is None:
        return True
    window = VMA_RETRY_MIN if row["type"] == "emergency" else config.ALERT_MAX_DELAY_MIN
    return now - ended <= window * 60


def retry_failed(publish, now=None):
    """Send again each push that failed (MQTT down at that moment), once
    per event and rule, or give it up when it is too late. A VMA is pushed
    only once, when it starts, so without this a broker reconnecting just
    then means no push at all. Returns the statuses of the pushes tried."""
    now = time.time() if now is None else now
    statuses = []
    for uid, rule_id in store.failed_pushes():
        row = store.get_event(uid)
        rule = store.get_rule(rule_id)
        if row is None or rule is None or not _worth_retrying(row, now):
            store.log_notification(uid, store.NOTIFY_EXPIRED,
                                   rule=rule or {"id": rule_id})
            log.warning("Push for %s (rule %s) not sent: too late or gone", uid,
                        rule["name"] if rule else rule_id)
            continue
        audio = f"/api/v1/audio/{uid}.ogg" if row.get("audio_path") else None
        payload = notify_rules.build_payload(row, rule, uid, config.WEB_UI_URL, audio)
        topic = f"notify/{rule['topic']}"
        status = _status(publish(topic, payload))
        store.log_notification(uid, status, rule=rule, topic=topic,
                               title=payload["title"])
        statuses.append(status)
        log.info("Push '%s' for %s from %s tried again: %s", rule["name"],
                 row.get("station_name") or row.get("pi"), row.get("node_name"), status)
        if status != store.NOTIFY_SENT:
            break       # the broker is gone again: the next sweep goes on
    return statuses


def dispatch_async(row, publish):
    def run():
        try:
            dispatch(row, publish)
        except Exception:
            log.exception("Push dispatch failed for %s", row.get("event_uid"))
    threading.Thread(target=run, daemon=True, name="notify").start()


def send_test(rule, publish):
    ev = notify_rules.test_event(rule)
    payload = notify_rules.build_payload(ev, rule, "test", config.WEB_UI_URL,
                                         test=True)
    topic = f"notify/{rule['topic']}"
    status = _status(publish(topic, payload))
    store.log_notification(None, status, rule=rule, topic=topic,
                           title=payload["title"], test=True)
    return status, topic, payload


# ---------------------------------------------------------------------------
# Trafikverket's updates of incidents a push already went out for
# ---------------------------------------------------------------------------

_gate = trafikverket.UpdateGate()


def trv_updates(dev_ids, after_vid, publish, skip_incidents=()):
    """Same as on the satellite: push what Trafikverket changed for
    incidents whose radio message was pushed, to the same rules."""
    now = store.trv.now()
    sent = 0
    for dev_id in dev_ids:
        dev = store.trv.get(dev_id, versions=False)
        incs = [i for i in store.incidents_for_deviation(dev_id)
                if i["id"] not in skip_incidents]
        if dev is None or not incs:
            continue
        changes = trafikverket.latest_changes(store.trv, dev_id, after_vid)
        ended = trafikverket.deviation_ended(dev, now)
        if not changes or not _gate.worth(dev_id, changes, ended):
            continue
        for inc in incs:
            keys = store.incident_event_keys(inc["id"])
            for rule_id in store.rules_sent_for(keys):
                rule = store.get_rule(rule_id)
                if not rule or not rule.get("enabled"):
                    continue
                payload = trafikverket.update_payload(
                    dev, changes, inc, rule, keys[-1], config.WEB_UI_URL,
                    zone(), now)
                topic = f"notify/{rule['topic']}"
                status = _status(publish(topic, payload))
                store.log_notification(keys[-1], status, rule=rule,
                                       topic=topic, title=payload["title"])
                sent += 1
                log.info("Push '%s', Trafikverket update for incident #%s: %s",
                         rule["name"], inc["id"], status)
    return sent
