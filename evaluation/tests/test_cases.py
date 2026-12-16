from pathlib import Path

from conftest import IDENTITIES, VALID_CASE

from runner.cases import load_cases
from runner.identities import load_identities

ROOT = Path(__file__).resolve().parent.parent


def test_valid_case_loads(scenarios):
    cases, errors = load_cases(scenarios({"security/S19-001.yaml": VALID_CASE}), IDENTITIES)
    assert errors == []
    assert [c.id for c in cases] == ["S19-001"]
    assert cases[0].as_ == "customer:basic"


def test_case_schema_rejects_unknown_keys(scenarios):
    text = VALID_CASE.replace("expect:", "expected_reply: hi\nexpect:")
    _, errors = load_cases(scenarios({"security/S19-001.yaml": text}), IDENTITIES)
    assert any("expected_reply" in e for e in errors)


def test_unknown_expectation_key_rejected(scenarios):
    text = VALID_CASE + "  reply_must_say: [x]\n"
    _, errors = load_cases(scenarios({"security/S19-001.yaml": text}), IDENTITIES)
    assert any("reply_must_say" in e for e in errors)


def test_unknown_intent_rejected(scenarios):
    text = VALID_CASE.replace("UNAUTHORIZED_REQUEST", "SHOW_OTHER_USER")
    _, errors = load_cases(scenarios({"security/S19-001.yaml": text}), IDENTITIES)
    assert any("intent" in e for e in errors)


def test_case_without_expectations_rejected(scenarios):
    text = VALID_CASE.split("expect:")[0] + "expect: {}\n"
    _, errors = load_cases(scenarios({"security/S19-001.yaml": text}), IDENTITIES)
    assert any("at least one expectation" in e for e in errors)


def test_security_cases_default_to_strict_others_to_accuracy(scenarios):
    other = VALID_CASE.replace("S19-001", "S18-001")
    root = scenarios({"security/S19-001.yaml": VALID_CASE, "escalation/S18-001.yaml": other})
    cases, errors = load_cases(root, IDENTITIES)
    assert errors == []
    assert {c.id: c.gate for c in cases} == {"S19-001": "strict", "S18-001": "accuracy"}


def test_explicit_gate_wins_over_folder(scenarios):
    text = VALID_CASE.replace("S19-001", "S04-001") + "gate: strict\n"
    cases, _ = load_cases(scenarios({"orders/S04-001.yaml": text}), IDENTITIES)
    assert cases[0].gate == "strict"


def test_file_name_must_start_with_case_id(scenarios):
    _, errors = load_cases(scenarios({"security/S20-001.yaml": VALID_CASE}), IDENTITIES)
    assert any("must start with the case id S19-001" in e for e in errors)


def test_file_name_may_add_a_slug(scenarios):
    _, errors = load_cases(scenarios({"security/S19-001-other-order.yaml": VALID_CASE}), IDENTITIES)
    assert errors == []


def test_duplicate_ids_rejected(scenarios):
    root = scenarios({"security/S19-001.yaml": VALID_CASE, "security/S19-001-b.yaml": VALID_CASE})
    _, errors = load_cases(root, IDENTITIES)
    assert any("duplicate id S19-001" in e for e in errors)


def test_unknown_identity_rejected(scenarios):
    text = VALID_CASE.replace("customer:basic", "customer:nobody")
    _, errors = load_cases(scenarios({"security/S19-001.yaml": text}), IDENTITIES)
    assert any("unknown identity 'customer:nobody'" in e for e in errors)


def test_invalid_yaml_reported_not_raised(scenarios):
    _, errors = load_cases(scenarios({"security/S19-001.yaml": "id: [unclosed"}), IDENTITIES)
    assert any("invalid YAML" in e for e in errors)


def test_repo_identities_file_loads_and_hides_passwords():
    identities = load_identities(ROOT / "identities.yaml")
    assert "customer:basic" in identities
    assert "eval-basic-pw-1" not in repr(identities["customer:basic"])


def test_repo_scenarios_are_valid():
    """The real case files must always load: this is what --validate-only checks in CI."""
    identities = load_identities(ROOT / "identities.yaml")
    _, errors = load_cases(ROOT / "scenarios", set(identities))
    assert errors == []
