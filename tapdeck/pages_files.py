"""Files page: big touch rows, places shortcuts, file actions, Advanced drawer."""
import os
import shlex
import threading
import time
import tkinter as tk

from . import files
from .monitor import human_bytes
from .ui import Button, Expander, Row, Segmented, SwitchRow

KIND_ICON = {"folder": "folder", "text": "doc", "image": "image", "media": "media", "capture": "sniff", "file": "doc"}
MAX_ROWS = 300      # never more than this in one folder view
FIRST_ROWS = 80     # drawn by itself; "Show more" adds the rest (each row is a widget: slow on the Pi)


def _short(path, home):
    return "~" + path[len(home):] if path == home or path.startswith(home.rstrip(os.sep) + os.sep) else path


def held_backspace(page, e, used):
    """Backspace held to clear a filter repeats: once the filter is empty, the rest of the same press must
    not go Back through the pages. used: this one deleted a letter. True = swallow it."""
    t = getattr(e, "time", 0)
    t = t if isinstance(t, int) else 0           # the key's own time: drawing the list delays the events
    last = getattr(page, "_bs", None)
    held = last is not None and 0 <= t - last < 700     # (the first repeat comes after 500 to 660 ms)
    if t and (used or held):
        page._bs = t
    return bool(t) and held


def folder_changed(app):
    """Something was copied, moved or deleted in the background: show it if Files is on screen, but keep
    an open dialog and a typed filter."""
    if not app.stack or app.stack[-1][0] != "files":
        return
    page = app.current_page
    if app.overlay is None and not getattr(page, "filter", ""):
        app.refresh()
    elif hasattr(page, "render"):
        page.render()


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
        self.find_btn = Button(top, p, "", icon="search", command=self.ask_filter, font=app.f_small, height=44, width=56)
        self.find_btn.pack(side="right", padx=(6, 0))
        tk.Label(top, text="Home" if self.path == self.home else _short(self.path, self.home), bg=p["bg"], fg=p["fg"], font=app.f_bold, anchor="w").pack(
            side="left", fill="x", expand=True, padx=10)
        n = 5 if app.root.winfo_width() >= 480 else 3
        for i, (label, ppath) in enumerate(fs.places()):
            if i % n == 0:                       # rows of five (three on a narrow phone): every drive gets its button
                pl = tk.Frame(app.body, bg=p["bg"])
                pl.pack(fill="x", padx=10, pady=(4, 2))
            Button(pl, p, label, command=lambda pp=ppath: self.open_dir(pp),
                   kind="primary" if os.path.normpath(ppath) == os.path.normpath(self.path) else "normal",
                   font=app.f_small, height=40, width=90).pack(side="left", expand=True, fill="x", padx=(0 if i % n == 0 else 4, 0))
        clip = getattr(app, "file_clip", None)
        if pick:
            self._pick_bar(pick)
        elif clip and os.path.lexists(clip[1]):      # (a link whose target is missing can be moved too)
            bar = tk.Frame(app.body, bg=p["bg"])
            bar.pack(fill="x", padx=10, pady=(4, 2))
            verb = "Move" if clip[0] == "move" else "Paste"
            Button(bar, p, f"{verb} “{os.path.basename(clip[1])[:22]}” here", icon="folder", kind="primary",
                   font=app.f_small, height=46, width=380, command=self._paste).pack(side="left", expand=True, fill="x")
            Button(bar, p, "Cancel", font=app.f_small, height=46, width=110,
                   command=lambda: (setattr(app, "file_clip", None), app.refresh())).pack(side="left", padx=(6, 0))
        self.filter = ""
        self.filter_lbl = tk.Label(app.body, text="", bg=p["bg"], fg=p["ink"], font=app.f_bold, anchor="w")
        self.filter_lbl.bind("<ButtonRelease-1>", lambda e: self.set_filter(""))
        self.area = app.scroll()
        self.render()
        if not pick:                             # what a copy left here when Tapdeck was killed (can be gigabytes)
            app.bg(lambda: fs.clean_leftovers(self.path), lambda n: folder_changed(app)
                   if isinstance(n, int) and n and app.current_page is self and app.s["files_hidden"] else None)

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
        if pick["want"] == "picture":
            acts = []                            # a folder or a new file is no picture
        acts.append(("Cancel", lambda: pick["done"](None), False))
        for i, (label, fn, main) in enumerate(acts):
            Button(bar, p, label, command=fn, kind="primary" if main else "normal", font=app.f_small, height=44,
                   width=100).pack(side="left", expand=True, fill="x", padx=(0 if i == 0 else 4, 0))
        tk.Label(app.body, text=f"Choose for “{pick['title']}”" + (": open a folder, then tap This folder" if
                 pick["want"] == "folder" else ": tap a picture" if pick["want"] == "picture" else ": tap a file, or This folder"), bg=p["bg"], fg=p["ink"], font=app.f_small,
                 anchor="w").pack(fill="x", padx=14)

    def _take(self, e):
        if self.picking["want"] == "folder" and not e["dir"]:
            self.app.toast("That is a file: open a folder, then tap This folder")
        else:
            self.picking["done"](e["path"])

    def _pick_new(self):
        """A file that is still to be made, for example the archive to write."""
        self.app.ask_text("New name", f"In {_short(self.path, self.home)}", ok_label="Use it", validate=files.valid_name,
                          on_submit=lambda name, d: (d.close(), self.picking["done"](os.path.join(self.path, name.strip()))))

    def handle_key(self, e):
        """Typing filters this folder; Backspace deletes, Esc clears. False = not handled."""
        if e.keysym == "BackSpace":
            if held_backspace(self, e, bool(self.filter)) and not self.filter:
                return True
            if not self.filter:
                return False                     # Backspace with no filter: normal Back
            self.set_filter(self.filter[:-1])
        elif e.keysym == "Escape" and self.filter:
            self.set_filter("")
        elif e.char and len(e.char) == 1 and e.char.isprintable() and not (e.state & 0x4) \
                and (self.filter or e.char != " "):            # Space alone still presses the marked row
            self.set_filter(self.filter + e.char)
        else:
            return False
        return True

    def ask_filter(self):
        """The magnifier: the same without a real keyboard."""
        if self.filter:
            self.set_filter("")
            return
        self.app.ask_text("Find in this folder", "A part of the name", ok_label="Find",
                          on_submit=lambda t, d: (d.close(), self.set_filter(t.strip())))

    def set_filter(self, text):
        self.filter = text
        self.find_btn.kind = "primary" if text else "normal"
        self.find_btn.redraw()
        if self.filter:
            self.filter_lbl.configure(text=f"Filter: {self.filter}   (tap here{'' if self.app.phone else ' or press Esc'} to end)")
            if not self.filter_lbl.winfo_ismapped():
                self.filter_lbl.pack(fill="x", padx=14, before=self.area)
        else:
            self.filter_lbl.pack_forget()
        self.render(read=False)
        nav = getattr(self.app, "keynav", None)
        first = next((w for w in self.area.inner.winfo_children() if isinstance(w, Row)), None) if text else None
        if nav and first is not None:            # Enter opens what was found
            self.area.inner.update_idletasks()
            nav._set(first, sound=False)

    def _paste(self):
        app = self.app
        if getattr(app, "paste_busy", False):     # (on the app: this page is rebuilt while it runs)
            app.toast("Still copying: wait until it is done")
            return
        mode, src = app.file_clip
        folder = self.path
        app.toast("Moving…" if mode == "move" else "Copying…")
        if mode == "move":
            app.file_clip = None
            app.refresh()

        def done(res):
            app.paste_busy = False
            ok, msg = res[0], res[1]
            if ok == "partly":
                app.toast(msg)                    # the copy is there: trying again would only make a second one
            elif ok:
                app.toast(("Moved here: " if mode == "move" else "Copied here: ") + os.path.basename(msg))
            else:
                if mode == "move" and app.file_clip is None:
                    app.file_clip = (mode, src)           # failed: keep it, so you can try again
                app.toast(msg)
            folder_changed(app)
        app.paste_busy = True
        app.bg(lambda: app.files_backend.paste(mode, src, folder), done)

    _reading = None                              # (thread, what it found): a drive that does not answer must not freeze everything

    def _read_folder(self, *how):
        """False: it takes long, render() comes again when it is there"""
        now = self._reading
        if now is None or now[2] != how:
            box, path, backend = [], self.path, self.app.files_backend

            def work():
                try:
                    box.append((backend.list_dir(path, *how), None))
                except OSError as exc:
                    box.append((None, exc.strerror or exc))
                except Exception as exc:
                    box.append((None, exc))
            t = threading.Thread(target=work, daemon=True)
            t.start()
            t.join(.5)
            now = self._reading = t, box, how
        if not now[1]:
            self._wait_for(now)
            return False
        self._reading = None
        self._listed, self._error = now[1][0]
        return True

    def _wait_for(self, now):
        def look():
            if self._reading is now and self.area.winfo_exists():
                self.render() if now[1] or not now[0].is_alive() else self.app.root.after(200, look)
        self.app.root.after(200, look)

    def render(self, read=True):
        """read=False: only the filter is another one, the folder is not read again."""
        app, p, s = self.app, self.app.pal, self.app.s
        f = self.area.inner
        # what is on the screen is built at once: with fewer rows the list would jump up
        seen = int(self.area.canvas.canvasy(0) // 50) + 12 if read else 0
        for w in f.winfo_children():
            w.destroy()
        if read and not self._read_folder(s["files_hidden"], s["files_sort"]):
            tk.Label(f, text="Reading the folder… The drive answers slowly.", bg=p["bg"], fg=p["mut"], font=app.f_body).pack(pady=12)
            return
        entries = self._listed
        if entries is None:
            tk.Label(f, text=f"Can't open this folder: {self._error}", bg=p["bg"], fg="#f0524f",
                     font=app.f_body, wraplength=app.wrap(580), justify="left", anchor="w").pack(fill="x", pady=10, padx=4)
        if entries is not None and not entries:
            tk.Label(f, text="This folder is empty.", bg=p["bg"], fg=p["mut"], font=app.f_body).pack(pady=12)
        flt = getattr(self, "filter", "").lower()
        if flt and entries:
            entries = [e for e in entries if flt in e["name"].lower()]
            if not entries:
                tk.Label(f, text="Nothing here matches the filter.", bg=p["bg"], fg=p["mut"], font=app.f_body).pack(pady=12)
        if entries and not self.picking:         # (nothing else says so)
            tk.Label(f, text="Hold a file or folder for copy, move, rename and trash.", bg=p["bg"], fg=p["mut"], font=app.f_small,
                     anchor="w").pack(fill="x", padx=4)
        self._rows_shown = 0
        self._entries = entries or []
        self._drawer = None
        self._add_rows(max(FIRST_ROWS, seen), seen)

    def _add_rows(self, most, at_once=0):
        """Rows until there are `most`. What stands below them waits for the last one: it must not move away
        from under a finger."""
        if self._drawer is not None:
            self._drawer.pack_forget()           # (kept: it can be open)
        start, end = self._rows_shown, min(len(self._entries), most, MAX_ROWS)
        self._rows_shown = end
        self.app.in_batches(self.area.inner, self._entries[start:end], self._row, lambda e: e["name"], at_once, self._below)

    def _row(self, e):
        app, k = self.app, files.kind(e)
        sub = "folder" if e["dir"] else f"{human_bytes(e['size'])} · {time.strftime('%d %b %H:%M', time.localtime(e['mtime']))}"
        Row(self.area.inner, app.pal, e["name"], sub, icon=(None if k == "folder" else files.picture(e["name"])) or KIND_ICON[k],
            font=app.f_bold, small=app.f_small,
            chevron=e["dir"], height=58, width=500,
            command=(lambda e=e: self.open_dir(e["path"])) if e["dir"] else (lambda e=e: self.tap(e)),
            on_long=lambda e=e: self.menu(e)).pack(fill="x")

    def _below(self):
        app, p, f = self.app, self.app.pal, self.area.inner
        rest = min(len(self._entries), MAX_ROWS) - self._rows_shown
        if rest > 0:
            more = Button(f, p, f"Show {rest} more", font=app.f_small, height=50, width=300,
                          command=lambda: (more.destroy(), self._add_rows(MAX_ROWS)))
            more.pack(fill="x", pady=4)
        elif len(self._entries) > MAX_ROWS:
            tk.Label(f, text=f"Showing the first {MAX_ROWS} of {len(self._entries)} items: the magnifier finds the others.",
                     bg=p["bg"], fg=p["mut"], font=app.f_small).pack(pady=4)
        if self._drawer is None:
            self._drawer = Expander(f, p, "Advanced", self._advanced, font=app.f_bold, small=app.f_small,
                                    sub="hidden files, sorting, new folder")
        self._drawer.pack(fill="x", pady=(12, 10))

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
            self._take(e)
        elif viewable(e):
            self.app.go("viewer", path=e["path"])
        else:
            self.menu(e)

    def menu(self, e):
        app = self.app
        if self.picking:                          # hold = take it, a folder too
            self._take(e)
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
            if k == "image" and app.launcher() and not e["name"].lower().endswith(".svg"):
                acts.append(("Use as wallpaper", "normal", lambda: app.set_wallpaper(e["path"])))
        acts.append(("Copy", "normal", lambda: self._clip("copy", e)))
        acts.append(("Move", "normal", lambda: self._clip("move", e)))
        acts.append(("Rename…", "normal", lambda: self._rename(e)))
        acts.append(("Details", "normal", lambda: app.sheet(e["name"], "\n".join([
            f"Where: {_short(os.path.dirname(e['path']), self.home)}",
            "Type: folder" if e["dir"] else f"Size: {human_bytes(e['size'])} ({e['size']} bytes)",
            "Modified: " + time.strftime("%d %b %Y, %H:%M", time.localtime(e["mtime"]))]), [], close_label="Close")))
        acts.append(("Move to trash", "danger", lambda: app.confirm(
            f"Move {e['name']} to the trash?", "You find it again in .local/share/Trash/files in your home folder, with hidden "
            "files shown." if app.ptos else "You can restore it from the desktop's Trash.", "Move to trash",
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
        if self.app.phone and self.app.term_usable():         # (its keys are there; another terminal may not be)
            self.app.term_new(e["name"], "${EDITOR:-nano} " + shlex.quote(e["path"]), force=True)
            return
        from . import terminal
        self.app.bg(lambda: terminal.open_in_terminal(e["name"], "${EDITOR:-nano} " + shlex.quote(e["path"]),
                                                      self.app.s["terminal"], "close"), lambda res: self.app.toast(res[1]))

    def _terminal_here(self, path):
        if self.app.preview:
            self.app.toast("Preview: a terminal would open here")
            return
        if self.app.phone and self.app.term_usable():
            self.app.term_new("Shell", None, cwd=path, force=True)
            return
        from . import terminal
        self.app.bg(lambda: terminal.open_in_terminal("Terminal", f"cd {shlex.quote(path)} && exec \"${{SHELL:-bash}}\" -l",
                                                      self.app.s["terminal"], "close"), lambda res: self.app.toast(res[1]))

    def _eject(self, mount):
        app = self.app
        if getattr(app, "eject_busy", False):
            app.toast("Still writing to the drive: don't unplug it yet")
            return
        if getattr(app, "paste_busy", False):    # (between two files nothing is open, and the drive would let go)
            app.toast("Still copying: eject it when that is done")
            return
        app.eject_busy = True
        app.toast("Ejecting… wait for “Safe to remove”")

        def done(res):
            app.eject_busy = False
            ok, msg = res[0], res[1]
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
        app = self.app
        app.toast("Moving to the trash…")

        def done(res):
            ok, msg = res[0], res[1]
            if ok is None:
                if app.overlay is None and app.current_page is self:
                    self._ask_delete(e, msg)
                else:                             # never put this question over something else
                    app.toast(f"{msg}: {e['name']} is still there")
                return
            app.toast(f"{e['name']} moved to the trash" if ok else msg)
            folder_changed(app)
        app.bg(lambda: app.files_backend.trash(e["path"]), done)

    def _ask_delete(self, e, why):
        app = self.app

        def done(res):
            app.toast(f"{e['name']} deleted" if res[0] else res[1])
            folder_changed(app)

        def yes():
            app.toast("Deleting…")
            app.bg(lambda: app.files_backend.delete(e["path"]), done)
        what = "The folder and everything in it" if e["dir"] and not os.path.islink(e["path"]) else "It"
        app.confirm(f"Delete {e['name']} for good?", f"{why}. {what} can't be restored afterwards.",
                    "Delete for good", yes, danger=True)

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
