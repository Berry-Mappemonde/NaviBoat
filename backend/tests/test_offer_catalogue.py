"""The signed local catalogue is the seeded public offer list."""

import hashlib

import pytest
from app.offer_catalogue import (
    CATALOGUE_PATH,
    PINNED_SHA256,
    SIGNATURE_PATH,
    CatalogueSignatureError,
    canonical_catalogue_bytes,
    load_signed_offers,
    matching_offers,
    offer_search_filters,
    signed_search_reply,
)


def test_pinned_file_is_the_seeded_offer_catalogue(db_session):
    raw = canonical_catalogue_bytes(db_session)
    assert hashlib.sha256(raw).hexdigest() == PINNED_SHA256
    assert raw == CATALOGUE_PATH.read_bytes()
    assert SIGNATURE_PATH.read_text(encoding="utf-8").strip() == PINNED_SHA256
    offers = load_signed_offers()
    ids = {row["id"] for row in offers}
    assert len(offers) == 38
    assert "offer-berry-leg-01" in ids
    assert "offer-bareboat-split" in ids
    assert {row["catalog_kind"] for row in offers} <= {"expedition", "example"}
    assert all(row["published_at"] is None for row in offers)


def test_one_byte_change_fails_the_pin(tmp_path, monkeypatch):
    raw = bytearray(CATALOGUE_PATH.read_bytes())
    raw[-2] ^= 0x01
    path = tmp_path / "catalogue.json"
    path.write_bytes(raw)
    monkeypatch.setattr("app.offer_catalogue.CATALOGUE_PATH", path)
    with pytest.raises(CatalogueSignatureError):
        load_signed_offers()


def test_search_words_select_the_same_filters_as_the_rules_mode():
    assert offer_search_filters("search mode a voyage legs") == {
        "legal_mode": "co_navigation",
        "offer_type": "voyage_leg",
    }
    assert offer_search_filters("search mode b bareboats")["offer_type"] == "bareboat"
    assert offer_search_filters("hello") is None
    rows = [
        {
            "id": "offer-berry-leg-01",
            "title": "Crew",
            "legal_mode": "co_navigation",
            "offer_type": "voyage_leg",
        },
        {
            "id": "offer-bareboat-split",
            "title": "Split",
            "legal_mode": "commercial_charter",
            "offer_type": "bareboat",
        },
    ]
    picked = matching_offers(rows, offer_search_filters("search mode a voyage legs") or {})
    assert [row["id"] for row in picked] == ["offer-berry-leg-01"]


def test_a_bad_pin_lists_no_offers(monkeypatch):
    monkeypatch.setattr("app.offer_catalogue.PINNED_SHA256", "0" * 64)
    reply = signed_search_reply("Search offers")
    assert reply is not None
    assert "failed SHA-256 verification" in reply
    assert "offer-berry-leg-01" not in reply
    assert signed_search_reply("List voyage legs") is None
