"""Tests for voice transcription (the Whisper model is faked)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from backend.services import speech
from backend.services.speech import SpeechError, transcribe


class FakeModel:
    def __init__(self, texts):
        self.texts = texts
        self.calls = []

    def transcribe(self, path, **kwargs):
        self.calls.append((path, kwargs))
        segments = (SimpleNamespace(text=t) for t in self.texts)
        return segments, SimpleNamespace(language="uz")


@pytest.fixture
def fake_model(monkeypatch):
    def install(texts):
        model = FakeModel(texts)
        monkeypatch.setattr(speech, "_get_model", lambda: model)
        return model
    return install


def test_segments_are_joined_and_trimmed(fake_model):
    model = fake_model([" naqd 45 ming", " taksiga. "])

    assert asyncio.run(transcribe("/tmp/v.ogg")) == "naqd 45 ming taksiga."
    path, kwargs = model.calls[0]
    assert path == "/tmp/v.ogg"
    assert kwargs["vad_filter"] is True


def test_silence_raises(fake_model):
    fake_model(["  ", ""])

    with pytest.raises(SpeechError, match="^I heard nothing in that voice message$"):
        asyncio.run(transcribe("/tmp/v.ogg"))


def test_model_failure_raises_speech_error(monkeypatch):
    def broken():
        raise RuntimeError("no model")

    monkeypatch.setattr(speech, "_get_model", broken)

    with pytest.raises(SpeechError, match="^Could not process that voice message. Try again or type it$"):
        asyncio.run(transcribe("/tmp/v.ogg"))


@pytest.mark.parametrize("seconds,ok", [(1, True), (speech.MAX_VOICE_SECONDS, True),
                                        (speech.MAX_VOICE_SECONDS + 1, False)])
def test_voice_length_limit(seconds, ok):
    assert speech.is_acceptable_length(seconds) is ok
