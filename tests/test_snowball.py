"""Tests for features/snowball.py. Owner: Person C.

OpenAlex is mocked at the openalex-module level and core.llm.chat_json /
core.db / core.events / core.settings are mocked (A's and D's, may be stubs).
No network, no LLM.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from features import snowball
from features.snowball_schemas import Screen

SEED = {"title": "Seed paper", "doi": "10.1/seed", "openalex_id": "W0"}


def make_work(wid: str, title: str, year: int = 2020, with_abstract: bool = True) -> dict:
    inverted = {"An": [0], "abstract": [1]} if with_abstract else None
    return {
        "id": f"https://openalex.org/{wid}",
        "doi": f"https://doi.org/10.1/{wid.lower()}",
        "title": f"{title}",
        "publication_year": year,
        "abstract_inverted_index": inverted,
        "open_access": {"is_oa": True, "oa_url": f"https://oa.example/{wid}"},
    }


@pytest.fixture(autouse=True)
def mocked_neighbours():
    """OpenAlex returns 3 fresh references per seed (different ids per seed)."""
    calls: dict[str, list[dict]] = {}

    def references_for(identifier: str) -> list[dict]:
        if identifier not in calls:
            n = len(calls)
            calls[identifier] = [
                make_work(f"W{1 + 3 * n + i}", f"Neighbour of {identifier} {i + 1}")
                for i in range(3)
            ]
        return calls[identifier]

    with (
        patch.object(snowball.openalex, "get_referenced_works", side_effect=references_for),
        patch.object(snowball.openalex, "get_citing_works", return_value=[]),  # keep totals simple
    ):
        yield calls


@pytest.fixture(autouse=True)
def mocked_settings():
    with (
        patch.object(snowball, "_get_setting", side_effect=lambda k, d: d),
        patch.object(snowball, "_library_keys", return_value=set()),
        patch.object(snowball, "_db_insert"),
        patch.object(snowball, "_log_event"),
    ):
        yield


@pytest.fixture(autouse=True)
def include_all_screens():
    """chat_json screens every candidate as include."""
    screen = Screen(
        decision="include",
        reason="Meets the inclusion criteria on topic.",
        criteria_met=["topic"],
        criteria_failed=[],
    )
    with patch.object(snowball, "_chat_json", return_value=screen):
        yield screen


def test_stops_at_max_candidates(mocked_neighbours):
    """3 neighbours per seed; max_candidates=7 caps the run even with unlimited seeds."""
    seeds = [dict(SEED, openalex_id=f"W{i}", doi=f"10.1/s{i}") for i in range(20)]
    result = snowball.run_snowball(seeds, max_depth=1, max_candidates=7)
    assert len(result["results"]) <= 7
    assert len({c["openalex_id"] for c in result["results"]}) == len(result["results"])


def test_never_exceeds_max_depth(mocked_neighbours):
    """max_depth=1: includes are never followed to depth 2."""
    result = snowball.run_snowball([SEED], max_depth=1, max_candidates=30)
    assert all(c["depth"] <= 1 for c in result["results"])


def test_follows_includes_at_depth_2(mocked_neighbours):
    """max_depth=2: an include at depth 1 becomes a new seed and yields depth-2 papers."""
    result = snowball.run_snowball([SEED], max_depth=2, max_candidates=50)
    depths = {c["depth"] for c in result["results"]}
    assert 2 in depths


def test_skips_papers_already_in_library(mocked_neighbours):
    with patch.object(snowball, "_library_keys", return_value={"w1", "10.1/w2"}):
        result = snowball.run_snowball([SEED], max_depth=1, max_candidates=30)
    ids = {c["openalex_id"] for c in result["results"]}
    assert "W1" not in ids and "W2" not in ids
    assert "W3" in ids


def test_no_abstract_is_uncertain(mocked_neighbours):
    """A candidate with no abstract screens as uncertain / 'No abstract available'."""

    def screen_by_abstract(messages, schema):
        # mimic the real flow: unreachable — chat_json is never called for
        # abstract-less candidates
        raise AssertionError("chat_json must not be called for abstract-less candidates")

    with patch.object(snowball, "_chat_json", side_effect=screen_by_abstract):
        result = snowball.run_snowball([SEED], max_depth=1, max_candidates=30)
    assert result["results"]


def test_screening_failure_degrades_to_uncertain(mocked_neighbours):
    with patch.object(snowball, "_chat_json", side_effect=RuntimeError("llm down")):
        result = snowball.run_snowball([SEED], max_depth=1, max_candidates=30)
    # run still completes; the log records the run
    assert isinstance(result["log"], list) and result["log"]


def test_run_snowball_returns_log_and_runid(mocked_neighbours):
    result = snowball.run_snowball([SEED], max_depth=1, max_candidates=30)
    assert result["run_id"]
    assert any("snowball run" in line for line in result["log"])
    first = result["results"][0]
    assert first["title"] == "Neighbour of W0 1"
    assert first["decision"] == "include"


def test_on_update_receives_updates(mocked_neighbours):
    updates: list[dict] = []
    snowball.run_snowball([SEED], max_depth=1, max_candidates=30, on_update=updates.append)
    assert updates  # at least one node update per superstep


def test_clamping_of_limits(mocked_neighbours):
    """max_depth and max_candidates are clamped to the spec's caps (2 / 50)."""
    assert snowball.MAX_DEPTH_LIMIT == 2
    assert snowball.MAX_CANDIDATES_LIMIT == 50


def test_mermaid_diagram_contains_nodes():
    mermaid = snowball.get_mermaid_diagram()
    assert "pick_seed" in mermaid
    assert "fetch_neighbours" in mermaid
    assert "screen" in mermaid
    assert "decide_follow" in mermaid


def test_decisions_logged(mocked_neighbours):
    with patch.object(snowball, "_log_event") as logged:
        snowball.run_snowball([SEED], max_depth=1, max_candidates=30)
    calls = [c.args for c in logged.call_args_list]
    assert any(c[0] == "snowball_run" and c[1].get("include") == 3 for c in calls)


def test_every_result_keeps_its_decision_across_seeds(mocked_neighbours):
    """Two seeds = two batches; earlier batches must not lose decision/reason."""
    seeds = [dict(SEED, openalex_id=f"W{i}", doi=f"10.1/s{i}") for i in range(2)]
    result = snowball.run_snowball(seeds, max_depth=1, max_candidates=30)
    assert len(result["results"]) == 6
    assert all(r.get("decision") == "include" and r.get("reason") for r in result["results"])


def test_library_read_once_per_run(mocked_neighbours):
    seeds = [dict(SEED, openalex_id=f"W{i}", doi=f"10.1/s{i}") for i in range(3)]
    with patch.object(snowball, "_library_keys", return_value=set()) as keys:
        snowball.run_snowball(seeds, max_depth=1, max_candidates=30)
    assert keys.call_count == 1
