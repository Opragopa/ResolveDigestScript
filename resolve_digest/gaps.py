"""Modeless gap editor for the Edit page. No media or layout regeneration."""
from .fusion import current_project, ResolveUpdateError


class GapEditor:
    def __init__(self):
        timeline = current_project().GetCurrentTimeline()
        if not timeline:
            raise ResolveUpdateError("Откройте таймлайн дайджеста.")
        self.timeline_id = timeline.GetUniqueId()
        self.name = timeline.GetName()
        matches = []
        for clip in timeline.GetItemListInTrack("video", 1) or []:
            comp = clip.GetFusionCompByIndex(1)
            if comp and comp.FindTool("DigestLayout"):
                matches.append(comp)
        if len(matches) != 1:
            raise ResolveUpdateError(
                "Нужна одна композиция с DigestLayout на V1. Для старого выпуска "
                "один раз запустите ResolveDigest в режиме «Только переверстать текст».")
        self.comp = matches[0]
        self.macro = self.comp.FindTool("DigestLayout")
        self.inspector = self.comp.FindTool("DigestTitle")
        if self.inspector and self.inspector.GetInput("Gap01") is None:
            self.inspector = None
        self.titles = []
        self.base = int(self.macro.GetInput("GapPx"))
        self.initial = []
        for i in range(1, 6):
            title = self.comp.FindTool(f"title_{i:02d}")
            self.titles.append(" ".join(title.GetInput("StyledText").split()))
            self.initial.append(self.read(i))

    def read(self, i):
        if self.inspector is not None:
            return int(self.inspector.GetInput(f"Gap{i:02d}"))
        return self.base + int(self.macro.GetInput(f"Offset{i:02d}"))

    def set_gap(self, i, value):
        if not 1 <= i <= 5 or abs(value - self.base) > 1000:
            raise ValueError("Поправка должна быть в пределах ±1000 px.")
        timeline = current_project().GetCurrentTimeline()
        if not timeline or timeline.GetUniqueId() != self.timeline_id:
            raise ResolveUpdateError("Сменился таймлайн. Откройте панель заново.")
        key = f"Offset{i:02d}"
        body = self.comp.FindTool(f"body_{i:02d}")
        if self.macro.GetInput("GapPx") != self.base or (
                f"DigestLayout.{key}" not in (body.Center.GetExpression() or "")):
            raise ResolveUpdateError("Верстка изменилась. Откройте панель заново.")
        if self.read(i) == value:
            return
        if self.inspector is not None:
            written = self.inspector.SetInput(f"Gap{i:02d}", value)
        else:
            written = self.macro.SetInput(key, value - self.base)
        if written is False or self.read(i) != value:
            raise ResolveUpdateError("Resolve не применил отступ. Проверьте DigestLayout.")


def show_gaps():
    import tkinter as tk
    from tkinter import messagebox, ttk

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        editor = GapEditor()
    except Exception as error:
        messagebox.showerror("Отступы дайджеста", str(error), parent=root)
        root.destroy()
        return
    root.title(f"Отступы · {editor.name}")
    root.resizable(False, False)
    bg, fg, accent = "#222326", "#f0f0f1", "#76dfbc"
    root.configure(bg=bg)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("TScale", background=bg, troughcolor="#484a4f",
                    bordercolor=bg, lightcolor=accent, darkcolor=accent, sliderlength=15)
    style.configure("TSpinbox", fieldbackground="#36373b", foreground=fg,
                    background="#484a4f", arrowcolor=fg, bordercolor=bg)
    status = tk.StringVar(value="Изменения применяются сразу")
    pending = {}

    def label(parent, text, color=fg):
        return tk.Label(parent, text=text, fg=color, bg=bg, font=("Segoe UI", 10), anchor="w")

    label(root, "ОТСТУП ПОД ЗАГОЛОВКОМ   /   PX", accent).pack(fill="x", padx=16, pady=(14, 6))

    def add_row(i, title, initial):
        row = tk.Frame(root, bg=bg)
        row.pack(fill="x", padx=16, pady=5)
        heading = label(row, "")
        heading.pack(fill="x")
        font = heading.cget("font")
        while title and root.tk.call("font", "measure", font, title) > 292:
            title = title[:-1]
        heading.configure(text=f"{i:02d}   {title}" + ("…" if title != editor.titles[i-1] else ""))
        text = tk.StringVar(value=str(initial))
        slider = tk.DoubleVar(value=initial)

        def apply():
            pending.pop(i, None)
            try:
                value = int(text.get())
                editor.set_gap(i, value)
                slider.set(value)
                status.set(f"Новость {i}   ·   {value} px")
            except ValueError:
                status.set("Введите целое число в пределах ±1000 от общего отступа.")
            except Exception as error:
                status.set(str(error))

        def schedule(delay=0):
            if i in pending:
                root.after_cancel(pending[i])
            pending[i] = root.after(delay, apply)

        def slide(value):
            text.set(str(round(float(value))))
            if i not in pending:
                schedule(60)

        def restore():
            text.set(str(initial))
            schedule()

        scale = ttk.Scale(row, from_=max(editor.base-1000, min(-100, initial)),
                          to=max(300, initial, editor.base), length=222,
                          variable=slider, command=slide)
        scale.pack(side="left", pady=4)
        number = ttk.Spinbox(row, from_=editor.base-1000, to=editor.base+1000, width=6,
                             textvariable=text, command=schedule, justify="right",
                             font=("Segoe UI", 10))
        number.pack(side="left", padx=8)
        number.bind("<Return>", lambda e: schedule())
        number.bind("<FocusOut>", lambda e: schedule())
        tk.Button(row, text="↶", command=restore, bg="#36373b", fg=fg, relief="flat",
                  font=("Segoe UI", 11), width=3, pady=0).pack(side="right")

    for i, title in enumerate(editor.titles, 1):
        add_row(i, title, editor.initial[i-1])
    tk.Label(root, textvariable=status, font=("Segoe UI", 9), fg=accent, bg=bg,
             wraplength=330, justify="left", anchor="w").pack(fill="x", padx=16, pady=(6, 12))

    def close():
        if pending:
            root.after(100, close)
        else:
            root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    root.bind("<Escape>", lambda e: close())
    root.update_idletasks()
    root.geometry(f"+{max(0, root.winfo_screenwidth()-root.winfo_reqwidth()-36)}+140")
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    show_gaps()
