"""Статистика стационара: отбор случаев, три файла, десятичная запятая в CSV."""

import pytest

from omsreg.core import DbfTable, JobError, money
from omsreg.utils._shared.stat_common import DAY_TYPE, ROUND_TYPE, Case, Dept
from omsreg.utils._shared.stat_stacionar_report import build_html, build_report, prepare
from omsreg.utils.stat_stacionar import collect, run_stat


@pytest.fixture
def stat_fields(registry_fields):
    """Поля реестра стационара: стандартный набор и NOM — вторая половина кода отделения."""
    return registry_fields + [("NOM", 3)]


def _row(kod, dept, kmkb, stoim, ishod):
    """Строка DBF; dept — код отделения «KOTD/NOM» (поле NOM идёт последним)."""
    kotd, nom = dept.split("/")
    return (kod, "Ф", "И", kotd, kmkb, stoim, ishod, nom)


def test_run_stat_outputs_and_split(make_dbf, stat_fields, tmp_path):
    rows = [
        _row("1", "61/15", "A00", "1500.50", "1"),   # дневной
        _row("2", "20/1", "B01", "3000.00", "7"),    # круглосуточный
        _row("3", "61/15", "A00", "2000.00", "9"),   # дневной
    ]
    dbf = make_dbf(tmp_path / "stat.dbf", stat_fields, rows)
    res = run_stat(str(dbf), "61", console=False)

    assert res["cases"] == 3
    for key in ("txt_path", "csv_path", "html_path", "log_path"):
        assert res[key].exists()

    csv = res["csv_path"].read_text(encoding="utf-8-sig")
    assert "1500,50" in csv          # десятичная запятая для русского Excel
    assert "1500.50" not in csv

    html = res["html_path"].read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html
    assert "Дневной стационар" in res["text"]
    assert "Круглосуточный стационар" in res["text"]


def test_outcomes_by_stationar_and_department(make_dbf, stat_fields, tmp_path):
    rows = [
        _row("1", "61/15", "A00", "100.00", "1"),   # дневной
        _row("2", "27/5", "I11.9", "200.00", "1"),  # круглосуточный, терапия
        _row("3", "27/5", "I25.5", "300.00", "5"),
    ]
    dbf = make_dbf(tmp_path / "s.dbf", stat_fields, rows)
    res = run_stat(str(dbf), "61", console=False)
    txt = res["text"]
    assert "ИСХОДЫ ПО СТАЦИОНАРАМ И ОТДЕЛЕНИЯМ" in txt
    assert "27/5 — Терапевтическое" in txt        # название отделения из DEPT_NAMES
    html = res["html_path"].read_text(encoding="utf-8")
    assert "Исходы по отделениям" in html
    assert "Терапевтическое" in html


def test_deleted_records_excluded(make_dbf, stat_fields, tmp_path):
    rows = [_row("1", "61/15", "A00", "100.00", "1"), _row("2", "61/15", "A00", "100.00", "1")]
    dbf = make_dbf(tmp_path / "s.dbf", stat_fields, rows, deleted=[False, True])
    res = run_stat(str(dbf), "61", console=False)
    assert res["cases"] == 1         # помеченная '*' запись исключена


def test_missing_field_raises_joberror(make_dbf, tmp_path):
    dbf = make_dbf(tmp_path / "bad.dbf", [("XCODE", 5)], [("1",)])
    with pytest.raises(JobError):
        run_stat(str(dbf), "61", console=False)


def test_bad_day_depts_raises_joberror(make_dbf, stat_fields, tmp_path):
    dbf = make_dbf(tmp_path / "s.dbf", stat_fields, [_row("1", "61/15", "A00", "1.00", "1")])
    with pytest.raises(JobError):
        run_stat(str(dbf), "61, ДС", console=False)


def test_department_is_kotd_and_nom(make_dbf, stat_fields, tmp_path):
    """Отделение — пара KOTD/NOM, а не один KOTD.

    Под KOTD 61 три разных дневных стационара, а 10/3 — круглосуточная неврология,
    хотя её KOTD совпадает с NOM Мусоргского (61/10).
    """
    rows = [
        _row("1", "61/15", "A00", "100.00", "1"),   # Сельма
        _row("2", "61/10", "A00", "200.00", "1"),   # Мусоргского
        _row("3", "61/12", "A00", "300.00", "1"),   # ВОП
        _row("4", "10/3", "G45.9", "400.00", "1"),  # неврология
        _row("5", "27/5", "I11.9", "500.00", "1"),  # терапия
        _row("6", "23/1", "J18.9", "600.00", "1"),  # пульмонология
    ]
    dbf = make_dbf(tmp_path / "d.dbf", stat_fields, rows)
    cases, _deleted, _has_fact = collect(DbfTable(dbf), {Dept(61)})
    by_dept = {c.dept: c.st_type for c in cases}
    assert by_dept == {
        Dept(61, 15): DAY_TYPE, Dept(61, 10): DAY_TYPE, Dept(61, 12): DAY_TYPE,
        Dept(10, 3): ROUND_TYPE, Dept(27, 5): ROUND_TYPE, Dept(23, 1): ROUND_TYPE,
    }

    txt = run_stat(str(dbf), console=False)["text"]          # отделения ДС по умолчанию — 61
    for line in ("61/15 — Сельма", "61/10 — Мусоргского", "61/12 — ВОП",
                 "10/3 — Неврологическое", "27/5 — Терапевтическое", "23/1 — Пульмонологическое"):
        assert line in txt
    depts = txt[txt.index("ПО ОТДЕЛЕНИЯМ"):txt.index("ПО ИСХОДАМ")]
    assert "10/3 — Неврологическое       Круглосуточный" in depts
    assert "61/10 — Мусоргского          Дневной" in depts


def test_day_list_accepts_single_departments(make_dbf, stat_fields, tmp_path):
    """В список ДС можно дать отдельные пары KOTD/NOM.

    Остальные отделения того же KOTD тогда — круглосуточные.
    """
    rows = [_row("1", "61/15", "A00", "100.00", "1"), _row("2", "61/10", "A00", "200.00", "1")]
    dbf = make_dbf(tmp_path / "p.dbf", stat_fields, rows)
    res = run_stat(str(dbf), "61/15", console=False)
    assert "отделения (KOTD/NOM): 61/15;" in res["text"]
    cases, _deleted, _has_fact = collect(DbfTable(dbf), {Dept(61, 15)})
    assert [c.st_type for c in cases] == [DAY_TYPE, ROUND_TYPE]


def test_without_nom_field_falls_back_to_kotd(make_dbf, registry_fields, tmp_path):
    """Нет поля NOM — отделение определяется одним KOTD, и об этом предупреждают в журнале."""
    rows = [("1", "Ф", "И", "61", "A00", "100.00", "1"), ("2", "Ф", "И", "27", "I11.9", "200.00", "1")]
    dbf = make_dbf(tmp_path / "n.dbf", registry_fields, rows)
    res = run_stat(str(dbf), "61", console=False)
    assert "в файле нет поля NOM" in res["log_path"].read_text(encoding="utf-8")
    assert "61/" not in res["text"]
    cases, _deleted, _has_fact = collect(DbfTable(dbf), {Dept(61)})
    assert [(c.dept, c.st_type) for c in cases] == [(Dept(61), DAY_TYPE), (Dept(27), ROUND_TYPE)]


def test_collect_returns_named_cases(make_dbf, stat_fields, tmp_path):
    """Случай из collect — это Case: поля доступны по имени, распаковка совместима."""
    rows = [_row("1", "61/15", "A00", "1500.50", "1"), _row("2", "20/1", "B01", "3000.00", "7")]
    dbf = make_dbf(tmp_path / "c.dbf", stat_fields, rows)
    cases, deleted, has_fact = collect(DbfTable(dbf), {Dept(61)})

    day, round_ = cases
    assert isinstance(day, Case)
    assert tuple(day) == (day.st_type, day.dept, day.kmkb, day.ishod, day.stoim, day.fact)
    assert (day.st_type, day.dept, day.kmkb, day.ishod, day.stoim) == (DAY_TYPE, Dept(61, 15), "A00", 1, 1500.5)
    assert round_.st_type == ROUND_TYPE
    assert day.fact is None and has_fact is False   # поля FACT в файле нет
    assert deleted == 0


def test_prepare_aggregates_once_for_both_forms(make_dbf, stat_fields, tmp_path):
    """Слой агрегации: группировки считаются один раз, .txt и .html берут их же цифры."""
    rows = [
        _row("1", "61/15", "A00", "100.00", "1"),    # дневной
        _row("2", "27/5", "I11.9", "200.00", "1"),   # круглосуточный
        _row("3", "27/5", "I11.9", "300.00", "9"),
    ]
    dbf = make_dbf(tmp_path / "p.dbf", stat_fields, rows)
    cases, _deleted, has_fact = collect(DbfTable(dbf), {Dept(61)})
    view = prepare(cases, has_fact)

    assert view.n == 3
    assert view.total_sum == pytest.approx(600.0)
    assert view.total_fact == 0                                  # поля FACT нет
    assert sorted(view.by_type) == sorted((DAY_TYPE, ROUND_TYPE))
    assert view.by_type[ROUND_TYPE].total == pytest.approx(500.0)
    assert view.by_type[ROUND_TYPE].depts == [Dept(27, 5)]
    assert sorted(view.by_ishod) == [1, 9]
    assert len(view.by_dept) == 2                                # (тип, отделение)

    text, csv_rows = build_report(dbf, cases, 0, has_fact, {Dept(61)}, len(rows))
    html = build_html(dbf, cases, 0, has_fact, {Dept(61)}, len(rows))
    assert f"ВСЕГО: случаев 3, сумма {money(600.0)}" in text[-1]
    assert f"Всего: случаев 3, сумма {money(600.0)}" in html     # те же цифры в HTML
    assert csv_rows[-1][:5] == ["ВСЕГО", "", "", "", 3]


def test_empty_type_reported_in_both_forms(make_dbf, stat_fields, tmp_path):
    """Пустой тип стационара: и в тексте, и в HTML честное «случаев нет»."""
    rows = [_row("1", "27/5", "I11.9", "100.00", "1")]
    dbf = make_dbf(tmp_path / "e.dbf", stat_fields, rows)
    res = run_stat(str(dbf), "99", console=False)               # дневных отделений нет

    assert f"{DAY_TYPE.upper()}: случаев нет" in res["text"]
    assert "случаев нет" in res["html_path"].read_text(encoding="utf-8")
