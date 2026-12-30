from dataclasses import replace
from decimal import Decimal

import pymupdf
import pytest
from app.agent import CalculationInput, calculate
from app.answering import Evidence, conflict_for, format_answer, select_evidence
from app.retrieval import Hit, reciprocal_rank_fusion, tokenize
from app.schemas import ChatInput, EquipmentInput
from app.storage import UnsafeDocument, validate_pdf
from app.worker import chunk_text
from pydantic import ValidationError


def test_rrf_rewards_agreement_and_drops_repeated_ids():
    result = reciprocal_rank_fusion({"sparse": ["a", "a", "b"], "dense": ["b", "c"]})
    assert [key for key, _ in result] == ["b", "a", "c"]
    assert result[1][1] == pytest.approx(1 / 61)
    assert tokenize("För M-204, använd filter.") == ["för", "m-204", "använd", "filter"]


def test_confirmation_is_required():
    with pytest.raises(ValidationError):
        EquipmentInput(code="M-204", name="Test module", confirmed=False)
    with pytest.raises(ValidationError):
        ChatInput(question="Example", strategy="unbounded")


def test_calculator_uses_validated_decimal_operands():
    assert calculate(CalculationInput(operation="subtract", left="21.5", right="8.2")) == Decimal("13.3")
    with pytest.raises(ValueError, match="divide by zero"):
        calculate(CalculationInput(operation="divide", left=1, right=0))
    with pytest.raises(ValidationError):
        CalculationInput(operation="expression", left=1, right=2)


def test_pdf_validation_and_word_windows():
    with pytest.raises(UnsafeDocument):
        validate_pdf(b"untrusted bytes")
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((32, 32), "Inspection record")
        assert validate_pdf(pdf.tobytes()) == [(1, "Inspection record")]
    words = [f"word{i}" for i in range(500)]
    chunks = [text.split() for text in chunk_text(" ".join(words))]
    assert chunks[0][0] == words[0] and chunks[-1][-1] == words[-1]
    assert set(chunks[0]).intersection(chunks[1])


def test_extractive_ranking_and_conflict_only_use_authorized_candidates():
    hit = Hit("page-one", "Service handbook", "2.0", 1, "", 1, True, "M-204")
    standard = Evidence(hit, "M-204 has a standard filter inspection interval of 45 days.")
    unrelated_text = Evidence(hit, "Inspect the intake filter and record its condition in the shift ledger.")
    question = "How often should I inspect the filter on M-204 under normal conditions?"
    assert select_evidence(question, [unrelated_text, standard], "en") == [standard]
    assert not select_evidence("What is the training budget for M-204?", [standard], "en")

    newer = Evidence(
        replace(hit, document_id="page-two"), "M-204 has a standard filter inspection interval of 30 days."
    )
    older = replace(newer, hit=replace(newer.hit, current=False))
    assert conflict_for(question, [standard], [standard, newer]) == [standard, newer]
    assert not conflict_for(question, [standard], [standard, older])
    result = format_answer(question, [standard, newer], "en", status="conflict")
    assert result.status == "conflict"
    assert [item["page"] for item in result.citations] == [1, 1]
