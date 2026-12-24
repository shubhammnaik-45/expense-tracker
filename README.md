# Expense Tracker 2.1 — Netflix-style dashboard

A single-file Python desktop app: **Tkinter GUI + SQLite storage**, no pip installs needed
(charts are drawn on `tk.Canvas`, so no matplotlib).

## Run

```
python expense_tracker.py
```

* Windows / macOS: the standard python.org installer already includes tkinter.
* Linux (Debian/Ubuntu): `sudo apt install python3-tk`.
* `python expense_tracker.py --version` prints the version.
* Your data stays in `expenses.db`, created next to the script. It uses the **same table
  and the same integer-paise amounts** as v1, so an existing database opens unchanged.

## What's in it

| Page | What you get |
|---|---|
| **Dashboard** | 4 KPI cards (total, entries, average per day, top category), interactive pie chart, daily bar chart, recent transactions list |
| **Expenses** | Search box, category filter, click any column heading to sort, Edit / Delete / Export CSV |
| **Trends** | Last 6 months bar chart + top categories (all time) bar list |

Interactions:

* **Pie chart** — hover a slice to highlight it and show its value in the centre hole; click it
  to jump to the Expenses page filtered to that category.
* **Bar charts** — hover a bar for the exact amount.

Animations (all on the Tk event loop, no extra libraries):

* the pie **sweeps in** clockwise when the data changes, and a hovered slice **pops out**
  (and settles back when the pointer leaves);
* bars **rise one after another** with an ease-out curve;
* KPI numbers **count up** to their new value instead of jumping;
* switching pages **slides** the new page in from the right;
* the toast **slides up**, waits, and slides away;
* the sidebar has an **Animations: on / off** switch that turns all of the above off
  (everything then updates instantly).
* **+ Add expense** (sidebar) or `Ctrl+N` — opens a dark dialog with inline validation.
  Amounts accept `250`, `199.50`, `1,299.99`, `₹250`.
* Double-click a table row (or a recent transaction) to edit it; `Delete` key or the Delete
  button removes the selected row (with a confirmation).
* Month selector (top right) switches every card and chart; "All time" shows the overall picture.
* `F5` refreshes; the sidebar shows the version.

## Code map (one file)

| Block | Lines (approx.) | Job |
|---|---|---|
| palette + `rupees()` / `short_money()` | 29–91 | colours, money and date formatting |
| animation helpers (`ANIMATE`, `ease_out`, `lerp`) | 93–103 | the one switch and the easing curve |
| `Database` | 106–160 | SQLite access: save/delete/fetch + aggregates (`by_category`, `by_day`, `by_month`, `months`) |
| `Btn`, `NavBtn` | 163–205 | flat themed buttons with hover / press |
| `PieChart`, `BarChart`, `HBarChart` | 208–464 | canvas charts, hover hit-testing, sweep / grow animation |
| `ExpenseDialog` | 467–546 | Add/Edit modal + validation |
| `App` | 549–1026 | layout, pages, refresh, count-up, slide, export, toast |
| `main()` | 1029–1037 | entry point + `--version` |

## Keeping it maintainable

1. **Version control.** `git init` in the folder; add a `.gitignore` with `__pycache__/`,
   `*.db`, `*.csv`. Commit after every working change, tag releases (`v2.0.0`).
   Bump `APP_VERSION` with each real change so you always know which copy you are running.
2. **Back up the database before schema changes.**
   `sqlite3 expenses.db ".backup expenses-backup.db"` (or just copy the file when the app is closed).
   Keep the rule "amounts are integer paise" — never store floats.
3. **Change the schema with a small migration, not by deleting the file.**
   Add a `PRAGMA user_version` check at `Database.__init__` and run `ALTER TABLE` /
   `CREATE TABLE` steps for each version:
   ```python
   v = self.con.execute("PRAGMA user_version").fetchone()[0]
   if v < 1:
       self.con.execute("ALTER TABLE expenses ADD COLUMN payment TEXT DEFAULT 'cash'")
       self.con.execute("PRAGMA user_version = 1")
   ```
4. **Keep the pure logic testable.** `Database` and the money helpers do not touch Tk; a short
   `test_db.py` (plain `assert`s, run with `python test_db.py`) that uses a temp file is enough
   to catch most regressions. Test the edge values: 0, 0.01, very large amounts, empty month,
   leap-year February.
5. **One source of truth for categories.** Add a category by editing `CATEGORIES` and
   `CATEGORY_COLORS` at the top — everything else reads from them. If you later let users
   delete categories, keep the old rows readable (`color_for()` already falls back for unknown
   names).
6. **Split the file when it grows past ~1200 lines.** Natural seams: `db.py` (storage),
   `charts.py` (the three canvas widgets), `app.py` (screens), `expense_tracker.py` (entry point).
   Do not split before you need to — a single file is easy to copy and run.
7. **Packaging when you want a double-clickable app:** `pip install pyinstaller` then
   `pyinstaller --onefile --windowed --name ExpenseTracker expense_tracker.py`. Keep the `.db`
   path next to the script (as it is now) so data survives rebuilds.
8. **Animations are one switch.** `ANIMATE` at the top of the file (and the sidebar "Animations: on/off") gates every effect; new effects should check it too, so the app stays usable on slow machines. Never block the event loop — use `after(16, ...)` frames like `_sweep_step`, `_step`, `_slide_in`, `count_to`.
9. **Dependencies:** stay on the standard library. If you add matplotlib for fancier charts,
   pin the version in `requirements.txt` and remember the app then needs an install step.
10. **Backlog ideas:** monthly budget per category with a progress bar, recurring expenses,
   CSV import, dark/light theme toggle, keyboard-first entry, encrypted DB
   (`sqlcipher` / `pysqlcipher3`) if the file leaves your machine.
