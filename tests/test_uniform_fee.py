from core.analytics.pipeline import analyze
from core.ingestion.validator import ingest


def path(ledger, *amounts, prefix="U"):
    for step, amount in enumerate(amounts):
        ledger.add(f"{prefix}{step}", f"2030-01-10 {12 + step}:00", f"{prefix}ACC{step}", f"{prefix}ACC{step + 1}", amount)
    return analyze(ledger.frame())


def found(result):
    return [item for item in result.findings if item.kind == "uniform_fee"]


def test_equal_rate_is_found_and_explained(ledger):
    result = path(ledger, 400_000, 388_000, 376_400, 365_100)
    finding, = found(result)
    assert finding.accounts == ("UACC1", "UACC2", "UACC3") and "3,0" in finding.title
    assert all("uniform_fee" in result.transaction_risk[f"U{n}"].indicators for n in range(4))
    # The ends of the path did not set a rate.
    assert "uniform_fee" not in result.account_risk["UACC0"].indicators
    assert "uniform_fee" in result.account_risk["UACC2"].indicators


def test_ordinary_chain_has_no_common_rate(ledger):
    result = path(ledger, 400_000, 388_000, 370_000, 362_000)
    assert not found(result) and any(item.kind == "chain" for item in result.findings)


def test_forwarding_everything_is_not_a_rate(ledger):
    assert not found(path(ledger, 400_000, 400_000, 400_000, 400_000))


def test_two_intermediaries_are_weaker_evidence(ledger):
    finding, = found(path(ledger, 400_000, 388_000, 376_400))
    assert finding.strength < 0.75


def test_organizer_cases(organizer_bytes):
    result = analyze(ingest(organizer_bytes).valid)
    assert sorted(len(item.accounts) for item in found(result)) == [2, 3, 4]
    # An independent ground: the rate sharpens a scheme but does not raise anything on its own.
    assert all({"chain", "circular"} & set(result.transaction_risk[tx].indicators) for item in found(result) for tx in item.transaction_ids)
