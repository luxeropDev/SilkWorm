"""PDF brief about one account. Every figure comes from the analysis."""

from __future__ import annotations

import math
from datetime import datetime

import networkx as nx
import pandas as pd
from fpdf import FPDF, FontFace
from fpdf.enums import Align, TableBordersLayout

from config.settings import DISCLAIMER, LEVEL_LABELS, PROJECT_ROOT
from core.analytics.evidence import CHAIN, CIRCULAR, INDICATOR_LABELS
from core.analytics.pipeline import Analysis
from core.analytics.preprocessing import format_amount
from core.network.flow_allocation import allocate_account
from core.network.network_analysis import explore
from core.text import counted, number, transfers

INK, MUTED, LINE, SAND, PEACH = (50, 16, 10), (107, 51, 36), (227, 191, 163), (253, 235, 216), (247, 189, 146)
LEVEL = {"Low": (63, 125, 85), "Medium": (189, 111, 0), "High": (181, 18, 43)}
MAX_ROWS, MAX_NODES = 40, 16
_FONTS = PROJECT_ROOT / "static" / "fonts"

FOLLOW_UP = {
    "flow": "Запросить у владельцев счетов основание переводов и сверить назначения платежей.",
    "fan_in": "Связаться с отправителями: они могут быть пострадавшими.",
    "burst": "Проверить, сам ли владелец входил в приложение в это время и с какого устройства.",
    "structuring": "Уточнить, почему сумма разделена, и нет ли лимита в приложении.",
    "new_account": "Проверить, как и кем открыт счёт.",
    "amount": "Попросить документ о покупке или сделке: крупная сумма часто имеет простое объяснение.",
}


class Document(FPDF):
    """A4 page with the project fonts, a repeated heading and page numbers."""

    def __init__(self, heading: str) -> None:
        super().__init__(format="A4")
        self.heading = heading
        for style, name in (("", "Regular"), ("B", "Bold")):
            self.add_font("Montserrat", style, _FONTS / f"Montserrat-{name}.ttf")
        self.set_margins(16, 18, 16)
        self.set_auto_page_break(True, 18)
        self.alias_nb_pages("{всего}")
        self.set_lang("ru")
        self.set_title(heading)

    def header(self) -> None:
        self.set_fill_color(*PEACH)
        self.rect(0, 0, self.w, 11, "F")
        self.set_xy(self.l_margin, 3)
        self.write_line("SilkWorm", 9, bold=True, width=60, stay=True)
        self.write_line(self.heading, 8, width=0, align=Align.R)
        self.set_y(18)

    def footer(self) -> None:
        self.set_y(-12)
        self.write_line(f"{self.page_no()} из {{всего}}", 8, color=MUTED, align=Align.C)

    def write_line(self, text: str, size: float = 9.5, *, bold: bool = False, color=INK, width: float = 0,
                   align=Align.L, stay: bool = False, leading: float = 1.45) -> None:
        self.set_font("Montserrat", "B" if bold else "", size)
        self.set_text_color(*color)
        self.multi_cell(width, size * 0.3528 * leading, printable(text), align=align,
                        new_x="RIGHT" if stay else "LMARGIN", new_y="TOP" if stay else "NEXT")

    def section(self, title: str) -> None:
        if self.will_page_break(38):  # a heading never stays alone at the bottom
            self.add_page()
        self.ln(3.5)
        self.write_line(title, 13, bold=True)
        self.ln(1)

    def bullets(self, lines: list[str], size: float = 9.5) -> None:
        for line in lines:
            self.set_x(self.l_margin)
            self.write_line("•", size, width=4, stay=True)
            self.write_line(line, size, width=self.epw - 4)
            self.ln(.6)

    def grid(self, head: list[str], rows: list[list], widths: list[float], size: float = 8, aligns=None) -> None:
        self.set_font("Montserrat", "", size)
        self.set_text_color(*INK)
        self.set_draw_color(*LINE)
        self.set_fill_color(255, 255, 255)  # cells take over the colour of the last drawn shape
        style = FontFace(emphasis="BOLD", color=INK, fill_color=SAND)
        with self.table(col_widths=widths, headings_style=style, line_height=size * .3528 * 1.4, padding=(1, 1.2),
                        borders_layout=TableBordersLayout.HORIZONTAL_LINES, text_align=aligns or "LEFT") as table:
            for values in [head, *rows]:
                line = table.row()
                for value in values:
                    line.cell(printable(value))


def printable(value) -> str:
    """Drop characters without a glyph or meaning on paper; the font covers Cyrillic, Latin and signs."""
    return "".join(char if char == "\n" or char.isprintable() or char == "\u00a0" else " " for char in str(value))


def _graph(pdf: Document, result: Analysis, account: str) -> None:
    """The account in the centre, neighbours around it; shape repeats what colour says."""
    area = explore(result.graph, account, steps=1, max_nodes=MAX_NODES)
    around = [name for name in area.distance if name != account]
    if not around:
        pdf.write_line("У счёта нет контрагентов.")
        return
    height = 78 if len(around) > 6 else 62
    if pdf.will_page_break(height + 12):
        pdf.add_page()
    top, cx = pdf.get_y(), pdf.w / 2
    cy, rx, ry = top + height / 2, pdf.epw / 2 - 22, height / 2 - 9
    place = {account: (cx, cy)}
    for index, name in enumerate(around):
        angle = 2 * math.pi * index / len(around) - math.pi / 2 + (math.pi / 4 if len(around) == 2 else 0)
        place[name] = (cx + rx * math.cos(angle), cy + ry * math.sin(angle))
    flows: dict[tuple[str, str], list] = {}
    for sender, receiver, data in nx.MultiDiGraph(area.graph).edges(data=True):
        if sender != receiver and account in (sender, receiver):
            item = flows.setdefault((sender, receiver), [0.0, "Low", 0])
            item[0] += data["amount"]
            if data["risk_score"] >= item[2]:
                item[1:] = [data["risk_level"], data["risk_score"]]
    for (sender, receiver), (_, level, _) in sorted(flows.items(), key=lambda pair: pair[1][2]):
        (x1, y1), (x2, y2) = place[sender], place[receiver]
        length = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        shift = 1.1 if (receiver, sender) in flows else 0  # opposite directions side by side
        sx, sy = -uy * shift, ux * shift
        ax, ay, bx, by = x1 + ux * 4 + sx, y1 + uy * 4 + sy, x2 - ux * 4 + sx, y2 - uy * 4 + sy
        pdf.set_draw_color(*(LEVEL[level] if level != "Low" else (195, 154, 128)))
        pdf.set_fill_color(*(LEVEL[level] if level != "Low" else (195, 154, 128)))
        pdf.set_line_width(.55 if level != "Low" else .3)
        pdf.line(ax, ay, bx - ux, by - uy)
        pdf.polygon([(bx, by), (bx - 2.4 * ux - uy, by - 2.4 * uy + ux), (bx - 2.4 * ux + uy, by - 2.4 * uy - ux)], style="F")
    pdf.set_line_width(.2)
    for name, (x, y) in place.items():
        level, size = result.accounts.at[name, "risk_level"], 3.2 if name == account else 2.2
        pdf.set_fill_color(*LEVEL[level])
        if level == "High":
            pdf.rect(x - size, y - size, 2 * size, 2 * size, "F")
        elif level == "Medium":
            pdf.polygon([(x, y - size * 1.25), (x + size * 1.25, y), (x, y + size * 1.25), (x - size * 1.25, y)], style="F")
        else:
            pdf.ellipse(x - size, y - size, 2 * size, 2 * size, "F")
        label = f"{name[:16]}, {result.accounts.at[name, 'risk_score']}"
        if name == account:  # a white plate keeps arrows off the main label
            pdf.set_font("Montserrat", "B", 7.5)
            plate = pdf.get_string_width(label) + 2
            pdf.set_fill_color(255, 255, 255)
            pdf.rect(x - plate / 2, y + size + .8, plate, 3.4, "F")
        pdf.set_xy(x - 22, y + size + .8 if y >= cy else y - size - 4.6)
        pdf.write_line(label, 7.5, bold=name == account, width=44, align=Align.C, leading=1.2)
    pdf.set_y(top + height + 3)
    note = "Квадрат — высокий риск счёта, ромб — средний, круг — низкий. Число — оценка. Стрелка показывает направление денег."
    pdf.write_line(note + (f" Не показано контрагентов: {area.hidden}." if area.hidden else ""), 8, color=MUTED)


def account_pdf(result: Analysis, account: str, *, review: str | None = None, now: datetime | None = None) -> bytes:
    """`review` is the analyst's note when the account is marked for manual review."""
    row, risk, table = result.accounts.loc[account], result.account_risk[account], result.transactions
    pdf = Document("Справка по счёту")
    pdf.add_page()
    pdf.write_line(f"Счёт {account}", 22, bold=True, leading=1.2)
    pdf.write_line(f"Сформировано {now or datetime.now():%d.%m.%Y %H:%M}. Период данных: {table['timestamp'].min():%d.%m.%Y} — {table['timestamp'].max():%d.%m.%Y}.",
                   8.5, color=MUTED)
    pdf.ln(2)
    pdf.write_line(f"Оценка риска {risk.score} из 100, {LEVEL_LABELS[risk.level].lower()} риск", 14, bold=True, color=LEVEL[risk.level])
    pdf.ln(1)
    pdf.write_line(DISCLAIMER, 8.5, color=MUTED)
    if review is not None:
        pdf.ln(1)
        pdf.write_line("Отмечен для ручной проверки." + (f" Заметка аналитика: {review}" if review else ""), 9.5, bold=True)

    pdf.section("Почему счёт попал в поле внимания" if risk.score >= 40 else "Из чего сложилась оценка")
    counted_reasons = [f"{INDICATOR_LABELS[item.indicator]}, +{item.points:.0f}. {item.text}" for item in risk.contributions]
    pdf.bullets(counted_reasons + [f"{INDICATOR_LABELS[item.indicator]}, без баллов. {item.text}" for item in risk.supporting]
                or [risk.explanations[0]])

    pdf.section("Обороты")
    flow = allocate_account(table, account, result.links, result.config)
    community = "нет" if pd.isna(row.community) else f"№ {int(row.community)}, {counted(int((result.accounts['community'] == row.community).sum()), 'счёт', 'счёта', 'счетов')}"
    pdf.grid(["Показатель", "Значение"], [
        ["Получено", f"{format_amount(row.incoming_volume)}, {transfers(row.incoming_count)}"],
        ["Отправлено", f"{format_amount(row.outgoing_volume)}, {transfers(row.outgoing_count)}"],
        ["Отправлено из недавно полученного (модель)", format_amount(flow.explained) + (", источник неоднозначен" if flow.ambiguous else "")],
        ["Контрагенты", number(row.counterparties)],
        ["Возраст при последнем переводе", "не указан" if pd.isna(row.account_age_days) else counted(int(row.account_age_days), "день", "дня", "дней")],
        ["Сообщество", community]], [70, 108], 8.5)

    pdf.section("Прямые связи")
    _graph(pdf, result, account)

    findings = result.findings_for(account)
    pdf.section("Обнаруженные схемы")
    if not findings:
        pdf.write_line("Счёт не участвует ни в одной обнаруженной схеме.")
    for finding in findings[:8]:
        if pdf.will_page_break(24):
            pdf.add_page()
        pdf.write_line(finding.title, 10, bold=True)
        pdf.write_line(f"{INDICATOR_LABELS[finding.kind]}, {finding.start:%d.%m.%Y %H:%M} — {finding.end:%d.%m.%Y %H:%M}", 8, color=MUTED)
        pdf.write_line(finding.summary, 9)
        shown = finding.transaction_ids[:14]
        more = f" и ещё {len(finding.transaction_ids) - len(shown)}" if len(finding.transaction_ids) > len(shown) else ""
        pdf.write_line(f"Транзакции: {', '.join(shown)}{more}", 8.5)
        pdf.ln(2)
    if len(findings) > 8:
        pdf.write_line(f"Показаны 8 схем из {len(findings)}.", 8.5, color=MUTED)

    history = table[(table["sender_account"] == account) | (table["receiver_account"] == account)]
    shown = history.sort_values(["risk_score", "timestamp"], ascending=[False, True], kind="stable").head(MAX_ROWS)
    pdf.section("Транзакции")
    pdf.write_line(f"По убыванию оценки, {number(len(shown))} из {number(len(history))}.", 8.5, color=MUTED)
    pdf.ln(1)
    pdf.grid(["Оценка", "Транзакция", "Время", "Откуда → куда", "Сумма", "Признаки"], [
        [f"{item.risk_score}, {LEVEL_LABELS[item.risk_level].lower()}", item.transaction_id, f"{item.timestamp:%d.%m.%Y %H:%M}",
         f"{item.sender_account} → {item.receiver_account}", format_amount(item.amount), item.indicators or "нет"]
        for item in shown.itertuples()], [22, 21, 24, 37, 23, 51], 7.5)

    kinds = set(risk.indicators)
    advice = [FOLLOW_UP["flow"]] if kinds & {CHAIN, CIRCULAR, "pass_through", "uniform_fee"} else []
    advice += [text for name, text in FOLLOW_UP.items() if name in kinds]
    pdf.section("Что проверить дальше")
    pdf.bullets(advice if advice and risk.score >= 40 else ["Дополнительных действий по правилам не требуется. Решение остаётся за аналитиком."])
    pdf.section("Ограничения")
    pdf.bullets([
        "Оценка рассчитана по экспертным правилам и не является вероятностью нарушения.",
        "Связь поступлений и отправок выведена по сумме и времени. Она не доказывает, что это одни и те же деньги.",
        "Счёт может принадлежать пострадавшему или участвовать в законных расчётах.",
        "Справка не является основанием для ограничения счёта. Решение принимает человек."])
    return bytes(pdf.output())
