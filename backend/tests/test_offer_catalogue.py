"""The pinned local catalogue is the seeded public offer list."""

import hashlib

import pytest
from app.api.routes.agent_llm import ModelRequest, rules_choice
from app.offer_catalogue import (
    CATALOGUE_PATH,
    PINNED_SHA256,
    SEARCH_LIMIT,
    CatalogueChecksumError,
    canonical_catalogue_bytes,
    load_pinned_offers,
    matching_offers,
    offer_search_filters,
    pinned_search_reply,
)


def test_pinned_file_is_the_seeded_offer_catalogue(db_session):
    raw = canonical_catalogue_bytes(db_session)
    assert hashlib.sha256(raw).hexdigest() == PINNED_SHA256
    assert raw == CATALOGUE_PATH.read_bytes()
    offers = load_pinned_offers()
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
    with pytest.raises(CatalogueChecksumError):
        load_pinned_offers()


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
            "is_active": True,
        },
        {
            "id": "offer-bareboat-split",
            "title": "Split",
            "legal_mode": "commercial_charter",
            "offer_type": "bareboat",
            "is_active": True,
        },
        {
            "id": "offer-withdrawn-leg",
            "title": "Withdrawn",
            "legal_mode": "co_navigation",
            "offer_type": "voyage_leg",
            "is_active": False,
        },
    ]
    picked = matching_offers(rows, offer_search_filters("search mode a voyage legs") or {})
    assert [row["id"] for row in picked] == ["offer-berry-leg-01"]


def test_a_bad_pin_lists_no_offers(monkeypatch):
    monkeypatch.setattr("app.offer_catalogue.PINNED_SHA256", "0" * 64)
    assert pinned_search_reply("Search offers") is None
    assert pinned_search_reply("List voyage legs") is None


def test_a_seed_copy_says_it_is_not_the_live_catalogue():
    reply = pinned_search_reply("Search offers")
    assert reply is not None
    assert "copy of the seed, not the live catalogue" in reply
    assert "copie du seed, pas le catalogue en ligne" in reply
    assert "offer-bareboat-split" in reply
    assert "offer-berry-leg-01" not in reply
    assert PINNED_SHA256 not in reply
    listed = [line for line in reply.splitlines() if "(offer-" in line]
    assert len(listed) == SEARCH_LIMIT
    assert "matching_count: 38" in reply


def test_example_listings_keep_the_site_label():
    offers = load_pinned_offers()
    examples = [row for row in offers if row["catalog_kind"] == "example"]
    others = [row for row in offers if row["catalog_kind"] != "example"]
    assert len(examples) == 6
    assert len(others) == 32
    bareboats = pinned_search_reply("Search Mode B bareboats")
    assert bareboats is not None
    for row in examples:
        if row["offer_type"] == "bareboat":
            assert f"{row['title']} ({row['id']}) — Example listing / Exemple" in bareboats
    expedition = pinned_search_reply("Search offers")
    assert expedition is not None
    assert "offer-berry-cabin-01" in expedition
    assert "offer-berry-cabin-01) — Example listing" not in expedition


def test_a_tool_less_search_reads_the_seed_copy():
    choice = rules_choice(_search_body())
    content = choice["message"]["content"]
    assert "Local offer catalogue (SHA-256 checksum)" in content
    assert "matching_count: 38" in content
    assert "offer-bareboat-helsinki" in content
    assert "Example listing / Exemple" in content


def test_an_empty_seed_copy_names_both_languages(monkeypatch):
    monkeypatch.setattr("app.offer_catalogue.load_pinned_offers", lambda: [])
    reply = pinned_search_reply("Search offers")
    assert reply is not None
    assert "No matching records. Aucun enregistrement correspondant." in reply


def _search_body(*tool_names: str) -> ModelRequest:
    return ModelRequest(
        model="browser-model",
        messages=[{"role": "user", "content": "Search offers"}],
        tools=[
            {"type": "function", "function": {"name": name, "parameters": {}}}
            for name in tool_names
        ],
        stream=False,
    )


def test_a_live_search_tool_stays_ahead_of_the_seed_copy():
    choice = rules_choice(_search_body("website_search_offers"))
    message = choice["message"]
    assert message["tool_calls"][0]["function"]["name"] == "website_search_offers"
    assert "offer-berry-leg-01" not in message["tool_calls"][0]["function"]["arguments"]


def test_a_checksum_mismatch_keeps_the_deterministic_reply(monkeypatch):
    monkeypatch.setattr("app.offer_catalogue.PINNED_SHA256", "0" * 64)
    choice = rules_choice(_search_body())
    content = choice["message"]["content"]
    assert "offer-berry-leg-01" not in content
    assert "Offline assistant" in content
    assert "catalogue en ligne" not in content
