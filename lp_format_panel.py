"""
lp_format_panel.py
The Format panel next to the profile page: a list of the figure's elements (with Show and Lock
switches) and the editable properties of the selected element(s). Every edit goes through
lp_edit.apply_edit() and then page._commit(), so it is drawn at once and can be undone.

Used by pages/longitudinal_profile.py (and by tests/test_lp_page.py):
  FormatPanel(parent, page)   page provides .spec, ._registry, ._last_df, .controller, ._commit()
  refresh()                   after every render: rebuild the list, show the selection again
  show(item_ids)              editors for these items (several of one kind are edited together)
  apply_value(field, value)   apply a typed value to the items shown; False if it was refused
  expand() / collapse() / toggle()
  current_items               the items being edited
  tree_items()                item ids in list order
"""
from __future__ import annotations

from tkinter import colorchooser, ttk

import customtkinter as ctk

import lp_edit
import ui_widgets
from lp_render import resolved_series_style, with_computed_series
from lp_spec import LINESTYLES, MARKERS

WIDTH = 330
LIST_ORDER = ("page", "title", "axes", "legend", "symbolkey", "series:", "bridge:", "poi:", "ref:")
# fields whose change must also be shown in the Setup panel on the left
SETUP_FIELDS = {"name", "m", "kind", "note", "text", "mode", "show_chainage_labels", "position", "value", "label",
                "soffit", "deck"}


def _list_rank(item_id: str) -> int:
    for i, prefix in enumerate(LIST_ORDER):
        if item_id == prefix or (prefix.endswith(":") and item_id.startswith(prefix)):
            return i
    return len(LIST_ORDER)          # not listed (e.g. single chainage labels)


class FormatPanel(ctk.CTkFrame):
    def __init__(self, parent, page):
        super().__init__(parent, width=WIDTH)
        self.page = page
        self.current_items: list[str] = []
        self._collapsed = False

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=6, pady=(6, 2))
        ctk.CTkLabel(head, text="Format", font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")
        ctk.CTkButton(head, text="Hide", width=56, fg_color="gray30", hover_color="gray20",
                      command=self.collapse).pack(side="right")

        style = ttk.Style()
        try:
            style.theme_use("clam")      # same as ui_widgets.DataFrameTable; the default theme ignores colours
        except Exception:
            pass
        style.configure("LP.Treeview", rowheight=22, font=("Segoe UI", 9), background="#2b2b2b",
                        fieldbackground="#2b2b2b", foreground="white")
        style.configure("LP.Treeview.Heading", font=("Segoe UI", 9, "bold"))
        style.map("LP.Treeview", background=[("selected", "#1f6aa5")])
        self.tree = ttk.Treeview(self, columns=("show", "lock"), height=9, selectmode="extended", style="LP.Treeview")
        self.tree.heading("#0", text="Element")
        self.tree.heading("show", text="Show")
        self.tree.heading("lock", text="Lock")
        self.tree.column("#0", width=WIDTH - 120, stretch=True)
        self.tree.column("show", width=46, anchor="center", stretch=False)
        self.tree.column("lock", width=46, anchor="center", stretch=False)
        self.tree.pack(fill="x", padx=6, pady=(2, 6))
        self.tree.bind("<<TreeviewSelect>>", self._tree_selected)
        self.tree.bind("<Button-1>", self._tree_click, add="+")

        self.editor = ctk.CTkScrollableFrame(self, width=WIDTH - 30, label_text="Properties")
        self.editor.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.show([])

    # ------------------------------------------------------------------ #
    def collapse(self):
        self._collapsed = True
        self.grid_remove()

    def expand(self):
        self._collapsed = False
        self.grid()

    def toggle(self):
        self.expand() if self._collapsed else self.collapse()

    def tree_items(self) -> list:
        return list(self.tree.get_children())

    def refresh(self):
        """Rebuild the element list from the page's registry and show the selection again."""
        reg = self.page._registry
        self.tree.delete(*self.tree.get_children())
        if reg is not None:
            for item_id in sorted(reg.items, key=_list_rank):       # stable: drawing order within a group
                if _list_rank(item_id) == len(LIST_ORDER):
                    continue
                self.tree.insert("", "end", iid=item_id, text=reg.items[item_id], values=self._flags(item_id))
        self.show(list(self.page.controller.selection))

    def show(self, item_ids):
        reg = self.page._registry
        self.current_items = [i for i in item_ids if reg is not None and i in reg.items]
        listed = [i for i in self.current_items if self.tree.exists(i)]
        if list(self.tree.selection()) != listed:
            self.tree.selection_set(listed)
        for w in self.editor.winfo_children():
            w.destroy()
        if not self.current_items:
            ctk.CTkLabel(self.editor, text="Click an element on the figure,\nor pick one in the list above.",
                         text_color="gray60", justify="left").pack(anchor="w", padx=4, pady=8)
            return
        kinds = {lp_edit.item_kind(i)[0] for i in self.current_items}
        if len(kinds) > 1:
            ctk.CTkLabel(self.editor, text=f"{len(self.current_items)} items of different kinds selected.\n"
                                           "Use the Show / Lock switches in the list.",
                         text_color="gray60", justify="left").pack(anchor="w", padx=4, pady=8)
            return
        kind = kinds.pop()
        first = self.current_items[0]
        title = reg.items.get(first, first)
        if len(self.current_items) > 1:
            title += f"   (+{len(self.current_items) - 1} more)"
        ctk.CTkLabel(self.editor, text=title, font=ctk.CTkFont(weight="bold"), wraplength=WIDTH - 60,
                     justify="left").pack(anchor="w", padx=4, pady=(4, 6))
        for f in lp_edit.FIELDS.get(kind, ()):
            self._field_row(kind, first, f)
        if kind == "legend":
            ctk.CTkLabel(self.editor, text="Entries (tick = shown; ^ v = order)",
                         font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=4, pady=(10, 2))
            for key, text, shown in lp_edit.legend_entries(self.page.spec, reg):
                self._legend_row(key, text, shown)
        if kind == "page":
            self._button("Fit margins now", lambda: self.apply_value("margins_mode", "auto"))
        if kind in ("poi", "bridge", "ref", "chainage", "symbolkey", "legend"):
            self._button("Reset position", self._reset_position)
        remove = getattr(self.page, "_remove_computed", None)               # Stage 6 (F12/F13)
        if kind == "series" and remove is not None and self._is_computed(first):
            self._button("Remove this line", lambda: remove(first.split(":", 1)[1]))

    def apply_value(self, field, value) -> bool:
        """Apply one typed value to every item shown. Returns False (with a message) if refused."""
        if not self.current_items:
            return False
        spec = self.page.spec
        kind = lp_edit.item_kind(self.current_items[0])[0]
        refs = []
        if kind == "ref":       # editing a reference line's value/label changes its id: follow it
            refs = [lp_edit._obj(spec, i)[2] for i in self.current_items]
        try:
            for item_id in self.current_items:
                lp_edit.apply_edit(spec, item_id, field, value)
        except ValueError as e:
            ui_widgets.show_error(self, "Not changed", str(e))
            return False
        if refs:
            self.page.controller.selection = [f"ref:{r.id}" for r in refs]
        label = next((f[1] for f in lp_edit.FIELDS.get(kind, ()) if f[0] == field), field)
        self.page._commit(f"{label} changed", setup_changed=field in SETUP_FIELDS)
        return True

    # ------------------------------------------------------------------ #
    def _flags(self, item_id):
        """(Show, Lock) texts for the list."""
        kind = lp_edit.item_kind(item_id)[0]
        s = self.page.spec
        try:
            if kind in ("poi", "bridge", "ref"):
                return ("no" if lp_edit.get_value(s, item_id, "hidden") else "yes",
                        "yes" if lp_edit.get_value(s, item_id, "locked") else "")
            if kind == "series":
                return ("yes" if lp_edit.get_value(s, item_id, "visible") else "no", "")
        except ValueError:
            return ("", "")
        if kind == "legend":
            return ("no" if s.legend.position == "hidden" else "yes", "")
        if kind == "symbolkey":
            return ("yes" if s.legend.show_symbol_key else "no", "")
        return ("", "")

    def _tree_selected(self, _event=None):
        sel = list(self.tree.selection())
        if sel != list(self.page.controller.selection):
            self.page.controller.select(sel)          # highlights them; the page then calls show()

    def _tree_click(self, event):
        column = self.tree.identify_column(event.x)   # "#0" element, "#1" show, "#2" lock
        item_id = self.tree.identify_row(event.y)
        if not item_id or column not in ("#1", "#2"):
            return None
        kind = lp_edit.item_kind(item_id)[0]
        if column == "#1":
            self._toggle_show(item_id, kind)
        elif kind in ("poi", "bridge", "ref"):
            self._set_one(item_id, "locked", not lp_edit.get_value(self.page.spec, item_id, "locked"))
        return "break"                                 # a click on a switch does not change the selection

    def _toggle_show(self, item_id, kind):
        s = self.page.spec
        if kind in ("poi", "bridge", "ref"):
            self._set_one(item_id, "hidden", not lp_edit.get_value(s, item_id, "hidden"))
        elif kind == "series":
            self._set_one(item_id, "visible", not lp_edit.get_value(s, item_id, "visible"))
        elif kind == "legend":
            self._set_one("legend", "position", "bottom" if s.legend.position == "hidden" else "hidden", setup=True)
        elif kind == "symbolkey":
            self._set_one("symbolkey", "show", not s.legend.show_symbol_key)

    def _set_one(self, item_id, field, value, setup=False):
        try:
            lp_edit.apply_edit(self.page.spec, item_id, field, value)
        except ValueError as e:
            ui_widgets.show_error(self, "Not changed", str(e))
            return
        self.page._commit(f"{field.capitalize()} changed", setup_changed=setup)

    def _display_value(self, kind, item_id, field, value):
        """For a series field left at its default, show the default (colour, line type...)."""
        if kind != "series" or value is not None or field not in ("color", "linestyle", "linewidth", "marker",
                                                                  "markersize"):
            return value
        key = item_id.split(":", 1)[1]
        computed = {}
        if self.page._last_df is not None:
            computed = with_computed_series(self.page._last_df, self.page.spec)[1]
        st = resolved_series_style(key, self.page.spec, computed)
        if field == "color":
            return st["color"]
        if field == "linestyle":
            return next((k for k, v in LINESTYLES.items() if v == st["ls"]), "solid")
        if field == "marker":
            return next((k for k, v in MARKERS.items() if v == st["marker"]), "none")
        return st["lw"] if field == "linewidth" else st["ms"]

    def _is_computed(self, item_id) -> bool:
        key = item_id.split(":", 1)[1]
        s = self.page.spec
        labels = {e.label for e in s.envelopes} | {(f.label or f"{f.base} + {f.offset_m:g} m") for f in s.freeboard}
        return key in labels

    # ------------------------------------------------------------------ #
    def _field_row(self, kind, item_id, f):
        field, label, ftype = f[0], f[1], f[2]
        choices = f[3] if len(f) > 3 else None
        value = lp_edit.get_value(self.page.spec, item_id, field)
        shown = self._display_value(kind, item_id, field, value)
        row = ctk.CTkFrame(self.editor, fg_color="transparent")
        row.pack(fill="x", padx=2, pady=2)
        ctk.CTkLabel(row, text=label, width=150, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left")
        if ftype == "bool":
            box = ctk.CTkCheckBox(row, text="", width=24, command=lambda: self.apply_value(field, bool(box.get())))
            if value:
                box.select()
            box.pack(side="left")
        elif ftype == "choice":
            menu = ctk.CTkOptionMenu(row, values=[str(c) for c in choices], width=140,
                                     command=lambda v: self.apply_value(field, v))
            menu.set(str(shown) if shown is not None else str(choices[0]))
            menu.pack(side="left")
        elif ftype == "color":
            ctk.CTkButton(row, text=shown or "(default)", width=104, fg_color=shown or "gray30",
                          text_color="white" if not shown else self._text_on(shown),
                          command=lambda: self._pick_colour(field, shown)).pack(side="left")
            ctk.CTkButton(row, text="x", width=26, fg_color="gray30", hover_color="gray20",
                          command=lambda: self.apply_value(field, None)).pack(side="left", padx=2)
        else:
            original = lp_edit.format_value(ftype, shown)
            entry = ctk.CTkEntry(row, width=140)
            entry.insert(0, original)
            entry.pack(side="left")

            def commit(_event=None):
                self._entry_commit(entry, field, ftype, original)
            entry.bind("<Return>", commit)
            entry.bind("<FocusOut>", commit)

    def _entry_commit(self, entry, field, ftype, original):
        if not entry.winfo_exists():                  # destroyed by a redraw: nothing to do
            return
        text = entry.get()
        if text == original:
            return
        try:
            value = lp_edit.parse_field(ftype, text)
        except ValueError as e:
            ui_widgets.show_error(self, "Not changed", f"{text!r}: {e}")
            value = None
            ok = False
        else:
            ok = self.apply_value(field, value)
        if not ok and entry.winfo_exists():
            entry.delete(0, "end")
            entry.insert(0, original)

    def _pick_colour(self, field, current):
        _rgb, colour = colorchooser.askcolor(color=current or "#000000", parent=self, title="Colour")
        if colour:
            self.apply_value(field, colour.upper())

    @staticmethod
    def _text_on(colour: str) -> str:
        r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
        return "black" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "white"

    def _legend_row(self, key, text, shown):
        row = ctk.CTkFrame(self.editor, fg_color="transparent")
        row.pack(fill="x", padx=2, pady=1)
        box = ctk.CTkCheckBox(row, text="", width=24,
                              command=lambda: self._legend_edit(key, shown=bool(box.get())))
        if shown:
            box.select()
        box.pack(side="left")
        entry = ctk.CTkEntry(row, width=170)
        entry.insert(0, text)
        entry.pack(side="left", padx=2)

        def commit(_event=None):
            if entry.winfo_exists() and entry.get() != text:
                self._legend_edit(key, label=entry.get())
        entry.bind("<Return>", commit)
        entry.bind("<FocusOut>", commit)
        ctk.CTkButton(row, text="^", width=26, command=lambda: self._legend_move(key, -1)).pack(side="left", padx=1)
        ctk.CTkButton(row, text="v", width=26, command=lambda: self._legend_move(key, 1)).pack(side="left")

    def _legend_edit(self, key, label=None, shown=None):
        lp_edit.set_legend_entry(self.page.spec, key, label=label, shown=shown)
        self.page._commit("Legend changed")

    def _legend_move(self, key, step):
        lp_edit.move_legend_entry(self.page.spec, self.page._registry, key, step)
        self.page._commit("Legend order changed")

    def _reset_position(self):
        for item_id in self.current_items:
            lp_edit.reset_item(self.page.spec, item_id)
        self.page._commit("Position reset")

    def _button(self, text, command):
        ctk.CTkButton(self.editor, text=text, width=160, fg_color="gray30", hover_color="gray20",
                      command=command).pack(anchor="w", padx=4, pady=(8, 2))
