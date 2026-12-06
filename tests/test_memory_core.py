"""The pure memory rules: provenance is well formed, matching ignores Turkish diacritics, inferred never wins."""

import pytest
from pydantic import ValidationError

from lekas.core.memory import MemoryDraft, Origin, fold, match_query, topic_key


def draft(origin: Origin, confidence: float | None) -> MemoryDraft:
    return MemoryDraft(topic="şehir", text="İzmir", origin=origin, confidence=confidence, run_id="r1", created_at=1.0)


@pytest.mark.parametrize(("origin", "confidence"), [("owner_said", 0.9), ("inferred", None), ("inferred", 0.0)])
def test_confidence_must_fit_the_origin(origin: Origin, confidence: float | None) -> None:
    with pytest.raises(ValidationError, match="confidence"):
        draft(origin, confidence)


def test_matching_folds_turkish_letters_and_the_two_is() -> None:
    assert fold("ISPARTA İzmir ığşüöç") == "isparta izmir igsuoc"
    assert topic_key(" Şehir  ") == topic_key("sehir") == "sehir"
    assert match_query("İzmir'de yaşıyor mu?") == '"izmir"* OR "de"* OR "yasiyor"* OR "mu"*'
    assert match_query("? a") is None
