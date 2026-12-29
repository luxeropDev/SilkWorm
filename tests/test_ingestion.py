import pytest

from config.settings import REQUIRED_COLUMNS
from core.ingestion.loader import DataFileError
from core.ingestion.statistics import describe
from core.ingestion.validator import ingest
from tests.conftest import HEADER, make_csv

GOOD = "T1,2030-01-01 10:00:00,A,B,1000,card,Testville,100"


def test_valid_file_and_statistics():
    data = ingest(make_csv(GOOD, "T2,2030-01-02 10:00:00,B,C,3000,web,Testville,200"))
    stats = describe(data.valid)
    assert (stats.transactions, stats.accounts, stats.volume, stats.mean_amount) == (2, 3, 4000, 2000)
    assert str(stats.first) == "2030-01-01 10:00:00"
    assert data.invalid.empty and data.warnings == []


def test_column_order_case_and_extra_columns_do_not_matter():
    header = ",".join(reversed(REQUIRED_COLUMNS)).upper() + ",note"
    data = ingest(make_csv("100,Testville,card,1000,B,A,2030-01-01 10:00:00,T1,hello", header=header))
    row = data.valid.iloc[0]
    assert (row.transaction_id, row.sender_account, row.receiver_account, row.amount) == ("T1", "A", "B", 1000)
    assert any("note" in warning for warning in data.warnings)


def test_missing_columns_are_named():
    with pytest.raises(DataFileError, match="amount"):
        ingest(make_csv("T1,x", header="transaction_id,timestamp"))


@pytest.mark.parametrize("row, problem", [
    ("T2,not-a-date,A,B,1000,card,X,1", "неверная дата или время"),
    ("T2,2030-13-45 10:00:00,A,B,1000,card,X,1", "неверная дата или время"),
    ("T2,2030-01-01 10:00:00,A,B,abc,card,X,1", "сумма не является числом"),
    ("T2,2030-01-01 10:00:00,A,B,inf,card,X,1", "сумма не является числом"),
    ("T2,2030-01-01 10:00:00,A,B,-5,card,X,1", "сумма не больше нуля"),
    ("T2,2030-01-01 10:00:00,A,B,0,card,X,1", "сумма не больше нуля"),
    ("T2,2030-01-01 10:00:00,,B,1000,card,X,1", "нет sender_account"),
    (",2030-01-01 10:00:00,A,B,1000,card,X,1", "нет transaction_id"),
    ("T1,2030-01-01 11:00:00,A,B,1000,card,X,1", "повтор transaction_id"),
    ("T2,2030-01-01 10:00:00,A,B", "неверное число полей"),
])
def test_bad_rows_are_quarantined_with_a_reason(row, problem):
    data = ingest(make_csv(GOOD, row))
    assert data.valid["transaction_id"].tolist() == ["T1"]
    assert data.invalid["problem"].tolist() == [problem]
    assert data.invalid["source_line"].tolist() == [3]
    assert data.total_rows == 2


def test_invalid_row_does_not_reserve_its_identifier():
    data = ingest(make_csv("T1,broken,A,B,1000,card,X,1", GOOD))
    assert data.valid["transaction_id"].tolist() == ["T1"]
    assert data.invalid["problem"].tolist() == ["неверная дата или время"]


def test_optional_context_is_kept_with_a_warning():
    data = ingest(make_csv("T1,2030-01-01 10:00:00,A,A,1000,,,"))
    assert data.valid.loc[0, ["channel", "city"]].tolist() == ["не указан", "не указан"]
    assert len(data.warnings) == 4  # channel, city, age, self-transfer


def test_identifiers_keep_leading_zeros_and_na_like_text():
    data = ingest(make_csv("000123,2030-01-01 10:00:00,007,NA,1000,card,X,1"))
    assert data.valid.loc[0, ["transaction_id", "sender_account", "receiver_account"]].tolist() == ["000123", "007", "NA"]


@pytest.mark.parametrize("content", [
    b"", b"   \n\n", HEADER.encode(), b"\x89PNG\x00\x00\x01\x02", b"just some text", b'"unterminated,\nquote',
    make_csv("T1,bad,A,B,bad,card,X,1"),
])
def test_unusable_files_raise_a_readable_error(content):
    with pytest.raises(DataFileError) as error:
        ingest(content)
    message = str(error.value)
    assert len(message) > 15 and message[0] in "ФПВНКС"  # a Russian sentence, not a Python error


def test_huge_amounts_do_not_overflow():
    data = ingest(make_csv(GOOD, "T2,2030-01-01 11:00:00,A,B,1e30,card,X,1"))
    assert data.valid["amount"].tolist() == [1000, 1e30]


def test_missing_values_in_required_fields_are_all_reported():
    data = ingest(make_csv(GOOD, "T2,,,,,card,X,1"))
    assert data.problem_counts() == {
        "нет sender_account": 1, "нет receiver_account": 1, "неверная дата или время": 1, "сумма не является числом": 1}


def test_semicolons_bom_and_cp1251():
    header = HEADER.replace(",", ";")
    body = f"{header}\nT1;01.02.2030 10:00:00;A;B;1 000;card;Алматы;5"
    for encoded in (body.encode("utf-8-sig"), body.encode("cp1251")):
        row = ingest(encoded).valid.iloc[0]
        assert (row.city, row.amount, row.timestamp.month) == ("Алматы", 1000, 2)


def test_organizer_dataset(organizer_bytes):
    data = ingest(organizer_bytes)
    assert len(data.valid) == 1000 and data.invalid.empty and data.warnings == []


def test_hidden_characters_and_endless_identifiers_are_rejected():
    dataset = ingest(make_csv(f"T1,2030-01-01,{'A' * 65},B,10,card,X,1", "T2,2030-01-01,A\u202eB,C,10,card,X,1", "T3,2030-01-01,A,B,10,card,X,1"))
    assert dataset.valid["transaction_id"].tolist() == ["T3"]
    assert dataset.problem_counts() == {"недопустимый идентификатор": 2}


def test_too_many_rows_are_refused(monkeypatch):
    monkeypatch.setattr("core.ingestion.loader.MAX_ROWS", 2)
    with pytest.raises(DataFileError, match="Разделите"):
        ingest(make_csv(*(f"T{n},2030-01-01,A,B,10,card,X,1" for n in range(3))))


def test_pipe_delimiter_and_direction_counts():
    content = make_csv("T1,2030-01-01,A,B,10,card,X,1", "T2,2030-01-01,A,C,10,card,X,1").replace(b",", b"|")
    stats = describe(ingest(content).valid)
    assert (stats.senders, stats.receivers, stats.accounts) == (1, 2, 3)
