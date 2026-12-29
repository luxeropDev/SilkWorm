from __future__ import annotations

import pandas as pd
import streamlit as st

from config.settings import HIGH_THRESHOLD
from core.analytics.pipeline import analyze
from core.evaluation import sensitivity
from core.evaluation.metrics import NO_LABELS, Metrics, by_scenario, evaluate, load_labels, precision_recall_points
from core.evaluation.synthetic import SCENARIO_LABELS, generate
from core.ingestion.loader import DataFileError
from core.export.results_exporter import table_csv
from core.text import number, percent, transactions
from ui import state
from ui.charts.figures import CONFIG, precision_recall_chart, sensitivity_chart
from ui.components.elements import header, no_data, panel, prose, strip

_SEEDS = range(1, 6)
_MODES = {"synthetic": "Синтетическая проверка", "labels": "Своя разметка", "sensitivity": "Устойчивость оценок"}


def _value(share: float | None) -> str:
    return "не определено" if share is None else f"{number(100 * share, 0 if share >= .1 or share == 0 else 1)}\u00a0%"


def _metrics(result: Metrics) -> None:
    strip([
        ("Точность (precision)", _value(result.precision), "отмеченных действительно подозрительны"),
        ("Полнота (recall)", _value(result.recall), "подозрительных найдено"),
        ("F1", "не определено" if result.f1 is None else number(result.f1, 2), "общая мера"),
        ("ROC-AUC", "не определено" if result.roc_auc is None else number(result.roc_auc, 3), "качество порядка"),
        ("Ложные тревоги", _value(result.false_positive_rate), "среди обычных операций"),
        ("Пропуски", _value(result.false_negative_rate), "среди подозрительных"),
    ])


def _errors(result: Metrics) -> None:
    st.dataframe(pd.DataFrame({
        "На самом деле": ["Подозрительные", "Обычные"],
        f"Оценка {HIGH_THRESHOLD} и выше": [result.true_positive, result.false_positive],
        f"Оценка ниже {HIGH_THRESHOLD}": [result.false_negative, result.true_negative]}), hide_index=True)


@st.cache_resource(show_spinner="Рассчитываем синтетические наборы")
def _synthetic(config):
    """The current parameters on five generated datasets; the first one is shown in detail."""
    runs = []
    for seed in _SEEDS:
        sample = generate(seed)
        table = analyze(sample.transactions, config).transactions
        scores = table.set_index("transaction_id")["risk_score"]
        runs.append((evaluate(scores, sample.truth.set_index("transaction_id")["is_suspicious"]), scores, sample.truth,
                     table.set_index("transaction_id")["ml_percentile"]))
    return runs


def _synthetic_view() -> None:
    st.info("Это проверка на придуманных данных с известным ответом. Она показывает, как метод ведёт себя на заданных "
            "сценариях, и ничего не говорит о точности на наборе организаторов.", icon=":material/science:")
    runs = _synthetic(st.session_state.config)
    first, scores, truth, unusual = runs[0]
    _metrics(first)
    left, right = st.columns([1.5, 1], gap="medium")
    with left, panel("scenarios"):
        st.subheader("Что найдено и что пропущено", anchor=False)
        table = by_scenario(scores, truth)
        table["scenario"] = table["scenario"].map(SCENARIO_LABELS)
        table["is_suspicious"] = table["is_suspicious"].map({1: "подозрительно", 0: "обычно"})
        table["correct"] = 100 * table["correct"]
        st.dataframe(table, hide_index=True, height=430, column_config={
            "scenario": "Сценарий", "is_suspicious": "Ответ", "transactions": "Всего", "flagged": "Отмечено",
            "median": st.column_config.NumberColumn("Медиана", format="%.0f"),
            "correct": st.column_config.NumberColumn("Верно", format="%.0f %%")})
        st.caption("Медленные цепочки и посредники с большим удержанием намеренно выходят за пределы правил, а «Деньги "
                   "родителей на учёбу» намеренно похожи на транзит. Это известные пропуски и ложные тревоги.")
    with right:
        with panel("matrix"):
            st.subheader("Матрица ошибок", anchor=False)
            _errors(first)
        with panel("curve"):
            st.subheader("Точность и полнота при разных порогах", anchor=False)
            points = precision_recall_points(scores, truth.set_index("transaction_id")["is_suspicious"])
            st.plotly_chart(precision_recall_chart(points), config=CONFIG, theme=None, key="pr_curve")
    with panel("model_check"):
        st.subheader("Правила и модель Isolation Forest", anchor=False)
        rows = []
        for seed, (metrics, _, labels, percentile) in zip(_SEEDS, runs, strict=True):
            row = {"seed": seed, "precision": metrics.precision, "recall": metrics.recall, "rules": metrics.average_precision, "model": None}
            if percentile.notna().all():
                row["model"] = evaluate(percentile.astype(float), labels.set_index("transaction_id")["is_suspicious"]).average_precision
            rows.append(row)
        share = st.column_config.NumberColumn
        st.dataframe(pd.DataFrame(rows).astype({"model": float}).round(2), hide_index=True, column_config={
            "seed": "Набор", "precision": share("Precision", format="localized"), "recall": share("Recall", format="localized"),
            "rules": share("Средняя точность правил (AP)", format="localized"), "model": share("Средняя точность модели (AP)", format="localized")})
        prose("Модель хуже правил упорядочивает операции и почти ничего к ним не добавляет, поэтому по умолчанию не меняет оценку. "
              "Она остаётся вторым мнением: показывает необычные операции, на которые правила не среагировали.")


def _labels_view() -> None:
    result = state.analysis()
    if result is None:
        return no_data()
    if state.is_organizer_dataset():
        st.info(NO_LABELS, icon=":material/info:")
    prose("Если для загруженного набора есть проверенные ответы, загрузите CSV с колонками transaction_id и is_suspicious (0 или 1). "
          "Разметка используется только для подсчёта метрик и не влияет на оценки.")
    file = st.file_uploader("Файл CSV с разметкой", type=["csv", "txt"], key="labels_file")
    if file is None:
        st.caption("Для пробы загрузите в «Анализ данных» файл samples/synthetic_transactions.csv, а сюда — samples/synthetic_labels.csv.")
        return
    try:
        labels, notes = load_labels(file.getvalue(), set(result.transaction_risk))
    except DataFileError as error:
        st.error(f"Разметка не загружена. {error}", icon=":material/error:")
        return
    for note in notes:
        st.info(note, icon=":material/info:")
    scores = result.transactions.set_index("transaction_id")["risk_score"]
    metrics = evaluate(scores, labels)
    st.caption(f"Метрики по файлу {file.name}: {transactions(len(labels))} с меткой.")
    _metrics(metrics)
    left, right = st.columns([1, 1.4], gap="medium")
    with left, panel("own_matrix"):
        st.subheader("Матрица ошибок", anchor=False)
        _errors(metrics)
    with right, panel("own_errors"):
        st.subheader("Ошибки, с которых стоит начать", anchor=False)
        table = result.transactions.set_index("transaction_id").loc[labels.index]
        wrong = table[(table["risk_score"] >= HIGH_THRESHOLD) != (labels == 1)].copy()
        wrong["kind"] = ["ложная тревога" if value >= HIGH_THRESHOLD else "пропуск" for value in wrong["risk_score"]]
        if wrong.empty:
            st.caption("Все отмеченные операции совпали с разметкой.")
        else:
            st.dataframe(wrong.reset_index(names="transaction_id")[["kind", "transaction_id", "risk_score", "explanation"]].head(500), hide_index=True, column_config={
                "kind": "Ошибка", "transaction_id": "ID", "risk_score": "Оценка", "explanation": st.column_config.TextColumn("Объяснение", width="large")})


def _sensitivity_view() -> None:
    data = state.dataset()
    if data is None:
        return no_data()
    prose("Веса и пороги выбраны экспертно. Расчёт по очереди меняет их и показывает, какие случаи остаются подозрительными. "
          "Без проверенных ответов нельзя сказать, какой вариант лучше, видна только устойчивость.")
    key = (st.session_state.digest, st.session_state.config)
    saved = st.session_state.get("sensitivity")
    if saved is None or saved[0] != key:
        if len(data.valid) > 5000:
            st.caption("На большом наборе расчёт может занять несколько минут.")
        if not st.button("Проверить устойчивость", type="primary", icon=":material/tune:"):
            return
        bar = st.progress(0.0, "Пересчитываем набор с другими параметрами")
        table = sensitivity.run(data.valid, st.session_state.config, bar.progress)
        bar.empty()
        saved = st.session_state.sensitivity = (key, table)
    table = saved[1]
    worst = table.iloc[1:].sort_values("stable").iloc[0]
    strip([
        ("Подозрительных сейчас", number(table.at[0, "high"]), "оценка 70 и выше"),
        ("Вариантов проверено", number(len(table) - 1), ""),
        ("Без изменений в списке", number(int(((table["entered"] == 0) & (table["left"] == 0)).iloc[1:].sum())), "вариантов"),
        ("Самый чувствительный", percent(worst["stable"]), f"случаев остаётся: {worst['variant']}"),
    ])
    with panel("sensitivity"):
        st.subheader("Доля нынешних подозрительных операций, которая сохраняется", anchor=False)
        st.plotly_chart(sensitivity_chart(table.iloc[1:]), config=CONFIG, theme=None, key="sensitivity_chart")
    shown = table.assign(stable=100 * table["stable"], mean_change=table["mean_change"].round(2))
    st.dataframe(shown, hide_index=True, column_config={
        "group": "Группа", "variant": st.column_config.TextColumn("Вариант", width="medium"), "high": "Высокий", "medium": "Средний", "low": "Низкий",
        "entered": "Добавилось", "left": "Выбыло", "stable": st.column_config.NumberColumn("Сохранилось", format="%.0f %%"),
        "mean_change": st.column_config.NumberColumn("Среднее изменение", format="localized"), "max_change": "Наибольшее изменение",
        "indicators_changed": "Сменились индикаторы"})
    st.download_button("Скачать таблицу", table_csv(table), "sensitivity.csv", "text/csv", icon=":material/download:")


def render() -> None:
    header("Проверка качества", "Насколько можно доверять оценкам: известные ошибки, метрики по разметке и устойчивость к настройкам.")
    mode = st.segmented_control("Раздел", list(_MODES), format_func=_MODES.get, key="quality_view", default="synthetic", required=True,
                                label_visibility="collapsed")
    {"synthetic": _synthetic_view, "labels": _labels_view, "sensitivity": _sensitivity_view}[mode]()
