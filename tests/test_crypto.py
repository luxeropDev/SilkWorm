import pytest

from config.settings import PROJECT_ROOT
from core.analytics.pipeline import analyze
from core.crypto.bridge import find_cross_paths, find_hypotheses
from core.crypto.transfers import COLUMNS, OWNER_COLUMNS, ingest_crypto
from core.ingestion.loader import DataFileError

HEADER = ",".join([*COLUMNS, *OWNER_COLUMNS])


def data(*rows, header=HEADER, accounts=("A", "HUB", "EXIT", "Z")):
    return ingest_crypto("\n".join([header, *rows]).encode(), set(accounts))


@pytest.fixture
def bank(ledger):
    ledger.add("B1", "2030-01-10 12:00", "A", "HUB", 500_000).add("B2", "2030-01-11 09:00", "EXIT", "Z", 480_000)
    return analyze(ledger.frame()).transactions


ROUTE = ("K1,2030-01-10 13:00,W1,W2,1000,usdt,HUB,", "K2,2030-01-10 14:00,W2,W3,990,USDT,,", "K3,2030-01-10 15:00,W3,W4,980,USDT,,EXIT")


def test_bad_rows_are_kept_with_reasons():
    found = data("K1,2030-01-10 13:00,W1,W2,10,USDT,,", "K1,2030-01-10 13:00,W1,W2,10,USDT,,", "K2,never,W1,W2,10,USDT,,",
                 "K3,2030-01-10,W1,W1,10,USDT,,", "K4,2030-01-10,W1,W2,-1,USDT,,", "K5,2030-01-10,,W2,1,USDT,,",
                 "K6,2030-01-10,W1,W2,x,,,", "too,few")
    assert len(found.valid) == 1 and len(found.invalid) == 7
    assert {"повтор transaction_id", "нет кошелька", "отправитель и получатель совпадают", "неверное число полей"} <= set(found.problem_counts())


def test_file_level_errors():
    with pytest.raises(DataFileError, match="sender_wallet"):
        ingest_crypto(b"a,b\n1,2\n", set())
    with pytest.raises(DataFileError, match="Корректных крипто-переводов"):
        data("K1,never,W1,W2,1,USDT,,")


def test_owner_columns_are_optional_and_unknown_accounts_are_reported():
    plain = data("K1,2030-01-10,W1,W2,1,USDT", header=",".join(COLUMNS))
    assert plain.owners.empty and any("подтверждённых связей" in text for text in plain.warnings)
    strange = data("K1,2030-01-10,W1,W2,1,USDT,NOBODY,")
    assert strange.owners.empty and any("NOBODY" in text for text in strange.warnings)


def test_path_crosses_both_worlds(bank):
    crypto = data(*ROUTE)
    path, = find_cross_paths(bank, crypto.valid, crypto.owners)
    assert [step.transaction_id for step in path.steps] == ["B1", "K1", "K2", "K3", "B2"]
    assert (path.entry_account, path.exit_account) == ("HUB", "EXIT")


def test_no_path_without_a_stated_owner(bank):
    crypto = data(*(row.replace("HUB", "") for row in ROUTE))
    assert find_cross_paths(bank, crypto.valid, crypto.owners) == []


@pytest.mark.parametrize("second", [
    "K2,2030-01-10 12:30,W2,W3,990,USDT,,",  # earlier than the first
    "K2,2030-01-10 14:00,W2,W3,990,BTC,,",  # another asset
    "K2,2030-01-10 14:00,W2,W3,300,USDT,,",  # most of the money stayed
])
def test_unrelated_transfers_do_not_continue_a_path(bank, second):
    crypto = data(ROUTE[0], second)
    assert find_cross_paths(bank, crypto.valid, crypto.owners) == []


def test_hypotheses_need_a_rate_and_never_create_owners(bank):
    crypto = data("K9,2030-01-10 13:00,W9,W8,1000,USDT,,")
    assert find_hypotheses(bank, crypto.valid, crypto.owners, {}).empty
    guess = find_hypotheses(bank, crypto.valid, crypto.owners, {"USDT": 500})
    assert guess[["bank_transaction", "wallet"]].values.tolist() == [["B1", "W9"]] and crypto.owners.empty
    assert find_cross_paths(bank, crypto.valid, crypto.owners) == []


def test_educational_sample(organizer_bytes):
    from core.ingestion.validator import ingest
    result = analyze(ingest(organizer_bytes).valid)
    crypto = ingest_crypto((PROJECT_ROOT / "samples" / "crypto_transfers.csv").read_bytes(), set(result.accounts.index))
    assert crypto.invalid.empty
    paths = find_cross_paths(result.transactions, crypto.valid, crypto.owners)
    assert paths[0].entry_account == "ACC0177" and paths[0].exit_account == "ACC0208"
