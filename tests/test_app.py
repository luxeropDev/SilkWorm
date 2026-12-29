"""End-to-end smoke tests: every page runs against the real pipeline."""

import pytest
from streamlit.testing.v1 import AppTest

from config.settings import DISCLAIMER, ORGANIZER_DATASET, PROJECT_ROOT
from tests.conftest import make_csv

PAGES = ["overview", "data_explorer", "risk_intelligence", "network", "account", "quality", "export"]


def page_script(module: str):
    from importlib import import_module

    import streamlit as st

    from ui import state
    state.initialise()
    st.session_state.pages = {}
    import_module(f"ui.views.{module}").render()


def run(module: str, **session) -> AppTest:
    app = AppTest.from_function(page_script, args=(module,), default_timeout=60)
    for key, value in session.items():
        app.session_state[key] = value
    return app.run()


@pytest.fixture(autouse=True)
def _needs_dataset(request, monkeypatch):
    for name in ("SILKWORM_LLM_API_KEY", "SILKWORM_LLM_BASE_URL", "SILKWORM_LLM_MODEL"):
        monkeypatch.setenv(name, "")  # an empty value also wins over a developer's .env
    if "without_data" not in request.node.name and not ORGANIZER_DATASET.exists():
        pytest.skip("organizer dataset is not available")


def test_application_starts():
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception
    assert app.title[0].value == "SilkWorm"
    labels = [link.proto.label for link in app.get("page_link")]
    assert {"Обзор", "Анализ данных", "Анализ рисков", "Исследование связей", "Анализ счёта", "Экспорт и отчёты", "Качество"} <= set(labels)


@pytest.mark.parametrize("module", PAGES)
def test_page_renders(module):
    app = run(module)
    assert not app.exception and app.title


@pytest.mark.parametrize("module", PAGES)
def test_page_without_data_shows_an_empty_state(module):
    app = run(module, content=None, digest=None, source_name=None)
    assert not app.exception and app.title


@pytest.mark.parametrize("mode", ["neighborhood", "flows", "communities", "bridge"])
def test_network_modes(mode):
    assert not run("network", network_mode=mode).exception


def test_page_with_a_minimal_dataset():
    """One ordinary transaction: no findings, no history, no flows."""
    import hashlib
    content = make_csv("T1,2030-01-01 10:00:00,A,B,1000,card,X,")
    session = dict(content=content, digest=hashlib.sha256(content).hexdigest(), source_name="tiny.csv")
    for module in PAGES:
        app = run(module, **session)
        assert not app.exception, module
    assert not run("network", network_mode="flows", **session).exception


def test_risk_filters_and_configuration():
    app = run("risk_intelligence")
    app.session_state["filter_kinds"] = ["circular"]
    app.run()
    assert len(app.dataframe[0].value) == 7
    app.slider[0].set_value(10)
    next(button for button in app.button if button.label == "Применить и пересчитать").click().run()
    assert not app.exception
    assert app.session_state["config"].weight_amount == 0.10


def test_account_selection_is_shown():
    app = run("account", account="ACC0188")
    assert app.selectbox[0].value == "ACC0188"
    app.selectbox[0].select("ACC0109").run()
    assert not app.exception and app.session_state["account"] == "ACC0109"


def test_disclaimer_text_is_the_agreed_one():
    assert "не доказательство преступления" in DISCLAIMER


def test_organizer_dataset_is_recognised_by_content():
    """A different file with the same name must not be presented as the organizer dataset."""
    import hashlib
    content = make_csv("T1,2030-01-01 10:00:00,A,B,1000,card,X,1")
    other = run("data_explorer", content=content, digest=hashlib.sha256(content).hexdigest(), source_name=ORGANIZER_DATASET.name)
    assert any(button.label == "Вернуть набор организаторов" for button in other.button)
    assert not any(button.label == "Вернуть набор организаторов" for button in run("data_explorer").button)


@pytest.mark.parametrize(("content", "message"), [
    (b"", "Файл пуст"), (b"\x89PNG\x00\x00", "двоичный файл"), (b"transaction_id,timestamp\nT1,x\n", "Не хватает обязательных колонок"),
])
def test_unreadable_upload_keeps_the_previous_dataset(content, message):
    app = run("data_explorer")
    digest = app.session_state["digest"]
    app.file_uploader[0].upload("broken.csv", content, "text/csv").run()
    assert not app.exception
    assert any(message in error.value for error in app.error)
    assert app.session_state["digest"] == digest


def test_failing_page_shows_a_message_instead_of_a_traceback(monkeypatch):
    from ui.views import overview

    def fail():
        raise RuntimeError("internal detail")
    monkeypatch.setattr(overview, "render", fail)
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception
    assert "Не удалось показать раздел" in app.error[0].value
    assert "internal detail" not in app.error[0].value


def press(app, label):
    next(button for button in app.button if button.label == label).click().run()
    assert not app.exception
    return app


def test_marking_for_review_reaches_the_journal():
    app = press(run("account", account="ACC0188"), "Отметить для проверки")
    app.text_input[0].set_value("позвонить владельцу").run()
    assert app.session_state["reviews"] == {("Счёт", "ACC0188"): "позвонить владельцу"}
    kept = {name: app.session_state[name] for name in ("content", "digest", "source_name", "reviews")}
    journal = run("export", **kept)
    assert any("Заметка" in frame.value and frame.value.at[0, "Номер"] == "ACC0188" for frame in journal.dataframe)
    assert not press(app, "Снять отметку").session_state["reviews"]


def test_no_control_blocks_or_accuses():
    for module in PAGES:
        labels = " ".join(button.label.lower() for button in run(module).button)
        assert not any(word in labels for word in ("блокир", "замороз", "винов"))


def test_assistant_without_a_key_says_so_and_shows_what_would_be_sent():
    app = run("account", account="ACC0223")
    assert any("не подключён" in info.value for info in app.info)
    assert "ACC0" not in app.code[0].value and '"S1"' in app.code[0].value
    assert not any("Составить черновик" in button.label for button in app.button)


def test_assistant_failure_is_a_message(monkeypatch):
    monkeypatch.setenv("SILKWORM_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("SILKWORM_LLM_MODEL", "m")
    app = press(run("account", account="ACC0223"), "Составить черновик справки")
    assert "Не удалось связаться" in app.error[0].value


def test_educational_wallets_are_shown():
    app = press(run("network", network_mode="bridge"), "Показать учебный пример")
    assert any("ACC0177" in str(box.options) for box in app.selectbox)


def test_organizer_labels_are_never_invented():
    app = run("quality", quality_view="labels")
    assert any("Разметка организаторов недоступна" in info.value for info in app.info)


def test_sensitivity_page():
    app = press(run("quality", quality_view="sensitivity"), "Проверить устойчивость")
    assert len(app.dataframe[0].value) > 25


def test_unusual_operations_without_a_rule():
    app = run("risk_intelligence")
    app.toggle[0].set_value(True).run()
    table = app.dataframe[0].value
    assert not app.exception and len(table) and (table["risk_score"] < 40).all()
