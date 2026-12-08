"""Экономика стационара: разложение стоимости КСГ, прерванность, доходность койки."""

import pytest

from omsreg.core import JobError
from omsreg.utils._shared.stat_common import DAY_TYPE, ROUND_TYPE
from omsreg.utils._shared.stat_economics_report import SHORT_KSG_LIMIT, TOP_KSG_LIMIT
from omsreg.utils.stat_economics import (
    SHORT_CASE_DAYS,
    TRANSFER_ISHOD,
    base_rate,
    base_rates_by_type,
    cause_breakdown,
    full_payment,
    is_short,
    koef_counts,
    koef_str,
    run_economics,
    type_order,
    underpaid,
)

ECON_FIELDS = [("KOTD", 2), ("NOM", 3), ("KMKB", 6), ("STOIM", 10), ("FACT", 3), ("ISHOD", 2),
               ("GRUPPA", 10), ("KOEF_Z", 8), ("KOEF_UP", 8), ("KOEF_PR", 6)]


def _between(text: str, start: str, end: str) -> str:
    """Кусок текста от первого вхождения start до следующего end (для разбора разделов отчёта)."""
    i = text.index(start)
    return text[i:text.index(end, i)]


def test_cost_model_helpers():
    assert base_rate(30000, 0.9, 1.0, 1.0) == pytest.approx(33333.33, abs=0.01)
    assert base_rate(0, 0.9, 1.0, 1.0) is None       # нет данных
    assert full_payment(9000, 0.3) == pytest.approx(30000)
    assert underpaid(9000, 0.3) == pytest.approx(21000)   # недополучено
    assert underpaid(30000, 1.0) == 0                # полный случай — потерь нет


def test_short_case_threshold_named():
    # порог «короткого случая» — одна именованная константа, а не тройка в семи местах
    assert is_short({"fact": SHORT_CASE_DAYS})
    assert not is_short({"fact": SHORT_CASE_DAYS + 1})
    assert not is_short({"fact": None})              # длительность неизвестна — не короткий


def test_type_order_and_koef_str():
    # публичные имена (были _type_order и coef_str): круглосуточный стационар выводится первым
    assert type_order(ROUND_TYPE) == 0
    assert type_order(DAY_TYPE) == 1
    assert koef_str(1.5, None) == "1.5"              # одно значение на группу
    assert koef_str(None, (0.8, 1.2)) == "0.8–1.2"   # в группе разные значения — диапазон
    assert koef_str(None, None) == "—"


def test_cause_breakdown_recoverable_is_machine_readable():
    # признак «возвратно» — поле Cause.recoverable, а не разбор русской фразы note
    cases = [
        {"interrupted": True, "ishod": 1, "fact": 2, "gruppa": "st27.005", "underpaid": 1000.0},
        {"interrupted": True, "ishod": 1, "fact": 2, "gruppa": "st99.999", "underpaid": 500.0},
        {"interrupted": True, "ishod": 1, "fact": 9, "gruppa": "st27.005", "underpaid": 300.0},
        {"interrupted": True, "ishod": TRANSFER_ISHOD, "fact": 4, "gruppa": "st27.005",
         "underpaid": 200.0},
        {"interrupted": False, "ishod": 1, "fact": 1, "gruppa": "st27.005", "underpaid": 0.0},
    ]
    causes = cause_breakdown(cases, {"st27.005"})
    assert [c.recoverable for c in causes] == [True, None, False, False]
    assert [len(c.cases) for c in causes] == [1, 1, 1, 1]   # полный случай ни в одну причину не попал
    # возвратный резерв берётся по признаку, а не по первой строке списка
    reserve = sum(x["underpaid"] for c in causes if c.recoverable for x in c.cases)
    assert reserve == pytest.approx(1000.0)
    # подписи причин построены от того же порога
    assert f"1–{SHORT_CASE_DAYS} дня" in causes[0].label
    assert f"≥{SHORT_CASE_DAYS + 1} дней" in causes[2].label


def test_economics_report(make_dbf, tmp_path):
    rows = [
        ("27", "5", "I11.9", "30000.00", "10", "1", "st27.005", "0.90000", "1.00000", "1.0"),  # полный
        ("10", "3", "G93.4", "9000.00", "2", "1", "st61.001", "0.90000", "1.00000", "0.3"),    # прерван
        ("61", "10", "A00", "15000.00", "8", "1", "ds15.001", "0.70000", "0.90000", "1.0"),    # дневной
    ]
    dbf = make_dbf(tmp_path / "e.dbf", ECON_FIELDS, rows)
    res = run_economics(str(dbf), "61", console=False)

    assert res["cases"] == 3
    assert res["total"] == pytest.approx(54000)
    assert res["underpaid"] == pytest.approx(21000)   # 30000 (полная) − 9000 (факт)

    txt = res["text"]
    assert "ГЛАВНОЕ" in txt                            # ключевые выводы наверху
    assert "КАК ОТРАБОТАЛИ ОТДЕЛЕНИЯ" in txt
    assert "ГДЕ НЕДОПОЛУЧЕНО" in txt                   # разбор недооплаты по причинам
    assert "МЕТОДИКА" in txt                           # пояснения вынесены в конец
    assert "КСГ:" in txt                               # расшифровка КСГ примерами диагнозов
    assert "21 000" in txt                             # упущенная выручка
    assert "27/5 — Терапевтическое" in txt             # название отделения из DEPT_NAMES
    assert "дневные — 61/10;" in txt                    # дневной стационар — KOTD 61, по паре KOTD/NOM
    assert "10/3 — Неврологическое" in txt              # KOTD 10 — круглосуточная неврология
    assert "КАК ФОРМИРУЕТСЯ ОПЛАТА СЛУЧАЯ" in txt       # расшифровка формулы оплаты
    assert "вес КСГ" in txt and "тариф полн" in txt     # базовая стоимость и вес в блоке КСГ
    assert "попр.коэф." in txt                          # поправочный коэффициент отдельным столбцом
    assert "st… (круглосуточные КСГ)" in txt            # базовая ставка подписана кодом КСГ, не «дневной»
    assert "не «уровень отделения»" in txt              # честная трактовка KOEF_UP
    assert "уровня отделения" not in txt                # прежняя ложная формулировка убрана
    assert "наименование КСГ" in txt                    # колонка наименования из справочника КСГ
    assert "Гипертоническая болезнь" in txt             # наименование st27.005 (в txt длинное обрезается)
    assert res["html_path"].exists()
    html = res["html_path"].read_text(encoding="utf-8")
    assert "Экономика" in html
    assert "Как формируется оплата случая" in html
    assert "попр. коэф." in html
    # длинное наименование КСГ обрезается по ширине, полное — во всплывающей подсказке (title)
    assert 'class="ksg-name"' in html
    assert 'title="Гипертоническая болезнь в стадии обострения"' in html


def test_txt_and_html_cut_tables_alike(make_dbf, tmp_path):
    # таблицы обрезаются одинаково в .txt и .html: обе формы берут одну именованную константу
    groups = SHORT_KSG_LIMIT + 5
    rows = [("27", "5", "I11.9", f"{1000 + i * 100}.00", "1", "1", f"st27.{i:03d}",
             "0.90000", "1.00000", "0.5") for i in range(groups)]
    dbf = make_dbf(tmp_path / "many.dbf", ECON_FIELDS, rows)
    res = run_economics(str(dbf), "61", console=False)
    codes = [f"st27.{i:03d}" for i in range(groups)]

    txt_short = _between(res["text"], f"Короткие случаи (1–{SHORT_CASE_DAYS}", "ИТОГО")
    html = res["html_path"].read_text(encoding="utf-8")
    html_short = _between(html, f"Короткие случаи (1–{SHORT_CASE_DAYS}", "</table>")
    assert [c for c in codes if c in txt_short] == [c for c in codes if c in html_short]
    assert sum(c in txt_short for c in codes) == SHORT_KSG_LIMIT
    # обрезка таблицы больше не молчит: ИТОГО считается по всем группам — и об этом сказано
    cut = f"Показаны первые {SHORT_KSG_LIMIT} групп из {groups}; ИТОГО — по всем группам."
    assert cut in res["text"] and cut in html

    txt_ksg = _between(res["text"], "КСГ: ЧТО ЭТО ЗА ГРУППЫ", "МЕТОДИКА")
    html_ksg = _between(html, "КСГ: что это за группы", "<h2>Методика")
    assert [c for c in codes if c in txt_ksg] == [c for c in codes if c in html_ksg]
    assert sum(c in txt_ksg for c in codes) == TOP_KSG_LIMIT


def test_base_rate_and_koef_helpers():
    # базовая ставка восстанавливается по префиксу кода КСГ (st…/ds…), а не по отделению
    cases = [
        {"stoim": 30000.0, "kz": 0.9, "kup": 1.0, "kpr": 1.0, "gruppa": "st27.005"},
        {"stoim": 9000.0, "kz": 0.9, "kup": 1.0, "kpr": 0.3, "gruppa": "st27.005"},
        {"stoim": 15000.0, "kz": 0.7, "kup": 0.9, "kpr": 1.0, "gruppa": "ds15.001"},
    ]
    bs = base_rates_by_type(cases)
    assert round(bs["st"], 2) == 33333.33
    assert round(bs["ds"], 2) == 23809.52
    assert koef_counts(cases, "kpr", reverse=True) == [(1.0, 2), (0.3, 1)]


def test_economics_without_coefficients(make_dbf, tmp_path):
    # только базовые поля — отчёт всё равно строится (разделы по коэффициентам сокращаются)
    rows = [("27", "30000.00", "10"), ("27", "20000.00", "8")]
    dbf = make_dbf(tmp_path / "e.dbf", [("KOTD", 2), ("STOIM", 10), ("FACT", 3)], rows)
    res = run_economics(str(dbf), "61", console=False)
    assert res["cases"] == 2
    assert res["underpaid"] == 0                      # нет KOEF_PR — прерванность не считается
    assert "КАК ОТРАБОТАЛИ ОТДЕЛЕНИЯ" in res["text"]


def test_economics_missing_stoim_raises(make_dbf, tmp_path):
    dbf = make_dbf(tmp_path / "bad.dbf", [("KOTD", 2)], [("27",)])
    with pytest.raises(JobError):
        run_economics(str(dbf), "61", console=False)
