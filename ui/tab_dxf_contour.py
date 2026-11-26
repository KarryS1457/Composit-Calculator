import tkinter as tk
from tkinter import filedialog, ttk

ALL_LAYERS = "Все слои"


class TabDxfContour(tk.Frame):
    """Анализ контуров DXF: общая длина всех линий чертежа (бывшая
    отдельная программа dxf_analyser.exe).

    Файл можно бросить в окно программы, пока открыт этот экран (см.
    ui/dnd.py), или выбрать кнопкой. После разбора в списке слоев появляются
    слои чертежа — длину можно посчитать по одному слою."""

    def __init__(self, parent, presenter):
        super().__init__(parent)
        self.presenter = presenter
        self.current_path = None

        tk.Button(self, text="← НАЗАД В МЕНЮ", font=("Arial", 9),
                  fg="#7f8c8d", relief="flat",
                  command=self.presenter.show_main_menu).pack(anchor="w", pady=(0, 10))

        tk.Label(self, text="АНАЛИЗ КОНТУРОВ DXF",
                 font=("Arial", 10, "bold")).pack(anchor="w")
        tk.Label(self, text="Общая длина всех линий чертежа, как они нарисованы — "
                            "без отбора линий реза, как на экране плазмы.",
                 font=("Arial", 8), fg="#7f8c8d", justify="left",
                 wraplength=560).pack(anchor="w")

        drop = tk.Frame(self, bg="#ecf0f1", relief="groove", bd=2)
        drop.pack(fill="x", pady=(8, 8), ipady=6)
        tk.Label(drop, text="Перетащите DXF-файл в окно программы",
                 font=("Arial", 11, "bold"), fg="#2c3e50", bg="#ecf0f1").pack(pady=(6, 2))
        tk.Button(drop, text="Выбрать файл вручную", font=("Arial", 9),
                  command=self.open_file).pack(pady=(0, 4))

        row = tk.Frame(self)
        row.pack(fill="x")
        tk.Label(row, text="Слой:", font=("Arial", 10)).pack(side="left")
        self.combo_layer = ttk.Combobox(row, values=[ALL_LAYERS], state="readonly", width=30)
        self.combo_layer.set(ALL_LAYERS)
        self.combo_layer.pack(side="left", padx=6)
        self.combo_layer.bind("<<ComboboxSelected>>", lambda _e: self.recalc())

        self.res_box = tk.Label(self, text="Ожидание файла...", justify="left",
                                anchor="nw", font=("Consolas", 11), bg="#ecf0f1",
                                fg="#555555", relief="sunken", padx=10, pady=8)
        self.res_box.pack(fill="both", expand=True, pady=(8, 6))
        self.res_box.bind("<Configure>",
                          lambda e: self.res_box.config(wraplength=max(200, e.width - 24)))

    # --- ввод ------------------------------------------------------------
    def open_file(self):
        path = filedialog.askopenfilename(
            title="Выберите DXF чертеж",
            filetypes=[("Чертежи DXF", "*.dxf"), ("Все файлы", "*.*")])
        if path:
            self.presenter.handle_contour_file(path, reset_layer=True)

    def recalc(self):
        if self.current_path:
            self.presenter.handle_contour_file(self.current_path)

    def get_layer(self):
        """Выбранный слой или None — все слои."""
        value = self.combo_layer.get()
        return None if value == ALL_LAYERS else value

    def reset_layer(self):
        self.combo_layer.set(ALL_LAYERS)

    # --- вывод -----------------------------------------------------------
    def show_results(self, text, error=False):
        self.res_box.config(text=text, fg="#c0392b" if error else "#333333")

    def show_file(self, path, result):
        """Файл разобран: запомнить его и обновить список слоев."""
        self.current_path = path
        self.combo_layer.config(values=[ALL_LAYERS] + result["layers"])
        self.combo_layer.set(result["layer"] or ALL_LAYERS)

    def clear_file(self):
        self.current_path = None
        self.combo_layer.config(values=[ALL_LAYERS])
        self.combo_layer.set(ALL_LAYERS)
