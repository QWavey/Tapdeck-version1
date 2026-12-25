"""Home, app lists, search and System pages (mixed into the Tapdeck class)."""
import os
import shlex
import sys
import time
import tkinter as tk

# (the first page waits for everything that is imported here: the other pages import what they need themselves)
from . import anim, catalog, device, smooth, terminal
from . import ui as _ui
from . import files as files_mod
from .formstart import FormMixin
from .pages_missing import MissingMixin
from .launchers import LauncherMixin
from .settings import ACCENTS, LOOKS, THEMES
from .keynav import type_into
from .ui import Button, Expander, Row, ScrollArea, Segmented, Swatches, SwitchRow, Tile, \
    draw_icon, round_rect, Pressable


class SysTile(Pressable):
    """System page: a square with an icon and up to two short lines."""

    def __init__(self, master, pal, icon, label, command, font):
        self.pal, self.icon, self.label, self.font = pal, icon, label, font
        super().__init__(master, command=command, bg=pal["bg"], width=120, height=92)

    def draw(self, pressed):
        p, w, h = self.pal, self.winfo_width(), self.winfo_height()
        round_rect(self, 0, 0, w, h, 16, fill=anim.mix(p["tile"], p["acc"], self.press_t), outline="")
        dark = self.press_t > 0.5
        draw_icon(self, self.icon, (w - 34) / 2, h * 0.13, 34, p["on_acc"] if dark else p["ink"])
        self.create_text(w / 2, h * 0.75, text=self.label, width=w - 8, justify="center", font=self.font,
                         fill=p["on_acc"] if dark else p["fg"])


class Letters:
    """A list from A to Z by keyboard: Up and Down go from row to row, Left and Right from letter to letter."""

    def __init__(self, app):
        self.app, self.rows = app, []            # [(letter, row)]

    def arrow(self, dx, dy, cell):
        at = next((i for i, (_, row) in enumerate(self.rows) if row is cell), None)
        if not dx or at is None:
            return False
        starts = [i for i, (letter, _) in enumerate(self.rows) if i == 0 or letter != self.rows[i - 1][0]]
        if dx > 0:
            to = next((i for i in starts if i > at), 0)                      # (after the last letter the first)
        else:
            to = next((i for i in reversed(starts) if i < at), starts[-1])   # (first to the beginning of this letter)
        self.app.root.update_idletasks()         # (a held key: the list has to stand where it was scrolled to)
        self.app.keynav._set(self.rows[to][1])
        return True


class MainPages(FormMixin, MissingMixin, LauncherMixin):
    # ------------------------------------------------------------ shared pieces
    def header(self, title, sub=""):
        h = tk.Frame(self.body, bg=self.pal["bg"])
        h.pack(fill="x", padx=14, pady=(10, 4))
        tk.Label(h, text=title, bg=self.pal["bg"], fg=self.pal["fg"], font=self.f_title).pack(side="left")
        if sub:
            tk.Label(h, text=sub, bg=self.pal["bg"], fg=self.pal["mut"], font=self.f_small).pack(side="right")
        return h

    def scroll(self):
        area = ScrollArea(self.body, bg=self.pal["bg"])
        area.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        return area

    def _section(self, parent, title):
        tk.Label(parent, text=title, bg=self.pal["bg"], fg=self.pal["mut"], font=self.f_small, anchor="w").pack(
            fill="x", padx=4, pady=(12, 4))

    FIRST_ROWS = 12      # built right away: a screenful and a bit (on a tall screen more)
    BATCH_ROWS = 8       # then added in batches so long lists don't freeze the screen

    def in_batches(self, parent, items, build, name=None, first=FIRST_ROWS, done=None):
        """build(item) for the first screenful at once and for the rest in small batches after the page has slid
        in; done() after the last one. It ends when the page goes, or when `parent` is filled anew.
        name(item): the text on its control. The one that Back returns to is there when it gets its mark."""
        token = parent.batch = object()
        first = max(first, self.root.winfo_height() // 64 + 2)
        until = next((i + 1 for i, x in enumerate(items) if name(x) == self.came_from), 0) if self.came_from and name else 0

        def more(i, end):
            if not parent.winfo_exists() or parent.batch is not token or \
                    Pressable.leaving and str(parent).startswith(Pressable.leaving + "."):
                return
            for x in items[i:end]:
                build(x)
            if end < len(items):
                self.root.after(15, more, end, end + self.BATCH_ROWS)
            else:
                body.unfinished = False
                if done:
                    done()
        for x in items[:first]:
            build(x)
        body = self.body
        if first < len(items):
            body.unfinished = True
            rest = lambda: more(first, max(until, first + self.BATCH_ROWS))
            self.after_slide.append(rest) if self.sliding_in else self.root.after(15, rest)
        elif done:
            done()

    def letter_rows(self, parent, apps):
        """A–Z list with a letter header before each new letter."""
        last, page = [None], Letters(self)
        if self.current_page is None:
            self.current_page = page

        def build(app):
            if app.letter != last[0]:
                last[0] = app.letter
                tk.Label(parent, text=app.letter, bg=self.pal["bg"], fg=self.pal["ink"], font=self.f_bold,
                         anchor="w").pack(fill="x", padx=6, pady=(8, 0))
            page.rows.append((app.letter, self.app_row(parent, app)))
        self.in_batches(parent, apps, build, lambda app: app.name)

    def app_row(self, parent, app, sub=None):
        fav = app.id in self.s["favourites"]
        row = Row(parent, self.pal, app.name, sub if sub is not None else app.comment, icon="term",
                  right_text="★" if fav else "", font=self.f_bold, small=self.f_small,
                  command=lambda a=app: self.open_app(a),
                  on_long=lambda a=app: self.app_menu(a), height=64, width=500)
        row.pack(fill="x")
        self.icons.show(row, app.icon, Row.PICTURE, row.set_picture)
        return row

    def open_app(self, app):
        """A tap on an app. On a phone it starts, as everywhere on phones (hold it for the menu with its page). What runs in a terminal
        mostly wants to be asked something first: always its page."""
        o = self.app_opts(app)
        if self.phone and not app.terminal and not o["root"] and not o["hold"]:
            self.opening(app)
            self.launch(app)
        else:
            self.go("app", app_id=app.id)

    _opening = None

    def opening(self, app):
        """As on other phones: a page with the app's icon rises with the tap, the app's window comes over it when it is ready. It goes down
        again when you are back, or with a tap."""
        self.opened()
        if not self.smooth or not anim.ENABLED or app.terminal:
            return
        os.environ["PTOS_OPENING"] = "1"          # PocketTerm OS' own pages come sideways by themselves: not when this page is there already
        p, w, h = self.pal, self.root.winfo_width(), self.root.winfo_height()
        self._opening = f = tk.Frame(self.root, bg=p["bg"])
        c = tk.Canvas(f, bg=p["bg"], highlightthickness=0, bd=0)
        c.place(x=0, y=0, relwidth=1, relheight=1)
        mid, size = h * .42, 124
        round_rect(c, w / 2 - size / 2, mid - size / 2, w / 2 + size / 2, mid + size / 2, size / 2 / _ui.ROUND, fill=p["tile"], outline="")
        pic = self.icons.soon(app.icon, 74, .06)
        if pic:
            c.create_image(w / 2, mid, image=pic)
        else:
            c.create_text(w / 2, mid, text=app.name[:1].upper(), fill=p["ink"], font=(self.f_body[0], -52, "bold"), tags="letter")
        c.create_text(w / 2, mid + size / 2 + 34, text=app.name, fill=p["fg"], font=self.f_title, width=w - 60, justify="center")
        keep = {"pic": pic}

        def ready(pic):
            keep["pic"] = pic
            c.delete("letter")
            c.create_image(w / 2, mid, image=pic)
        c.kept = keep
        if not pic:
            self.icons.show(c, app.icon, 74, ready)
        c.bind("<ButtonRelease-1>", lambda e: self.opened())
        f.place(x=0, y=h, relwidth=1, relheight=1)
        tk.Misc.tkraise(f)
        smooth.painted(self.root, f)
        smooth.Glide(self.root, [(f, 0, h, 0, 0)], 220, lambda: f.winfo_exists() and self._opening is f and f.place_configure(y=0))
        self.root.after(12000, lambda: self._opening is f and not self.is_away() and self.opened())     # no window came

    def opened(self):
        """That page goes again."""
        f, self._opening = self._opening, None
        if f is not None and f.winfo_exists() and self.goes_down():
            f.destroy()
        elif f is not None and f.winfo_exists():
            smooth.Glide(self.root, [(f, 0, 0, 0, self.root.winfo_height())], 190, lambda: f.winfo_exists() and f.destroy(), smooth.away)

    @staticmethod
    def goes_down():
        """Is the window of the program that has just ended on its way down (PocketTerm OS: foreign-windows)? One page after the other would be one too many"""
        try:
            return abs(time.time() - os.stat(os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "ptos-goes-down")).st_mtime) < .5
        except OSError:
            return False

    def app_menu(self, app):
        fav = app.id in self.s["favourites"]
        self.sheet(app.name, app.comment or app.command(), [
            ("Open", "primary", lambda: (self.opening(app), self.launch(app))),
            ("Remove from favourites" if fav else "Add to favourites", "normal", lambda: self.toggle_fav(app)),
            ("Details", "normal", lambda: self.go("app", app_id=app.id))]
            + (self.home_acts("app:" + app.id) if self.launcher() else [])
            + ([("Open as form", "normal", lambda: self.open_form(app.program()))] if app.terminal and app.program() else []),
            picture=self.icons.get(app.icon, Row.PICTURE))

    def toggle_fav(self, app, quiet=False):
        favs = [x for x in self.s["favourites"] if x != app.id]
        added = app.id not in self.s["favourites"]
        if added:
            favs.append(app.id)
            self._to_home("app:" + app.id)
        self.s.set("favourites", favs)
        if not quiet:
            self.toast(f"{app.name} {'added to' if added else 'removed from'} favourites")
        self.refresh()

    def _note_recent(self, app):
        rec = [app.id] + [x for x in self.s["recent"] if x != app.id]
        self.s.set("recent", rec[:8])

    @staticmethod
    def _n(n):
        return f"{n} app" if n == 1 else f"{n} apps"

    def app_opts(self, app):
        return dict({"root": False, "hold": "", "args": ""}, **self.s["app_opts"].get(app.id, {}))

    def set_app_opt(self, app, key, value):
        allopts = dict(self.s["app_opts"])
        cur = dict(allopts.get(app.id, {}))
        cur[key] = value
        allopts[app.id] = cur
        self.s.set("app_opts", allopts)

    def app_command(self, app, args=None):
        """What actually runs: the menu command, or program + arguments; with sudo if asked."""
        o = self.app_opts(app)
        first, cmd = "", app.command()
        if args:
            first, cmd = app.start()             # first = a "cd …" that the program needs
            if any(c.isspace() for c in cmd):
                cmd = shlex.quote(cmd)
            cmd += " " + args
        # (the sudo of the menu entry itself got lost when only its program was taken)
        if (o["root"] or (args and app.as_root)) and not cmd.startswith("sudo "):
            cmd = "sudo " + cmd
        if app.cwd and os.path.isdir(app.cwd):
            first = f"cd {shlex.quote(app.cwd)} && " + first
        return first + cmd

    def launch(self, app, args=None):
        self._note_recent(app)
        o = self.app_opts(app)
        cmd = self.app_command(app, args)
        if not app.terminal and not args and not o["root"] and not o["hold"]:
            # graphical app (Wireshark, Firefox …): start it directly, no terminal needed
            if self.preview:
                self.toast(f"Preview: would start {app.name}")
                return

            def start():
                if terminal.syntax_error(cmd):
                    return False
                terminal.run_detached(["bash", "-c", cmd])
                return True

            def started(ok):
                if ok is not True:
                    self.toast("The menu entry's command has a quoting mistake")
                    return
                terminal.notify_launch()
                self.toast(f"Starting {app.name}…")
            self.bg(start, started)
            return
        if self.s["apps_in"] == "tapdeck" and self.term_usable():
            self.term_new(app.name, cmd)
            return
        if self.preview:
            self.toast(f"Preview: would run  {cmd}")
            return
        self.bg(lambda: terminal.open_in_terminal(app.name, cmd, self.s["terminal"], o["hold"] or self.s["hold"]),
                lambda res: self.toast(f"{app.name}: {res[1]}" if res[0] else res[1]))

    # ------------------------------------------------------------ Tapdeck terminal
    def term_usable(self):
        from . import term
        return term.pyte is not None and (self.preview or term.available())

    def term_new(self, title, command, show=True, on_done=None, cwd=None, force=False, env=None):
        """Start a session in the Tapdeck terminal (falls back to the desktop's terminal).
        force=True: always the Tapdeck terminal when it works (updates need to see the result)."""
        if not self.term_usable() or (not force and self.s["apps_in"] == "desktop" and show and command is not None):
            self.open_external(title, command)
            return None

        watch = None if force else self.missing_watch(title, command)      # does it lack other programs?

        def exited(sess):
            self.call_soon(self.update_awake)
            if watch and command and not getattr(sess, "killed", False):
                self.call_soon(watch.look, True)
            if on_done:
                self.call_soon(on_done, sess)
            if sess.command is None and not getattr(sess, "killed", False):
                # 'exit' in a shell closes its tab, like a terminal window (Kill keeps it to read)
                self.call_soon(self.term_close, sess)
        from . import term
        cls = term.DemoSession if self.preview else term.Session
        cols, rows = self.term_size()
        try:
            sess = cls(title, command, cols=cols, rows=rows, cwd=cwd, on_exit=exited,
                       on_output=watch and watch.feed, **({"env": env} if env else {}))
        except OSError as exc:
            self.toast(f"Could not start: {exc}")
            return None
        if watch:
            watch.sess = sess
        self.sessions.append(sess)
        if len(self.sessions) > 6:                 # keep the tab row short: drop the oldest finished one
            done = [x for x in self.sessions[:-1] if not x.alive]      # (never the new one)
            if done:
                self.term_close(done[0])          # closes it properly (and keeps its log, if wanted)
        self.term_cur = self.sessions.index(sess)
        self.update_awake()
        if show:
            self.go("terminal")
        return sess

    def term_size(self):
        """Columns/rows the terminal page will have, so a session starts at its final size
        (shrinking a terminal later drops lines from the top)."""
        if getattr(self, "_term_size", None):
            return self._term_size
        import tkinter.font as tkfont
        from .pages_term import TerminalPage
        f = tkfont.Font(family=TerminalPage._mono(), size=-self.s["term_font"])
        cw, ch = max(1, f.measure("M")), max(1, f.metrics("linespace"))
        w = max(320, self.root.winfo_width() or 640) - 8
        h = max(240, self.root.winfo_height() or 480) - self.bar_h() - self.nav_h() - 42 - self.key_h(38) - 12
        return max(20, w // cw), max(5, h // ch)

    def term_close(self, sess):
        if sess is None or sess not in self.sessions:
            return                               # (a shell that ends because its tab was closed asks again)
        if self.s["term_logs"] and hasattr(sess, "full_text"):
            self._save_term_log(sess)
        sess.close()
        i = self.sessions.index(sess)
        self.sessions.remove(sess)
        self.update_awake()
        if i < self.term_cur:
            self.term_cur -= 1                   # the tab in front stays in front
        self.term_cur = max(0, min(self.term_cur, len(self.sessions) - 1))
        if self.stack and self.stack[-1][0] == "terminal":
            if self.sessions or self.overlay or self.cover.open():
                self.refresh()                   # (Back would only close what is on top; a new shell starts)
            else:
                self.back()

    def _save_term_log(self, sess):
        """System → Terminal → Save each tab's output: keep it in ~/Documents/terminal-logs."""
        import time as _t
        try:
            text = getattr(sess, "clean", lambda t: t)(sess.full_text())     # (without passwords filled into a form)
            if not text.strip():
                return
            folder = os.path.join(self.files_backend.home(), "Documents", "terminal-logs")
            os.makedirs(folder, exist_ok=True)
            safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in sess.title)[:24] or "terminal"
            name = f"{_t.strftime('%Y%m%d-%H%M%S')}-{safe}.txt"
            path = os.path.join(folder, files_mod.free_name(folder, name))   # two tabs saved in the same second
            with open(path, "x", encoding="utf-8") as fh:
                fh.write(text)
        except OSError as exc:
            self.toast(f"Could not save the terminal log: {exc.strerror or exc}")

    def update_awake(self):
        """Pause screen blanking while an app (not a plain shell) runs in a Tapdeck terminal tab, if wanted.
        Uses xdg-screensaver suspend/resume on Tapdeck's window (GNOME, KDE, XFCE understand it)."""
        if self.preview or os.name != "posix":
            return
        want = self.s["awake_apps"] and any(s.alive and s.command for s in self.sessions)
        if want == getattr(self, "_awake_on", False):
            return
        self._awake_on = want                    # Tapdeck's own screen saver looks at this
        import shutil
        import subprocess
        tool = shutil.which("xdg-screensaver")
        if not tool:
            return
        try:
            wid = str(int(self.root.wm_frame(), 16))
            subprocess.Popen([tool, "suspend" if want else "resume", wid], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except (ValueError, OSError, tk.TclError):
            pass

    def term_kill(self, sess):
        """Kill button: force-stop the session; its tab stays so the output can be read."""
        if sess is not None:
            if sess.kill():
                self.toast(f"{sess.title} killed")
            else:
                self.toast(f"{sess.title} runs as root: closed its terminal instead")

    def term_restart(self, sess):
        if sess is None:
            return
        i = self.sessions.index(sess) if sess in self.sessions else len(self.sessions)
        self.term_close(sess)
        if getattr(sess, "restart", None):       # it knows better (the update has to be downloaded again)
            sess.restart()
            return
        new = self.term_new(sess.title, sess.command, show=False)
        if new and new in self.sessions:
            self.sessions.remove(new)
            self.sessions.insert(min(i, len(self.sessions)), new)
            self.term_cur = self.sessions.index(new)
        self.go("terminal", push=not (self.stack and self.stack[-1][0] == "terminal"), direction=0)

    def open_external(self, title, command=None):
        """The desktop's own terminal (konsole, gnome-terminal, xfce4-terminal …)."""
        if self.preview:
            self.toast("Preview: the desktop's terminal would open here")
            return
        self.bg(lambda: terminal.open_shell(self.s["terminal"]) if command is None else
                terminal.open_in_terminal(title, command, self.s["terminal"], self.s["hold"]), lambda res: self.toast(res[1]))

    def open_terminal(self):
        if self.term_usable():
            self.go("terminal")
        else:
            self.open_external("Terminal")

    def page_terminal(self):
        from .pages_term import TerminalPage
        self.current_page = TerminalPage(self)

    # ------------------------------------------------------------ home
    def page_home(self):
        if self.launcher():
            from .launchers import Launcher
            self.current_page = Launcher(self, self.launcher(), self.body)
            return
        p = self.pal
        area = self.scroll()
        grid = area.inner
        cols = self.s["columns"]
        ssid = self.status.get("ssid")
        job = self.update_job
        n_upd = self.s["updates_available"]
        if job and job.state == "running":
            upd = f"updating {int(job.progress * 100)}%"
        elif n_upd > 0:
            upd = f"{n_upd} update{'s' if n_upd != 1 else ''} available"
        elif self.s["last_update"]:
            upd = "last: " + self.s["last_update"].split(",")[0]
        else:
            upd = "system & apps"
        nfav = len([a for a in self.apps if a.id in self.s["favourites"]])
        tiles = [("az", "All A–Z", self._n(len(self.apps)), lambda: self.go("all")),
                 ("star", "Favourites", f"{nfav} + recent" if nfav else "hold an app to add", lambda: self.go("favourites")),
                 ("wifi", "Wi-Fi", ssid or "status & networks", lambda: self.go("wifi")),
                 ("bt", "Bluetooth", "power & devices", lambda: self.go("bluetooth")),
                 ("update", "Update", upd, lambda: self.go("update")),
                 ("chart", "Monitor", "CPU, heat, memory", lambda: self.go("monitor")),
                 ("folder", "Files", "home, downloads, USB", lambda: self.go("files")),
                 ("form", "Command forms", f"{len(self.runs_going())} running" if self.runs_going() else "any program, step by step",
                  lambda: self.go("forms"))]
        for c in self.cats:
            tiles.append((c.icon, c.label, self._n(len(c.apps)), lambda c=c: self.go("category", key=c.key) if len(c.apps) > 1 else
                          self.open_app(c.apps[0])))                         # (a list of one app: straight to it)
        tiles.append(("sliders", "System", "look, setup, power", lambda: self.go("system")))
        hidden = set(self.s["hidden_tiles"])
        tiles = [t for t in tiles if t[1] not in hidden or t[1] in ("All A–Z", "System")]
        tiles = self._ordered(tiles)
        self._home_labels = [t[1] for t in tiles]
        tile_h = 170 if cols <= 3 else 140

        def build(tile):
            i, (icon, label, sub, cmd) = tile
            t = Tile(grid, p, icon, label, sub, command=cmd, hot=(i == 0), font=self.f_tile, small=self.f_small,
                     width=180, height=tile_h, on_long=lambda l=label: self._tile_menu(l))
            t.grid(row=i // cols, column=i % cols, sticky="nsew", padx=4, pady=4)
        self.in_batches(grid, list(enumerate(tiles)), build, lambda t: t[1][1],
                        first=max(12, cols * (self.root.winfo_height() // (tile_h + 8) + 2)))
        for c in range(cols):
            grid.columnconfigure(c, weight=1, uniform="tile")
        if not self.apps:
            tk.Label(grid, text="No apps found in the desktop menu.", bg=p["bg"], fg=p["mut"],
                     font=self.f_body).grid(row=99, column=0, columnspan=cols, pady=8)

    # ------------------------------------------------------------ lists
    def _ordered(self, tiles):
        order = {label: i for i, label in enumerate(self.s["tile_order"])}
        default = {t[1]: i for i, t in enumerate(tiles)}
        # tiles the user placed come in their order; the rest keep their default spot
        return sorted(tiles, key=lambda t: (order.get(t[1], len(order) + default[t[1]]),))

    def _tile_menu(self, label):
        labels = list(self._home_labels)
        i = labels.index(label)

        def move(new_i):
            labels.insert(max(0, min(len(labels) - 1, new_i)), labels.pop(i))
            self.s.set("tile_order", labels)
            self.refresh()

        acts = []
        if i > 0:
            acts.append(("Move to front", "normal", lambda: move(0)))
            acts.append(("Move left", "normal", lambda: move(i - 1)))
        if i < len(labels) - 1:
            acts.append(("Move right", "normal", lambda: move(i + 1)))
        if label not in ("All A–Z", "System"):
            acts.append(("Hide this tile", "danger", lambda: (
                self.s.set("hidden_tiles", list(self.s["hidden_tiles"]) + [label]), self.refresh(),
                self.toast(f"{label} hidden · Look & feel → Home screen tiles brings it back"))))
        if self.s["tile_order"]:
            acts.append(("Reset tile order", "normal", lambda: (self.s.set("tile_order", []), self.refresh())))
        self.sheet(label, "Arrange the home screen", acts)

    def home_tile_names(self):
        return (["Favourites", "Wi-Fi", "Bluetooth", "Update", "Monitor", "Files", "Command forms"] + [c.label for c in self.cats])

    def page_favourites(self):
        favs = [a for a in self.apps if a.id in self.s["favourites"]]
        by_id = {a.id: a for a in self.apps}
        recent = [by_id[i] for i in self.s["recent"] if i in by_id]
        self.header("Favourites")
        f = self.scroll().inner
        p = self.pal
        if not favs:
            tk.Label(f, text="No favourites yet. Hold an app in a list, or tap the star on its page.",
                     bg=p["bg"], fg=p["mut"], font=self.f_body, wraplength=self.wrap(580), justify="left", anchor="w").pack(fill="x", pady=8, padx=4)
            Row(f, p, "All apps", "find one to add", icon="az", font=self.f_bold, small=self.f_small,
                command=lambda: self.go("all"), height=60, width=500).pack(fill="x", pady=(4, 0))
        for a in favs:
            self.app_row(f, a)
        self.favourite_forms(f)
        if recent:
            self._section(f, "Recently opened")
            for a in recent:
                self.app_row(f, a)

    def page_all(self, letter=None):
        if self.launcher() and self.launcher() != "thumb" and not letter:
            from .launchers import all_apps
            all_apps(self, self.launcher())
            return
        if letter:                               # from the letters of the thumb list, which had no room for all
            some = [a for a in self.apps if self.letter_of(a) == letter]
            self.header(f"Apps with {letter}", str(len(some)))
            self.letter_rows(self.scroll().inner, some)
            return
        self.header("All apps", f"{len(self.apps)} · A–Z")
        self.letter_rows(self.scroll().inner, self.apps)

    def page_category(self, key):
        cat = next((c for c in self.cats if c.key == key), None)
        if not cat:
            self.page_home()
            return
        self.header(cat.label, f"{len(cat.apps)} · A–Z")
        self.letter_rows(self.scroll().inner, cat.apps)

    def page_app(self, app_id):
        app = next((a for a in self.apps if a.id == app_id), None)
        if not app:
            self.page_home()
            return
        p = self.pal
        # buttons pinned at the bottom; everything else scrolls above them
        row = tk.Frame(self.body, bg=p["bg"])
        row.pack(side="bottom", fill="x", padx=16, pady=(4, 10))
        Button(row, p, "Open", icon="term", command=lambda: self.launch(app), kind="primary", font=self.f_key,
               height=68, width=260).pack(side="left", expand=True, fill="x", padx=(0, 8))
        fav = app.id in self.s["favourites"]
        Button(row, p, "★" if fav else "☆", command=lambda: self.toggle_fav(app), kind="primary" if fav else "normal",
               font=self.f_key, height=68, width=90).pack(side="left", padx=(0, 8))
        if not self.phone:                   # (no room, and Back is right below)
            Button(row, p, "Back", command=self.back, font=self.f_key, height=68, width=160).pack(side="left", expand=True, fill="x")
        area = ScrollArea(self.body, bg=p["bg"])
        area.pack(fill="both", expand=True, padx=16, pady=(10, 0))
        box = area.inner
        top = tk.Canvas(box, height=56, bg=p["bg"], highlightthickness=0)
        top.pack(fill="x")
        draw_icon(top, "term", 0, 8, 40, p["ink"])

        def picture(img):
            top.delete("all")
            top.picture = img            # Tk itself keeps no reference
            top.create_image(20, 28, image=img)
            title()

        def title():
            top.create_text(56, 28, text=app.name, anchor="w", fill=p["fg"], font=self.f_title)
        title()
        self.icons.show(top, app.icon, 40, picture)
        if app.comment:
            tk.Label(box, text=app.comment, bg=p["bg"], fg=p["mut"], font=self.f_body, anchor="w", justify="left",
                     wraplength=self.wrap(580)).pack(fill="x", pady=(4, 0))
        o = self.app_opts(app)
        own = not app.terminal and not o["root"] and not o["hold"]         # (the same question as in launch)
        tk.Label(box, text="Opens in its own window." if own else
                 "Opens in a terminal. Close it and the app closes with it.",
                 bg=p["bg"], fg=p["mut"], font=self.f_small, anchor="w", justify="left", wraplength=self.wrap(580)).pack(fill="x", pady=(10, 0))
        tk.Label(box, text="$ " + self.app_command(app), bg=p["tile"], fg=p["fg"],
                 font=("DejaVu Sans Mono", self.f_small[1]), anchor="w", justify="left", wraplength=self.wrap(580),
                 padx=10, pady=8).pack(fill="x", pady=(10, 0))
        if app.terminal and app.program():
            Row(box, p, "Open as form", f"asks what {app.program()} needs, step by step", icon="form", font=self.f_bold,
                small=self.f_small, height=60, width=500,
                command=lambda: self.open_form(app.program())).pack(fill="x", pady=(8, 0))

        def adv(body):
            o = self.app_opts(app)
            prog = app.program()
            Row(body, p, "Open with arguments…", f"runs {prog} with what you type" + (f" · last: {o['args']}" if o["args"] else ""),
                icon="term", font=self.f_bold, small=self.f_small, height=62, width=500,
                command=lambda: self.ask_text(f"{prog} arguments", f"Runs: {prog} <arguments> in a terminal",
                                              initial=self.app_opts(app)["args"], ok_label="Run",
                                              on_submit=lambda a, d: (d.close(), self.set_app_opt(app, "args", a.strip()),
                                                                      self.launch(app, a.strip() or None)))).pack(fill="x")
            SwitchRow(body, p, "Run as root (sudo)", "asks for your password in the terminal", o["root"],
                      lambda v: (self.set_app_opt(app, "root", v), self.root.after(220, self.refresh)),
                      font=self.f_bold, small=self.f_small).pack(fill="x", pady=(4, 0))
            SwitchRow(body, p, "Keep terminal open", "wait for Enter after the app ends", o["hold"] == "wait",
                      lambda v: self.set_app_opt(app, "hold", "wait" if v else ""),
                      font=self.f_bold, small=self.f_small).pack(fill="x", pady=(4, 0))
            tk.Label(body, text=f"Menu entry: {app.path}", bg=p["bg"], fg=p["mut"], font=self.f_small, anchor="w",
                     wraplength=self.wrap(580), justify="left").pack(fill="x", padx=4, pady=(6, 4))
        Expander(box, p, "Advanced", adv, font=self.f_bold, small=self.f_small,
                 sub="arguments, root, keep open").pack(fill="x", pady=(8, 8))
        self.missing_row(box, top, app)

    # ------------------------------------------------------------ search
    # settings and actions that search can find: (words, title, where, icon, action-name, args)
    ACTIONS = [
        ("all apps list a-z every programs", "All apps", "every app, A–Z", "az", "go", ("all",)),
        ("check keys keyboard typing sound debug diagnose problem", "Check keys & sound", "System", "kbd", "go", ("diag",)),
        ("fan cooling cool quiet temperature heat", "Fan", "System monitor: speed and profile", "fan", "go", ("monitor",)),
        ("wizard setup first start welcome tour", "Setup wizard", "look, sounds, keyboard, startup", "star", "wizard", ()),
        ("sound click tap beep volume mute", "Tap sound", "Look & feel", "speaker", "go", ("sys_look",)),
        ("whats new changelog release notes version", "What's new", "changes in this version", "info", "news", ()),
        ("wifi wlan wireless network connect internet", "Wi-Fi", "networks, status", "wifi", "go", ("wifi",)),
        ("monitor mode capture sniff wlan1 adapter", "Monitor mode", "Wi-Fi page switch", "wifi", "go", ("wifi",)),
        ("hotspot tether share access point ap qr", "Hotspot", "Wi-Fi page switch", "wifi", "go", ("wifi",)),
        ("mac address random ip static dhcp dns gateway", "IP, MAC and DNS", "Wi-Fi → Advanced", "net", "go", ("wifi",)),
        ("bluetooth bt pair headphones keyboard", "Bluetooth", "power, devices", "bt", "go", ("bluetooth",)),
        ("update upgrade apt packages full-upgrade", "System update", "apt, no terminal", "update", "go", ("update",)),
        ("cpu temperature heat memory ram disk storage process kill", "System monitor", "live graphs", "chart", "go", ("monitor",)),
        ("brightness screen display rotate rotation blank timeout auto light sensor", "Display", "brightness, rotation", "image", "go", ("display",)),
        ("volume sound audio mute quick", "Quick settings", "Wi-Fi, Bluetooth, brightness, volume", "chev", "quick", ()),
        ("files folder usb eject trash downloads", "Files", "browse, USB eject", "folder", "go", ("files",)),
        ("command forms form tool cli options arguments gui program", "Command forms", "any program as a touch form", "form", "go",
         ("forms",)),
        ("results output runs history finished", "Results", "what your command forms printed", "doc", "forms", ("results",)),
        ("scripts script own bash shell", "My scripts", "your own scripts, by touch", "code", "forms", ("scripts",)),
        ("home page launcher theme wallpaper cards list folders dots tiles background", "Home page", "five to choose from, in pictures", "home", "go",
         ("homes",)),
        ("theme colour color dark light accent font text size tiles", "Look & feel", "theme, colours, tiles", "palette", "go", ("sys_look",)),
        ("terminal konsole xterm shell", "Terminal settings", "which terminal", "term", "go", ("sys_term",)),
        ("reboot restart shutdown power off lock logout log out", "Power", "reboot, shut down, lock", "power", "go", ("sys_power",)),
        ("setup pocketterm overlay kde netplan touch", "PocketTerm setup", "setup.sh", "setup", "go", ("setup",)),
        ("screenshot screen shot capture picture", "Take a screenshot", "saved to Pictures", "image", "shot", ()),
        ("favourites favorites star", "Favourites", "starred and recent apps", "star", "go", ("favourites",)),
        ("missing programs extras recommended install dependencies", "Offer missing programs", "Terminal settings", "toolbox",
         "go", ("sys_term",)),
        ("autostart login startup boot", "Start Tapdeck at login", "System → Startup", "sys", "go", ("sys_startup",)),
        ("windows running tasks switch close open apps", "Running", "open windows and terminal tabs", "windows", "windows", ()),
        ("shortcuts keys keyboard combo ctrl alt", "Keyboard shortcuts", "all keys at a glance", "kbd", "keys", ()),
    ]

    pi, phone = True, False         # is this a Raspberry Pi, a phone? (set by the app)

    def _open_found(self, path):
        from .pages_viewer import viewable
        from .pages_viewer import _size
        if not os.path.exists(path):
            self.toast("That file is gone")
            return
        entry = {"name": os.path.basename(path), "path": path, "dir": False, "size": _size(path)}
        if viewable(entry):
            self.go("viewer", path=path)
        else:
            self.go("files", path=os.path.dirname(path))

    def search_actions(self, text):
        t = text.strip().lower()
        if len(t) < 2:
            return []
        # what only the PocketTerm has is not offered elsewhere
        missing = [] if self.pi else ["PocketTerm setup"] + ([] if self.has_fan() else ["Fan"])
        missing += ["Keyboard shortcuts"] if self.phone else []
        hits = [a for a in self.ACTIONS if a[1] not in missing and (any(w.startswith(t) for w in a[0].split())
                                                                    or t in a[1].lower())]
        hits.sort(key=lambda a: (not a[1].lower().startswith(t), t not in a[1].lower()))      # "wi": Wi-Fi first
        return hits[:4]

    def run_action(self, a):
        kind, args = a[4], a[5]
        if kind == "go":
            self.go(*args)
        elif kind == "forms":
            self.go("formlist", view=args[0])
        elif kind == "quick":
            self.home()
            self.root.after(300, self.open_quick)
        elif kind == "shot":
            self.take_screenshot()
        elif kind == "wizard":
            self.welcome()
        elif kind == "keys":
            self.show_shortcuts()
        elif kind == "windows":
            self.open_windows()
        elif kind == "news":
            from . import __version__
            major, minor = (int(x) for x in __version__.split(".")[:2])
            self.whats_new(f"{major}.{minor - 1}.999" if minor else f"{major - 1}.999.999",   # all of this x.y
                           title=f"What's new in Tapdeck {major}.{minor}")

    def page_search(self, initial=""):
        from .launcher_pages import Search, page_there
        if page_there(self) and not device.has_keyboard():
            self.current_page = Search(self, self.launcher(), self.body, initial)
            return
        p = self.pal
        top = tk.Frame(self.body, bg=p["bg"])
        top.pack(fill="x", padx=12, pady=(4, 2))
        var = tk.StringVar(value=initial)
        entry = tk.Entry(top, textvariable=var, font=self.f_title, bg=p["tile"], fg=p["fg"], insertbackground=p["acc"],
                         relief="flat", bd=8, highlightthickness=2, highlightcolor=p["acc"], highlightbackground=p["line"])
        entry.pack(side="left", fill="x", expand=True)
        # (a first letter: you typed it on the real keyboard)
        state = {"kb": not initial, "files": None}
        pending = {"job": None}
        results = ScrollArea(self.body, bg=p["bg"])

        def indexed(idx):                        # the file index arrives from a worker thread
            if isinstance(idx, list):
                state["files"] = idx
                # only added below what you see: scroll position and marked row stay
                # (while a redraw is pending the rows are from an older text: it adds the files itself, as do
                # rows that are not all there yet)
                if results.inner.winfo_exists() and not pending["job"] and state["full"]:
                    show_files(files_mod.find_names(idx, var.get()))
        self.bg(lambda: files_mod.index_names(self.files_backend.home()), indexed)

        def render(*_):
            pending["job"] = None
            if not results.inner.winfo_exists():
                return   # the page was left before the delayed redraw ran
            if self.stack and self.stack[-1][0] == "search":
                self.stack[-1] = ("search", {"initial": var.get()} if var.get() else {})      # (Back finds the whole word again)
            for w in results.inner.winfo_children():
                w.destroy()
            found = catalog.search(self.apps, var.get())
            acts = self.search_actions(var.get())
            index = state["files"]
            hits = files_mod.find_names(index or [], var.get())
            state["none"], state["full"] = None, False
            if acts:
                for a in acts:
                    Row(results.inner, p, a[1], a[2], icon=a[3], font=self.f_bold, small=self.f_small,
                        command=lambda a=a: self.run_action(a), height=56, width=500).pack(fill="x")
                if found:
                    tk.Label(results.inner, text="Apps", bg=p["bg"], fg=p["mut"], font=self.f_small,
                             anchor="w").pack(fill="x", padx=4, pady=(8, 2))
            if not var.get().strip():
                tk.Label(results.inner, text="Search apps, settings and files.", bg=p["bg"], fg=p["mut"],
                         font=self.f_body).pack(pady=12)
            elif not found and not acts and not hits:
                state["none"] = tk.Label(results.inner, text="No match.", bg=p["bg"], fg=p["mut"], font=self.f_body)
                state["none"].pack(pady=12)

            def end():
                if len(found) > 20:
                    tk.Label(results.inner, text=f"{len(found) - 20} more: keep typing to narrow it down", bg=p["bg"],
                             fg=p["mut"], font=self.f_small).pack(pady=6)
                state["full"] = True
                # (the file index can have arrived between two batches)
                show_files(hits if state["files"] is index else files_mod.find_names(state["files"], var.get()))
            self.in_batches(results.inner, found[:20], lambda a: self.app_row(results.inner, a), lambda a: a.name, first=8,
                            done=end)
            results.scroll_top()

        def show_files(hits):
            if hits:
                if state["none"] is not None:
                    state["none"].destroy()
                    state["none"] = None
                tk.Label(results.inner, text="Files", bg=p["bg"], fg=p["mut"], font=self.f_small,
                         anchor="w").pack(fill="x", padx=4, pady=(8, 2))
                home = self.files_backend.home()
                for name, path in hits:
                    where = os.path.dirname(path).replace(home, "~", 1)
                    Row(results.inner, p, name, where, icon="doc", font=self.f_bold, small=self.f_small,
                        command=lambda path=path: self._open_found(path), height=56, width=500).pack(fill="x")

        def marked():
            """The result that the arrow keys marked, or None."""
            f = self.keynav.focus
            return f if f in results.inner.winfo_children() and self.keynav._valid() else None

        def mark(step):
            """Arrow keys and Tab: walk through the results; up from the first one goes back to the text."""
            if state["kb"]:
                toggle_kb()             # the real keyboard is in use: give the results the room
                self.root.update_idletasks()
            rows = [w for w in results.inner.winfo_children() if isinstance(w, Row)]
            cur = marked()
            i = (rows.index(cur) if cur else -1) + step
            if rows and i < len(rows):
                self.keynav._set(rows[i] if i >= 0 else None)
            return "break"

        def enter():
            """Open the marked result, else the first one in the list."""
            if marked() and not pending["job"]:       # (typed on since: the rows are old)
                self.keynav.press()
                return
            if pending["job"]:           # the rows are a moment behind the text
                self.root.after_cancel(pending["job"])
                render()
            rows = [w for w in results.inner.winfo_children() if isinstance(w, Row)]
            if rows:
                rows[0].command()

        def key(k):
            if k == "\n":
                enter()
            else:
                type_into(entry, k)

        kb = self.keyboard(self.body, key, "Open")

        def toggle_kb():
            state["kb"] = not state["kb"]
            if state["kb"]:
                kb.pack(side="bottom", fill="x", before=results)
            else:
                kb.pack_forget()
            kbtn.kind = "primary" if state["kb"] else "normal"
            kbtn.redraw()

        kbtn = Button(top, p, "", icon="kbd", command=toggle_kb, kind="primary" if state["kb"] else "normal", font=self.f_bold,
                      height=52, width=64)
        kbtn.pack(side="left", fill="y", padx=(8, 0))
        results.pack(fill="both", expand=True, padx=10)

        def show_kb():
            # the page slides in first; ~45 keys moving every frame is too heavy for the Pi and
            # showed the keyboard half drawn / cut off. It appears once the page stands still.
            try:
                if state["kb"] and not kb.winfo_ismapped() and kb.winfo_exists():
                    kb.pack(side="bottom", fill="x", before=results)
            except tk.TclError:
                pass
        from .app import SLIDE_MS
        if self.smooth:                          # (there it is ready and rises while the page comes)
            show_kb()
        else:
            self.root.after(SLIDE_MS + 20 if getattr(self, "sliding_in", False) else 0, show_kb)

        def physical(e):
            if state["kb"] and e.char and e.char.isprintable():
                toggle_kb()  # typing on the real keyboard: give the results the room

        entry.bind("<Key>", physical)
        for seq, step in (("<Down>", 1), ("<Tab>", 1), ("<Up>", -1), ("<Shift-Tab>", -1), ("<ISO_Left_Tab>", -1)):
            try:
                entry.bind(seq, lambda e, step=step: mark(step))
            except tk.TclError:
                pass                     # ISO_Left_Tab is only known on X11
        self.keynav.for_entry(entry)
        for seq in ("<Return>", "<KP_Enter>"):
            entry.bind(seq, lambda e: key("\n"))

        def cancel_pending(_e=None):
            if pending["job"]:
                self.root.after_cancel(pending["job"])
                pending["job"] = None
        results.bind("<Destroy>", cancel_pending, add="+")

        def render_soon(*_):
            if pending["job"]:
                self.root.after_cancel(pending["job"])
            pending["job"] = self.root.after(80, render)   # wait for a pause in typing
        var.trace_add("write", render_soon)
        render()
        entry.focus_set()
        entry.icursor("end")

    # ------------------------------------------------------------ connectivity pages
    def page_wifi(self):
        from .pages_conn import WifiPage
        self.current_page = WifiPage(self)

    def page_bluetooth(self):
        from .pages_conn import BluetoothPage
        self.current_page = BluetoothPage(self)

    def page_files(self, path=None, pick=None):
        from .pages_files import FilesPage
        self.current_page = FilesPage(self, path, pick)

    SHORTCUTS = [
        ("Ctrl+Alt+R", "restart Tapdeck (also when it hangs)"),
        ("Arrow keys", "move between tiles and buttons; ← → from letter to letter in a list of apps"),
        ("↑ (top row)", "open quick settings; ↓ closes them"),
        ("Enter or Space", "press the marked tile or button"),
        ("Shift+Enter", "all open windows (or swipe up)"),
        ("Backspace / Esc", "go back / close a dialog"),
        ("Ctrl+Enter", "like holding: the menu of the marked one"),
        ("Tab / Shift+Tab", "next / previous item"),
        ("Type letters", "search apps and settings"),
        ("In the terminal", "Shift+Esc: back · Ctrl+Shift+M: menu · F: find · V: paste"),
    ]

    def show_notices(self):
        log = getattr(self, "notice_log", [])
        text = "\n".join(f"{t}  {msg.replace(chr(10), ' · ')}"[:90] for t, msg in log[:20 if self.tall() else 7]) or \
            "No notices since Tapdeck started."
        self.sheet("Notices", text, [], close_label="Close")

    def show_shortcuts(self):
        self.sheet("Keyboard shortcuts", self.SHORTCUTS, [], close_label="Close")

    def page_diag(self):
        from .pages_diag import DiagPage
        self.current_page = DiagPage(self)

    def page_viewer(self, path):
        from .pages_viewer import ViewerPage
        self.current_page = ViewerPage(self, path)

    def page_display(self):
        from .pages_extra import DisplayPage
        self.current_page = DisplayPage(self)

    def page_monitor(self):
        from .pages_extra import MonitorPage
        self.current_page = MonitorPage(self)

    def page_update(self):
        from .pages_conn import UpdatePage
        self.current_page = UpdatePage(self)

    def page_packages(self, items=None):
        from .pages_pkgs import PackagesPage
        self.current_page = PackagesPage(self, items)

    # ------------------------------------------------------------ system
    def system_groups(self):
        """[(title, [(icon, name, what a tap does)])]"""
        go = lambda page: lambda: self.go(page)
        return [
            ("Connect and look", [("wifi", "Wi-Fi", go("wifi")), ("bt", "Bluetooth", go("bluetooth")),
                                  ("image", "Display", go("display")), ("palette", "Look & feel", go("sys_look"))]),
            ("Device", [("update", "Update", go("update")), ("chart", "Monitor", go("monitor")),
                        ("power", "Power", go("sys_power")), ("door", "Startup", go("sys_startup"))]),
            ("Apps and tools", [("term", "Terminal settings", go("sys_term")), ("form", "Command forms", go("forms")),
                                ("refresh", "Reload app list", self._reload)]
             + ([("setup", "PocketTerm setup", go("setup"))] if self.pi else [])),
            ("Help", [("bell", "Notices", self.show_notices)]
             + ([] if self.phone else [("kbd", "Shortcuts", self.show_shortcuts)]) + [
                      ("diag", "Check keys & sound", go("diag")), ("info", "About", go("sys_about"))]),
        ]

    def page_system(self):
        """Everything about the device and Tapdeck itself, in four groups of big squares."""
        from .launcher_pages import System, page_there
        if page_there(self):
            self.current_page = System(self, self.launcher(), self.body, page="system")
            return
        self.header("System")
        f = self.scroll().inner
        p = self.pal
        for title, items in self.system_groups():
            self._section(f, title)
            row = tk.Frame(f, bg=p["bg"])
            row.pack(fill="x")
            for i, (icon, label, cmd) in enumerate(items):
                SysTile(row, p, icon, label, cmd, self.f_small).grid(row=0, column=i, sticky="nsew",
                                                                     padx=(0 if i == 0 else 6, 0))
                row.columnconfigure(i, weight=1, uniform="s")
        if not self.s["show_status"] and not self.preview:      # otherwise a tap on the status bar opens it
            Row(f, p, "Quick settings", "Wi-Fi, Bluetooth, brightness, volume", icon="chev", font=self.f_bold,
                small=self.f_small, command=self.open_quick, height=60, width=500).pack(fill="x", pady=(8, 0))
        tk.Frame(f, bg=p["bg"], height=10).pack()

    preview_autostart = False

    def _autostart_on(self):
        if self.preview:
            return MainPages.preview_autostart
        from . import autostart
        return autostart.enabled()

    def page_sys_startup(self):
        self.header("Startup")
        f = self.scroll().inner
        p = self.pal
        if not self.ptos:                        # (there Tapdeck is the desktop: it always starts)
            Button(f, p, "Start at login and stay on top", icon="power", kind="primary", font=self.f_key, height=68,
                   width=400, command=self._kiosk_all).pack(fill="x", pady=(2, 4))
            tk.Label(f, text="Turns on both switches below. At boot you log in as usual (user and password), "
                             "then Tapdeck opens full screen and stays on top.", bg=p["bg"], fg=p["mut"],
                     font=self.f_small, wraplength=self.wrap(580), justify="left", anchor="w").pack(fill="x", padx=4, pady=(0, 8))
            self._login_row = SwitchRow(f, p, "Start Tapdeck at login", "opens full screen after you log in",
                                        self._autostart_on(), self._autostart, font=self.f_bold, small=self.f_small)
            self._login_row.pack(fill="x", pady=(0, 4))
        self._top_row = SwitchRow(f, p, "Stay on top of everything", "full screen above other windows; steps aside "
                                  "while an app you opened is in front", self.s["on_top"], self._on_top,
                                  font=self.f_bold, small=self.f_small)
        self._top_row.pack(fill="x", pady=(0, 4))
        tk.Label(f, text='With "Stay on top of everything" on, ' + ("" if self.phone else "the Esc key and ") +
                         "the buttons at the bottom still work. "
                         "You can switch it off here at any time.",
                 bg=p["bg"], fg=p["mut"], font=self.f_small, wraplength=self.wrap(580), justify="left", anchor="w").pack(fill="x", padx=4, pady=6)
        tk.Frame(f, bg=p["bg"], height=4).pack()
        Expander(f, p, "Advanced", self._startup_advanced, font=self.f_bold, small=self.f_small,
                 sub=("" if self.ptos else "edge swipes, ") + "login screen, automatic login").pack(fill="x", pady=(4, 10))

    def _startup_advanced(self, body):
        p = self.pal
        tk.Frame(body, bg=p["bg"], height=4).pack()
        from . import startup as _st
        self._theme_row = SwitchRow(body, p, "Tapdeck login screen",
                                    "Tapdeck's look; still asks for user and password",
                                    (not self.preview) and _st.login_theme_on(), self._login_theme,
                                    font=self.f_bold, small=self.f_small)
        self._theme_row.pack(fill="x", pady=(0, 6))
        self._theme_note = tk.Frame(body, bg=p["bg"])      # what is wrong with it, and the way out
        self._theme_note.pack(fill="x")
        self._check_login_theme()
        from . import bootsplash
        if self.preview or bootsplash.available():
            self._boot_row = SwitchRow(body, p, "PocketTerm boot picture", "instead of the text that scrolls by at start "
                                       "(Esc still shows it)", (not self.preview) and bootsplash.on(), self._boot_picture,
                                       font=self.f_bold, small=self.f_small)
            self._boot_row.pack(fill="x", pady=(0, 6))
        self._edge_row = SwitchRow(body, p, "Block the desktop's edge swipes",
                                   "pull-down opens Tapdeck's panel, not the desktop bar", False, self._edge_block,
                                   font=self.f_bold, small=self.f_small)
        if not self.ptos:                        # (PocketTerm OS has no bars and no swipes of its own)
            self._edge_row.pack(fill="x", pady=(0, 6))
            bars_row = SwitchRow(body, p, "Desktop bars while an app is open",
                      'GNOME, with "Stay on top of everything" on. Off: only a small gold bar at the bottom edge; tap it to get back to Tapdeck',
                      self.s["bars_in_apps"], lambda on: self.s.set("bars_in_apps", on),
                      font=self.f_bold, small=self.f_small)
            bars_row.pack(fill="x", pady=(0, 6))
        keys_row = SwitchRow(body, p, "Shift+Enter shows open windows",
                             "on GNOME in every app. Off: apps get this key (a new line in chats)",
                             self.s["shift_enter"], lambda on: self.s.set("shift_enter", on),
                             font=self.f_bold, small=self.f_small)
        if not self.phone:
            keys_row.pack(fill="x", pady=(0, 6))

        def edge_known(st):
            if isinstance(st, dict) and self._edge_row.winfo_exists():
                self._edge_row.switch.set(st["on"], animate=False)
                if not st["desktop"]:
                    self._edge_row.set_sub("only for GNOME and KDE")
                elif st["desktop"] == "gnome" and not st["on"]:
                    keys_row.set_sub("in Tapdeck; in other apps too with the edge swipes above blocked")
                    if not self.ptos:
                        bars_row.set_sub("works only with the edge swipes above blocked")
                elif st["desktop"] == "gnome" and any(x in (st.get("note") or "") for x in ("next login", "log out")):
                    keys_row.set_sub("in Tapdeck; in other apps after your next login")
                if st["desktop"] and st.get("note"):
                    self._edge_row.set_sub("GNOME extension, also hides the bars: " + st["note"])
        if self.preview:
            edge_known({"desktop": "gnome", "on": MainPages.preview_edge})
        else:
            self.bg(_st.edge_block_status, edge_known)
        self._auto_row = SwitchRow(body, p, "Log in automatically at boot", "checking the login manager…", False,
                                   self._autologin, font=self.f_bold, small=self.f_small)
        self._auto_row.pack(fill="x", pady=(0, 2))
        tk.Label(body, text="Off by default. When on, there is no login screen: anyone who starts the "
                            f"{self.device} gets to your desktop without a password.", bg=p["bg"], fg="#f2a200",
                 font=self.f_small, wraplength=self.wrap(580), justify="left", anchor="w").pack(fill="x", padx=4, pady=(0, 8))
        self._auto_row.switch.disabled = True
        token = object()
        self._startup_token = token

        def show(st):
            if self._startup_token is not token or not self._auto_row.winfo_exists() or not isinstance(st, dict):
                return
            self._autologin_state = st
            sw = self._auto_row.switch
            if st["dm"]:
                sw.disabled = False
                sw.set(st["enabled"], animate=False)
                who = st["user"] or self.startup.current_user()
                self._auto_row.set_sub(f"login manager: {st['dm'].upper()} · user {who}")
            else:
                self._auto_row.set_sub("no SDDM, LightDM or GDM found; set it in your login manager")
            sw.redraw()
        self.bg(self.startup.autologin_status, show)

    preview_edge = False

    def _edge_block(self, on):
        from . import startup as _st
        if self.preview:
            MainPages.preview_edge = on
            self.toast("Preview: desktop swipes " + ("off" if on else "on"))
            return
        sw = self._edge_row.switch

        def done(res):
            ok, msg = res[0], str(res[1])       # (a failed call comes back with three parts)
            if ok and _st.on_gnome():
                self.s.set("kiosk", "user" if on else "off")     # your choice: on-top mode leaves it alone
                self._desktop_bars()                             # (the dock follows it)
            elif not ok and sw.winfo_exists():
                sw.set(not on)
            self.toast(msg[:100])
        self.bg(lambda: _st.edge_block(on), done)

    def _check_login_theme(self):
        """Look whether the login screen really shows Tapdeck's look; when not, say why and offer the repair."""
        from . import startup as _st
        if self.preview:
            return
        note = self._theme_note

        def show(st):
            if not note.winfo_exists() or not isinstance(st, dict):
                return
            for w in note.winfo_children():
                w.destroy()
            tk.Frame(note, bg=self.pal["bg"], height=1).pack()      # an emptied frame would keep its height
            self._theme_state = st
            sw = self._theme_row.switch
            sw.disabled = not st["on"] and st["dm"] not in ("sddm", "lightdm")
            sw.set(st["on"], animate=False)
            if st["ok"]:
                return
            tk.Label(note, text=st["text"], bg=self.pal["bg"], fg="#f2a200", font=self.f_small, wraplength=self.wrap(580),
                     justify="left", anchor="w").pack(fill="x", padx=4, pady=(0, 4))
            if st["action"]:
                label, cmd = {"repair": ("Repair", lambda: self._login_theme(True)),
                              "switch": ("Use SDDM instead…", self._switch_to_sddm)}[st["action"]]
                Button(note, self.pal, label, font=self.f_bold, height=56, width=260, command=cmd).pack(
                    anchor="w", pady=(0, 8))
        self.bg(_st.login_theme_check, show)

    def _login_theme(self, on):
        from . import startup as _st
        if self.preview:
            self.toast("Preview: login theme " + ("on" if on else "off"))
            return
        dm = (getattr(self, "_theme_state", None) or {}).get("dm") or "sddm"
        self._run_login_theme(_st.login_theme_script(on, dm=dm),
                              "Login screen: " + ("Tapdeck" if on else "as before") + " (after logout)")

    def _boot_picture(self, on):
        from . import bootsplash
        if self.preview:
            self.toast("Preview: boot picture " + ("on" if on else "off"))
            return
        sw = self._boot_row.switch
        sw.set_busy(True)

        def end(ok):
            if sw.winfo_exists():
                sw.set_busy(False)
                if not ok:
                    sw.set(not on)

        def done(rc, out):
            end(rc == 0)
            last = (out.strip().splitlines() or ["it did not work"])[-1]
            self.toast(("Boot picture on: you see it at the next start" if on else "Boot picture off") if rc == 0 else last[:160])
        self._root_work("change the boot picture", bootsplash.enable_script() if on else bootsplash.disable_script(),
                        done, on_cancel=lambda: end(False))

    def _switch_to_sddm(self):
        from . import startup as _st
        self.confirm("Use SDDM as login screen?",
                     "GDM is replaced by SDDM with Tapdeck's look from the next restart on (SDDM is installed when "
                     "it is missing). You still log in with user and password. GNOME's own screen lock works only "
                     "with GDM. Back again: sudo dpkg-reconfigure gdm3", "Use SDDM",
                     lambda: self._run_login_theme(_st.switch_to_sddm_script(), "SDDM is used after a restart"))

    def _run_login_theme(self, script, ok_text):
        sw = self._theme_row.switch
        sw.set_busy(True)

        def end():
            if sw.winfo_exists():
                sw.set_busy(False)
                self._check_login_theme()         # also puts the switch where the system really is

        def done(rc, out):
            end()
            last = (out.strip().splitlines() or ["it did not work"])[-1]
            self.toast(ok_text if rc == 0 else last[:160])
        self._root_work("change the login screen", script, done, on_cancel=end)

    def _autologin(self, on, then=None):
        st = getattr(self, "_autologin_state", None)
        if not st or not st["dm"]:
            return
        user = self.startup.current_user()
        try:
            script = self.startup.autologin_script(st["dm"], on, user, self.startup.current_session())
        except ValueError as exc:
            self.toast(str(exc))
            self._auto_row.switch.set(not on)
            return
        sw = self._auto_row.switch
        sw.set_busy(True)

        def done(rc, out):
            if sw.winfo_exists():
                sw.set_busy(False)
                if rc != 0:
                    sw.set(not on)
            self.toast((f"Automatic login {'on' if on else 'off'} for {user}") if rc == 0 else out.strip()[-100:])
            if then and rc == 0:
                then()
        self.as_root("change automatic login", script, done,
                     on_cancel=lambda: (sw.set_busy(False), sw.set(not on)))

    def _on_top(self, on):
        self.s.set("on_top", on)
        self.apply_on_top()
        self.toast("Tapdeck stays on top" if on else "Normal window behaviour")

    def _kiosk_all(self):
        """Start at login + stay on top. The login screen still asks for user and password."""
        if not self._autostart(True):
            return                             # it says why
        if self._login_row.winfo_exists():
            self._login_row.switch.set(True)
        self.s.set("on_top", True)
        if self._top_row.winfo_exists():
            self._top_row.switch.set(True)
        self.apply_on_top()
        self.toast("Done: after you log in, Tapdeck opens and stays on top")

    def _autostart(self, on):
        """Returns whether it worked."""
        if self.preview:
            MainPages.preview_autostart = on
            self.toast("Preview: autostart " + ("on" if on else "off"))
            return True
        from . import autostart
        ok, msg = autostart.set_enabled(on)
        self.toast(("Tapdeck starts at login" if on else "Autostart off") if ok else msg)
        row = getattr(self, "_login_row", None)      # (the setup wizard comes here without that page)
        if not ok and row is not None and row.winfo_exists():
            row.switch.set(self._autostart_on())
        return ok

    def _reload(self):
        self.reload_apps()
        self.toast(f"{len(self.apps)} apps loaded")
        self.refresh()

    def _set(self, key, value, rebuild=True):
        self.s.set(key, value)
        if key == "animations":
            anim.ENABLED = value
        if rebuild:
            page, kw = self.stack[-1]

            def change():
                tops = [a.canvas.canvasy(0) for a in self.areas(self.body)]
                self.build()
                self.go(page, push=False, direction=0, **kw)
                self._draw_status()
                self.scroll_to(tops)
            self.anew(change)

    def _set_launcher(self, kind):
        self.s.set("launcher", kind)

        def change():
            self.build()                         # (rounder shapes)
            self.go("home", reset=True, direction=0)          # (seen at once; Look & feel is one tap away)
            self._draw_status()
        self.anew(change)
        self.toast({"tiles": "Tapdeck's big tiles", "cards": "Swipe up: all apps · down: quick settings · hold an icon to move it",
                    "thumb": "Slide along the letters · up: all apps · down: quick settings", "glass": "Tap a folder · up: all apps · down: quick settings",
                    "dots": "Swipe up: all apps · down: quick settings · hold an icon to move it"}[kind])

    def page_sys_look(self):
        self.header("Look & feel")
        f = self.scroll().inner
        p = self.pal
        self._section(f, "Theme")
        Segmented(f, p, [(k, k.capitalize()) for k in THEMES], self.s["theme"], lambda v: self._set("theme", v),
                  font=self.f_bold).pack(fill="x")
        self._section(f, "Accent colour")
        theirs = LOOKS[self.s["launcher"]]["acc"] if self.s["launcher"] in LOOKS else None        # first the one that goes with the home page

        def pick(v):
            self.s.set("accent_own", v != "theme")
            self._set("accent", "yellow" if v == "theme" else v)
        Swatches(f, p, {**({"theme": theirs} if theirs else {}), **ACCENTS}, "theme" if theirs and not self.s.own_accent() else self.s["accent"], pick, size=52).pack(anchor="w")
        self._section(f, "Text size")
        Segmented(f, p, [("S", "Small"), ("M", "Medium"), ("L", "Large")], self.s["text_size"],
                  lambda v: self._set("text_size", v), font=self.f_bold).pack(fill="x")
        from .launchers import NAMES
        self._section(f, "Home page")
        Row(f, p, dict(NAMES)[self.s["launcher"] if self.launcher() else "tiles"], "five to choose from, in pictures", icon="home", font=self.f_bold,
            small=self.f_small, command=lambda: self.go("homes"), height=60, width=500).pack(fill="x")
        Row(f, p, "Wallpaper", "one of your pictures, or the theme's own" if self.launcher() else "for Cards, List, Folders and Dots", icon="image",
            font=self.f_bold, small=self.f_small, command=self.pick_wallpaper, height=60, width=500).pack(fill="x", pady=(6, 0))
        if not self.launcher():
            self._section(f, "Home tiles per row")
            Segmented(f, p, [(2, "2 · huge"), (3, "3 · big"), (4, "4 · more")], self.s["columns"],
                      lambda v: self._set("columns", v), font=self.f_bold).pack(fill="x")
        if self.phone and self.tall():
            self._section(f, "Navigation at the lower edge")
            Segmented(f, p, [("line", "Line"), ("buttons", "3 buttons"), ("bar", "Bar")], self.nav_style(),
                      lambda v: self._set("navigation", v), font=self.f_bold).pack(fill="x")
        self._section(f, "Full screen")
        Segmented(f, p, [("auto", "Auto"), ("on", "On"), ("off", "Window")], self.s["fullscreen"],
                  lambda v: (self.s.set("fullscreen", v), self.apply_on_top(), v == "off" and self.s["on_top"] and
                             self.toast("“Stay on top of everything” is on: always full screen")),
                  font=self.f_bold).pack(fill="x")
        SwitchRow(f, p, "Hide the mouse pointer in full screen", "", self.s["hide_cursor"],
                  lambda v: (self.s.set("hide_cursor", v), self._apply_cursor()), font=self.f_bold,
                  small=self.f_small).pack(fill="x", pady=(6, 0))
        def build_tiles(body):
            tk.Label(body, text="All A–Z and System always stay. To move a tile, hold it on the home screen.", bg=p["bg"],
                     fg=p["mut"], font=self.f_small, wraplength=self.wrap(580), justify="left", anchor="w").pack(fill="x", padx=4, pady=(4, 4))
            for name in self.home_tile_names():
                SwitchRow(body, p, name, "", name not in self.s["hidden_tiles"],
                          lambda v, n=name: self.s.set("hidden_tiles", [x for x in self.s["hidden_tiles"] if x != n] + ([] if v else [n])),
                          font=self.f_bold, small=self.f_small, height=54).pack(fill="x", pady=(0, 3))
        tk.Frame(f, bg=p["bg"], height=8).pack()
        if not self.launcher():
            Expander(f, p, "Home screen tiles", build_tiles, font=self.f_bold, small=self.f_small,
                     sub="show or hide each tile").pack(fill="x")
        if not self.ptos:                                      # (there is no other one on PocketTerm OS)
            osk_row = SwitchRow(f, p, "System on-screen keyboard", "the desktop's own keyboard (Tapdeck has its own)",
                                not self.s["osk_disabled"], lambda v: self.set_system_osk(v, switch=osk_row.switch),
                                font=self.f_bold, small=self.f_small)
            osk_row.pack(fill="x", pady=(10, 0))

            def osk_known(found):                # what is really on, whoever switched it
                if isinstance(found, list) and osk_row.winfo_exists() and not getattr(self, "_osk_busy", False):
                    osk_row.switch.set(bool(found), animate=False)
            if not self.preview:
                from . import osk
                self.bg(lambda: osk.found(self.s["osk_disabled"]), osk_known)
        if self.float_keys.available():
            SwitchRow(f, p, "Keyboard over other programs", "a small button at the right edge opens Tapdeck's keyboard there. " + (
                          "The house on it leads back here; off: the button itself is the house" if self.float_keys.house() else
                          "The house on it leads back here"),
                      self.float_keys.wanted(), lambda v: (self.s.set("float_keys", "on" if v else "off"),
                                                           self.float_keys.update()),
                      font=self.f_bold, small=self.f_small).pack(fill="x", pady=(10 if self.ptos else 4, 0))
        elif self.ptos:
            tk.Label(f, text="Tapdeck's keyboard over other programs needs the package libxtst6. The button at their right edge "
                             "only leads back here for now.", bg=p["bg"], fg=p["mut"], font=self.f_small,
                     wraplength=self.wrap(580), justify="left", anchor="w").pack(fill="x", padx=4, pady=(10, 0))
        self._section(f, "Tap sound")
        Segmented(f, p, [("off", "Off"), ("low", "Soft"), ("medium", "Medium"), ("high", "Loud")], self.s["tap_sound"],
                  lambda v: (self.s.set("tap_sound", v), v != "off" and __import__("tapdeck.sound", fromlist=["play"]).play(v)),
                  font=self.f_bold).pack(fill="x")
        SwitchRow(f, p, "Typing sounds", "as loud as the tap sound, silent when that is off",
                  self.s["key_sounds"], lambda v: self.s.set("key_sounds", v), font=self.f_bold,
                  small=self.f_small).pack(fill="x", pady=(4, 0))
        self._section(f, "Behaviour")
        for key, title, sub in (("animations", "Animations", "slides, switches, press feedback"),
                                ("show_status", "Status bar", "network, temperature, clock at the top"),
                                ("show_clock", "Clock", "time in the status bar")):
            SwitchRow(f, p, title, sub, self.s[key], lambda v, k=key: self.root.after(220, self._set, k, v),
                      font=self.f_bold, small=self.f_small).pack(fill="x", pady=(0, 4))
        def build_reset(body):
            Button(body, p, "Reset all settings", kind="danger", font=self.f_bold, height=56, width=400,
                   command=lambda: self.confirm("Reset all settings?", "Look, tiles, favourites and Tapdeck's switches go back "
                                               "to their defaults, and the desktop gets its keyboard back. These stay: rotation, "
                                               "fan, performance mode, start at login, login screen, boot picture, automatic "
                                               "login, your forms, scripts and saved commands.", "Reset", self._reset, danger=True)).pack(fill="x", pady=(4, 0))
            Button(body, p, "Run the setup wizard again", font=self.f_bold, height=56, width=400,
                   command=self.welcome).pack(fill="x", pady=(6, 0))
        tk.Frame(f, bg=p["bg"], height=6).pack()
        Expander(f, p, "Advanced", build_reset, font=self.f_bold, small=self.f_small,
                 sub="reset, setup wizard").pack(fill="x")
        tk.Frame(f, bg=p["bg"], height=12).pack()

    def _reset(self):
        self.s.reset()
        # what Tapdeck took from the desktop goes back too: the edge swipes (GNOME: apply_settings does it) ...
        self.s.set("kiosk", "on_top" if self.s["kiosk"] in ("on_top", "user") else "")
        if not self.preview:
            from . import startup as st
            self.bg(lambda: not st.on_gnome() and st.edge_block_status()["on"] and st.edge_block(False))
        if self.s["osk_disabled"]:             # ... and its keyboard
            self.set_system_osk(True)
        anim.ENABLED = self.s["animations"]
        self.apply_settings()                  # window, power button, screen saver … follow at once
        self.update_awake()
        self.build()
        self.go("home", reset=True, direction=0)
        self.toast("Settings reset")

    # ------------------------------------------------------------ welcome tour
    def welcome(self, i=0):
        """First start: the setup wizard (look, sounds, keyboard, startup)."""
        from . import wizard
        wizard.run(self, i)

    def page_sys_term(self):
        self.header("Terminal settings")
        f = self.scroll().inner
        p = self.pal
        self._section(f, "Apps open in")
        Segmented(f, p, [("tapdeck", "Tapdeck terminal"), ("desktop", "Desktop terminal")], self.s["apps_in"],
                  lambda v: self._set("apps_in", v, rebuild=False), font=self.f_bold).pack(fill="x")
        if not self.term_usable():
            tk.Label(f, text="A part of the Tapdeck terminal is missing: install Tapdeck again.", bg=p["bg"],
                     fg="#f2a200", font=self.f_small, anchor="w").pack(fill="x", padx=4, pady=(2, 0))
        SwitchRow(f, p, "Keep the screen on while an app runs", "e.g. during a long scan in a terminal tab",
                  self.s["awake_apps"], lambda v: (self.s.set("awake_apps", v), self.update_awake()),
                  font=self.f_bold, small=self.f_small).pack(fill="x", pady=(6, 0))
        SwitchRow(f, p, "Save each tab's output when it closes", "into Documents/terminal-logs (e.g. scan results)",
                  self.s["term_logs"], lambda v: self.s.set("term_logs", v),
                  font=self.f_bold, small=self.f_small).pack(fill="x", pady=(6, 0))
        SwitchRow(f, p, "Offer missing programs", "when an app says that it needs something that is not installed",
                  self.s["offer_missing"], self.set_offer_missing,
                  font=self.f_bold, small=self.f_small).pack(fill="x", pady=(6, 0))
        found = terminal.installed_terminals()
        current = terminal.pick_terminal(self.s["terminal"])
        self._section(f, f"Desktop terminal: {current or 'none found'}")
        head, rows = f.winfo_children()[-1], {}

        def choose(v):                           # (the page is not drawn again: it would jump back to its top)
            self._set("terminal", v, rebuild=False)
            head.configure(text=f"Desktop terminal: {terminal.pick_terminal(v) or 'none found'}")
            for k, r in rows.items():
                r.hot = k == v
                r.redraw()
        rows["auto"] = Row(f, p, "Automatic", "pick the terminal that fits this desktop", icon="refresh", font=self.f_bold,
                           small=self.f_small, hot=self.s["terminal"] == "auto", chevron=False,
                           command=lambda: choose("auto"), height=60, width=500)
        rows["auto"].pack(fill="x")
        for t in found:
            rows[t] = Row(f, p, t, "", icon="term", font=self.f_bold, small=self.f_small, hot=self.s["terminal"] == t,
                chevron=False, command=lambda t=t: choose(t), height=56, width=500)
            rows[t].pack(fill="x")
        self._section(f, "When an app ends (desktop terminal)")
        Segmented(f, p, [("auto", "Smart"), ("close", "Close"), ("wait", "Keep open")], self.s["hold"],
                  lambda v: self._set("hold", v, rebuild=False), font=self.f_bold).pack(fill="x")
        tk.Label(f, text="Smart closes the terminal when the app ends normally, and keeps it open when the app "
                         "failed or ended within 3 seconds, so you can read the message. Keep open waits for Enter.",
                 bg=p["bg"], fg=p["mut"], font=self.f_small, justify="left", wraplength=self.wrap(560), anchor="w").pack(fill="x", padx=4, pady=6)
        Button(f, p, "Test the chosen terminal", icon="term", font=self.f_bold, height=60,
               command=lambda: self.open_external("Terminal") if self.s["apps_in"] == "desktop" else self.open_terminal(),
               width=300).pack(fill="x", pady=(8, 12))

    def restore_rotation(self):
        from .pages_extra import restore_rotation
        restore_rotation(self)

    def update_running(self):
        """Something is being installed: a system update or repair, extras of an app, or single packages. Switching
        off now can leave a system that does not start."""
        from . import updater
        job, extras, single = self.update_job, getattr(self, "_missing_job", None), self.pkg_installs
        if self._system_work or job and job.state == "running" and job.kind in ("update", "repair") or \
                extras and extras.state == "running" or single and single.running:
            return True
        # started by a Tapdeck that was closed or restarted since
        return not self.preview and (updater.running() in ("update", "repair") or updater.installing())

    _system_work = 0         # root scripts at work that may install something, but end with Tapdeck

    def _root_work(self, reason, script, done, on_cancel=None, tell=""):
        """Like as_root(); while it runs, the power button and the restarts ask first. tell: said when it starts."""
        def ended(rc, out):
            self._system_work -= 1
            done(rc, out)

        def start():
            self._system_work += 1
            if tell:
                self.notify(tell, seconds=20)
            self.root_runner.run(script, on_done=ended)
        self.as_root(reason, None, None, then=start, on_cancel=on_cancel)

    def copy_note(self):
        """What a question before closing Tapdeck says first while files are being copied."""
        return "Files are still being copied; that stops now. " if getattr(self, "paste_busy", False) else ""

    def _unless_copying(self, title, label, act):
        """Close or restart Tapdeck: at once, or ask first while files are being copied."""
        if self.copy_note():
            self.confirm(title + "?", self.copy_note() + "The originals stay.", label, act, danger=True)
        else:
            act()

    def _confirm_power(self, title, what):
        text = "Unsaved work in other apps is lost."
        if self.update_running():
            text = "An install or update is still running. Switching off now can break the system: better wait " \
                   "until it is done. " + text
        self.confirm(title + "?", self.copy_note() + text, title,
                     self.shut_down if what == "poweroff" else lambda: self._power(what), danger=True)

    def shut_down(self):
        """You chose it. On a Pi 5, once: shall it cut the power from now on? It shuts down whatever the answer is,
        and without one."""
        def off():
            self._power("poweroff")

        def known(state):
            if state == "set":
                self.s.set("real_off_asked", True)
            if state != "ask" or self.overlay is not None or self.cover.open():
                off()
                return
            self.s.set("real_off_asked", True)
            answered = []

            def go(yes=False):
                if not answered and not getattr(self, "_closing", False):
                    answered.append(yes)
                    self._eeprom_poweroff(then=off) if yes else off()
            self.sheet("Really off from now on?",
                       "After Shut down a Pi 5 still uses a little power. Tapdeck can set it to cut the power, starting with "
                       "the next time. You then start it with the power button.\n"
                       f"Without an answer it just shuts down in {self.REAL_OFF_SECS} seconds.",
                       [("Yes, set it and shut down", "primary", lambda: go(True))], close_label="No, just shut down")
            ov = self.overlay
            ov.bind("<Destroy>", lambda e: e.widget is ov and self.call_soon(go), add="+")
            self.root.after(self.REAL_OFF_SECS * 1000, lambda: self.overlay is ov and self.close_overlay())
        if self.pi5 and not self.s["real_off_asked"] and not self.update_running():
            self.bg(self._real_off_state, known)
        else:
            off()

    REAL_OFF_SECS = 20

    def _real_off_state(self):
        """"set": it does that already | "ask": Tapdeck can set it | "no": not now (its package can't be fetched)"""
        import re
        import shutil
        from .privileged import run_user
        there = shutil.which("rpi-eeprom-config")
        if there and re.search(r"^POWER_OFF_ON_HALT=1\s*$", run_user([there], timeout=4)[1], re.M):
            return "set"
        return "ask" if there or self.online() else "no"

    def page_sys_power(self):
        self.header("Power")
        p = self.pal
        f = self.scroll().inner
        hold = ". Hold: by force" if self.ptos else ""
        rows = [
            ("refresh", "Reboot", f"restart the {self.device}{hold}", lambda: self._confirm_power("Reboot", "reboot")),
            ("power", "Shut down", f"turn the {self.device} off{hold}", lambda: self._confirm_power("Shut down", "poweroff")),
            ("moon", "Sleep", "screen off until you touch it or press the power button", self.sleep_now),
            ("lock", "Lock screen", "asks for your login password", self._lock),
            ("door", "Log out", "end this desktop session", lambda: self.confirm(
                "Log out?", self.copy_note() + "All apps in this session close." + (
                    " Something is still being installed, and that stops halfway: better wait." if self._system_work else
                    " The install or update goes on meanwhile: don't switch the device off." if self.update_running() else ""),
                "Log out", self._logout, danger=True)),
            ("key", "Forget sudo password", "Tapdeck keeps it in memory until you quit", self._forget_pw),
            ("refresh", "Restart Tapdeck", "reload the launcher",
             lambda: self._unless_copying("Restart Tapdeck", "Restart", self._restart)),
        ] + ([] if self.ptos else [              # (there Tapdeck is the desktop: nothing would be left)
            ("x", "Quit Tapdeck", "close the launcher", lambda: self._unless_copying("Quit Tapdeck", "Quit", self.shutdown))])
        for icon, title, sub, cmd in rows:
            hard = {"Reboot": "reboot", "Shut down": "poweroff"}.get(title) if self.ptos else None
            Row(f, p, title, sub, icon=icon, font=self.f_bold, small=self.f_small, command=cmd, height=66, width=500, chevron=False,
                on_long=(lambda w=hard: self.cover.ask_force(w)) if hard else None).pack(fill="x")

        from .powerbutton import CHOICES
        if self.phone:
            tk.Label(f, text="The power button: press it to switch the screen off and lock it, hold it to shut down, sleep "
                             "or reboot.", bg=p["bg"], fg=p["mut"], font=self.f_small, wraplength=self.wrap(580),
                     justify="left", anchor="w").pack(fill="x", padx=4, pady=(10, 4))
        else:
            self._section(f, "When the power button is pressed")
            Segmented(f, p, CHOICES, self.s["power_button"], self._set_power_button, font=self.f_small, height=50).pack(fill="x")

        def adv(body):
            SwitchRow(body, p, "Leave the power button to the desktop", "Tapdeck then does not notice it",
                      self.s["power_button"] == "system",
                      lambda v: (self._set_power_button("system" if v else "ask"), self.root.after(250, self.refresh)),
                      font=self.f_bold, small=self.f_small).pack(fill="x", pady=(0, 4))
            Row(body, p, "Set up the power button again", "if pressing it still shows the desktop's own window", icon="power",
                font=self.f_bold, small=self.f_small, height=62, width=500, chevron=False,
                command=self.setup_power_button).pack(fill="x", pady=(0, 4))
            if self.pi:
                Row(body, p, "Really power off (Pi 5)", "if 'Shut down' only sleeps and wakes up again", icon="power",
                    font=self.f_bold, small=self.f_small, height=62, width=500, chevron=False,
                    command=lambda: self.confirm(
                        "Really power off on shutdown?",
                        "Sets the Pi 5 firmware to cut power when it shuts down (POWER_OFF_ON_HALT=1) and not to wake "
                        "from GPIO (WAKE_ON_GPIO=0). Takes effect after the next reboot. Start it again with the power button.",
                        "Set it", self._eeprom_poweroff)).pack(fill="x")
        tk.Frame(f, bg=p["bg"], height=6).pack()
        Expander(f, p, "Advanced", adv, font=self.f_bold, small=self.f_small,
                 sub="power button" + (", Pi 5 power-off" if self.pi else "")).pack(fill="x")

    @staticmethod
    def _eeprom_script():
        from .missing import install_script
        return ("command -v rpi-eeprom-config >/dev/null || (\n" + install_script(["rpi-eeprom"]) + "\n) || exit 1\n"
                "t=$(mktemp); rpi-eeprom-config > \"$t\" && "
                "sed -i '/^POWER_OFF_ON_HALT=/d;/^WAKE_ON_GPIO=/d' \"$t\" && "
                "printf 'POWER_OFF_ON_HALT=1\\nWAKE_ON_GPIO=0\\n' >> \"$t\" && rpi-eeprom-config --apply \"$t\"")

    def _eeprom_poweroff(self, then=None):
        """then: what follows in any case, also when it could not be set or you gave no password (Shut down)."""
        if self.preview:
            self.toast("Preview: the firmware setting would be applied")
            if then:
                then()
            return

        def done(rc, out):
            if rc == 0:
                self.s.set("real_off_asked", True)
                self.toast("Set. It counts from the next start on." if then else "Set. It applies after the next reboot.")
            else:
                from .pages_pkgs import reason
                self.notify("The power setting could not be changed: " + reason(out)[:140], seconds=12)
            if then:
                self.root.after(800 if rc == 0 else 5000, then)     # (time to read why)
        if self.update_running():
            self.toast("Something else is being installed. Try again when it is finished.")
            if then:
                then()
            return
        self._root_work("change the Pi 5 power-off setting", self._eeprom_script(), done, on_cancel=then,
                        tell="The power setting is being changed" + (", then it shuts down." if then else "…"))

    def _set_power_button(self, what):
        before = self.s["power_button"]
        self.s.set("power_button", what)
        if what == "system":
            self.stop_power_button()
        elif before == "system" or getattr(self, "_power_btn", None) is None:
            self.s.set("power_asked", False)        # not set up yet: offer it again
            self.start_power_button()

    def _lock(self):
        if self.can_check_password():
            self.cover.lock_now()
            return
        self.bg(self.session.lock, lambda r: None if r[0] else self.toast("Lock failed: " + r[1][:80]))

    def _logout(self):
        self.bg(self.session.logout, lambda r: None if r[0] else self.toast("Log out failed: " + r[1][:80]))

    def take_screenshot(self):
        # let the panel/overlay disappear first so it isn't in the picture
        self.close_overlay()
        def done(r):
            if r[0]:
                self.toast("Saved " + r[1])
                return
            import re as _re
            m = _re.search(r"sudo apt install ([a-z0-9][a-z0-9+.-]*[a-z0-9+])", r[1])
            acts = []
            if m and not self.preview:
                pkg = m.group(1)
                from .missing import install_script
                from .pages_pkgs import reason
                acts.append((f"Install {pkg}", "primary", lambda: self.as_root(
                    f"install {pkg}", install_script([pkg]),
                    lambda rc, out: self.toast(f"{pkg} installed: try Screenshot again" if rc == 0 else reason(out)[:90]))))
            self.sheet("Screenshot failed", r[1], acts, close_label="Close")
        self.root.after(700, lambda: self.bg(self.session.screenshot, done))

    def _forget_pw(self):
        self.root_runner.forget()
        self.toast("Password forgotten")

    def _power(self, what, force=False):
        """force: right now. systemd ends everything hard and only saves the disks (sync, unmount)"""
        if self.preview:
            self.toast(f"Preview: the {self.device} would {what} now")
            return
        # systemctl goes through logind/polkit, which lets the user on the active local seat do
        # this; if polkit says no, ask for the sudo password and do it as root
        from .privileged import run_user

        def done(res):
            rc, out = res
            if rc != 0 and force:
                self.as_root(what, f"sync; systemctl {what} --force", lambda rc2, o: rc2 == 0 or self.toast(o.strip()[:100]))
            elif rc != 0:
                # -i: also when a running update asked to wait (Tapdeck warned about it before)
                self.as_root(what, f"systemctl {what} -i", lambda rc2, o: rc2 == 0 or self.toast(o.strip()[:100]))
        # (PocketTerm OS has a unit for the hard way, which the user in front of the phone may start)
        cmd = ["systemctl", "--no-ask-password", "start", f"ptos-force@{what}.service"] if force else ["systemctl", what]
        self.bg(lambda: run_user(cmd, timeout=15), done)

    def _restart(self):
        self.shutdown()
        args = [a for a in sys.argv[1:] if a.startswith("--")]    # only Tapdeck's own flags
        os.execv(sys.executable, [sys.executable, "-m", "tapdeck"] + args)

    def page_sys_about(self):
        from .app import APP_NAME, VERSION
        self.header("About")
        p = self.pal
        f = self.scroll().inner                 # (large text is longer than the page)
        text = (f"{APP_NAME} {VERSION}{'  (preview mode, sample data)' if self.preview else ''}\n\n"
                f"Touch launcher for the Waveshare PocketTerm35{' and for phones' if self.phone else ''}.\n"
                + ("" if self.phone else "If Tapdeck ever hangs: press Ctrl+Alt+R to restart it.\n") +
                "The app list comes from the desktop menu (.desktop files), so it shows what is installed.\n\n"
                + ("" if self.device == "PocketTerm" else f"Device: {self.device}\n") +
                f"Desktop: {os.environ.get('XDG_CURRENT_DESKTOP', 'unknown')}\n"
                f"Session: {os.environ.get('XDG_SESSION_TYPE', 'unknown')}\n"
                f"Terminal: {terminal.pick_terminal(self.s['terminal']) or 'none'}\n"
                f"Settings: {self.s.path}")
        row = tk.Frame(f, bg=p["bg"])
        row.pack(fill="x", pady=(4, 8))
        news = [x for x in self.ACTIONS if x[4] == "news"][0]
        Button(row, p, "What's new", icon="info", font=self.f_bold, height=56, width=200,
               command=lambda: self.run_action(news)).pack(side="left", expand=True, fill="x")
        Button(row, p, "Setup wizard", icon="star", font=self.f_bold, height=56, width=200,
               command=self.welcome).pack(side="left", expand=True, fill="x", padx=(8, 0))
        tk.Label(f, text=text, bg=p["bg"], fg=p["fg"], font=self.f_body, justify="left", anchor="nw",
                 wraplength=self.wrap(590)).pack(fill="x", padx=6, pady=(0, 10))

    def page_setup(self):
        from . import setupwrap
        setupwrap.page(self)
