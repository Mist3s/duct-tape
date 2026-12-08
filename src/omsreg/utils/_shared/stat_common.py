"""Общий словарь домена «стационар» для отчётных утилит stacionar и economics.

Справочники (типы стационара, исходы, названия отделений, наименования групп КСГ),
отделение (Dept — пара KOTD/NOM), описание случая лечения (Case), классификация
случая по отделению, группировка случаев по признаку, разбор связанных настроек и
повторяющиеся аргументы командной строки. Тянет только omsreg.core и данные ksg_catalog, tkinter нет.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import NamedTuple

from omsreg.core import JobError
from omsreg.utils._shared.ksg_catalog import KSG

# коды исходов -> человекочитаемое название
ISHOD_NAMES = {
    1: "выписан",
    5: "перевод",
    7: "выписан с улучшением",
    9: "смерть",
    11: "самовольное прерывание лечения",
    12: "выписан без перемен",
}

# метки типов стационара
DAY_TYPE = "Дневной стационар"
ROUND_TYPE = "Круглосуточный стационар"


class Dept(NamedTuple):
    """Отделение стационара — пара кодов из полей DBF KOTD и NOM.

    Одного KOTD мало: под KOTD 61 в реестре лежат три разных дневных стационара,
    различает их только NOM. nom=None — «любой NOM этого KOTD»: так задаются
    правила на весь KOTD (61 — весь дневной стационар) и так выглядит отделение
    из файла без поля NOM.
    """

    kotd: int | None
    nom: int | None = None

    @property
    def code(self) -> str:
        """Код для отчёта: '61/15', '61' (без NOM) или '?' (KOTD пуст)."""
        if self.kotd is None:
            return "?"
        return str(self.kotd) if self.nom is None else f"{self.kotd}/{self.nom}"

    def sort_key(self) -> tuple:
        """Ключ сортировки: по KOTD, затем по NOM; пустые коды — в конце."""
        return (self.kotd is None, self.kotd or 0, self.nom is None, self.nom or 0)


# Отделения дневного стационара по умолчанию — ЕДИНЫЙ источник истины для всех
# слоёв: аргумент --day-depts, значения по умолчанию у run_stat/run_economics и поле
# вкладки в интерфейсе. KOTD 61 — весь дневной стационар (Сельма, Мусоргского, ВОП).
DAY_DEPTS_DEFAULT = "61"

# Названия отделений по паре KOTD/NOM — значение по умолчанию. Коды специфичны для
# учреждения, поэтому названия настраиваются (поле в интерфейсе / --dept-names /
# аргумент dept_names у run_*); этот словарь берётся, если ничего не задано.
DEPT_NAMES = {
    Dept(61, 15): "Сельма",
    Dept(61, 10): "Мусоргского",
    Dept(61, 12): "ВОП",
    Dept(10, 3): "Неврологическое",
    Dept(27, 5): "Терапевтическое",
    Dept(23, 1): "Пульмонологическое",
}


class Case(NamedTuple):
    """Один случай лечения — то, что утилиты читают из записи DBF стационара.

    Поля названы по именам полей DBF; dept собирается из KOTD и NOM, st_type
    вычисляется из dept функцией classify_type. Обращение по имени (c.stoim), а
    не по номеру в кортеже: вставка нового поля не ломает молча читателей.
    """

    st_type: str          # тип стационара: DAY_TYPE или ROUND_TYPE
    dept: Dept            # отделение (KOTD/NOM); пустые коды — None внутри Dept
    kmkb: str             # код МКБ (KMKB) или «(без кода МКБ)»
    ishod: int | None     # код исхода (ISHOD); None, если поле пустое
    stoim: float          # стоимость случая (STOIM), 0.0 при пустом поле
    fact: float | None    # койко-дни (FACT); None, если поля нет в файле


def classify_type(dept: Dept, day_depts) -> str:
    """Тип стационара по отделению.

    Дневной, если в day_depts есть само отделение (пара KOTD/NOM) или весь его
    KOTD (Dept(kotd) без NOM), иначе круглосуточный.
    """
    return DAY_TYPE if dept in day_depts or Dept(dept.kotd) in day_depts else ROUND_TYPE


def group_by(cases, key) -> dict:
    """Раскладывает случаи по key(случай), сохраняя порядок первого появления группы.

    Один способ группировки для обоих отчётов стационара (по типу, отделению,
    коду МКБ, исходу): раньше этот цикл был написан в каждом из них свой.
    """
    groups = defaultdict(list)
    for c in cases:
        groups[key(c)].append(c)
    return groups


def normalize_fields(defaults: dict, overrides=None) -> dict:
    """Копия defaults с переопределением непустыми overrides.

    Единый разбор заданных пользователем имён полей DBF: значения обрезаются,
    приводятся к верхнему регистру, пустые игнорируются.
    """
    f = dict(defaults)
    if overrides:
        f.update({k: str(v).strip().upper() for k, v in overrides.items() if str(v).strip()})
    return f


def parse_dept(s) -> Dept | None:
    """Разбирает код отделения: '61/15', '61 15', '61-15' -> Dept(61, 15); '61' -> Dept(61).

    None, если строка не похожа на код (пустая, буквы, больше двух чисел).
    """
    parts = re.split(r"\s*[/.\-]\s*|\s+", str(s).strip())
    if not 1 <= len(parts) <= 2 or not all(p.isdigit() for p in parts):
        return None
    return Dept(*map(int, parts))


def parse_depts(depts_str) -> set:
    """Разбирает список отделений дневного стационара '61, 23/1' -> {Dept(61), Dept(23, 1)}.

    Элементы разделяются ',' или ';'; элемент — KOTD (весь KOTD) или KOTD/NOM.
    """
    out = set()
    for item in str(depts_str).replace(";", ",").split(","):
        if not item.strip():
            continue
        dept = parse_dept(item)
        if dept is None:
            raise JobError(f"Некорректный список отделений дневного стационара: {depts_str} "
                           f"(ожидается KOTD или KOTD/NOM через запятую, например 61, 23/1)")
        out.add(dept)
    return out


def parse_dept_names(s) -> dict:
    """Разбирает строку настроек «KOTD/NOM=название» в словарь {Dept: название}.

    Пары разделяются ';' или переводом строки; ключ без NOM ('61=…') — название на
    весь KOTD. Пустое и некорректное игнорируется.
    """
    names: dict[Dept, str] = {}
    for part in str(s or "").replace("\n", ";").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        k, v = part.split("=", 1)
        dept, v = parse_dept(k), v.strip()
        if dept is not None and v:
            names[dept] = v
    return names


def format_dept_names(names: dict) -> str:
    """Обратное к parse_dept_names: словарь -> «KOTD/NOM=название; …»."""
    return "; ".join(f"{d.code}={v}" for d, v in sorted(names.items(), key=lambda kv: kv[0].sort_key()))


def ishod_name(code) -> str:
    """Код исхода с названием: '5 — перевод'. None -> '(не указан)'."""
    if code is None:
        return "(не указан)"
    return f"{code} — {ISHOD_NAMES.get(code, 'неизвестный исход')}"


def dept_name(dept: Dept, names=None) -> str:
    """Код отделения с названием, если оно известно: '27/5 — Терапевтическое'.

    names — словарь {Dept: название}; по умолчанию берётся встроенный DEPT_NAMES.
    Сначала ищется точная пара KOTD/NOM, затем название на весь KOTD.
    """
    if dept.kotd is None:
        return "?"
    names = DEPT_NAMES if names is None else names
    name = names.get(dept) or names.get(Dept(dept.kotd))
    return f"{dept.code} — {name}" if name else dept.code


def _ksg_lookup(code) -> tuple[str, str]:
    """(наименование, профиль) группы КСГ по коду; ('', '') для пустого/неизвестного."""
    if not code:
        return "", ""
    return KSG.get(str(code).strip().lower(), ("", ""))


def ksg_title(code) -> str:
    """Официальное наименование группы КСГ ('st05.001' -> 'Анемии (уровень 1)').

    Пустая строка, если код не из справочника (новый/неизвестный) или не задан.
    """
    return _ksg_lookup(code)[0]


def ksg_profile(code) -> str:
    """Профиль медпомощи группы КСГ ('st05.001' -> 'Гематология'); '' если неизвестен."""
    return _ksg_lookup(code)[1]


# --- повторяющиеся аргументы командной строки ---

def add_dept_args(parser) -> None:
    """Добавляет к парсеру общие для отчётных утилит --day-depts и --dept-names."""
    parser.add_argument("--day-depts", default=DAY_DEPTS_DEFAULT,
                        help="отделения дневного стационара через запятую: KOTD (весь KOTD) "
                             f"или KOTD/NOM (по умолчанию {DAY_DEPTS_DEFAULT})")
    parser.add_argument("--dept-names", default=None,
                        help="названия отделений: «10/3=Неврологическое; 27/5=Терапевтическое» "
                             "(по умолчанию встроенные)")


def resolve_dept_names(args):
    """Разбирает --dept-names в словарь; None, если аргумент не задан."""
    return parse_dept_names(args.dept_names) if args.dept_names else None
