"""The four lists behind the Command forms page: favourites, used lately, own scripts, results."""
import os
import tkinter as tk

from . import anim, runs, scripts
from .pages_form import cut, row_height
from .pages_run import COLOUR
from .ui import Button, Pressable, Row, round_rect

TITLE = {"favs": "Favourites", "last": "Used lately", "scripts": "My scripts", "results": "Results"}


def add_row(app, parent, title, sub, icon, fn, hold=None, right=""):
    Row(parent, app.pal, cut(title, app.f_bold, app.wrap(480)), cut(sub, app.f_small, app.wrap(510)), icon=icon, font=app.f_bold,
        small=app.f_small, command=fn, on_long=hold, right_text=right, height=row_height(app, sub), width=600).pack(fill="x")


def favourite_rows(app, parent, then):
    """Saved forms and starred scripts. then: draw the list again."""
    for x in [x for x in app.s["forms"] if isinstance(x, dict) and x.get("name") and x.get("tool")]:
        add_row(app, parent, x["name"], app.form_line(x), "form",
                lambda x=x: app.open_form(x["tool"], x.get("sub") or [], saved=x["name"]), lambda x=x: app.form_menu(x, then))
    for x in app.favourite_scripts():
        add_row(app, parent, x["title"], x["description"], "code", lambda x=x: app.open_form(x["path"]),
                lambda x=x: script_menu(app, x, then))


def script_menu(app, x, then):
    path, fav = x["path"], x["path"] in app.s["form_favs"]

    def star():
        app.s.set("form_favs", [p for p in app.s["form_favs"] if p != path] + ([] if fav else [path]))
        app.toast("Removed from Favourites" if fav else "Added to Favourites")
        then()
    app.sheet(cut(x["title"], app.f_title, app.wrap(580)), path.replace(app.files_backend.home(), "~", 1), [
        ("Open", "primary", lambda: app.open_form(path)),
        ("Remove from Favourites" if fav else "Add to Favourites", "normal", star),
        ("Read the script", "normal", lambda: app.go("viewer", path=path))], close_label="Close")


class ResultRow(Pressable):
    """One result: a coloured edge for how it ended, its name, when and how long."""

    def __init__(self, master, app, item, command):
        self.app, self.pal, self.item, self.title = app, app.pal, item, item["title"]
        super().__init__(master, command=command, width=600, height=66)

    def draw(self, pressed):
        p, a, w, h, x = self.pal, self.app, self.winfo_width(), self.winfo_height(), self.item
        col = COLOUR.get(x["state"], COLOUR["stopped"])
        round_rect(self, 0, 3, w, h - 3, 12, fill=anim.mix(p["tile"], p["tile2"], self.press_t), outline="")
        round_rect(self, 8, 12, 15, h - 12, 4, fill=col, outline="")
        state = {"done": "done", "stopped": "stopped"}.get(x["state"], f"failed ({runs.fail_text(x.get('code'))})")
        self.create_text(28, h * 0.34, text=cut(x["title"], a.f_bold, a.wrap(330)), anchor="w", font=a.f_bold, fill=p["fg"])
        self.create_text(w - 14, h * 0.34, text=runs.when(x["time"]), anchor="e", font=a.f_small, fill=p["mut"])
        t = self.create_text(28, h * 0.70, text=state, anchor="w", font=a.f_small,
                             fill=col if x["state"] != "stopped" else p["mut"])
        self.create_text(self.bbox(t)[2] + 8, h * 0.70, anchor="w", font=a.f_small, fill=p["mut"],
                         text=cut(f"· {runs.clock(x.get('secs') or 0)} · {x.get('line') or x['command']}", a.f_small, w - self.bbox(t)[2] - 24))


class FormListPage:
    def __init__(self, app, view):
        self.app, self.view = app, view
        self.head = app.header(TITLE[view])
        self.area = app.scroll()
        self.render()

    def text(self, text, font=None):
        app, p = self.app, self.app.pal
        tk.Label(self.area.inner, text=text, bg=p["bg"], fg=p["mut"], font=font or app.f_body, wraplength=app.wrap(590), justify="left",
                 anchor="w").pack(fill="x", padx=6, pady=10)

    def render(self):
        if not self.area.winfo_exists():
            return
        for w in self.area.inner.winfo_children():
            w.destroy()
        getattr(self, "show_" + self.view)(self.area.inner)

    def show_favs(self, f):
        favourite_rows(self.app, f, self.render)
        if not f.winfo_children():
            self.text("Nothing here yet. The star on a form keeps it with everything you filled in. Hold one of your scripts to "
                      "put it here too.")

    def show_last(self, f):
        app = self.app
        items = [(k, v) for k, v in reversed(list(app.s["form_last"].items())) if isinstance(v, dict) and v.get("tool")]
        for name, v in items:
            kept = [str(x) for x in (v.get("values") or {}).values() if isinstance(x, (str, int, float)) and not isinstance(x, bool)]
            add_row(app, f, v.get("title") or name, "with " + ", ".join(kept) if kept else "", "code" if app.is_script(v["tool"]) else "term",
                    lambda v=v: app.open_last(v))
        if not items:
            self.text("Nothing here yet. What you run from a form comes here, with your answers filled in.")

    # ---------------- own scripts
    def show_scripts(self, f):
        app, p = self.app, self.app.pal
        found, group = app.own_scripts(), None
        for x in found:
            cat = x["category"] or "Other"
            if cat != group:
                group = cat
                app._section(f, cat)
            missing = [n for n in x["needs"] if not scripts.shutil.which(n)]
            sub = f"needs {', '.join(missing)}" if missing else x["description"] or os.path.basename(x["path"])
            add_row(app, f, x["title"], sub, "code", lambda x=x: app.open_form(x["path"]),
                    lambda x=x: script_menu(app, x, self.render), right="★" if x["path"] in app.s["form_favs"] else "")
        self.text("Put your scripts in the folder Tapdeck in your home folder. A few lines at the top of a script say what it is "
                  "called and what it asks: then it becomes a form like any program.\n\n"
                  "# Title: Copy my photos\n# Ask: FOLDER | Which folder? | folder")
        if all(os.path.basename(x["path"]) != scripts.EXAMPLE_NAME for x in found):
            Button(f, p, "Create an example", command=self.example, font=app.f_bold, height=60, width=300).pack(anchor="w", padx=4, pady=(0, 10))

    def example(self):
        app = self.app
        try:
            path = scripts.create_example(app.script_folders()[0])
        except OSError as exc:
            app.toast(f"That did not work: {exc.strerror or exc}")
            return
        app.toast(f"Created: {path.replace(app.files_backend.home(), '~', 1)}")
        self.render()

    # ---------------- results
    def show_results(self, f):
        app, items = self.app, self.app.results().items()
        for w in self.head.winfo_children()[1:]:
            w.destroy()
        if items:
            Button(self.head, app.pal, "Delete all", command=self.clear, font=app.f_small, height=44, width=110).pack(side="right")
        for x in items:
            ResultRow(f, app, x, lambda x=x: self.menu(x)).pack(fill="x")
        if not items:
            self.text("Nothing here yet. What a program prints is kept here when you run it from a form: the last "
                      f"{runs.KEEP} runs.")

    def clear(self):
        self.app.confirm("Delete all results?", "The kept output of your runs is removed for good.", "Delete all",
                         lambda: (self.app.results().clear(), self.render()), danger=True)

    def menu(self, x):
        app = self.app
        path = app.results().path(x)

        def copy():
            app.root.clipboard_clear()
            app.root.clipboard_append(path)
            app.toast("Path copied")

        def delete():
            app.results().delete(x)
            self.render()
        app.sheet(cut(x["title"], app.f_title, app.wrap(580)), cut(x.get("line") or x["command"], app.f_small, app.wrap(1100)), [
            ("Open", "primary", lambda: app.go("viewer", path=path)), ("Run again", "normal", lambda: app.result_again(x)),
            ("Copy path", "normal", copy), ("Delete", "danger", delete)], close_label="Close")
