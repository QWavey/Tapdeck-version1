"""Files page: big touch rows, places shortcuts, file actions, Advanced drawer."""
import os
import shlex
import time
import tkinter as tk

from . import files
from .monitor import human_bytes
from .ui import Button, Expander, Row, Segmented, SwitchRow

KIND_ICON = {"folder": "folder", "text": "doc", "image": "image", "media": "media", "capture": "sniff", "file": "doc"}
MAX_ROWS = 300      # never more than this in one folder view
FIRST_ROWS = 80     # drawn at once; "Show more" adds the rest (each row is a widget: slow on the Pi)


def _short(path, home):
    return "~" + path[len(home):] if path.startswith(home) else path


class FilesPage:
    def __init__(self, app, path=None, pick=None):
        """pick: choose a file or folder for someone else: {"title", "want": "file" | "folder", "type":
        offer typing, "done": fn(path or None, type_it)} (command forms)."""
        self.app, self.picking = app, pick
        fs = app.files_backend
        self.home = fs.home()
        self.path = path or self.home
        p = app.pal
        top = tk.Frame(app.body, bg=p["bg"])
        top.pack(fill="x", padx=10, pady=(8, 2))
        parent = os.path.dirname(self.path.rstrip("/\\")) or "/"
        Button(top, p, "Up", icon="back", command=lambda: self.open_dir(parent), font=app.f_small,
               height=44, width=86).pack(side="left")
        mount = None if pick else fs.removable_mount(self.path)
        if mount:
            Button(top, p, "Eject", icon="power", command=lambda: self._eject(mount), kind="primary",
                   font=app.f_small, height=44, width=100).pack(side="right")
        tk.Label(top, text=_short(self.path, self.home), bg=p["bg"], fg=p["fg"], font=app.f_bold, anchor="w").pack(
            side="left", fill="x", expand=True, padx=10)
        pl = tk.Frame(app.body, bg=p["bg"])
        pl.pack(fill="x", padx=10, pady=(4, 2))
        for i, (label, ppath) in enumerate(fs.places()[:5]):
            Button(pl, p, label, command=lambda pp=ppath: self.open_dir(pp),
                   kind="primary" if os.path.normpath(ppath) == os.path.normpath(self.path) else "normal",
                   font=app.f_small, height=40, width=90).pack(side="left", expand=True, fill="x", padx=(0 if i == 0 else 4, 0))
        clip = getattr(app, "file_clip", None)
        if pick:
            self._pick_bar(pick)
        elif clip and os.path.exists(clip[1]):
            bar = tk.Frame(app.body, bg=p["bg"])
            bar.pack(fill="x", padx=10, pady=(4, 2))
            verb = "Move" if clip[0] == "move" else "Paste"
            Button(bar, p, f"{verb} “{os.path.basename(clip[1])[:22]}” here", icon="folder", kind="primary",
                   font=app.f_small, height=46, width=380, command=self._paste).pack(side="left", expand=True, fill="x")
            Button(bar, p, "Cancel", font=app.f_small, height=46, width=110,
                   command=lambda: (setattr(app, "file_clip", None), app.refresh())).pack(side="left", padx=(6, 0))
        self.filter = ""
        self.filter_lbl = tk.Label(app.body, text="", bg=p["bg"], fg=p["acc"], font=app.f_bold, anchor="w")
        self.area = app.scroll()
        self.render()

    def open_dir(self, path):
        self.app.go("files", path=path, **({"pick": self.picking} if self.picking else {}))

    def _pick_bar(self, pick):
        """What is being chosen, and the other ways to answer."""
        app, p = self.app, self.app.pal
        bar = tk.Frame(app.body, bg=p["bg"])
        bar.pack(fill="x", padx=10, pady=(4, 2))
        acts = [("This folder", lambda: pick["done"](self.path), pick["want"] == "folder"), ("New name…", self._pick_new, False)]
        if pick["type"]:
            acts.append(("Type it…", lambda: pick["done"](None, True), False))
        acts.append(("Cancel", lambda: pick["done"](None), False))
        for i, (label, fn, main) in enumerate(acts):
            Button(bar, p, label, command=fn, kind="primary" if main else "normal", font=app.f_small, height=44,
                   width=100).pack(side="left", expand=True, fill="x", padx=(0 if i == 0 else 4, 0))
        tk.Label(app.body, text=f"Choose for “{pick['title']}”" + (": open a folder, then tap This folder" if
                 pick["want"] == "folder" else ": tap a file, or This folder"), bg=p["bg"], fg=p["acc"], font=app.f_small,
                 anchor="w").pack(fill="x", padx=14)

    def _pick_new(self):
        """A file that is still to be made, for example the archive to write."""
        self.app.ask_text("New name", f"In {_short(self.path, self.home)}", ok_label="Use it", validate=files.valid_name,
                          on_submit=lambda name, d: (d.close(), self.picking["done"](os.path.join(self.path, name.strip()))))

    def handle_key(self, e):
        """Typing filters this folder; Backspace deletes, Esc clears. False = not handled."""
        if e.keysym == "BackSpace":
            if not self.filter:
                return False                     # Backspace with no filter: normal Back
            self.filter = self.filter[:-1]
        elif e.keysym == "Escape" and self.filter:
            self.filter = ""
        elif e.char and len(e.char) == 1 and e.char.isprintable() and not (e.state & 0x4) \
                and (self.filter or e.char != " "):            # Space alone still presses the marked row
            self.filter += e.char
        else:
            return False
        if self.filter:
            self.filter_lbl.configure(text=f"Filter: {self.filter}   (Backspace deletes · Esc clears)")
            if not self.filter_lbl.winfo_ismapped():
                self.filter_lbl.pack(fill="x", padx=14, before=self.area)
        else:
            self.filter_lbl.pack_forget()
        self.render()
        return True

    def _paste(self):
        app = self.app
        mode, src = app.file_clip
        folder = self.path
        app.toast("Moving…" if mode == "move" else "Copying…")
        if mode == "move":
            app.file_clip = None                  # a second tap can't start a second move
            app.refresh()

        def done(res):
            ok, msg = res if isinstance(res, tuple) and len(res) == 2 else (False, str(res))
            if ok:
                app.toast(("Moved here: " if mode == "move" else "Copied here: ") + os.path.basename(msg))
            else:
                if mode == "move" and app.file_clip is None:
                    app.file_clip = (mode, src)           # failed: keep it, so you can try again
                app.toast(msg)
            if app.stack and app.stack[-1][0] == "files":
                app.refresh()
        app.bg(lambda: app.files_backend.paste(mode, src, folder), done)

    def render(self):
        app, p, s = self.app, self.app.pal, self.app.s
        f = self.area.inner
        for w in f.winfo_children():
            w.destroy()
        try:
            entries = self.app.files_backend.list_dir(self.path, s["files_hidden"], s["files_sort"])
        except OSError as exc:
            tk.Label(f, text=f"Can't open this folder: {exc.strerror or exc}", bg=p["bg"], fg="#f0524f",
                     font=app.f_body, wraplength=580, justify="left", anchor="w").pack(fill="x", pady=10, padx=4)
            entries = None
        if entries is not None and not entries:
            tk.Label(f, text="This folder is empty.", bg=p["bg"], fg=p["mut"], font=app.f_body).pack(pady=12)
        flt = getattr(self, "filter", "").lower()
        if flt and entries:
            entries = [e for e in entries if flt in e["name"].lower()]
            if not entries:
                tk.Label(f, text="Nothing here matches the filter.", bg=p["bg"], fg=p["mut"], font=app.f_body).pack(pady=12)
        self._rows_shown = 0
        self._entries = entries or []
        self._more_btn = None
        self._tail = None
        self._add_rows(FIRST_ROWS)
        self._tail = tk.Frame(f, bg=p["bg"], height=8)
        self._tail.pack()
        Expander(f, p, "Advanced", self._advanced, font=app.f_bold, small=app.f_small,
                 sub="hidden files, sorting, new folder").pack(fill="x", pady=(4, 10))

    def _add_rows(self, n):
        app, p, f = self.app, self.app.pal, self.area.inner
        if self._more_btn is not None and self._more_btn.winfo_exists():
            self._more_btn.destroy()
        start, end = self._rows_shown, min(len(self._entries), self._rows_shown + n, MAX_ROWS)
        before = getattr(self, "_tail", None)
        for e in self._entries[start:end]:
            k = files.kind(e)
            sub = "folder" if e["dir"] else f"{human_bytes(e['size'])} · {time.strftime('%d %b %H:%M', time.localtime(e['mtime']))}"
            row = Row(f, p, e["name"], sub, icon=KIND_ICON[k], font=app.f_bold, small=app.f_small,
                      chevron=e["dir"], height=58, width=500,
                      command=(lambda e=e: self.open_dir(e["path"])) if e["dir"] else (lambda e=e: self.tap(e)),
                      on_long=lambda e=e: self.menu(e))
            row.pack(fill="x", before=before) if before is not None and before.winfo_exists() else row.pack(fill="x")
        self._rows_shown = end
        rest = min(len(self._entries), MAX_ROWS) - end
        if rest > 0:
            self._more_btn = Button(f, p, f"Show {rest} more", font=app.f_small, height=50, width=300,
                                    command=lambda: self._add_rows(MAX_ROWS))
            if before is not None and before.winfo_exists():
                self._more_btn.pack(fill="x", pady=4, before=before)
            else:
                self._more_btn.pack(fill="x", pady=4)
        elif len(self._entries) > MAX_ROWS:
            tk.Label(f, text=f"Showing the first {MAX_ROWS} of {len(self._entries)} items: type to filter.",
                     bg=p["bg"], fg=p["mut"], font=app.f_small).pack(pady=4, before=before) if before is not None \
                else None

    def _advanced(self, body):
        app, p = self.app, self.app.pal
        SwitchRow(body, p, "Show hidden files", "names starting with a dot", app.s["files_hidden"],
                  lambda v: (app.s.set("files_hidden", v), app.root.after(220, app.refresh)),
                  font=app.f_bold, small=app.f_small).pack(fill="x", pady=(0, 4))
        app._section(body, "Sort by")
        Segmented(body, p, [("name", "Name"), ("date", "Newest"), ("size", "Largest")], app.s["files_sort"],
                  lambda v: (app.s.set("files_sort", v), app.refresh()), font=app.f_small, height=46).pack(fill="x")
        row = tk.Frame(body, bg=p["bg"])
        row.pack(fill="x", pady=(8, 4))
        Button(row, p, "New folder", icon="folder", command=self._new_folder, font=app.f_small, height=50,
               width=200).pack(side="left", expand=True, fill="x", padx=(0, 6))
        Button(row, p, "Terminal here", icon="term", command=lambda: self._terminal_here(self.path), font=app.f_small,
               height=50, width=200).pack(side="left", expand=True, fill="x")

    # ---------------- actions
    def tap(self, e):
        """Tap on a file: show it inside Tapdeck when it can be shown, else the action menu."""
        from .pages_viewer import viewable
        if self.picking:
            self.picking["done"](e["path"])
        elif viewable(e):
            self.app.go("viewer", path=e["path"])
        else:
            self.menu(e)

    def menu(self, e):
        app = self.app
        if self.picking:                          # hold = take it, a folder too
            self.picking["done"](e["path"])
            return
        k = files.kind(e)
        acts = []
        if e["dir"]:
            acts.append(("Open folder", "primary", lambda: app.go("files", path=e["path"])))
            acts.append(("Terminal here", "normal", lambda: self._terminal_here(e["path"])))
        else:
            from .pages_viewer import viewable
            if viewable(e):
                acts.append(("View in Tapdeck", "primary", lambda: app.go("viewer", path=e["path"])))
            acts.append(("Open with app", "normal" if viewable(e) else "primary", lambda: self._open(e)))
            if k == "text":
                acts.append(("Edit in terminal (nano)", "normal", lambda: self._edit(e)))
        acts.append(("Copy", "normal", lambda: self._clip("copy", e)))
        acts.append(("Move", "normal", lambda: self._clip("move", e)))
        acts.append(("Rename…", "normal", lambda: self._rename(e)))
        acts.append(("Details", "normal", lambda: app.sheet(e["name"], "\n".join([
            f"Where: {_short(os.path.dirname(e['path']), self.home)}",
            "Type: folder" if e["dir"] else f"Size: {human_bytes(e['size'])} ({e['size']} bytes)",
            "Modified: " + time.strftime("%d %b %Y, %H:%M", time.localtime(e["mtime"]))]), [], close_label="Close")))
        acts.append(("Move to trash", "danger", lambda: app.confirm(
            f"Move {e['name']} to the trash?", "You can restore it from the desktop's Trash.", "Move to trash",
            lambda: self._trash(e), danger=True)))
        app.sheet(e["name"], "folder" if e["dir"] else human_bytes(e["size"]), acts)

    def _clip(self, mode, e):
        self.app.file_clip = (mode, e["path"])
        self.app.toast("Open the folder you want, then tap " + ("Move" if mode == "move" else "Paste") + " here")
        self.app.refresh()

    def _open(self, e):
        ok, msg = self.app.files_backend.open_default(e["path"])
        self.app.toast(f"Opening {e['name']}…" if ok else msg)

    def _edit(self, e):
        if self.app.preview:
            self.app.toast(f"Preview: {e['name']} would open in nano")
            return
        from . import terminal
        ok, msg = terminal.open_in_terminal(e["name"], "${EDITOR:-nano} " + shlex.quote(e["path"]),
                                            self.app.s["terminal"], "close")
        self.app.toast(msg)

    def _terminal_here(self, path):
        if self.app.preview:
            self.app.toast("Preview: a terminal would open here")
            return
        from . import terminal
        ok, msg = terminal.open_in_terminal("Terminal", f"cd {shlex.quote(path)} && exec \"${{SHELL:-bash}}\" -l",
                                            self.app.s["terminal"], "close")
        self.app.toast(msg)

    def _eject(self, mount):
        app = self.app
        app.toast("Ejecting…")

        def done(res):
            ok, msg = res if isinstance(res, tuple) and len(res) == 2 else (False, str(res))
            if ok:
                app.toast("Safe to remove the drive")
                if app.current_page is self:          # don't yank the user off another page
                    app.go("files", path=app.files_backend.home())
            else:
                app.toast(msg[:110])
        app.bg(lambda: app.files_backend.eject(mount), done)

    def _rename(self, e):
        app = self.app

        def done(new, dlg):
            ok, msg = app.files_backend.rename(e["path"], new)
            if ok:
                dlg.close()
                app.toast("Renamed")
                app.refresh()
            else:
                dlg.error(msg)
        app.ask_text("Rename", e["name"], initial=e["name"], ok_label="Rename", on_submit=done,
                     validate=files.valid_name)

    def _trash(self, e):
        ok, msg = self.app.files_backend.trash(e["path"])
        self.app.toast(f"{e['name']} moved to the trash" if ok else msg)
        self.app.refresh()

    def _new_folder(self):
        app = self.app

        def done(name, dlg):
            ok, msg = app.files_backend.mkdir(self.path, name)
            if ok:
                dlg.close()
                app.refresh()
            else:
                dlg.error(msg)
        app.ask_text("New folder", f"Inside {_short(self.path, self.home)}", ok_label="Create", on_submit=done,
                     validate=files.valid_name)
