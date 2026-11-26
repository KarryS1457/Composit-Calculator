# =====================================================================
# АНАЛИЗ КОНТУРОВ DXF — ОБЩАЯ ДЛИНА ЛИНИЙ ЧЕРТЕЖА
#
# Перенесено из отдельной программы dxf_analyser.exe («Анализ контуров |
# Comp-Norm-Calc»). Считает длину ВСЕХ линий чертежа как они нарисованы:
# отрезков, дуг, окружностей, полилиний, сплайнов и эллипсов.
#
# Чем отличается от разбора для плазмы (core/dxf_cut.py): здесь ничего не
# отбрасывается — тонкие, штриховые, осевые и повторяющиеся линии тоже
# входят в длину. Это «сколько всего нарисовано», а не «сколько резать».
# Можно ограничить подсчет одним слоем.
#
# Отличия от старой программы:
#   - сплайны считаются (старая программа на любом сплайне выдавала ошибку);
#   - эллипсы считаются (старая их пропускала молча);
#   - чертеж в дюймах, сантиметрах или метрах пересчитывается в мм
#     (старая показывала такие числа как миллиметры).
# Блоки (INSERT), как и в старой программе, не разбираются.
# =====================================================================
import math
import os

from core.dxf_cut import FLAT_DIST, UNITS_TO_MM, DxfError

__all__ = ["DxfError", "analyse", "TYPE_NAMES"]

# Подписи типов объектов для отчета (порядок — порядок вывода)
TYPE_NAMES = {
    "LINE": "отрезки",
    "ARC": "дуги",
    "CIRCLE": "окружности",
    "LWPOLYLINE": "полилинии",
    "POLYLINE": "полилинии",
    "SPLINE": "сплайны",
    "ELLIPSE": "эллипсы",
}


def _primitive_length(e):
    """Точная длина отрезка, дуги или окружности (в единицах чертежа, в плане).
    Те же формулы, что в старой программе."""
    t = e.dxftype()
    if t == "LINE":
        s, f = e.dxf.start, e.dxf.end
        return math.hypot(f.x - s.x, f.y - s.y)
    if t == "CIRCLE":
        return 2 * math.pi * e.dxf.radius
    if t == "ARC":
        a0 = math.radians(e.dxf.start_angle)
        a1 = math.radians(e.dxf.end_angle)
        if a1 < a0:
            a1 += 2 * math.pi
        return e.dxf.radius * (a1 - a0)
    return 0.0          # прочее, что дает разбор полилинии (грани сетей и т.п.)


def _flattened_length(e, scale):
    """Длина кривой (сплайн, эллипс) по ломаной с отклонением до 0.01 мм."""
    from ezdxf import path as ezpath
    pts = list(ezpath.make_path(e).flattening(distance=FLAT_DIST / scale))
    return sum(math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(pts, pts[1:]))


def _entity_length(e, scale):
    t = e.dxftype()
    if t in ("LINE", "ARC", "CIRCLE"):
        return _primitive_length(e)
    if t in ("LWPOLYLINE", "POLYLINE"):
        # полилиния раскладывается на отрезки и дуги (с учетом выпуклости)
        return sum(_primitive_length(sub) for sub in e.virtual_entities())
    if t in ("SPLINE", "ELLIPSE"):
        return _flattened_length(e, scale)
    return None


def analyse(path, layer=None):
    """Общая длина линий DXF-файла. Размеры — в мм.

    layer — имя слоя: считать только его (None или "" — все слои).
    Бросает DxfError с понятным текстом, если файл не прочитать."""
    try:
        import ezdxf
    except ImportError as e:  # pragma: no cover — библиотека входит в сборку
        raise DxfError(f"Не установлена библиотека чтения DXF (ezdxf): {e}") from e

    if not os.path.exists(path):
        raise DxfError(f"Файл не найден: {path}")
    try:
        doc = ezdxf.readfile(path)
    except IOError as e:
        raise DxfError(f"Не удалось открыть файл: {e}") from e
    except ezdxf.DXFStructureError as e:
        raise DxfError(f"Файл поврежден или это не DXF: {e}") from e

    warnings = []
    units = doc.header.get("$INSUNITS", 0)
    scale = UNITS_TO_MM.get(units)
    if scale is None:
        scale = 1.0
        warnings.append(f"Единицы чертежа не распознаны (код {units}) — размеры приняты в мм.")
    elif units not in (0, 4):
        warnings.append(f"Чертеж в других единицах (код {units}) — пересчитано в мм.")

    layers = set()          # слои, на которых есть линии (для выбора слоя)
    by_type = {}            # подпись типа -> [штук, длина мм]
    by_layer = {}           # слой -> длина мм
    blocks = 0
    unreadable = 0
    total = 0.0
    for e in doc.modelspace():
        t = e.dxftype()
        if t == "INSERT":
            blocks += 1
            continue
        if t not in TYPE_NAMES:
            continue
        lay = e.dxf.get("layer", "0")
        layers.add(lay)
        if layer and lay != layer:
            continue
        try:
            length = _entity_length(e, scale) * scale
        except Exception:
            unreadable += 1
            continue
        total += length
        row = by_type.setdefault(TYPE_NAMES[t], [0, 0.0])
        row[0] += 1
        row[1] += length
        by_layer[lay] = by_layer.get(lay, 0.0) + length

    if not layers:
        hint = ""
        if blocks:
            hint = ("\nВозможно, чертеж сохранен блоком — разбейте блок перед "
                    "выгрузкой в DXF.")
        raise DxfError("В файле нет линий." + hint)
    if layer and layer not in layers:
        raise DxfError(f"На слое «{layer}» нет линий.")

    if blocks:
        warnings.append(f"Блоков в чертеже: {blocks} — их линии в длину не входят.")
    if unreadable:
        warnings.append(f"Не удалось прочитать объектов: {unreadable} — в длину не входят.")

    return {
        "file": os.path.basename(path),
        "layer": layer or None,
        "layers": sorted(layers),
        "total": total,
        "by_type": by_type,
        "by_layer": dict(sorted(by_layer.items())),
        "warnings": warnings,
    }
