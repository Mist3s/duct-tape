"""Плагин: статистика стационара по DBF (текстовый/CSV/HTML отчёт)."""

from __future__ import annotations

from omsreg.gui.plugin_fields import (
    DAY_DEPTS_DEFAULT,
    day_depts_param,
    dbf_field_param,
    dept_names_param,
    target_param,
)
from omsreg.gui.spec import ActionSpec, JobResult, ParamSpec, RunContext, UtilitySpec
from omsreg.utils import parse_dept_names
from omsreg.utils import stat_stacionar as stat

_DF = stat.DEFAULT_FIELDS  # {"kotd": "KOTD", ...}


def _run(ctx: RunContext) -> JobResult:
    p = ctx.params
    fields = {"kotd": p["field_kotd"], "nom": p["field_nom"], "kmkb": p["field_kmkb"],
              "stoim": p["field_stoim"], "ishod": p["field_ishod"], "fact": p["field_fact"]}
    dept_names = parse_dept_names(p.get("dept_names", ""))
    res = stat.run_stat(p["target"], p["day_depts"] or DAY_DEPTS_DEFAULT, fields, dept_names,
                        extra_handlers=[ctx.log_handler], console=False)
    return JobResult(
        summary=(f"Готово. Случаев: {res['cases']}. Файлы: "
                 f"{res['txt_path'].name}, {res['csv_path'].name}, {res['html_path'].name}"),
        log_text=res["text"],
        open_path=res["html_path"],
    )


def _field(key: str, label: str, df_key: str, legacy: str | None = None) -> ParamSpec:
    return dbf_field_param(key, label, _DF[df_key], width=14, legacy_key=legacy)


SPEC = UtilitySpec(
    id="stat",
    order=30,
    title="Статистика стационара",
    description=(
        "Отчёт по DBF стационара: дневной/круглосуточный → диагнозы (МКБ) → исходы, "
        "с суммами, средней и мин/макс стоимостью. Сохраняется .txt, .csv (Excel) и .html. "
        "Койко-дни (поле FACT) — необязательно; если поля нет, раздел пропускается."
    ),
    params=(
        target_param(),
        day_depts_param(),
        dept_names_param(),
        _field("field_kotd", "Отделение (KOTD):", "kotd", "поле_отделение"),
        _field("field_nom", "Номер отд. (NOM):", "nom"),
        _field("field_kmkb", "Код МКБ:", "kmkb", "поле_мкб"),
        _field("field_stoim", "Стоимость:", "stoim", "поле_стоимость"),
        _field("field_ishod", "Исход:", "ishod", "поле_исход"),
        _field("field_fact", "Койко-дни:", "fact", "поле_койко_дни"),
    ),
    actions=(ActionSpec("build", "Построить отчёт", "Accent.TButton"),),
    run=_run,
)
