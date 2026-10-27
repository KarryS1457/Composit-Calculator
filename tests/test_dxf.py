"""Тест разбора DXF для плазменной резки и перетаскивания файла в окно.

Чертежи создаются здесь же, во временной папке: заводские DXF в репозиторий
не кладем. Ничего не пишет ни в журнал расчетов, ни в сетевую папку.
Запуск: python tests/test_dxf.py
"""
import math
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ezdxf

from core import calc_log, data, dxf_cut

calc_log.log_calc = lambda *a, **k: None

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  OK   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {detail}")


def near(a, b, tol=0.05):
    return abs(a - b) <= tol


tmp = tempfile.mkdtemp(prefix="dxf_test_")


def new_doc(units=4, kompas=True):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = units
    if kompas:
        doc.linetypes.add("K5LT_BASIC", pattern=[0.0])
        doc.linetypes.add("K5LT_THIN", pattern=[0.0])
    return doc


def rect(msp, x, y, w, h, lt="K5LT_BASIC", gap=0.0, reverse_some=False):
    pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    for i in range(4):
        a, b = pts[i], pts[(i + 1) % 4]
        if i == 3 and gap:
            b = (b[0], b[1] + gap)
        if reverse_some and i % 2:
            a, b = b, a
        msp.add_line(a, b, dxfattribs={"linetype": lt})


def save(doc, name):
    path = os.path.join(tmp, name)
    doc.saveas(path)
    return path


try:
    print("1. Деталь как из КОМПАС: контур, отверстия, паз, рамка, лишние линии")
    doc = new_doc()
    msp = doc.modelspace()
    rect(msp, 0, 0, 200, 100, reverse_some=True)          # стороны вразнобой
    for cx in (30, 170):
        msp.add_circle((cx, 50), 10, dxfattribs={"linetype": "K5LT_BASIC"})
    # паз 40 x 10 со скругленными концами: две прямые и две полуокружности
    msp.add_line((80, 45), (120, 45), dxfattribs={"linetype": "K5LT_BASIC"})
    msp.add_line((80, 55), (120, 55), dxfattribs={"linetype": "K5LT_BASIC"})
    msp.add_arc((120, 50), 5, -90, 90, dxfattribs={"linetype": "K5LT_BASIC"})
    msp.add_arc((80, 50), 5, 90, 270, dxfattribs={"linetype": "K5LT_BASIC"})
    msp.add_line((0, 50), (200, 50), dxfattribs={"linetype": "K5LT_THIN"})   # тонкая
    msp.add_xline((100, 0), (0, 1))                                        # вспомогательная
    msp.add_linear_dim(base=(0, -20), p1=(0, 0), p2=(200, 0)).render()     # размер
    frame = doc.blocks.new("U0")                                           # рамка блоком
    frame.add_line((-50, -50), (300, -50), dxfattribs={"linetype": "K5LT_BASIC"})
    frame.add_line((300, -50), (300, 200), dxfattribs={"linetype": "K5LT_BASIC"})
    msp.add_blockref("U0", (0, 0))
    path = save(doc, "деталь.dxf")
    r = dxf_cut.analyse(path, thickness=10)
    slot = 2 * 40 + math.pi * 10
    expected = 600 + 2 * math.pi * 20 + slot
    check("длина реза: контур + 2 отверстия + паз", near(r["cut_len"], expected), f"{r['cut_len']:.2f} != {expected:.2f}")
    check("врезок 4", r["pierces"] == 4, r["pierces"])
    check("отверстия сгруппированы: Ø20 × 2", r["round_holes"] == {20.0: 2}, r["round_holes"])
    check("паз — фигурный вырез", len(r["other_holes"]) == 1, len(r["other_holes"]))
    area = 200 * 100 - 2 * math.pi * 100 - (40 * 10 + math.pi * 25)
    check("площадь за вычетом отверстий и паза", near(r["area"], area, 0.5), f"{r['area']:.1f} != {area:.1f}")
    check("масса по плотности из норм", near(r["mass"], data.STEEL_DENSITY * 10 * area / 1000, 0.01), r["mass"])
    check("габарит 200 × 100 (рамка и размеры не в счет)",
          near(r["size"][0], 200) and near(r["size"][1], 100), r["size"])
    sk = r["skipped"]
    check("пропущены тонкая линия, прямая, размер, блок",
          sk.get("тонкие и штриховые линии") == 1 and sk.get("вспомогательные прямые") == 1
          and sk.get("размеры") == 1 and sk.get("блоки (рамка, штамп)") == 1, sk)
    check("предупреждений нет", r["warnings"] == [], r["warnings"])
    check("без толщины масса не считается", dxf_cut.analyse(path)["mass"] is None)

    print("2. Чертеж не из КОМПАС: полилиния со скруглением, осевая линия")
    doc = new_doc(kompas=False)
    doc.linetypes.add("CENTER", pattern=[2.0, 1.25, -0.25, 0.25, -0.25])
    msp = doc.modelspace()
    # прямоугольник 100 x 50 с одним скругленным углом R10 (bulge четверти дуги)
    b = math.tan(math.radians(90) / 4)
    msp.add_lwpolyline([(0, 0, 0), (90, 0, b), (100, 10, 0), (100, 50, 0), (0, 50, 0)],
                       format="xyb", close=True)
    msp.add_line((50, -10), (50, 60), dxfattribs={"linetype": "CENTER"})
    r = dxf_cut.analyse(save(doc, "generic.dxf"))
    expected = 90 + 40 + 100 + 50 + math.pi * 10 / 2
    check("полилиния со скруглением", near(r["cut_len"], expected), f"{r['cut_len']:.2f} != {expected:.2f}")
    check("осевая (штриховая) пропущена", r["skipped"].get("тонкие и штриховые линии") == 1, r["skipped"])

    print("3. Неисправные чертежи")
    doc = new_doc(); rect(doc.modelspace(), 0, 0, 100, 50, gap=0.5)
    r = dxf_cut.analyse(save(doc, "разрыв.dxf"))
    check("разрыв 0.5 мм найден", len(r["opened"]) == 1 and near(r["opened"][0]["gap"], 0.5, 0.01),
          r["opened"] and r["opened"][0]["gap"])
    check("предупреждение о незамкнутом участке", any("Незамкнутых" in w for w in r["warnings"]), r["warnings"])

    doc = new_doc(); rect(doc.modelspace(), 0, 0, 100, 50, gap=0.001)
    r = dxf_cut.analyse(save(doc, "погрешность.dxf"))
    check("погрешность стыка 0.001 мм — контур замкнут", not r["opened"] and r["pierces"] == 1, r["pierces"])

    doc = new_doc(); msp = doc.modelspace(); rect(msp, 0, 0, 100, 50)
    msp.add_line((100, 0), (0, 0), dxfattribs={"linetype": "K5LT_BASIC"})   # та же линия еще раз
    r = dxf_cut.analyse(save(doc, "повтор.dxf"))
    check("повторяющаяся линия не удваивает рез", near(r["cut_len"], 300) and r["duplicates"] == 1,
          (r["cut_len"], r["duplicates"]))

    doc = new_doc(); msp = doc.modelspace(); rect(msp, 0, 0, 100, 50); rect(msp, 200, 0, 30, 30)
    r = dxf_cut.analyse(save(doc, "две.dxf"))
    check("две детали в файле — предупреждение", len(r["outers"]) == 2
          and any("2 отдельных" in w for w in r["warnings"]), r["warnings"])

    doc = new_doc(units=5); rect(doc.modelspace(), 0, 0, 10, 5)
    r = dxf_cut.analyse(save(doc, "сантиметры.dxf"))
    check("чертеж в сантиметрах пересчитан в мм", near(r["cut_len"], 300), r["cut_len"])

    doc = new_doc(); frame = doc.blocks.new("U0")
    frame.add_line((0, 0), (10, 0), dxfattribs={"linetype": "K5LT_BASIC"})
    doc.modelspace().add_blockref("U0", (0, 0))
    try:
        dxf_cut.analyse(save(doc, "только_блок.dxf"))
        check("файл без контура — ошибка", False)
    except dxf_cut.DxfError as e:
        check("файл без контура — понятная ошибка с подсказкой про блок", "блоком" in str(e), str(e))

    bad = os.path.join(tmp, "не_dxf.dxf")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("это не чертеж")
    try:
        dxf_cut.analyse(bad)
        check("испорченный файл — ошибка", False)
    except dxf_cut.DxfError as e:
        check("испорченный файл — понятная ошибка", "DXF" in str(e) or "открыть" in str(e), str(e))

    if sys.platform == "win32":
        print("4. Перетаскивание файла в окно (то же сообщение, что шлет Проводник)")
        import ctypes
        from ctypes import wintypes

        from ui import dnd

        kernel32 = ctypes.WinDLL("kernel32")
        user32 = ctypes.WinDLL("user32")
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

        class DROPFILES(ctypes.Structure):
            _fields_ = [("pFiles", wintypes.DWORD), ("pt", wintypes.POINT),
                        ("fNC", wintypes.BOOL), ("fWide", wintypes.BOOL)]

        import time

        def pump(seconds=0.6):
            """Крутим очередь событий: брошенные файлы забираются по таймеру."""
            end = time.perf_counter() + seconds
            while time.perf_counter() < end:
                view.update()
                time.sleep(0.01)

        def drop(hwnd, paths):
            payload = ("\0".join(paths) + "\0\0").encode("utf-16-le")
            size = ctypes.sizeof(DROPFILES) + len(payload)
            h = kernel32.GlobalAlloc(0x0042, size)          # GMEM_MOVEABLE | GMEM_ZEROINIT
            p = kernel32.GlobalLock(h)
            df = DROPFILES.from_address(p)
            df.pFiles, df.fWide = ctypes.sizeof(DROPFILES), True
            ctypes.memmove(p + ctypes.sizeof(DROPFILES), payload, len(payload))
            kernel32.GlobalUnlock(h)
            user32.PostMessageW(hwnd, dnd.WM_DROPFILES, h, 0)

        from model import AppModel
        from presenter import AppPresenter
        from ui.tab_plasma_dxf import TabPlasmaDxf
        from view import MainView

        view = MainView()
        view.withdraw()
        pres = AppPresenter(AppModel(), view)
        pres.show_main_menu()
        got = []
        ok = dnd.enable_file_drop(view, lambda paths: (got.append(paths), pres.handle_dropped_files(paths)))
        check("перетаскивание включилось", ok)
        drop(view.winfo_id(), [path, os.path.join(tmp, "второй файл.txt")])
        pump()
        check("пути дошли до программы (с русскими буквами)", got and got[0][0] == path, got)
        check("программа сама перешла на экран DXF", isinstance(pres.current_screen, TabPlasmaDxf),
              type(pres.current_screen).__name__)
        text = pres.current_screen.res_box.cget("text")
        check("показан разбор: длина реза и врезки",
              "Длина реза" in text and "Врезок:           4" in text, text[:120])
        check("отмечено, что брошено два файла", "Брошено файлов: 2" in text, text[:60])
        pres.current_screen.ent_S.insert(0, "10")
        pres.current_screen.recalc()
        view.update()
        check("пересчет с толщиной — масса показана", "Масса (S=10 мм)" in pres.current_screen.res_box.cget("text"))
        check("эскиз нарисован: по линии на каждый из 4 контуров",
              len(pres.current_screen.canvas.find_all()) == 4,
              len(pres.current_screen.canvas.find_all()))
        shown = []
        view.show_error = shown.append
        drop(view.winfo_id(), [os.path.join(tmp, "второй файл.txt")])
        pump()
        check("не-DXF файл — сообщение, экран не меняется",
              shown and "только DXF" in shown[0] and isinstance(pres.current_screen, TabPlasmaDxf), shown)
        view.title("проверка после перехвата")
        view.update()
        check("окно после перехвата работает как раньше", view.title() == "проверка после перехвата")
        view.destroy()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\nИтого: пройдено {passed}, провалено {failed}")
sys.exit(1 if failed else 0)
