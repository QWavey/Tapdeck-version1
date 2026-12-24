"""What the rest of Tapdeck uses of the command forms: opening them, starting runs, keeping results. Read at the
start; the pages and the parser behind it (pages_form.py, pages_run.py, cliform.py) only when they are needed."""
import os


class RunMixin:
    """Starting programs from forms, and what is kept of them."""

    # ---------------- where things are
    def _data_home(self):
        from . import runs
        return runs.data_home(self.files_backend.home())

    def results(self):
        if getattr(self, "_results", None) is None:
            from . import runs
            self._results = runs.Results(os.path.join(self._data_home(), "results"))
        return self._results

    def script_folders(self):
        from . import scripts
        return scripts.folders(self.files_backend.home(), self._data_home())

    def own_scripts(self):
        from . import scripts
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

    def script_ready(self, spec, go, again=None):
        """Can this script run? If not, asks what to do about it and returns False. again(): starts it once what it
        needs is installed."""
        from . import scripts
        gone = scripts.missing_programs(spec)
        path = spec["script"]

        def allow():
            try:
                scripts.allow(path)
            except OSError as exc:
                self.toast(f"That did not work: {exc.strerror or exc}")
                return
            spec["runnable"] = True
            if self.script_ready(spec, go, again):       # (it may lack a program as well)
                go()
        if not spec["runnable"]:
            self.confirm("Allow it to run?", f"{os.path.basename(path)} is not marked as a program yet. Only allow scripts you know.",
                         "Allow and run", allow)
        elif gone and again and self.s["offer_missing"]:
            self.sheet("Something is missing", f"This script needs {', '.join(gone)}, which is not on this device.",
                       [("Install what is missing", "primary", lambda: self.offer_programs(gone, again, f"Start {spec['name']}")),
                        ("Run anyway", "normal", go)])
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
        from . import runs, scripts
        from .pages_run import KEEP_RUNS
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
            from .pages_run import RunPage
            self.current_page = RunPage(self, run)

    def stop_run(self, run):
        if run.state != "running":
            return
        from .pages_run import STOP_MS, RunPage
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
        from . import runs
        from .pages_run import RunPage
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
        from .pages_run import RunPage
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
                from . import runs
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
        if req["kind"] == "show":                # (no question. PocketTerm OS sends a new screenshot this way when it is tapped)
            answer({"ok": True} if self.show_file(req["text"]) else None)
            return
        sess = next((s for s in self.sessions if s.alive and getattr(s, "pid", None) in pids), None)
        if sess is None:
            answer(None)
            return
        self.asker.ask(req, next((r for r in self.runs if r.sess is sess), None), answer)

    def show_file(self, path):
        """A file in the viewer, over the app that is in front. Never past the lock page."""
        if self.cover.open() or not os.path.isabs(path) or not os.path.isfile(path):
            return False
        self.come_front()
        self.root.focus_force()
        self.go("viewer", path=path)
        return True


class FormMixin(RunMixin):
    """What the rest of Tapdeck uses: pages "form" and "forms", and open_form()."""

    def page_form(self, tool, sub=(), saved=None, plain=False):
        st = self.form_state.get((tool, tuple(sub), saved, plain)) or {}
        if (st.get("mode") or self.form_mode(tool)) == "all":
            from .pages_form import FormPage
            self.current_page = FormPage(self, tool, sub, saved, plain)
        else:
            from .pages_guide import GuidePage
            self.current_page = GuidePage(self, tool, sub, saved, plain)

    def page_forms(self):
        from .pages_form import FormsPage
        self.current_page = FormsPage(self)

    def page_formlist(self, view):
        from .pages_formlists import FormListPage
        self.current_page = FormListPage(self, view)

    def form_mode(self, tool):
        """How the form of this program opens: "guided", or "all" when you switched to all options."""
        return self.s["form_mode"].get(tool, "guided")

    def open_form(self, tool, sub=(), saved=None, plain=False, given=None):
        """Opens a form afresh: with the saved values, or those used last time. given: {"values", "root",
        "cwd"} from an earlier run instead."""
        key = (tool, tuple(sub), saved, plain)
        self.form_state.pop(key, None)
        if given is not None:
            self.form_state[key] = {"info": None, "values": dict(given.get("values") or {}), "root": bool(given.get("root")),
                                    "cwd": given.get("cwd") or "", "open": False, "scroll": 0.0, "again": given.get("again")}
        self.go("form", tool=tool, sub=tuple(sub), saved=saved, plain=plain)

    def open_last(self, v):
        self.open_form(v["tool"], v.get("sub") or [], plain=bool(v.get("plain")))

    def form_line(self, x):
        """What a saved form is made for, in one line."""
        if self.is_script(x["tool"]):
            return os.path.basename(x["tool"])
        return " ".join([x["tool"]] + list(x.get("sub") or []))

    def form_menu(self, x, then):
        self.sheet(x["name"], x["tool"], [
            ("Open", "primary", lambda: self.open_form(x["tool"], x.get("sub") or [], saved=x["name"])),
            ("Delete", "danger", lambda: (self.forget_form(x["name"]), then()))])

    def forget_form(self, name):
        self.s.set("forms", [f for f in self.s["forms"] if f.get("name") != name])
        self.toast(f"{name} deleted")
