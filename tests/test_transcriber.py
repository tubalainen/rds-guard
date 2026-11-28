"""Transcriber: model selection, ElevenLabs request and fallback."""

import pytest

from aggregator import transcriber
from aggregator.transcriber import Transcriber, parse_keyterms, resolve_model


class FakeResponse:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code = status
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


@pytest.fixture
def clip(tmp_path):
    path = tmp_path / "42.wav"
    path.write_bytes(b"RIFF....WAVE")
    return path


@pytest.fixture
def no_bundle(tmp_path, monkeypatch):
    monkeypatch.setattr(transcriber, "BUNDLED_SWEDISH_MODEL",
                        str(tmp_path / "missing"))


def test_explicit_model_wins(no_bundle):
    assert resolve_model("large-v3", "sv") == "large-v3"


def test_swedish_uses_hub_model_without_bundle(no_bundle):
    assert resolve_model("", "sv") == "KBLab/kb-whisper-small"


def test_swedish_prefers_bundled_model(tmp_path, monkeypatch):
    bundle = tmp_path / "kb-strict"
    bundle.mkdir()
    (bundle / "model.bin").write_bytes(b"")
    monkeypatch.setattr(transcriber, "BUNDLED_SWEDISH_MODEL", str(bundle))
    assert resolve_model(None, "sv") == str(bundle)


def test_other_language_uses_generic_model(no_bundle):
    assert resolve_model("", "en") == "small"


def test_parse_keyterms_drops_invalid_and_duplicates():
    raw = " E18 , Karlstad,,E18, väg  222, a b c d e f, bad<term>, " + "x" * 51
    assert parse_keyterms(raw) == ["E18", "Karlstad", "väg 222"]


def make_el(**kw):
    args = dict(engine="elevenlabs", language="sv",
                elevenlabs_api_key="key", elevenlabs_model="scribe_v3",
                elevenlabs_keyterms="E18,Karlstad")
    args.update(kw)
    return Transcriber(**args)


def test_elevenlabs_request(clip, monkeypatch):
    sent = {}

    def fake_post(url, headers, data, files, timeout):
        sent.update(url=url, headers=headers, data=data, timeout=timeout)
        return FakeResponse(payload={"text": "  På E18 vid Karlstad.  "})

    monkeypatch.setattr("requests.post", fake_post)
    text = make_el().transcribe(clip)

    assert text == "På E18 vid Karlstad."
    assert sent["url"] == transcriber.ELEVENLABS_URL
    assert sent["headers"] == {"xi-api-key": "key"}
    fields = sent["data"]
    assert ("model_id", "scribe_v3") in fields
    assert ("language_code", "sv") in fields
    assert ("numbers_format", "digits") in fields
    assert [v for k, v in fields if k == "keyterms"] == ["E18", "Karlstad"]


def test_scribe_v2_omits_numbers_format(clip, monkeypatch):
    sent = {}

    def fake_post(url, headers, data, files, timeout):
        sent["data"] = data
        return FakeResponse(payload={"text": "ok"})

    monkeypatch.setattr("requests.post", fake_post)
    make_el(elevenlabs_model="scribe_v2").transcribe(clip)
    assert "numbers_format" not in dict(sent["data"])


def test_elevenlabs_error_falls_back_to_local(clip, monkeypatch):
    monkeypatch.setattr("requests.post",
                        lambda *a, **k: FakeResponse(503, text="busy"))
    t = make_el()
    monkeypatch.setattr(t, "_load_local_model",
                        lambda: setattr(t, "_model", object()))
    monkeypatch.setattr(t, "_transcribe_local", lambda path, prompt=None: "lokal text")
    assert t.transcribe(clip) == "lokal text"


def test_elevenlabs_error_without_fallback_raises(clip, monkeypatch):
    monkeypatch.setattr("requests.post",
                        lambda *a, **k: FakeResponse(401, text="bad key"))
    with pytest.raises(RuntimeError, match="401"):
        make_el(fallback="none").transcribe(clip)


def test_missing_key_uses_fallback(clip, monkeypatch):
    def no_call(*a, **k):
        raise AssertionError("API must not be called without a key")

    monkeypatch.setattr("requests.post", no_call)
    t = make_el(elevenlabs_api_key="")
    t._model = object()
    monkeypatch.setattr(t, "_transcribe_local", lambda path, prompt=None: "lokal")
    assert t.transcribe(clip) == "lokal"


def test_factory_without_key_runs_locally(no_bundle):
    t = transcriber.create_transcriber("elevenlabs", "sv",
                                       elevenlabs_api_key="")
    assert t.engine == "local"


def test_factory_with_key_uses_elevenlabs(no_bundle):
    t = transcriber.create_transcriber("elevenlabs", "sv",
                                       elevenlabs_api_key="key")
    assert t.engine == "elevenlabs"
    assert t.fallback == "local"




def check(monkeypatch, caplog, response=None, exc=None):
    def fake_get(url, headers, timeout):
        assert url == transcriber.ELEVENLABS_ACCOUNT_URL
        assert headers == {"xi-api-key": "key"}
        if exc:
            raise exc
        return response

    monkeypatch.setattr("requests.get", fake_get)
    caplog.set_level("INFO", logger="rds-guard")
    t = make_el()
    return t, t.check_elevenlabs()


def test_check_ok_logs_plan_and_credits(monkeypatch, caplog):
    sub = {"tier": "starter", "character_count": 20264,
           "character_limit": 90000}
    t, status = check(monkeypatch, caplog, FakeResponse(200, sub))
    assert status == "ok" == t.elevenlabs_status
    assert "connected and authenticated (plan starter, 20 264 of 90 000 " \
        "credits used)" in caplog.text
    assert "scribe_v3" in caplog.text


def test_check_warns_when_credits_almost_used(monkeypatch, caplog):
    sub = {"tier": "free", "character_count": 9500, "character_limit": 10000}
    _, status = check(monkeypatch, caplog, FakeResponse(200, sub))
    assert status == "ok"
    assert "95% of this period's credits" in caplog.text


def test_check_invalid_key(monkeypatch, caplog):
    resp = FakeResponse(401, {"detail": {"status": "invalid_api_key",
                                         "message": "Invalid API key"}})
    _, status = check(monkeypatch, caplog, resp)
    assert status == "auth_failed"
    assert "authentication failed (HTTP 401: invalid_api_key)" in caplog.text
    assert "transcribed locally" in caplog.text


def test_check_restricted_key_is_accepted(monkeypatch, caplog):
    resp = FakeResponse(401, {"detail": {"status": "missing_permissions"}})
    _, status = check(monkeypatch, caplog, resp)
    assert status == "ok"
    assert "API key accepted" in caplog.text


def test_check_unreachable(monkeypatch, caplog):
    _, status = check(monkeypatch, caplog, exc=OSError("no route"))
    assert status == "unreachable"
    assert "could not reach api.elevenlabs.io" in caplog.text


def test_completion_names_engine(clip, monkeypatch):
    monkeypatch.setattr("requests.post",
                        lambda *a, **k: FakeResponse(payload={"text": "ok"}))
    t = make_el()
    t.transcribe(clip)
    assert t._last_engine == "ElevenLabs scribe_v3"
    monkeypatch.setattr("requests.post",
                        lambda *a, **k: FakeResponse(500, text="down"))
    t._model = object()
    monkeypatch.setattr(t, "_transcribe_local", lambda path, prompt=None: "lokal")
    t.transcribe(clip)
    assert t._last_engine.endswith("(fallback)")


def test_place_names_are_added_to_keyterms_and_prompt():
    t = make_el(initial_prompt="Trafikverket")
    hints = {"keyterms": ["Bergviksmotet", "E18", "Bad<name>"],
             "prompt": "Trafikmeddelande. Karlstad, Grums."}
    assert t._keyterms(hints) == ["E18", "Karlstad", "Bergviksmotet"]
    assert t._keyterms(None) == ["E18", "Karlstad"]
    assert t._prompt(hints) == "Trafikverket Trafikmeddelande. Karlstad, Grums."
    assert t._prompt(None) == "Trafikverket"


def test_elevenlabs_request_sends_the_clip_keyterms(clip, monkeypatch):
    sent = {}

    def post(url, headers, data, files, timeout):
        sent["keyterms"] = [v for k, v in data if k == "keyterms"]
        return FakeResponse(200, {"text": "ok"})

    import requests
    monkeypatch.setattr(requests, "post", post)
    make_el().transcribe(clip, {"keyterms": ["Våxnäsmotet"]})
    assert sent["keyterms"] == ["E18", "Karlstad", "Våxnäsmotet"]
