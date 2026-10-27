import tkinter as tk


class TabPlasma(tk.Frame):
    """Длина контура плазменной резки кольца/фланца из листа (раздел
    "Плазма" файла "Считай")."""

    def __init__(self, parent, presenter):
        super().__init__(parent)
        self.presenter = presenter
        self.inputs = []

        tk.Button(self, text="← НАЗАД В МЕНЮ", font=("Arial", 9),
                  fg="#7f8c8d", relief="flat",
                  command=self.presenter.show_main_menu).pack(anchor="w", pady=(0, 20))

        tk.Button(self, text="ДЕТАЛЬ ПРОИЗВОЛЬНОЙ ФОРМЫ ИЗ DXF-ФАЙЛА →",
                  bg="#34495e", fg="white", font=("Arial", 10, "bold"),
                  command=self.presenter.show_plasma_dxf).pack(fill="x", pady=(0, 15), ipady=4)

        self.add_label("ПЛАЗМЕННАЯ РЕЗКА: ДЛИНА КОНТУРА", bold=True)

        self.add_label("\nКольцо (фланец):", bold=True)
        self.ent_D = self.add_entry("Внешний диаметр D (мм):")
        self.ent_d = self.add_entry("Внутренний диаметр d (мм), 0 — диск:")
        self.ent_S = self.add_entry("Толщина листа S (мм):")
        self.ent_n = self.add_entry("Число сегментов (1 — цельное):", default="1")

        self.add_label("\nОтверстия (для закладных/разрезных):", bold=True)
        self.ent_holes = self.add_entry("Количество отверстий:")
        self.ent_hole_d = self.add_entry("Диаметр отверстия (мм):")

        self.btn_calc = tk.Button(self, text="РАССЧИТАТЬ", bg="#2c3e50", fg="white",
                                  font=("Arial", 12, "bold"), command=self.on_calc_click)
        self.btn_calc.pack(fill="x", pady=20, ipady=10)

        self.res_box = tk.Label(self, text="Результат появится здесь", justify="left",
                                anchor="nw", font=("Consolas", 10), bg="#ecf0f1",
                                relief="sunken", padx=10, pady=10)
        self.res_box.pack(fill="both", expand=True)

    def add_label(self, text, bold=False):
        f = ("Arial", 10, "bold") if bold else ("Arial", 10)
        tk.Label(self, text=text, font=f).pack(anchor="w")

    def add_entry(self, label_text, default=""):
        self.add_label(label_text)
        e = tk.Entry(self, validate="key", validatecommand=self.presenter.vcmd)
        if default:
            e.insert(0, default)
        e.pack(fill="x", pady=2)
        e.bind("<Return>", self.move_focus)
        e.bind("<Down>", self.move_focus)
        e.bind("<Up>", self.move_focus)
        self.inputs.append(e)
        return e

    def move_focus(self, event):
        current = event.widget
        if current in self.inputs:
            idx = self.inputs.index(current)
            if event.keysym in ("Down", "Return") and idx < len(self.inputs) - 1:
                self.inputs[idx + 1].focus_set()
            elif event.keysym == "Return" and idx == len(self.inputs) - 1:
                self.on_calc_click()
            elif event.keysym == "Up" and idx > 0:
                self.inputs[idx - 1].focus_set()
        return "break"

    def on_calc_click(self):
        def num(entry):
            return float(entry.get() or 0)

        try:
            raw = {
                "D": num(self.ent_D),
                "d": num(self.ent_d),
                "S": num(self.ent_S),
                "n": num(self.ent_n),
                "holes": num(self.ent_holes),
                "hole_d": num(self.ent_hole_d),
            }
        except ValueError:
            self.show_results("ОШИБКА: Проверьте ввод")
            return
        self.presenter.handle_plasma_calculation(raw)

    def show_results(self, text):
        self.res_box.config(text=text)
