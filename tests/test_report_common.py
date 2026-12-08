"""Общие примитивы отчётов: метка времени, полоса величины, группировка случаев, отделения."""

import re

import pytest

from omsreg.core import JobError
from omsreg.core.format import report_stamp
from omsreg.core.report_html import bar
from omsreg.utils._shared.stat_common import (
    DAY_DEPTS_DEFAULT,
    DAY_TYPE,
    DEPT_NAMES,
    ROUND_TYPE,
    Case,
    Dept,
    classify_type,
    dept_name,
    format_dept_names,
    group_by,
    parse_dept,
    parse_dept_names,
    parse_depts,
)


def test_report_stamp_formats():
    # текстовые формы отчётов пишут время с секундами, HTML — без
    assert re.fullmatch(r"\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}:\d{2}", report_stamp())
    assert re.fullmatch(r"\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}", report_stamp(seconds=False))


def test_bar_markup_and_clamp():
    # статистика стационара: один знак после запятой в ширине полосы
    assert bar(0.5, "100,00") == ('<div class="barwrap"><div class="bar" style="width:50.0%"></div>'
                                  '<span>100,00</span></div>')
    # экономика: ширина без дробной части
    assert 'style="width:33%"' in bar(1 / 3, "x", digits=0)
    # доля вне 0..1 не рвёт разметку
    assert 'style="width:100.0%"' in bar(1.5, "x")
    assert 'style="width:0.0%"' in bar(-1, "x")


def test_group_by_keeps_first_appearance_order():
    cases = [
        Case("Круглосуточный стационар", Dept(27, 5), "I11.9", 1, 100.0, 3),
        Case("Дневной стационар", Dept(61, 10), "A00", 1, 200.0, 1),
        Case("Круглосуточный стационар", Dept(10, 3), "G93.4", 9, 300.0, 5),
    ]
    by_type = group_by(cases, lambda c: c.st_type)
    # порядок групп — по первому появлению, внутри группы порядок чтения DBF
    assert list(by_type) == ["Круглосуточный стационар", "Дневной стационар"]
    assert [c.dept for c in by_type["Круглосуточный стационар"]] == [Dept(27, 5), Dept(10, 3)]
    # случай-словарь экономики группируется тем же помощником
    dicts = [{"dept": Dept(61, 10)}, {"dept": Dept(61, 15)}, {"dept": Dept(61, 10)}]
    assert [len(v) for v in group_by(dicts, lambda c: c["dept"]).values()] == [2, 1]


@pytest.mark.parametrize("text, dept", [
    ("61/15", Dept(61, 15)), ("61 15", Dept(61, 15)), (" 61 - 15 ", Dept(61, 15)),
    ("61.15", Dept(61, 15)), ("61", Dept(61)),
    ("", None), ("ДС", None), ("61/15/2", None), ("61/x", None),
])
def test_parse_dept(text, dept):
    assert parse_dept(text) == dept


def test_dept_code_and_order():
    assert (Dept(61, 15).code, Dept(61).code, Dept(None, 3).code) == ("61/15", "61", "?")
    depts = [Dept(61, 15), Dept(None), Dept(10, 3), Dept(61), Dept(61, 10)]
    assert sorted(depts, key=Dept.sort_key) == [Dept(10, 3), Dept(61, 10), Dept(61, 15),
                                                Dept(61), Dept(None)]


def test_parse_depts_and_classify():
    assert parse_depts(DAY_DEPTS_DEFAULT) == {Dept(61)}
    day = parse_depts("61; 23/1,")
    assert day == {Dept(61), Dept(23, 1)}
    assert classify_type(Dept(61, 12), day) == DAY_TYPE      # весь KOTD 61
    assert classify_type(Dept(23, 1), day) == DAY_TYPE       # отдельная пара
    assert classify_type(Dept(23, 2), day) == ROUND_TYPE
    assert classify_type(Dept(10, 3), day) == ROUND_TYPE     # неврология — не дневной
    assert classify_type(Dept(None), day) == ROUND_TYPE
    with pytest.raises(JobError):
        parse_depts("61, ДС")


def test_dept_names_roundtrip_and_lookup():
    names = parse_dept_names("61/15=Сельма; 61 = Дневной стационар\n10/3=Неврология; мусор; 7/=x")
    assert names == {Dept(61, 15): "Сельма", Dept(61): "Дневной стационар", Dept(10, 3): "Неврология"}
    assert parse_dept_names(format_dept_names(DEPT_NAMES)) == DEPT_NAMES
    assert dept_name(Dept(61, 15), names) == "61/15 — Сельма"           # точная пара
    assert dept_name(Dept(61, 99), names) == "61/99 — Дневной стационар"  # название на весь KOTD
    assert dept_name(Dept(10, 4), names) == "10/4"                       # нет ни пары, ни KOTD
    assert dept_name(Dept(None, 4), names) == "?"
    assert dept_name(Dept(10, 3)) == "10/3 — Неврологическое"            # встроенный справочник
