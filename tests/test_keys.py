import pytest

from src.keys import inspection_id, violation_id


def test_inspection_id_is_stable_and_sensitive_to_key_components() -> None:
    first = inspection_id("12345678", "2026-11-01", "Cycle Inspection / Initial Inspection")
    repeated = inspection_id("12345678", "2026-11-01", "Cycle Inspection / Initial Inspection")
    different = inspection_id("12345678", "2026-11-01", "Cycle Inspection / Re-inspection")

    assert first == repeated
    assert first != different
    assert first.startswith("insp_")
    assert len(first) == 37


def test_inspection_id_rejects_blank_key_components() -> None:
    with pytest.raises(ValueError, match="non-blank"):
        inspection_id("12345678", "", "Cycle Inspection / Initial Inspection")


def test_violation_id_is_stable_and_sensitive_to_code() -> None:
    inspection_identifier = inspection_id(
        "12345678", "2026-11-01", "Cycle Inspection / Initial Inspection"
    )

    first = violation_id(inspection_identifier, "02B")

    assert first == violation_id(inspection_identifier, "02B")
    assert first.startswith("viol_")
    assert len(first) == 37
    assert first != violation_id(inspection_identifier, "10F")


def test_violation_id_rejects_blank_components() -> None:
    with pytest.raises(ValueError, match="non-blank"):
        violation_id("insp_example", " ")
