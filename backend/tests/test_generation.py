from collections import OrderedDict
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from app import generation
from app.answering import Answer
from app.config import Settings

CANDIDATE = "The oil replacement interval for L-310 is 120 hours."


def test_synthesis_checks_quantities_identifiers_and_format():
    question = "When does the oil need replacement?"
    assert generation.grounded("Replace the oil every 120 hours.", question, (CANDIDATE,))
    assert not generation.grounded("Replace the oil every 120 days.", question, (CANDIDATE,))
    assert not generation.grounded("Replace the oil every 121 hours.", question, (CANDIDATE,))
    assert not generation.grounded("Replace L-311 oil every 120 hours.", question, (CANDIDATE,))
    assert not generation.grounded("Replace the oil every 120 hours. [42]", question, (CANDIDATE,))
    assert not generation.grounded("Never replace the oil.", question, (CANDIDATE,))


def test_synthesis_preserves_operating_conditions_in_text_or_question():
    manual = "The filter inspection interval during staffed production is 38 days."
    question = "How often should filters be inspected?"
    assert not generation.grounded("Inspect the filters every 38 days.", question, (manual,))
    assert generation.grounded(
        "During staffed production, inspect the filters every 38 days.", question, (manual,)
    )
    assert generation.grounded("Inspect every 38 days.", "How often during staffed production?", (manual,))
    tag = "Use the inspection mode only when the cabinet is isolated."
    assert not generation.grounded("Use inspection mode.", "When can I use inspection mode?", (tag,))


def test_generation_labels_live_cache_and_timeout_per_tenant(monkeypatch):
    cfg = SimpleNamespace(
        generation_mode="ollama",
        generation_context_tokens=1536,
        generation_output_tokens=48,
        ollama_model="local",
        hosted_model="",
        ollama_url="http://localhost:11434",
        hosted_model_url="",
    )
    monkeypatch.setattr(generation, "settings", lambda: cfg)
    monkeypatch.setattr(generation, "_cache", OrderedDict())
    called = []

    def provider(*args):
        called.append(args)
        return "Replace the oil every 120 hours.", {"total_tokens": 64}

    monkeypatch.setattr(generation, "_generate", provider)
    base = Answer("answered", CANDIDATE, [{"page": 2, "excerpt": CANDIDATE}])
    question = "When does the oil need replacement?"
    result = generation.synthesize(base, question, "en", "one", "generative")
    assert result.answer_mode == "generative" and result.answer.text.endswith(" [1]")
    assert result.answer.usage == {"total_tokens": 64}
    cached = generation.synthesize(base, question, "en", "one", "generative")
    assert cached.cache_hit and cached.answer.usage is None
    assert len(called) == 1
    generation.synthesize(base, question, "en", "two", "generative")
    assert len(called) == 2

    def unavailable(*_):
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(generation, "_generate", unavailable)
    fallback = generation.synthesize(base, question, "en", "three", "generative")
    assert fallback.status == "unavailable" and fallback.answer_mode == "extractive"
    assert fallback.answer == base
    abstained = generation.synthesize(
        replace(base, status="insufficient"), question, "en", "one", "generative"
    )
    assert abstained.status == "not_needed"


@pytest.mark.parametrize("configured", [False, True])
def test_https_application_cookies_are_always_secure(configured):
    assert Settings(app_origin="https://fieldwork.invalid", secure_cookies=configured).cookie_secure


def test_ollama_blank_local_override_uses_loopback():
    assert Settings(generation_mode="ollama", ollama_url="").ollama_url == "http://localhost:11434"
