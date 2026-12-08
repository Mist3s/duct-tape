"""Общие поля вкладок для отчётных утилит стационара (статистика и экономика).

Обе утилиты читают одни и те же DBF, поэтому первые три поля вкладки (путь,
отделения дневного стационара, названия отделений) и устройство полей с
именами полей DBF у них совпадают — здесь они описаны один раз.

Модуль лежит на уровне платформы (рядом с spec, registry, theme), а НЕ в пакете
plugins: там по соглашению один файл — одна вкладка, и каждый модуль объявляет SPEC.
Доменные значения (названия отделений, отделения дневного стационара) сюда не дублируются,
а берутся из omsreg.utils — единого источника истины домена.
"""

from __future__ import annotations

from omsreg.gui.spec import ParamKind, ParamSpec
from omsreg.utils import DAY_DEPTS_DEFAULT, DEPT_NAMES, format_dept_names


def target_param() -> ParamSpec:
    """Поле «DBF-файл или папка» — источник данных отчёта."""
    return ParamSpec("target", "DBF-файл или папка:", ParamKind.PATH, required=True,
                     filetypes=(("DBF", "*.dbf"),),
                     require_msg="Укажите DBF-файл или папку.", legacy_key="статистика_путь")


# У двух полей ниже нет legacy_key, и ключи у них новые (прежде day_kotd/kotd_names):
# старые значения задавали отделение одним KOTD («10,15,12» — на деле номера NOM), и
# подхваченные из настроек они снова сломали бы отчёт. Новый ключ — чистый старт.

def day_depts_param() -> ParamSpec:
    """Поле «Отделения ДС» — остальные отделения считаются круглосуточными."""
    return ParamSpec("day_depts", "Отделения ДС:", ParamKind.TEXT,
                     default=DAY_DEPTS_DEFAULT, width=18,
                     hint="KOTD или KOTD/NOM через запятую (61 — весь KOTD 61); "
                          "остальные — круглосуточный")


def dept_names_param() -> ParamSpec:
    """Поле «Названия отделений» — справочник KOTD/NOM -> название для отчёта."""
    return ParamSpec("dept_names", "Названия отделений:", ParamKind.TEXT, advanced=True,
                     default=format_dept_names(DEPT_NAMES),
                     hint="формат: KOTD/NOM=название через «;», например 10/3=Неврологическое; "
                          "27/5=Терапевтическое")


def dbf_field_param(key: str, label: str, default: str, width: int,
                    legacy_key: str | None = None) -> ParamSpec:
    """Поле с именем поля DBF — уходит под разделитель «Дополнительно», сеткой 2-в-ряд."""
    return ParamSpec(key, label, ParamKind.TEXT, default=default, advanced=True,
                     group="fields", width=width, legacy_key=legacy_key)
