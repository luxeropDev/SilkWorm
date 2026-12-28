"""End-to-end smoke tests: every page runs against the real pipeline."""

import pytest
from streamlit.testing.v1 import AppTest

from config.settings import DISCLAIMER, ORGANIZER_DATASET, PROJECT_ROOT
from tests.conftest import make_csv

PAGES = ["overview", "data_explorer", "risk_intelligence", "network", "account", "export"]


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
def _needs_dataset(request):
    if "without_data" not in request.node.name and not ORGANIZER_DATASET.exists():
        pytest.skip("organizer dataset is not available")


def test_application_starts():
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception
    assert app.title[0].value == "SilkWorm"
    labels = [link.proto.label for link in app.get("page_link")]
    assert {"Обзор", "Анализ данных", "Анализ рисков", "Исследование связей", "Анализ счёта", "Экспорт и отчёты"} <= set(labels)


@pytest.mark.parametrize("module", PAGES)
def test_page_renders(module):
    app = run(module)
    assert not app.exception and app.title


@pytest.mark.parametrize("module", PAGES)
def test_page_without_data_shows_an_empty_state(module):
    app = run(module, content=None, digest=None, source_name=None)
    assert not app.exception and app.title


@pytest.mark.parametrize("mode", ["neighborhood", "flows", "communities"])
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
