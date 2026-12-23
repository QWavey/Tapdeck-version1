"""The run screen of command forms: what the program prints, under a bar that always says in what state it
is (gold = running, green = done, red = failed, grey = stopped). It is the terminal page with other bars, so
a program that asks something can be answered as usual. Also here: starting runs and keeping their results."""
import os
import time
import tkinter as tk

from . import runs, scripts
from .pages_term import CHROME, TerminalPage
from .settings import text_on
from .ui import Button, Pressable, draw_icon, round_rect

COLOUR = {"running": "#f2c200", "done": "#2fbf71", "failed": "#d0433f", "stopped": "#5b5f66"}
STOP_MS = 2500                     # Ctrl+C first, so that the program can clean up; then it is ended
KEEP_RUNS = 8                      # finished ones whose screen stays in memory


class BarButton(Pressable):
    """A dark button on the coloured bar."""

    def __init__(self, master, app, icon, text, command, colour, width):
        self.app, self.icon, self.text = app, icon, text
        super().__init__(master, command=command, width=width, height=50, bg=colour)

    def draw(self, pressed):
        w, h = self.winfo_width(), self.winfo_height()
        round_rect(self, 0, 0, w, h, 14, fill="#3a3d42" if pressed else "#17181b", outline="")
        if self.icon == "stop":
            self.create_rectangle(18, h / 2 - 9, 36, h / 2 + 9, fill="#ff6b6b", outline="")
        else:
            draw_icon(self, self.icon, (w - 28) / 2 if not self.text else 14, (h - 28) / 2, 28, "#ebe8e2")
        if self.text:
            self.create_text((w + 32) / 2, h / 2, text=self.text, fill="#ffffff", font=self.app.f_key)


class RunPage(TerminalPage):
    sets_size = False

    def __init__(self, app, run):
        self.run = run
        self.over = run.state != "running"       # then the keys are for the buttons, not for the program
        self.foot = self.asking = None
        super().__init__(app)
        if self.over:
            self.ended()
        self._tick()

    def session(self):
        return self.run.sess

    # ---------------- bars
    def _keyrow(self):
        """Esc, Tab, arrows …: together with the keyboard, most programs only want to be watched."""
        super()._keyrow()
        self.row.pack_forget()

    def _toggle_kb(self):
        self.kb_on = not self.kb_on
        for w in (self.row, self.kb):
            w.pack(fill="x") if self.kb_on else w.pack_forget()
        self._grab_keys()

    def _tabs(self):
        """The state bar. Built once for each state; every second only its text changes."""
        if not self.top.winfo_exists():
            return
        self._alive = [s.alive for s in self.app.sessions]
        app, run = self.app, self.run
        for w in self.top.winfo_children():
            w.destroy()
        col = COLOUR[run.state]
        fg = text_on(col)
        bar = tk.Frame(self.top, bg=col)
        bar.pack(fill="x")
        if run.state == "running":
            b = BarButton(bar, app, "stop", "Stop", self.ask_stop, col, 124)
            b.pack(side="right", padx=(6, 8), pady=5)
            BarButton(bar, app, "kbd", "", self._toggle_kb, col, 60).pack(side="right", pady=5)
        from .pages_form import _font
        tall = _font(app.f_title).metrics("linespace") + _font(app.f_small).metrics("linespace")
        text = tk.Frame(bar, bg=col, height=max(60, tall + 8))
        text.pack(side="left", fill="both", expand=True, padx=(14, 0))
        text.pack_propagate(False)
        self.head = tk.Label(text, bg=col, fg=fg, font=app.f_title, anchor="w", pady=0, bd=0)
        self.head.pack(fill="x", pady=(3, 0))
        self.below = tk.Label(text, bg=col, fg=fg, font=app.f_small, anchor="w", pady=0, bd=0)
        self.below.pack(fill="x")
        self._say()

    def _say(self):
        from .pages_form import cut
        run = self.run
        self.head.configure(text=run.headline())
        note = "asks for your password: type it, then Enter" if run.state == "running" and self._password_wanted() else run.note
        room = self.app.wrap(420 if run.state == "running" else 600)
        self.below.configure(text=cut(f"{run.title}  ·  {note}" if note else run.title, self.app.f_small, room))

    def _password_wanted(self):
        s = self.run.sess
        with s.lock:
            line = s.screen.buffer[s.screen.cursor.y]
            text = "".join(line[x].data for x in range(min(s.screen.cursor.x, s.screen.columns)))
        return runs.asks_password(text + " ")

    def _tick(self):
        if self.app._page_token is not self.token or not self.canvas.winfo_exists() or self.run.state != "running":
            return
        if not self.app.is_away():
            self._say()
        self.app.root.after(1000, self._tick)

    # ---------------- stopping
    def ask_stop(self):
        run = self.run
        if run.stopping:
            return
        self.app.confirm(f"Stop {run.title}?", "The program is ended. What it printed so far stays.", "Stop",
                         lambda: self.app.stop_run(run), danger=True)
        self.asking = self.app.overlay

    # ---------------- after the end
    def ended(self):
        """The program ended: the bar takes its colour, and the buttons come."""
        app, p, run = self.app, self.app.pal, self.run
        self.over, self.kb_on = True, False
        if self.asking is not None and app.overlay is self.asking:
            app.close_overlay()                  # "Stop?" has no meaning any more
        self.row.pack_forget()
        self.kb.pack_forget()
        self._tabs()
        if self.foot is not None:
            self.foot.destroy()
        self.foot = tk.Frame(self.bottom, bg=CHROME)
        self.foot.pack(fill="x")
        first = []
        if run.offer or run.hint:
            text, help_ = run.hint[1] if run.hint else "", None
            if run.offer:
                text, help_ = run.offer[0], ("Install", lambda: app.go("missing", req=run.offer[1]))
            elif run.hint[0] == "root":
                help_ = "Run as root", lambda: app.run_again(run, root=True)
            line = tk.Frame(self.foot, bg=CHROME)
            line.pack(fill="x", padx=10, pady=(8, 0))
            if help_:
                b = Button(line, p, help_[0], kind="primary", font=app.f_bold, height=52, width=170, bg=CHROME, command=help_[1])
                b.pack(side="right")
                first.append(b)
            tk.Label(line, text=text, bg=CHROME, fg="#ebe8e2", font=app.f_bold, anchor="w", justify="left",
                     wraplength=app.wrap(430 if help_ else 610)).pack(side="left", fill="x")
        line = tk.Frame(self.foot, bg=CHROME)
        line.pack(fill="x", padx=8, pady=8)
        for i, (text, fn) in enumerate((("Run again", lambda: app.run_again(run)), ("Change", lambda: app.run_change(run)),
                                        ("Save output", self._save))):
            b = Button(line, p, text, kind="normal" if i or first else "primary", font=app.f_bold, height=60, width=190, bg=CHROME, command=fn)
            b.pack(side="left", expand=True, fill="x", padx=3)
            first.append(b)
        for b in first:                          # a tap meant for the program must not start it again
            b.armed_at = time.monotonic() + 0.6
        s = self.session()
        s.dirty = True
        try:
            if app.overlay is None and not app.cover.open():     # (else you may be typing in what lies on top)
                app.root.focus_set()
        except tk.TclError:
            pass

    def _ended_bar(self, s):
        pass                                     # the bar and the buttons say it

    def _ended_tap(self, e):
        pass

    # ---------------- keys
    def _send(self, data):
        """Never a restart: an Enter for a program that has just ended must not run it again."""
        if self.run.sess.alive:
            self.run.sess.write(data)
            self._wake()

    def _key(self, e):
        return None if self.over else super()._key(e)    # (None: the window's own keys: arrows, Enter, Back)

    def _grab_keys(self):
        if not self.over:
            super()._grab_keys()

    def handle_key(self, e):
        """Only asked once the program has ended: page through what it printed."""
        s = self.session()
        if e.keysym in ("Prior", "Next") and s is not None:
            s.scroll(-1 if e.keysym == "Prior" else 1)
            return True
        return False


class RunMixin:
    """Starting programs from forms, and what is kept of them."""

    # ---------------- where things are
    def _data_home(self):
        return runs.data_home(self.files_backend.home())

    def results(self):
        if getattr(self, "_results", None) is None:
            self._results = runs.Results(os.path.join(self._data_home(), "results"))
        return self._results

    def script_folders(self):
        return scripts.folders(self.files_backend.home(), self._data_home())

    def own_scripts(self):
        return scripts.scan(self.script_folders())

    def is_script(self, tool):
        return os.path.isabs(tool) and os.path.dirname(tool) in self.script_folders()

    def favourite_scripts(self):
        favs = self.s["form_favs"]
        return [x for x in self.own_scripts() if x["path"] in favs] if favs else []

    def favourite_forms(self, parent):
        """Saved forms and starred scripts, on the Favourites page."""
        from .pages_formlists import favourite_rows
        if self.s["forms"] or self.favourite_scripts():
            self._section(parent, "Command forms")
            favourite_rows(self, parent, self.refresh)

    def script_ready(self, spec, go):
        """Can this script run? If not, asks what to do about it and returns False."""
        gone = scripts.missing_programs(spec)
        path = spec["script"]

        def allow():
            try:
                scripts.allow(path)
            except OSError as exc:
                self.toast(f"That did not work: {exc.strerror or exc}")
                return
            spec["runnable"] = True
            go()
        if not spec["runnable"]:
            self.confirm("Allow it to run?", f"{os.path.basename(path)} is not marked as a program yet. Only allow scripts you know.",
                         "Allow and run", allow)
        elif gone:
            self.confirm("Something is missing", f"This script needs {', '.join(gone)}, which is not on this device.", "Run anyway", go)
        else:
            return True
        return False

    # ---------------- running
    def runs_going(self):
        return [r for r in self.runs if r.state == "running"]

    def form_start(self, req, replace=False):
        """Run a request (see runs.py) and show its run screen. replace: instead of the one that is open."""
        run = runs.Run(req)
        cmd = runs.command_line(req["tool"], req["spec"], req["values"], req["root"], req["cwd"], hide=False, sub=req["sub"])
        env = scripts.secret_env(req["spec"], req["values"])
        kw = {"env": env} if env else {}
        sess = self.term_new(run.title, cmd, show=False, on_done=lambda s: self.run_ended(run), **kw)
        if sess is None:
            return                               # no terminal here: it opened in the desktop's (or said why not)
        run.sess = sess
        # for the terminal page: Restart, Root, and saving what was printed
        sess.restart = lambda: self.run_again(run)
        sess.as_root = lambda: self.run_again(run, root=True)
        sess.clean = lambda text: runs.redact(text, runs.secrets(req["spec"], req["values"]))
        self.runs.append(run)
        old = [r for r in self.runs if r.state != "running"]
        for r in old[:-KEEP_RUNS]:
            self.runs.remove(r)
        self._draw_status()
        if self.preview:
            from .preview import play_run
            play_run(self, sess)
        if replace and self.stack and self.stack[-1][0] == "run":
            self.stack[-1] = ("run", {"n": run.id})
            self.go("run", push=False, direction=0, n=run.id)
        else:
            self.go("run", n=run.id)

    def page_run(self, n):
        run = next((r for r in self.runs if r.id == n), None)
        if run is None:                          # too long ago: its output is among the results
            self.page_formlist("results")
        else:
            self.current_page = RunPage(self, run)

    def stop_run(self, run):
        if run.state != "running":
            return
        run.stopping = True
        run.sess.write(b"\x03")

        def now():
            if run.sess.alive:
                run.sess.kill()
        self.root.after(STOP_MS, now)
        page = getattr(self, "current_page", None)
        if isinstance(page, RunPage) and page.run is run:
            page._say()

    def run_ended(self, run):
        if run.state != "running":
            return
        text, cut = runs.output(run.sess)
        killed = run.stopping
        by_hand = getattr(run.sess, "killed", False) or getattr(run.sess, "closed", False)
        run.finish(None if by_hand else run.sess.exit_code, text)
        if killed:
            runs.end_group(getattr(run.sess, "pid", None))
        self._draw_status()
        results = self.results()

        def keep():
            try:
                run.result = results.add(run, text, cut)
            except OSError as exc:
                self.call_soon(self.toast, f"The output could not be kept: {exc.strerror or exc}")
        self.bg(keep)
        page = getattr(self, "current_page", None)
        seen = isinstance(page, RunPage) and page.run is run
        if run.state != "stopped":
            self.click_sound("done" if run.state == "done" else "fail")
        if seen:
            page.ended()
        elif run.state != "stopped":
            self.notify(f"{run.title} finished" if run.state == "done" else f"{run.title} failed", "Show",
                        lambda: self.go("run", n=run.id), seconds=9)
        if type(page).__name__ == "FormsPage" and not page.var.get():
            page.render()                        # its list of running programs

    def run_offer(self, sess, req, text):
        """Missing programs were found in what a run printed. True when its run screen is open and shows the offer."""
        page = getattr(self, "current_page", None)
        if not isinstance(page, RunPage) or page.run.sess is not sess or not page.over:
            return False
        page.run.offer = (text, req)
        page.ended()
        return True

    def stop_runs(self):
        """Tapdeck closes, and its terminals with it: keep what the running ones have printed."""
        for run in self.runs_going():
            try:
                run.stopping = True
                text, cut = runs.output(run.sess)
                run.finish(None, text)
                self.results().add(run, text, cut)
            except Exception:
                pass                             # nothing may stop Tapdeck from closing
        server = getattr(self, "_ui_server", None)
        if server is not None:
            server.stop()

    def run_again(self, run, root=False):
        req = dict(run.req, root=run.req["root"] or root)
        self.form_start(req, replace=True)

    def run_change(self, run):
        """Back to the form this came from, with its answers."""
        req = run.req
        form = ("form", {"tool": req["tool"], "sub": tuple(req["sub"]), "saved": req["saved"], "plain": req["plain"]})
        if self.stack and self.stack[-1][0] == "run":
            self.stack.pop()
        if self.stack and self.stack[-1] == form:
            st = self.form_state.get((req["tool"], tuple(req["sub"]), req["saved"], req["plain"]))
            if st:                               # (it may show another run's values by now)
                st.update(values=dict(req["values"]), root=req["root"], cwd=req["cwd"])
            self.go("form", push=False, direction=-1, **form[1])
        else:
            self.open_form(**form[1], given=req)

    def result_again(self, item):
        """Run a kept result once more. Without the password it had, the form asks for that first."""
        self.open_form(item["tool"], item["sub"], saved=item.get("saved"), plain=item.get("plain", False),
                       given=dict(item, again=not item.get("secret")))
        if item.get("secret"):
            self.toast("Passwords are never kept: type it again")

    # ---------------- questions from scripts (tapdeck-ui)
    def start_ui_server(self):
        from .uiserver import Asker, Server
        self.asker = Asker(self)
        if self.preview or os.name != "posix":
            return
        own = os.path.expanduser("~/.local/bin")         # where install.sh puts tapdeck-ui
        if own not in os.environ.get("PATH", "").split(os.pathsep):
            os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + own
        self._ui_server = Server(lambda req, pids, answer: self.call_soon(self.ui_asked, req, pids, answer),
                                 lambda req: self.call_soon(self.asker.gone, req))
        self._ui_server.start()

    def ui_asked(self, req, pids, answer):
        """Only programs in Tapdeck's own terminals may ask; for others tapdeck-ui asks in their terminal."""
        sess = next((s for s in self.sessions if s.alive and getattr(s, "pid", None) in pids), None)
        if sess is None:
            answer(None)
            return
        self.asker.ask(req, next((r for r in self.runs if r.sess is sess), None), answer)
