#!/usr/bin/env python3
"""Expense Tracker - Netflix-inspired dashboard.  Run: python expense_tracker.py

What changed vs. the original script
------------------------------------
* Dark "Netflix" look: black background, red accent, sidebar navigation,
  card layout, hover effects everywhere.
* Dashboard page: 4 KPI cards, an interactive pie chart (hover a slice for
  details, click it to filter the expenses list), a daily bar chart with
  hover tooltips, and a recent-transactions list.
* Trends page: last 6 months bar chart + top categories bar list.
* Expenses page: live search, click-to-sort columns, category filter.
* Add / Edit opens a dark modal dialog with inline validation (no popup).
* Same SQLite file (expenses.db) and same schema, amounts still stored as
  integer paise - existing data keeps working.
* --version prints the version; the sidebar shows it too.
"""
import csv
import math
import sqlite3
import sys
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

APP_VERSION = "2.1.0"
DB_FILE = Path(__file__).with_name("expenses.db")
CATEGORIES = ["Food", "Travel", "Shopping", "Bills", "Education", "Health", "Other"]
ALL_TIME = "All time"

# ---- palette (Netflix-ish: near black + red) ------------------------------
BG = "#0b0b10"
SIDEBAR = "#0f0f16"
CARD = "#181820"
CARD_HI = "#23232f"
LINE = "#2a2a37"
TEXT = "#f5f5f7"
MUTED = "#8b8b99"
ACCENT = "#e50914"
ACCENT_DARK = "#b20710"
ACCENT_SOFT = "#ff4d57"
GOOD = "#1f8a4c"

CATEGORY_COLORS = {
    "Food": "#e50914", "Travel": "#f5a623", "Shopping": "#7b61ff",
    "Bills": "#00b8d4", "Education": "#2ecc71", "Health": "#ff6ec7",
    "Other": "#8b8b99",
}
PALETTE = ["#e50914", "#f5a623", "#7b61ff", "#00b8d4", "#2ecc71",
           "#ff6ec7", "#4d8dff", "#ffd166", "#8b8b99"]

FONT = "TkDefaultFont"  # replaced at startup with a font that exists


def color_for(label):
    if label in CATEGORY_COLORS:
        return CATEGORY_COLORS[label]
    return PALETTE[sum(ord(c) for c in str(label)) % len(PALETTE)]


def rupees(paise):
    return f"₹{paise / 100:,.2f}"


def short_money(paise):
    v = paise / 100
    if v >= 1_00_00_000:
        return f"₹{v / 1_00_00_000:.1f}Cr"
    if v >= 1_00_000:
        return f"₹{v / 1_00_000:.1f}L"
    if v >= 1000:
        return f"₹{v / 1000:.1f}k"
    return f"₹{v:.0f}"


def month_label(month):
    """'2026-12' -> 'December 2026'."""
    try:
        return datetime.strptime(month, "%Y-%m").strftime("%B %Y")
    except ValueError:
        return month or ALL_TIME


def days_in_month(month):
    y, m = map(int, month.split("-"))
    return ((date(y + (m == 12), m % 12 + 1, 1) - date(y, m, 1)).days)


# ---- animation helpers ------------------------------------------------------
ANIMATE = True  # toggled from the sidebar ("Animations: on / off")


def ease_out(t):
    """0..1 -> 0..1: quick start, soft landing."""
    return 1 - (1 - t) ** 3


def lerp(a, b, t):
    return a + (b - a) * t


# ---- storage ---------------------------------------------------------------
class Database:
    """Amounts are stored as integer paise to avoid rounding errors."""

    def __init__(self, path=DB_FILE):
        self.con = sqlite3.connect(path)
        with self.con:
            self.con.execute(
                "CREATE TABLE IF NOT EXISTS expenses("
                "id INTEGER PRIMARY KEY, day TEXT NOT NULL, category TEXT NOT NULL,"
                "note TEXT, paise INTEGER NOT NULL)")

    def save(self, row, row_id=None):
        with self.con:
            if row_id is None:
                self.con.execute(
                    "INSERT INTO expenses(day,category,note,paise) VALUES(?,?,?,?)", row)
            else:
                self.con.execute(
                    "UPDATE expenses SET day=?,category=?,note=?,paise=? WHERE id=?",
                    (*row, row_id))

    def delete(self, row_id):
        with self.con:
            self.con.execute("DELETE FROM expenses WHERE id=?", (row_id,))

    def fetch(self, month="", category="All", search=""):
        sql = "SELECT id,day,category,note,paise FROM expenses WHERE day LIKE ?"
        args = [month + "%"]
        if category and category != "All":
            sql += " AND category=?"
            args.append(category)
        if search:
            sql += " AND (note LIKE ? OR category LIKE ?)"
            args += [f"%{search}%", f"%{search}%"]
        return self.con.execute(sql + " ORDER BY day DESC, id DESC", args).fetchall()

    def by_category(self, month=""):
        return self.con.execute(
            "SELECT category, SUM(paise) FROM expenses WHERE day LIKE ?"
            " GROUP BY category ORDER BY SUM(paise) DESC", (month + "%",)).fetchall()

    def by_day(self, month=""):
        return self.con.execute(
            "SELECT day, SUM(paise) FROM expenses WHERE day LIKE ?"
            " GROUP BY day ORDER BY day", (month + "%",)).fetchall()

    def by_month(self, limit=6):
        return self.con.execute(
            "SELECT substr(day,1,7) AS m, SUM(paise) FROM expenses"
            " GROUP BY m ORDER BY m DESC LIMIT ?", (limit,)).fetchall()

    def months(self):
        return [r[0] for r in self.con.execute(
            "SELECT DISTINCT substr(day,1,7) FROM expenses ORDER BY 1 DESC")]


# ---- small themed widgets ---------------------------------------------------
class Btn(tk.Label):
    """Flat clickable label with hover colour (tk.Button cannot be themed dark on Windows)."""

    def __init__(self, master, text, command=None, bg=CARD, fg=TEXT, hover=CARD_HI,
                 font=None, padx=14, pady=8, **kw):
        super().__init__(master, text=text, bg=bg, fg=fg, font=font, padx=padx, pady=pady,
                         cursor="hand2", **kw)
        self._bg, self._hover, self._cmd = bg, hover, command
        self.bind("<Enter>", lambda e: self.config(bg=self._hover))
        self.bind("<Leave>", lambda e: self.config(bg=self._bg))
        self.bind("<ButtonPress-1>", lambda e: self.config(bg=self._hover))
        self.bind("<ButtonRelease-1>", lambda e: self.config(bg=self._bg))
        self.bind("<Button-1>", lambda e: self._cmd and self._cmd())


class NavBtn(tk.Frame):
    """Sidebar item: a thin red indicator bar + a text label."""

    def __init__(self, master, text, command, font):
        super().__init__(master, bg=SIDEBAR, cursor="hand2")
        self.indicator = tk.Frame(self, width=3, bg=SIDEBAR)
        self.indicator.pack(side="left", fill="y")
        self.label = tk.Label(self, text=text, bg=SIDEBAR, fg=MUTED, font=font,
                              anchor="w", padx=18, pady=11)
        self.label.pack(side="left", fill="x", expand=True)
        self.command = command
        self.active = False
        for w in (self, self.indicator, self.label):
            w.bind("<Button-1>", lambda e: self.command())
            w.bind("<Enter>", self._enter)
            w.bind("<Leave>", self._leave)

    def _enter(self, _e):
        self.label.config(bg=CARD_HI, fg=TEXT)

    def _leave(self, _e):
        self.label.config(bg=SIDEBAR, fg=TEXT if self.active else MUTED)

    def set_active(self, active):
        self.active = active
        self.indicator.config(bg=ACCENT if active else SIDEBAR)
        self.label.config(fg=TEXT if active else MUTED, font=(FONT, 11, "bold" if active else "normal"))


# ---- charts drawn on a tk.Canvas (no matplotlib needed) --------------------
class PieChart(tk.Canvas):
    """Interactive pie: hover a slice to highlight + show its value, click to select."""

    def __init__(self, master, on_select=None, height=260, **kw):
        super().__init__(master, bg=CARD, highlightthickness=0, height=height, **kw)
        self.on_select = on_select
        self.items = []
        self.slices = []
        self.hover = None
        self._cx = self._cy = self._r = 0
        self._anim = 1.0          # sweep-in progress, 0..1
        self._pop = 0.0           # hover pop-out progress, 0..1
        self._after = None
        self._pop_after = None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self.bind("<Button-1>", self._click)

    def set_data(self, items):
        items = [(k, v) for k, v in items if v > 0]
        changed = items != self.items
        self.items = items
        self.hover = None
        self._pop = 0.0
        if ANIMATE and changed and items:
            if self._after:
                self.after_cancel(self._after)
            self._anim = 0.0
            self.redraw()
            self._after = self.after(16, self._sweep_step)
        else:
            self._anim = 1.0
            self.redraw()

    def _sweep_step(self):
        """Slices sweep in clockwise from the top."""
        self._anim = min(1.0, self._anim + 0.085)
        self.redraw()
        self._after = self.after(16, self._sweep_step) if self._anim < 1.0 else None

    def redraw(self):
        self.delete("all")
        self.slices = []
        w, h = self.winfo_width(), self.winfo_height()
        if w < 60 or h < 60:
            return
        if not self.items:
            self.create_text(w / 2, h / 2, text="No expenses yet for this period",
                             fill=MUTED, font=(FONT, 10))
            return
        total = sum(v for _, v in self.items)
        r = max(40, min(w * 0.25, h * 0.34))
        self._r = r
        cx = 24 + r
        cy = h / 2
        self._cx, self._cy = cx, cy
        start = 90.0
        for label, value in self.items:
            extent = 360.0 * value / total
            shown = extent * self._anim                     # sweep-in
            dx = dy = 0.0
            if self.hover == label:
                mid = math.radians(start - extent / 2)
                dx, dy = 9 * self._pop * math.cos(mid), -9 * self._pop * math.sin(mid)
            self.create_arc(cx - r + dx, cy - r + dy, cx + r + dx, cy + r + dy,
                            start=start, extent=-shown, fill=color_for(label),
                            outline=CARD, width=2)
            self.slices.append((label, value, start, extent))
            start -= extent
        # centre label, on a small "donut hole" so the text is readable at any size
        hw, hh = min(46, r * 0.58), min(22, r * 0.30)
        self.create_oval(cx - hw, cy - hh, cx + hw, cy + hh, fill=CARD, width=0)
        if self.hover:
            val = next(v for l, v in self.items if l == self.hover)
            self.create_text(cx, cy - 7, text=self.hover, fill=TEXT, font=(FONT, 9, "bold"))
            self.create_text(cx, cy + 8, text=short_money(val), fill=MUTED, font=(FONT, 8))
        else:
            self.create_text(cx, cy - 7, text="TOTAL", fill=MUTED, font=(FONT, 8))
            self.create_text(cx, cy + 8, text=short_money(total), fill=TEXT, font=(FONT, 11, "bold"))
        # legend (drops the amount when the canvas is too narrow to fit it)
        lx = cx + r + 22
        compact = w - (lx + 18) - 12 < 150
        ly = max(12, h / 2 - len(self.items) * 13)
        for i, (label, value) in enumerate(self.items):
            y = ly + i * 26
            self.create_rectangle(lx, y, lx + 10, y + 10, fill=color_for(label), width=0)
            self.create_text(lx + 18, y + 5, anchor="w", text=label, fill=TEXT,
                             font=(FONT, 8 if compact else 9))
            self.create_text(w - 10, y + 5, anchor="e", fill=MUTED, font=(FONT, 8),
                             text=f"{value / total * 100:.0f}%" if compact
                             else f"{short_money(value)} · {value / total * 100:.0f}%")

    def _set_hover(self, label):
        if label != self.hover:
            self.hover = label
            self.config(cursor="hand2" if label else "")
            if ANIMATE:
                self._animate_pop()
            else:
                self._pop = 1.0 if label else 0.0
                self.redraw()

    def _animate_pop(self):
        """Slide the hovered slice out; let it settle back when the pointer leaves."""
        if self._pop_after:
            self.after_cancel(self._pop_after)
            self._pop_after = None
        target = 1.0 if self.hover else 0.0
        step = 0.2 if target > self._pop else -0.2
        self._pop = max(0.0, min(1.0, self._pop + step))
        self.redraw()
        if (step > 0 and self._pop < 1.0) or (step < 0 and self._pop > 0.0):
            self._pop_after = self.after(16, self._animate_pop)

    def _motion(self, e):
        if not self.slices or self._anim < 1.0:
            return
        label = None
        if math.hypot(e.x - self._cx, e.y - self._cy) <= self._r:
            ang = math.degrees(math.atan2(self._cy - e.y, e.x - self._cx)) % 360
            for lab, _val, start, extent in self.slices:
                if (start - ang) % 360 <= extent:
                    label = lab
                    break
        self._set_hover(label)

    def _click(self, _e):
        if self.hover and self.on_select:
            self.on_select(self.hover)


class BarChart(tk.Canvas):
    """Vertical bars with a short grow animation and a hover value label."""

    def __init__(self, master, height=260, **kw):
        super().__init__(master, bg=CARD, highlightthickness=0, height=height, **kw)
        self.labels, self.values = [], []
        self.hover = -1
        self._slots = []
        self._scales = []
        self._frame = 0
        self._after = None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._set_hover(-1))

    def set_data(self, labels, values, animate=True):
        if self._after:
            self.after_cancel(self._after)
            self._after = None
        self.labels, self.values = list(labels), list(values)
        self.hover = -1
        self._frame = 0
        self._scales = [1.0] * len(self.values)
        if animate and ANIMATE and self.values:
            self._scales = [0.0] * len(self.values)
            self._after = self.after(16, self._step)
        self.redraw()

    def _step(self):
        """Bars rise one after another, easing into place."""
        self._frame += 1
        n = len(self.values)
        self._scales = [ease_out(max(0.0, min(1.0, (self._frame - i * 1.2) / 14)))
                        for i in range(n)]
        self.redraw()
        if self._frame < 14 + 1.2 * n:
            self._after = self.after(16, self._step)
        else:
            self._after = None
            self._scales = [1.0] * n
            self.redraw()

    def redraw(self):
        self.delete("all")
        self._slots = []
        w, h = self.winfo_width(), self.winfo_height()
        if w < 60 or h < 60:
            return
        if not self.values or max(self.values) <= 0:
            self.create_text(w / 2, h / 2, text="No expenses yet for this period",
                             fill=MUTED, font=(FONT, 10))
            return
        left, right, top, bottom = 56, 12, 22, 26
        pw, ph = w - left - right, h - top - bottom
        peak = max(self.values)
        for i in range(5):
            y = top + ph * i / 4
            self.create_line(left, y, w - right, y, fill=LINE)
            self.create_text(left - 8, y, anchor="e", text=short_money(peak * (1 - i / 4)),
                             fill=MUTED, font=(FONT, 8))
        n = len(self.values)
        slot = pw / n
        bw = max(4, min(slot * 0.62, 38))
        step = 1 if n <= 14 else math.ceil(n / 12)
        for i, (lab, val) in enumerate(zip(self.labels, self.values)):
            xc = left + slot * (i + 0.5)
            bh = ph * val / peak * self._scales[i]
            y0 = top + ph - bh
            col = ACCENT_SOFT if i == self.hover else ACCENT
            self.create_rectangle(xc - bw / 2, y0, xc + bw / 2, top + ph, fill=col, width=0)
            if i % step == 0:
                self.create_text(xc, top + ph + 12, text=lab, fill=MUTED, font=(FONT, 8))
            self._slots.append((xc - slot / 2, xc + slot / 2))
            if i == self.hover and self._scales[i] >= 0.999:
                self.create_text(min(max(xc, left + 30), w - right - 30), max(y0 - 10, 10),
                                 text=rupees(val), fill=TEXT, font=(FONT, 9, "bold"))

    def _set_hover(self, idx):
        if idx != self.hover:
            self.hover = idx
            self.redraw()

    def _motion(self, e):
        idx = -1
        for i, (x0, x1) in enumerate(self._slots):
            if x0 <= e.x <= x1:
                idx = i
                break
        self._set_hover(idx)


class HBarChart(tk.Canvas):
    """Horizontal bars: used for the top-categories list on the Trends page."""

    def __init__(self, master, height=260, **kw):
        super().__init__(master, bg=CARD, highlightthickness=0, height=height, **kw)
        self.items = []
        self.bind("<Configure>", lambda e: self.redraw())

    def set_data(self, items):
        self.items = list(items)
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 60 or h < 60:
            return
        if not self.items:
            self.create_text(w / 2, h / 2, text="No expenses yet", fill=MUTED, font=(FONT, 10))
            return
        peak = max(v for _, v in self.items)
        row_h = min(36, (h - 8) / len(self.items))
        label_w = 88
        for i, (label, value) in enumerate(self.items):
            y = 4 + i * row_h
            self.create_text(10, y + row_h / 2, anchor="w", text=label, fill=TEXT, font=(FONT, 10))
            x0 = label_w + 10
            maxw = max(20, w - x0 - 100)
            bw = max(2, maxw * value / peak)
            self.create_rectangle(x0, y + row_h * 0.22, x0 + bw, y + row_h * 0.78,
                                  fill=color_for(label), width=0)
            self.create_text(x0 + bw + 8, y + row_h / 2, anchor="w", text=short_money(value),
                             fill=MUTED, font=(FONT, 9))


# ---- Add / Edit dialog ------------------------------------------------------
class ExpenseDialog(tk.Toplevel):
    def __init__(self, app, row=None):
        super().__init__(app)
        self.app = app
        self.row_id = row[0] if row else None
        self.result = None
        self.title("Edit expense" if row else "Add expense")
        self.configure(bg=CARD)
        self.resizable(False, False)
        self.transient(app)
        self.day = tk.StringVar(value=row[1] if row else date.today().isoformat())
        self.category = tk.StringVar(value=row[2] if row else CATEGORIES[0])
        self.amount = tk.StringVar(value=f"{row[4] / 100:.2f}" if row else "")
        self.note = tk.StringVar(value=row[3] if row else "")

        box = tk.Frame(self, bg=CARD, padx=22, pady=18)
        box.pack(fill="both", expand=True)
        tk.Label(box, text="EDIT EXPENSE" if row else "ADD EXPENSE", bg=CARD, fg=ACCENT,
                 font=(FONT, 13, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        fields = [("DATE (YYYY-MM-DD)", tk.Entry(box, textvariable=self.day)),
                  ("CATEGORY", ttk.Combobox(box, textvariable=self.category, state="readonly",
                                            values=CATEGORIES)),
                  ("AMOUNT (₹)", tk.Entry(box, textvariable=self.amount)),
                  ("NOTE", tk.Entry(box, textvariable=self.note))]
        self.widgets = []
        for i, (label, widget) in enumerate(fields, start=1):
            tk.Label(box, text=label, bg=CARD, fg=MUTED, font=(FONT, 8, "bold")).grid(
                row=i * 2 - 1, column=0, sticky="w", pady=(6, 2))
            if isinstance(widget, tk.Entry) and not isinstance(widget, ttk.Widget):  # ttk widgets reject bg/fg
                widget.configure(bg=CARD_HI, fg=TEXT, insertbackground=TEXT, relief="flat",
                                 font=(FONT, 11), width=30, highlightthickness=1,
                                 highlightbackground=LINE, highlightcolor=ACCENT)
            widget.grid(row=i * 2, column=0, sticky="ew")
            widget.bind("<Return>", lambda e: self.save())
            self.widgets.append(widget)
        self.err = tk.Label(box, text="", bg=CARD, fg=ACCENT_SOFT, font=(FONT, 9), anchor="w")
        self.err.grid(row=9, column=0, sticky="w", pady=(8, 0))
        btns = tk.Frame(box, bg=CARD)
        btns.grid(row=10, column=0, sticky="e", pady=(6, 0))
        Btn(btns, "Cancel", self.destroy, bg=CARD_HI, hover=LINE, font=(FONT, 10), padx=18).pack(
            side="left", padx=(0, 8))
        Btn(btns, "Save", self.save, bg=ACCENT, hover=ACCENT_DARK, fg="white",
            font=(FONT, 10, "bold"), padx=22).pack(side="left")

        self.bind("<Escape>", lambda e: self.destroy())
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = app.winfo_rootx() + max(0, (app.winfo_width() - w) // 2)
        y = app.winfo_rooty() + max(0, (app.winfo_height() - h) // 3)
        self.geometry(f"+{x}+{y}")
        self.grab_set()
        self.widgets[0].focus_set()

    def read_form(self):
        try:
            day = datetime.strptime(self.day.get().strip(), "%Y-%m-%d").date()
        except ValueError:
            raise ValueError("Date must look like 2026-12-24")
        text = self.amount.get().strip().replace("₹", "").replace(",", "")
        try:
            value = Decimal(text)
        except InvalidOperation:
            raise ValueError("Amount must be a number, e.g. 250 or 199.50")
        if not value.is_finite() or not 0 < value <= 1_000_000_000:
            raise ValueError("Amount out of range (max ₹100 crore)")
        paise = int(round(value * 100))
        if paise <= 0:
            raise ValueError("Amount too small")
        return day.isoformat(), self.category.get(), self.note.get().strip(), paise

    def save(self):
        try:
            row = self.read_form()
        except ValueError as err:
            self.err.config(text=str(err))
            return
        self.app.db.save(row, self.row_id)
        self.result = row
        self.destroy()


# ---- main window ------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        global FONT
        self.title(f"Expense Tracker {APP_VERSION}")
        self.geometry("1280x820")
        self.minsize(1060, 700)
        self.configure(bg=BG)
        FONT = self.pick_font()
        self.db = Database()
        self.month = tk.StringVar(value=date.today().strftime("%Y-%m"))
        self.cat_filter = tk.StringVar(value="All")
        self.search = tk.StringVar()
        self.sort_col, self.sort_desc = "day", True
        self.rows = []
        self.page = None
        self._toast = None
        self._slide_job = None
        self._count_jobs = {}
        self._shown = {}
        self.build_style()
        self.build_sidebar()
        self.build_main()
        self.show_page("dashboard")
        self.bind("<Control-n>", lambda e: self.add_expense())
        self.bind("<F5>", lambda e: self.refresh())

    # -- theme ---------------------------------------------------------------
    def pick_font(self):
        fams = set(tkfont.families(self))
        for f in ("Segoe UI", "Helvetica Neue", "DejaVu Sans", "Arial", "Helvetica"):
            if f in fams:
                return f
        return "TkDefaultFont"

    def build_style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT,
                     rowheight=32, borderwidth=0, font=(FONT, 10))
        st.configure("Treeview.Heading", background=CARD, foreground=MUTED, relief="flat",
                     font=(FONT, 9, "bold"), padding=(8, 8))
        st.map("Treeview", background=[("selected", "#3a0d10")], foreground=[("selected", "#ffffff")])
        st.map("Treeview.Heading", background=[("active", CARD_HI)])
        st.configure("TCombobox", fieldbackground=CARD_HI, background=CARD_HI, foreground=TEXT,
                     arrowcolor=TEXT, bordercolor=LINE, lightcolor=CARD_HI, darkcolor=CARD_HI,
                     padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", CARD_HI)],
               foreground=[("readonly", TEXT)], selectbackground=[("readonly", CARD_HI)],
               selectforeground=[("readonly", TEXT)])
        st.configure("Vertical.TScrollbar", background=CARD_HI, troughcolor=BG,
                     bordercolor=BG, arrowcolor=MUTED)
        self.option_add("*TCombobox*Listbox.background", CARD_HI)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "white")

    # -- layout ----------------------------------------------------------------
    def build_sidebar(self):
        bar = tk.Frame(self, bg=SIDEBAR, width=222)
        bar.pack(side="left", fill="y")
        bar.pack_propagate(False)
        logo = tk.Frame(bar, bg=SIDEBAR)
        logo.pack(fill="x", padx=20, pady=(22, 20))
        tk.Label(logo, text="EXPENSE", font=(FONT, 19, "bold"), bg=SIDEBAR, fg=ACCENT).pack(anchor="w")
        tk.Label(logo, text="TRACKER", font=(FONT, 19, "bold"), bg=SIDEBAR, fg=TEXT).pack(anchor="w")
        self.nav = {}
        for key, text in (("dashboard", "Dashboard"), ("expenses", "Expenses"), ("trends", "Trends")):
            b = NavBtn(bar, text, lambda k=key: self.show_page(k), (FONT, 11))
            b.pack(fill="x", pady=1)
            self.nav[key] = b
        tk.Frame(bar, bg=SIDEBAR).pack(fill="both", expand=True)
        Btn(bar, "+  Add expense", self.add_expense, bg=ACCENT, hover=ACCENT_DARK, fg="white",
            font=(FONT, 11, "bold"), pady=12).pack(fill="x", padx=18, pady=(0, 10))
        self.anim_lbl = tk.Label(bar, text="Animations: on", bg=SIDEBAR, fg=MUTED,
                                 font=(FONT, 8), cursor="hand2")
        self.anim_lbl.pack(pady=(0, 2))
        self.anim_lbl.bind("<Button-1>", lambda e: self.toggle_animations())
        tk.Label(bar, text="Ctrl+N add · F5 refresh", bg=SIDEBAR, fg=MUTED,
                 font=(FONT, 8)).pack(pady=(0, 4))
        tk.Label(bar, text=f"v{APP_VERSION}", bg=SIDEBAR, fg=MUTED,
                 font=(FONT, 8)).pack(pady=(0, 14))

    def build_main(self):
        main = tk.Frame(self, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        head = tk.Frame(main, bg=BG)
        head.pack(fill="x", padx=24, pady=(18, 12))
        self.title_lbl = tk.Label(head, text="Dashboard", font=(FONT, 22, "bold"), bg=BG, fg=TEXT)
        self.title_lbl.pack(side="left")
        self.sub_lbl = tk.Label(head, text="", font=(FONT, 10), bg=BG, fg=MUTED)
        self.sub_lbl.pack(side="left", padx=12, pady=(9, 0))
        self.month_box = ttk.Combobox(head, textvariable=self.month, state="readonly",
                                      width=13, font=(FONT, 10))
        self.month_box.pack(side="right", ipady=3)
        self.month_box.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        tk.Label(head, text="Month", bg=BG, fg=MUTED, font=(FONT, 9)).pack(side="right", padx=8)
        self.body = tk.Frame(main, bg=BG)
        self.body.pack(fill="both", expand=True, padx=24, pady=(0, 18))
        self.pages = {}
        self.build_dashboard()
        self.build_expenses()
        self.build_trends()

    def build_dashboard(self):
        page = tk.Frame(self.body, bg=BG)
        self.pages["dashboard"] = page
        for i in range(4):
            page.columnconfigure(i, weight=1, uniform="kpi")
        page.rowconfigure(1, weight=1)

        self.kpi = {}
        for i, (key, title) in enumerate((("total", "TOTAL SPENT"), ("count", "ENTRIES"),
                                          ("avg", "AVG / DAY"), ("top", "TOP CATEGORY"))):
            card = tk.Frame(page, bg=CARD)
            card.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 12, 0), pady=(0, 14))
            tk.Label(card, text=title, bg=CARD, fg=MUTED, font=(FONT, 8, "bold")).pack(
                anchor="w", padx=16, pady=(12, 0))
            val = tk.Label(card, text="—", bg=CARD, fg=TEXT, font=(FONT, 18, "bold"))
            val.pack(anchor="w", padx=16)
            sub = tk.Label(card, text="", bg=CARD, fg=MUTED, font=(FONT, 8))
            sub.pack(anchor="w", padx=16, pady=(0, 12))
            self.kpi[key] = (val, sub)

        charts = tk.Frame(page, bg=BG)
        charts.grid(row=1, column=0, columnspan=4, sticky="nsew")
        charts.columnconfigure(0, weight=1)
        charts.columnconfigure(1, weight=1)
        charts.rowconfigure(0, weight=1)

        left = tk.Frame(charts, bg=CARD)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        tk.Label(left, text="Spending by category", bg=CARD, fg=TEXT,
                 font=(FONT, 11, "bold")).pack(anchor="w", padx=16, pady=(12, 0))
        tk.Label(left, text="Hover a slice for its value · click it to filter the Expenses page",
                 bg=CARD, fg=MUTED, font=(FONT, 8)).pack(anchor="w", padx=16)
        self.pie = PieChart(left, on_select=self.pick_category)
        self.pie.pack(fill="both", expand=True, padx=8, pady=8)

        right = tk.Frame(charts, bg=CARD)
        right.grid(row=0, column=1, sticky="nsew")
        tk.Label(right, text="Spending per day", bg=CARD, fg=TEXT,
                 font=(FONT, 11, "bold")).pack(anchor="w", padx=16, pady=(12, 0))
        tk.Label(right, text="Hover a bar to see the exact amount", bg=CARD, fg=MUTED,
                 font=(FONT, 8)).pack(anchor="w", padx=16)
        self.day_bars = BarChart(right)
        self.day_bars.pack(fill="both", expand=True, padx=8, pady=8)

        recent = tk.Frame(page, bg=CARD)
        recent.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(14, 0))
        tk.Label(recent, text="Recent transactions", bg=CARD, fg=TEXT,
                 font=(FONT, 11, "bold")).pack(anchor="w", padx=16, pady=(10, 2))
        self.recent_box = tk.Frame(recent, bg=CARD)
        self.recent_box.pack(fill="x", padx=16, pady=(0, 10))

    def build_expenses(self):
        page = tk.Frame(self.body, bg=BG)
        self.pages["expenses"] = page

        bar = tk.Frame(page, bg=BG)
        bar.pack(fill="x", pady=(0, 10))
        tk.Label(bar, text="Search", bg=BG, fg=MUTED, font=(FONT, 9)).pack(side="left")
        entry = tk.Entry(bar, textvariable=self.search, bg=CARD, fg=TEXT, insertbackground=TEXT,
                         relief="flat", font=(FONT, 10), width=26, highlightthickness=1,
                         highlightbackground=LINE, highlightcolor=ACCENT)
        entry.pack(side="left", padx=(8, 16), ipady=4)
        entry.bind("<KeyRelease>", lambda e: self.refresh())
        tk.Label(bar, text="Category", bg=BG, fg=MUTED, font=(FONT, 9)).pack(side="left")
        combo = ttk.Combobox(bar, textvariable=self.cat_filter, state="readonly", width=12,
                             values=["All", *CATEGORIES], font=(FONT, 10))
        combo.pack(side="left", padx=8, ipady=2)
        combo.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        Btn(bar, "Export CSV", self.export, font=(FONT, 10)).pack(side="right")
        Btn(bar, "Delete", self.delete_selected, font=(FONT, 10)).pack(side="right", padx=6)
        Btn(bar, "Edit", self.edit_selected, font=(FONT, 10)).pack(side="right")

        frame = tk.Frame(page, bg=CARD)
        frame.pack(fill="both", expand=True)
        cols = ("day", "category", "note", "amount")
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        for col, width, anchor in zip(cols, (110, 120, 480, 130), ("w", "w", "w", "e")):
            self.tree.column(col, width=width, anchor=anchor)
            self.tree.heading(col, text=col.title(), command=lambda c=col: self.sort_by(c))
        scroll = ttk.Scrollbar(frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(1, 0), pady=1)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.edit_selected())
        self.tree.bind("<Delete>", lambda e: self.delete_selected())
        self.footer = tk.Label(page, text="", bg=BG, fg=MUTED, font=(FONT, 10), anchor="w")
        self.footer.pack(fill="x", pady=(8, 0))

    def build_trends(self):
        page = tk.Frame(self.body, bg=BG)
        self.pages["trends"] = page
        page.columnconfigure(0, weight=3)
        page.columnconfigure(1, weight=2)
        page.rowconfigure(0, weight=1)

        left = tk.Frame(page, bg=CARD)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        tk.Label(left, text="Last 6 months", bg=CARD, fg=TEXT,
                 font=(FONT, 11, "bold")).pack(anchor="w", padx=16, pady=(12, 0))
        tk.Label(left, text="Total spent each month (all categories)", bg=CARD, fg=MUTED,
                 font=(FONT, 8)).pack(anchor="w", padx=16)
        self.month_bars = BarChart(left)
        self.month_bars.pack(fill="both", expand=True, padx=8, pady=8)

        right = tk.Frame(page, bg=CARD)
        right.grid(row=0, column=1, sticky="nsew")
        tk.Label(right, text="Top categories (all time)", bg=CARD, fg=TEXT,
                 font=(FONT, 11, "bold")).pack(anchor="w", padx=16, pady=(12, 0))
        tk.Label(right, text="Where the money goes overall", bg=CARD, fg=MUTED,
                 font=(FONT, 8)).pack(anchor="w", padx=16)
        self.cat_bars = HBarChart(right)
        self.cat_bars.pack(fill="both", expand=True, padx=8, pady=8)

    # -- navigation -------------------------------------------------------------
    def show_page(self, key):
        for frame in self.pages.values():
            frame.place_forget()
        page = self.pages[key]
        self.page = key
        for k, b in self.nav.items():
            b.set_active(k == key)
        self.title_lbl.config(text={"dashboard": "Dashboard", "expenses": "Expenses",
                                    "trends": "Trends"}[key])
        if ANIMATE:
            self._slide_in(page)
        else:
            page.place(x=0, y=0, relwidth=1, relheight=1)
        self.refresh()

    def _slide_in(self, page):
        """New page slides in from the right."""
        if self._slide_job:
            self.after_cancel(self._slide_job)
            self._slide_job = None
        frames, state = 10, {"i": 0}
        page.place(x=36, y=0, relwidth=1, relheight=1)

        def step():
            state["i"] += 1
            t = ease_out(min(1.0, state["i"] / frames))
            page.place_configure(x=int(round(36 * (1 - t))))
            if state["i"] < frames:
                self._slide_job = self.after(16, step)
            else:
                self._slide_job = None
                page.place_configure(x=0)

        step()

    # -- data helpers -------------------------------------------------------------
    def current_month(self):
        m = self.month.get()
        return "" if m == ALL_TIME else m

    def update_month_choices(self):
        cur = date.today().strftime("%Y-%m")
        months = self.db.months()
        if cur not in months:
            months = [cur] + months
        values = months + [ALL_TIME]
        if list(self.month_box["values"]) != values:
            self.month_box["values"] = values
        if self.month.get() not in values:
            self.month.set(cur)

    def toggle_animations(self):
        global ANIMATE
        ANIMATE = not ANIMATE
        self.anim_lbl.config(text=f"Animations: {'on' if ANIMATE else 'off'}")
        self.refresh()

    def sort_by(self, col):
        if self.sort_col == col:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_col, self.sort_desc = col, True
        self.refresh()

    def pick_category(self, label):
        self.cat_filter.set(label)
        self.show_page("expenses")

    # -- refresh everything -------------------------------------------------------
    def refresh(self):
        self.update_month_choices()
        month = self.current_month()
        cat = self.cat_filter.get() or "All"
        rows = self.db.fetch(month, cat, self.search.get().strip())
        idx = {"day": 1, "category": 2, "note": 3, "amount": 4}[self.sort_col]
        rows = sorted(rows, key=lambda r: (r[idx] or "").lower() if idx != 4 else r[4],
                      reverse=self.sort_desc)
        self.rows = rows
        self.fill_table()
        self.refresh_dashboard(month)
        self.refresh_trends()

    def fill_table(self):
        self.tree.delete(*self.tree.get_children())
        for row_id, day, category, note, paise in self.rows:
            self.tree.insert("", "end", iid=str(row_id),
                             values=(day, category, note, rupees(paise)))
        arrows = {c: (" ▼" if self.sort_desc else " ▲") if c == self.sort_col else ""
                  for c in ("day", "category", "note", "amount")}
        for col, arrow in arrows.items():
            self.tree.heading(col, text=col.title() + arrow)
        total = sum(r[4] for r in self.rows)
        self.footer.config(text=f"Total: {rupees(total)}   ({len(self.rows)} entries shown)")

    def refresh_dashboard(self, month):
        cats = self.db.by_category(month)
        rows = self.db.fetch(month, "All", "")
        total = sum(r[4] for r in rows)
        count = len(rows)
        self.sub_lbl.config(text=month_label(month))

        self.count_to(self.kpi["total"][0], self._shown.get("total", 0), total, rupees)
        self.kpi["total"][1].config(text=f"{month_label(month)}")
        self.count_to(self.kpi["count"][0], self._shown.get("count", 0), count, str)
        self.kpi["count"][1].config(text="expenses recorded")
        if month:
            if month == date.today().strftime("%Y-%m"):
                days = date.today().day
            else:
                days = days_in_month(month)
        else:
            days = len({r[1] for r in rows}) or 1
        avg = total // max(days, 1)
        self.count_to(self.kpi["avg"][0], self._shown.get("avg", 0), avg, rupees)
        self.kpi["avg"][1].config(text=f"over {days} day{'s' if days != 1 else ''}")
        self._shown.update(total=total, count=count, avg=avg)
        if cats:
            name, amount = cats[0]
            self.kpi["top"][0].config(text=name)
            self.kpi["top"][1].config(
                text=f"{short_money(amount)} · {amount / total * 100:.0f}% of spending")
        else:
            self.kpi["top"][0].config(text="—")
            self.kpi["top"][1].config(text="no expenses yet")

        self.pie.set_data(cats)
        if month:
            data = self.db.by_day(month)
            self.day_bars.set_data([d[8:] for d, _ in data], [v for _, v in data])
        else:
            data = list(reversed(self.db.by_month(6)))
            self.day_bars.set_data([m[5:] + "/" + m[2:4] for m, _ in data], [v for _, v in data])

        for w in self.recent_box.winfo_children():
            w.destroy()
        recent = self.db.fetch(month, "All", "")[:5]
        if not recent:
            tk.Label(self.recent_box, text="Nothing here yet — press “+ Add expense” to start.",
                     bg=CARD, fg=MUTED, font=(FONT, 9)).pack(anchor="w", pady=6)
        for row_id, day, category, note, paise in recent:
            line = tk.Frame(self.recent_box, bg=CARD, cursor="hand2")
            line.pack(fill="x", pady=1)
            tk.Label(line, text=day, bg=CARD, fg=MUTED, font=(FONT, 9), width=11,
                     anchor="w").pack(side="left")
            tk.Label(line, text=category, bg=CARD, fg=color_for(category), font=(FONT, 9, "bold"),
                     width=11, anchor="w").pack(side="left")
            tk.Label(line, text=note or "—", bg=CARD, fg=TEXT, font=(FONT, 9),
                     anchor="w").pack(side="left", fill="x", expand=True)
            tk.Label(line, text=rupees(paise), bg=CARD, fg=TEXT,
                     font=(FONT, 9, "bold")).pack(side="right")
            for w in (line, *line.winfo_children()):
                w.bind("<Button-1>", lambda e, rid=row_id: self.edit_row(rid))

    def refresh_trends(self):
        data = list(reversed(self.db.by_month(6)))
        self.month_bars.set_data([m[5:] + "/" + m[2:4] for m, _ in data], [v for _, v in data])
        self.cat_bars.set_data(self.db.by_category(""))

    # -- actions --------------------------------------------------------------------
    def add_expense(self):
        dlg = ExpenseDialog(self)
        self.wait_window(dlg)
        if dlg.result:
            self.refresh()
            self.toast("Expense added")

    def edit_row(self, row_id):
        row = next((r for r in self.rows if r[0] == row_id), None)
        if row is None:
            return
        dlg = ExpenseDialog(self, row)
        self.wait_window(dlg)
        if dlg.result:
            self.refresh()
            self.toast("Expense updated")

    def selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("No selection", "Select an expense first.", parent=self)
            return None
        return int(sel[0])

    def edit_selected(self):
        row_id = self.selected()
        if row_id is not None:
            self.edit_row(row_id)

    def delete_selected(self):
        row_id = self.selected()
        if row_id is not None and messagebox.askyesno("Delete", "Delete this expense?", parent=self):
            self.db.delete(row_id)
            self.refresh()
            self.toast("Expense deleted")

    def export(self):
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv", filetypes=[("CSV files", "*.csv")],
            initialfile="expenses.csv")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(["Date", "Category", "Note", "Amount"])
                for _, day, category, note, paise in self.rows:
                    writer.writerow([day, category, note, f"{paise / 100:.2f}"])
        except OSError as err:
            messagebox.showerror("Export failed", str(err), parent=self)
            return
        self.toast(f"Exported {len(self.rows)} rows")

    def toast(self, text):
        if self._toast is not None and self._toast.winfo_exists():
            self._toast.destroy()
        lbl = tk.Label(self, text=text, bg=GOOD, fg="white", font=(FONT, 10, "bold"),
                       padx=18, pady=9)
        self._toast = lbl
        lbl.place(relx=0.62, rely=1.0, anchor="s", y=0 if ANIMATE else -24)
        if ANIMATE:
            self._slide_toast(lbl, 0, -24, 8)
        self.after(2000, lambda: self._hide_toast(lbl))

    def _slide_toast(self, lbl, frm, to, frames, i=0):
        if not lbl.winfo_exists():
            return
        i += 1
        lbl.place_configure(y=int(lerp(frm, to, ease_out(min(1.0, i / frames)))))
        if i < frames:
            self.after(16, lambda: self._slide_toast(lbl, frm, to, frames, i))

    def _hide_toast(self, lbl):
        if not lbl.winfo_exists():
            return
        if ANIMATE:
            self._slide_toast(lbl, -24, 0, 6)
        self.after(140, lambda: lbl.winfo_exists() and lbl.destroy())

    def count_to(self, label, start, end, fmt):
        """Roll a KPI number from its previous value to the new one."""
        prev = self._count_jobs.get(label)
        if prev:
            self.after_cancel(prev)
            self._count_jobs.pop(label, None)
        if not ANIMATE or start == end:
            label.config(text=fmt(end))
            return
        frames, state = 18, {"i": 0}

        def step():
            state["i"] += 1
            t = ease_out(min(1.0, state["i"] / frames))
            label.config(text=fmt(round(lerp(start, end, t))))
            if state["i"] < frames:
                self._count_jobs[label] = self.after(16, step)
            else:
                self._count_jobs.pop(label, None)
                label.config(text=fmt(end))

        step()


def main():
    if "--version" in sys.argv:
        print(f"expense_tracker {APP_VERSION}")
        return
    App().mainloop()


if __name__ == "__main__":
    main()
