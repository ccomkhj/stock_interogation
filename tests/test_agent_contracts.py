"""The agent prompts, the schema doc and the renderer describe one contract.

Nothing in a hunt reads `docs/verdict-schema.md` at runtime. The personas have no `Read` tool
at all, so the standard of proof and the confidence rubric have to be written into each agent
file, and three copies of a rule drift into three rules — usually silently, and usually only
visible months later as a run whose verdicts are not comparable to the last one's.

These tests pin the parts that must agree: the gate names, the confidence ladder's countable
thresholds, the rubric block the four personas share verbatim, and the ownership of the price
seat — the one gate no persona would cover unless it is somebody's explicit job.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
AGENTS = REPO_ROOT / "agents"
SCHEMA = REPO_ROOT / "docs" / "verdict-schema.md"
RENDERER = REPO_ROOT / "scripts" / "render_report.py"

PERSONAS = ("forensic-accountant", "moat-analyst", "short-seller", "contrarian")
GATES = (
    "accountant_survives",
    "moat_intact",
    "catalyst_named",
    "bear_case_answered",
    "margin_of_safety",
)
RUBRIC_HEADING = "## Confidence — by rubric, not by feel"


def text_of(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def flowed(path: Path) -> str:
    """One file with its line wrapping collapsed, so assertions can quote a whole sentence."""
    return re.sub(r"\s+", " ", text_of(path))


def rubric_of(path: Path) -> str:
    """The shared confidence rubric block: its heading up to the next heading."""
    body = text_of(path)
    start = body.index(RUBRIC_HEADING)
    end = body.index("\n## ", start + len(RUBRIC_HEADING))
    return body[start:end]


# --- the five gates ---------------------------------------------------------


@pytest.mark.parametrize("gate", GATES)
def test_every_gate_is_named_in_the_judge_prompt_the_schema_and_the_renderer(gate):
    assert gate in text_of(AGENTS / "judge.md"), f"the judge cannot set a gate it is not told about: {gate}"
    assert gate in text_of(SCHEMA)
    assert gate in text_of(RENDERER), "a gate the renderer does not know is a gate nothing checks"


def test_the_renderer_checks_exactly_the_gates_the_schema_pins():
    declared = re.search(r"TEMPORARY_GATES = \((.*?)\)", text_of(RENDERER), re.DOTALL)
    assert declared, "the renderer no longer declares TEMPORARY_GATES"

    assert tuple(re.findall(r'"([a-z_]+)"', declared.group(1))) == GATES


def test_the_judge_is_the_only_agent_that_decides_gates():
    """A persona asserting a gate would be answering the judge's question, not its own."""
    for persona in PERSONAS:
        body = text_of(AGENTS / f"{persona}.md")
        assert "temporary_gates" not in body, f"{persona} should not be setting the judge's gates"


# --- the confidence rubric --------------------------------------------------


def test_the_four_personas_share_one_rubric_verbatim():
    rubrics = {persona: rubric_of(AGENTS / f"{persona}.md") for persona in PERSONAS}
    reference = rubrics["forensic-accountant"]

    for persona, rubric in rubrics.items():
        assert rubric == reference, (
            f"{persona}'s confidence rubric has drifted from the others -- the judge compares "
            "these levels against each other, so they have to mean the same thing"
        )


def test_the_rubric_defines_the_terms_it_ranks_on():
    rubric = rubric_of(AGENTS / "forensic-accountant.md")

    for term in ("Load-bearing claim", "Primary source", "Stale"):
        assert term in rubric, f"the rubric ranks on {term!r} without defining it"
    for level in ('`high`', '`medium`', '`low`'):
        assert level in rubric


def test_the_evidence_count_for_high_confidence_matches_the_renderers():
    threshold = re.search(r"HIGH_CONFIDENCE_EVIDENCE = (\d+)", text_of(RENDERER))
    assert threshold, "the renderer no longer declares HIGH_CONFIDENCE_EVIDENCE"
    count = int(threshold.group(1))

    rubric = rubric_of(AGENTS / "forensic-accountant.md")
    assert f"at least {count} entries" in rubric, (
        f"the renderer refuses `high` under {count} evidence entries; the rubric the agents "
        "read has to ask for the same number"
    )
    assert f"at least {count} entries" in text_of(SCHEMA)


def test_the_judge_confidence_caps_are_written_where_the_judge_will_read_them():
    judge = text_of(AGENTS / "judge.md")

    assert "lower of the `moat-analyst`'s and the" in judge
    assert "caps at `medium`" in judge


# --- the standard of proof --------------------------------------------------


def test_every_agent_carries_the_asymmetry_between_the_verdicts():
    """The bar on TEMPORARY is the whole point; an agent that never saw it cannot hold it."""
    claims_proof = {
        "judge.md": "must be **proven**",
        "moat-analyst.md": "the claim that needs proving",
        "contrarian.md": "requires a mechanism",
        "short-seller.md": "two ways a bear case fails",
        "forensic-accountant.md": "also a claim requiring proof",
    }
    for name, phrase in claims_proof.items():
        assert phrase in text_of(AGENTS / name), f"{name} no longer states its standard of proof"


def test_the_schema_states_the_null_hypothesis_the_agents_are_held_to():
    schema = text_of(SCHEMA)

    assert "null hypothesis" in schema
    assert "absence of\nevidence of impairment is not evidence of cyclicality" in schema


def test_the_price_seat_is_assigned_to_the_contrarian_and_tested_by_the_short_seller():
    """The only gate about the shares rather than the business needs an owner, or it is skipped."""
    contrarian = flowed(AGENTS / "contrarian.md")
    assert "panel's only price seat" in contrarian
    assert "figure on normalised earnings power or asset value" in contrarian
    assert "State the discount." in contrarian

    short_seller = flowed(AGENTS / "short-seller.md")
    assert "Whether the price already discounts you" in short_seller


def test_the_report_says_what_a_temporary_verdict_is_not():
    """The verdict is read as a buy signal unless the artifact itself says otherwise."""
    template = (REPO_ROOT / "templates" / "report.html").read_text(encoding="utf-8")

    assert "not a recommendation to buy" in template
