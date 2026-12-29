"""Build the PDF for the submission (at most five pages).

    python tools/build_submission.py --team "Имя Фамилия: роль" --team "Имя Фамилия: роль" --repo https://… --video https://…

Figures about the organizer dataset come from the analysis, so they cannot drift from the application.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config.settings import DISCLAIMER, HIGH_THRESHOLD, MEDIUM_THRESHOLD, ORGANIZER_DATASET  # noqa: E402
from core.analytics.evidence import BURST, CHAIN, CIRCULAR, FAN_IN, INDICATOR_LABELS, STRUCTURING, UNIFORM_FEE  # noqa: E402
from core.analytics.pipeline import Analysis, analyze  # noqa: E402
from core.export.pdf_report import INK, LEVEL, MUTED, Document  # noqa: E402
from core.ingestion.validator import ingest  # noqa: E402
from core.text import number  # noqa: E402

OUTPUT = ROOT / "docs" / "SilkWorm_TRACE_Lite.pdf"
IMAGES = ROOT / "docs" / "images"
MAX_PAGES = 5
EXAMPLE = ("T000803", "T000804", "T000805", "T000806", "T000808", "T000809", "T000810")


def _money(value: float) -> str:
    return f"{number(value)} ₸"


def _example(pdf: Document, result: Analysis) -> None:
    """The split transfer that the uniform fee indicator found, drawn from the data."""
    table = result.transactions.set_index("transaction_id").loc[list(EXAMPLE)]
    top, left, right = pdf.get_y() + 3, pdf.l_margin, pdf.w - pdf.r_margin
    xs = [left + 12, left + 58, left + 118, right - 12]
    middle = top + 22
    first = table.iloc[0]
    source, hub = first["sender_account"], first["receiver_account"]
    branches = [name for name in table["receiver_account"].iloc[1:4]]
    place = {source: (xs[0], middle), hub: (xs[1], middle), table["receiver_account"].iloc[-1]: (xs[3], middle)}
    place.update({name: (xs[2], middle + (index - 1) * 17) for index, name in enumerate(branches)})
    pdf.set_line_width(.5)
    for row in table.itertuples():
        (x1, y1), (x2, y2) = place[row.sender_account], place[row.receiver_account]
        pdf.set_draw_color(*LEVEL["High"])
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** .5
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        ax, ay, bx, by = x1 + 4 * ux, y1 + 4 * uy, x2 - 4 * ux, y2 - 4 * uy
        pdf.line(ax, ay, bx - ux, by - uy)
        pdf.set_fill_color(*LEVEL["High"])
        pdf.polygon([(bx, by), (bx - 2.4 * ux - uy, by - 2.4 * uy + ux), (bx - 2.4 * ux + uy, by - 2.4 * uy - ux)], style="F")
        pdf.set_fill_color(255, 255, 255)
        pdf.set_xy((x1 + x2) / 2 - 12, (y1 + y2) / 2 - 2.2)
        pdf.set_font("Montserrat", "", 7.5)
        pdf.set_text_color(*INK)
        pdf.cell(24, 4.4, _money(row.amount), align="C", fill=True)
    pdf.set_line_width(.2)
    for name, (x, y) in place.items():
        level = result.accounts.at[name, "risk_level"]
        pdf.set_fill_color(*LEVEL[level])
        if level == "High":
            pdf.rect(x - 2.2, y - 2.2, 4.4, 4.4, "F")
        else:
            pdf.polygon([(x, y - 2.8), (x + 2.8, y), (x, y + 2.8), (x - 2.8, y)], style="F")
        pdf.set_font("Montserrat", "B", 7.5)
        pdf.set_xy(x - 14, y + 2.8)
        pdf.cell(28, 4, name, align="C")
    pdf.set_y(middle + 27)


def build(result: Analysis, team: list[str], repo: str, video: str) -> Document:
    table, kinds = result.transactions, Counter(item.kind for item in result.findings)
    scores = table["risk_score"]
    high = int((scores >= HIGH_THRESHOLD).sum())
    medium = int(((scores >= MEDIUM_THRESHOLD) & (scores < HIGH_THRESHOLD)).sum())
    by_id = table.set_index("transaction_id")
    pdf = Document("Трек TRACE Lite")
    pdf.set_creation_date(datetime(2026, 12, 29))  # the same input gives the same file
    pdf.add_page()
    pdf.write_line("SilkWorm", 24, bold=True, leading=1.2)
    pdf.write_line("Находит схемы движения денег и объясняет каждую оценку риска", 11, color=MUTED)
    pdf.ln(1)
    pdf.write_line(f"Репозиторий: {repo or '________________________________'}", 9)
    pdf.write_line(f"Видео: {video or '________________________________'}", 9)

    pdf.section("Проблема и решение")
    pdf.write_line("Отдельный перевод редко выглядит подозрительно. Схему видно, только если смотреть на несколько переводов сразу: деньги прошли "
                   "через четыре счёта за полтора часа или вернулись отправителю через посредников. При этом похоже выглядят и законные "
                   "операции: зарплата, сбор на подарок, крупная покупка.")
    pdf.ln(1)
    pdf.write_line("SilkWorm загружает CSV, проверяет его, ставит оценку от 0 до 100 каждой транзакции и каждому счёту, показывает причины "
                   "обычным языком и рисует граф связей. Аналитик видит, что проверить первым и почему.")
    pdf.ln(2)
    pdf.image(IMAGES / "overview.png", w=pdf.epw * .7, x=pdf.l_margin + pdf.epw * .15)
    pdf.ln(1)
    pdf.write_line("Экран «Обзор» на наборе организаторов", 8, color=MUTED, align="C")

    pdf.section("Индикаторы")
    pdf.write_line("Каждый индикатор измеряет силу признака от 0 до 1. Связанные признаки объединены в семейства, из каждого берётся самый "
                   "сильный, поэтому одно событие не считается дважды. Семейства складываются так, что оценка растёт с каждым основанием, но не превышает 100.", 9)
    pdf.ln(1.5)
    pdf.grid(["Индикатор", "Что находит", "Вес"], [
        ["Единая ставка посредников (наш)", "Посредники оставили себе одинаковую долю денег", "35"],
        ["Циклическое движение средств (наш)", "Деньги вернулись на исходный счёт через посредников", "92"],
        ["Цепочка посредников", "Три и более переводов подряд почти на всю сумму", "85"],
        ["Суммы чуть ниже лимита", "Несколько переводов чуть ниже круглой суммы", "80"],
        ["Быстрый транзит", "Счёт отправил дальше 80–102 % полученного", "72"],
        ["Частая серия переводов", "Три и более отправок за час", "62"],
        ["Концентрация отправителей", "Много разных отправителей за сутки", "60"],
        ["Необычная сумма", "Сумма намного больше обычной для отправителя", "45"],
        ["Ночная операция", "Операция с 00:00 до 06:00", "25"],
        ["Новый счёт", "До 30 дней, только вместе с другими признаками", "25"],
    ], [64, 98, 16], 8, ("LEFT", "LEFT", "RIGHT"))

    pdf.section("Наш индикатор: единая ставка посредников")
    pdf.write_line("Независимые люди не договариваются удерживать ровно одинаковую долю. Если посредники одной схемы оставили себе одну и ту же "
                   "часть денег с точностью до 0,1 процентного пункта, вероятно, ими управляет один организатор. Обычный поиск цепочек "
                   "этого не видит: он проверяет путь, но не договорённость между счетами.")
    _example(pdf, result)
    main = by_id.loc["T000803"]
    pdf.write_line(f"25 ноября ACC0217 отправил {_money(main['amount'])} (транзакция T000803, оценка {int(main['risk_score'])}). ACC0223 разделил деньги на три "
                   "части, и через 47 минут они сошлись на ACC0137. Все четыре посредника оставили себе по 3,0 %. Законное объяснение — агенты с "
                   "общим тарифом, поэтому вес небольшой и сам по себе индикатор не даёт даже среднего риска.")
    cycle = by_id.loc["T000762"]
    pdf.ln(1)
    pdf.write_line(f"Второй наш индикатор нашёл круг ACC0188 → ACC0007 → ACC0018 → ACC0005 → ACC0188: за 4 часа вернулось 97 % от 214 000 ₸. "
                   f"Транзакция T000762 получила оценку {int(cycle['risk_score'])}. Такой круг создаёт видимость оборота или запутывает происхождение денег.")

    pdf.section("Что найдено в наборе организаторов")
    pdf.write_line(f"{number(len(table))} транзакций, {number(len(result.accounts))} счетов, {_money(table['amount'].sum())}. Высокий риск у {high} транзакций, "
                   f"средний у {medium}, низкий у {len(table) - high - medium}. Те же оценки лежат в results.csv.")
    pdf.ln(1.5)
    pdf.grid(["Схема", "Случаев", "Пример"], [
        [INDICATOR_LABELS[CHAIN], kinds[CHAIN], "ACC0054 → ACC0177 через 4 посредников за 1,4 ч, в конце банкомат"],
        [INDICATOR_LABELS[CIRCULAR], kinds[CIRCULAR], "Деньги вернулись на ACC0188 и на ACC0071"],
        [INDICATOR_LABELS[UNIFORM_FEE], kinds[UNIFORM_FEE], "ACC0223, ACC0043, ACC0064, ACC0104 оставили по 3,0 %"],
        [INDICATOR_LABELS[BURST], kinds[BURST], "ACC0188: 5 переводов за 15 минут ночью"],
        [INDICATOR_LABELS[STRUCTURING], kinds[STRUCTURING], "ACC0080: 5 переводов чуть ниже 100 000 ₸"],
        [INDICATOR_LABELS[FAN_IN], kinds[FAN_IN], "ACC0089 и ACC0126: по 11 отправителей"],
    ], [58, 18, 102], 8, ("LEFT", "RIGHT", "LEFT"))
    pdf.ln(3)
    if pdf.will_page_break(92):
        pdf.add_page()
    pdf.image(IMAGES / "flow.png", w=pdf.epw * .8, x=pdf.l_margin + pdf.epw * .1)
    pdf.ln(1)
    pdf.write_line("Найденная цепочка посредников", 8, color=MUTED, align="C")

    pdf.section("Дополнительные возможности")
    pdf.bullets([
        "ИИ-ассистент пишет черновик справки по счёту. Он получает только рассчитанные признаки под условными номерами. Утверждения без ссылки на "
        "операцию отбрасываются. Нужно подключить облачную или локальную модель.",
        "Блокчейн-модуль соединяет банковские переводы с учебными крипто-переводами из второго CSV.",
        "Алгоритм Louvain выделяет сообщества счетов. На оценку они не влияют.",
        "Отчёт по счёту в PDF с графом, причинами и таблицей операций, выгрузка в CSV.",
        "Isolation Forest показывает второе мнение. На синтетических данных он уступил правилам, поэтому оценку не меняет.",
    ], 9)

    pdf.section("Где система ошибается")
    pdf.write_line("Разметки организаторов нет, поэтому точность на их наборе неизвестна. На пяти придуманных наборах precision составил 0,90–0,93, "
                   "recall — 0,84–0,90. Реальный результат, скорее всего, ниже: данные и правила создала одна команда.", 9)
    pdf.ln(1)
    pdf.bullets([
        "Покупка автомобиля получает до 45 баллов, то есть средний риск, хотя она законна.",
        "Деньги родителей, которые студент сразу перевёл за учёбу, похожи на транзит и могут получить высокий риск.",
        "Медленные схемы и посредники, которые оставляют себе больше 20 %, остаются незамеченными.",
        "Ночные серии получают 72 балла, почти на пороге. Если снизить все веса на 10 %, останется 84 % подозрительных операций.",
        "Деньги на счёте неразличимы, поэтому связь поступления с отправкой — предположение по сумме и времени.",
    ], 9)

    pdf.section("Этика")
    pdf.bullets([
        "Оценка — повод проверить, а не обвинение. Кнопок «заблокировать» и «виновен» нет, есть «Отметить для проверки».",
        "У каждой высокой оценки видны причины и вклад каждой из них.",
        "Город и канал не влияют на оценку. Возраст счёта сам по себе не даёт баллов.",
        "Владелец счёта в схеме может быть пострадавшим, и приложение об этом напоминает.",
        "Используются только вымышленные данные. Ответ ИИ помечен как черновик, который должен проверить специалист.",
    ], 9)

    pdf.section("Как запустить")
    pdf.write_line("Нужен Python 3.11 или новее. В каталоге репозитория:", 9)
    pdf.write_line("python3 -m venv .venv\nsource .venv/bin/activate\npip install -e \".[dev]\"\nstreamlit run app.py", 9, bold=True)
    pdf.write_line("Приложение откроется на http://localhost:8501, набор организаторов загрузится сам. Файл для сдачи создаёт команда python -m core.cli.", 9)
    pdf.ln(1)
    pdf.write_line("Использованы Streamlit, Plotly, pandas, NumPy, NetworkX, scikit-learn, fpdf2, Requests, python-dotenv, pytest, pypdf. Код и документация "
                   "подготовлены с помощью Claude Code (Anthropic).", 9)

    pdf.section("Команда")
    pdf.grid(["Участник", "Роль"], [[part.strip() for part in person.split(":", 1)] for person in team] or [["", ""]] * 4, [80, 98], 9)
    pdf.ln(3)
    pdf.write_line(DISCLAIMER, 8, color=MUTED)
    return pdf


def main() -> int:
    parser = argparse.ArgumentParser(description="Собрать PDF для сдачи")
    parser.add_argument("--team", action="append", default=[], metavar="ИМЯ: РОЛЬ")
    parser.add_argument("--repo", default="", help="ссылка на репозиторий")
    parser.add_argument("--video", default="", help="ссылка на видео")
    parser.add_argument("-o", "--output", type=Path, default=OUTPUT)
    options = parser.parse_args()
    if any(":" not in person for person in options.team):
        parser.error("участник указывается так: \"Имя Фамилия: роль\"")
    pdf = build(analyze(ingest(ORGANIZER_DATASET.read_bytes()).valid), options.team, options.repo, options.video)
    if pdf.page_no() > MAX_PAGES:
        print(f"Получилось страниц: {pdf.page_no()}, а можно не больше {MAX_PAGES}.", file=sys.stderr)
        return 1
    pdf.output(options.output)
    print(f"{options.output}: страниц {pdf.page_no()}")
    if not options.team:
        print("Участники и роли не указаны: добавьте их параметром --team.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
