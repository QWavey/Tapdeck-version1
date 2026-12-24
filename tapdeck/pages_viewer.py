"""Look at a file inside Tapdeck, without another app: text (scrollable), pictures (fitted to the
screen) and audio/video (played by mpv inside Tapdeck's window when mpv is installed)."""
import codecs
import os
import shutil
import stat
import subprocess
import threading
import tkinter as tk

from . import files
from .monitor import human_bytes
from .pages_files import held_backspace
from .pages_form import cut
from .ui import Button, Spinner

TEXT_LIMIT = 256 * 1024          # show at most this much of a big log file
NEVER_TEXT = {".xz", ".gz", ".zip", ".7z", ".bz2", ".zst", ".tar", ".img", ".iso", ".deb", ".bin", ".so", ".dtbo",
              ".pdf", ".pcap", ".pcapng", ".cap"}
PIL_EXT = {".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
# the package lists on the device are tried first; on Kali a list some days old can name files that are gone
LONG = 1500                      # characters of one row in the window
MAX_HITS = 2000                  # the search marks at most this many places: typing stays fast
NOT_IN_TEXT = bytes(b for b in range(256) if b < 9 or 13 < b < 32 and b != 27 or 127 <= b < 160)


def is_text(path, probe=4096):
    """Text file? (no NUL bytes and decodes as UTF-8 or Latin-1 at the start)."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(probe)
    except OSError:
        return False
    if head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return True                              # from Windows
    if b"\0" in head:
        return False
    try:
        head.decode("utf-8")
        return True
    except UnicodeDecodeError as exc:
        return exc.start > len(head) - 4 or not _has_controls(head) or _windows(head) is not None    # cut off at the end, or Latin-1


def _has_controls(data):
    """Bytes that no text has (in Latin-1): then it is a program, a key, ..."""
    return len(data.translate(None, NOT_IN_TEXT)) < len(data)


def _special(path):
    """A pipe or device: reading it can wait forever and freeze the window."""
    try:
        return not stat.S_ISREG(os.stat(path).st_mode)
    except OSError:
        return False


def read_text(path, limit=TEXT_LIMIT):
    """(text, truncated) of a text file; decoding errors are replaced, never fatal."""
    with open(path, "rb") as fh:
        data = fh.read(limit + 1)
    cut = len(data) > limit
    return _decode(data[:limit], cut), cut


def _windows(data):
    """Text as older Windows programs save it: Latin-1 with quotes, dashes and € in the place of control characters. None: it is not that"""
    if len(data.translate(None, bytes(b for b in NOT_IN_TEXT if b < 128))) < len(data):
        return None
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError:
        return None


def _decode(data, cut):
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", "replace").replace("\r\n", "\n")
    try:                                         # (cut: half a character at the end is no error)
        return codecs.getincrementaldecoder("utf-8")().decode(data, not cut)
    except UnicodeDecodeError:
        pass
    # Latin-1 only when nothing in it is UTF-8: a log with one broken byte keeps its umlauts
    if data.decode("utf-8", "ignore").isascii():
        text = data.decode("latin-1") if not _has_controls(data) else _windows(data)
        if text is not None:
            return text
    return data.decode("utf-8", "replace")


def viewable(entry):
    """"text" | "image" | "media" | None: what the viewer can show for a file entry."""
    k = files.kind(entry)
    if k != "folder" and _special(entry.get("path") or ""):
        return None
    if k in ("text", "image", "media"):
        return k
    ext = os.path.splitext(entry["name"])[1].lower()
    if k == "file" and ext not in NEVER_TEXT and entry.get("size", 0) < 4 * 1024 * 1024 and is_text(entry["path"]):
        return "text"                             # config files without an extension, logs, ...
    return None


class ViewerPage:
    def __init__(self, app, path):
        self.app, self.path = app, path
        self.proc = self.wheel = None
        self.gone = self.loading = False
        p = app.pal
        name = os.path.basename(path)
        app.header(cut(name, app.f_title, app.wrap(600)))        # as much of it as fits, a phone is narrow
        bar = tk.Frame(app.body, bg=p["bg"], height=50)      # its buttons come later: a picture is fitted before that
        bar.pack(fill="x", side="bottom", padx=10, pady=(0, 8))      # first, so the content can't push it off
        self.box = tk.Frame(app.body, bg=p["bg"])
        self.box.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        entry = {"name": name, "path": path, "dir": False, "size": _size(path)}
        kind = viewable(entry)
        if kind == "text":
            self._text(bar)
        elif kind == "image":
            self._image()
            self._siblings(bar)
        elif kind == "media":
            self._media(bar)
        else:
            self._message("Tapdeck can't show this kind of file.")
        Button(bar, p, "Open with app", icon="chev", font=app.f_small, height=50, width=180,
               command=self._open_app).pack(side="right")
        body = app.body                          # this page's frame (app.body points to the next page later)

        def left(e):
            if e.widget is body:
                self.gone = True
                self.stop()
        body.bind("<Destroy>", left, add="+")

    # ---------------- text
    def _text(self, bar):
        app, p = self.app, self.app.pal
        try:
            text, cut = read_text(self.path)
        except OSError as exc:
            self._message(f"Can't read it: {exc.strerror or exc}")
            return
        from .pages_term import TerminalPage
        mono = TerminalPage._mono()
        t = tk.Text(self.box, bg=p["tile"], fg=p["fg"], font=(mono, -app.s["viewer_font"]), relief="flat",
                    wrap="word", padx=10, pady=8, highlightthickness=0, insertwidth=0, cursor="")
        shown, self.joints = [], set()           # a very long line (one-line JSON) in pieces: Tk takes seconds for each step with it
        for line in text.split("\n"):
            while len(line) > LONG:
                shown.append(line[:LONG])
                self.joints.add(len(shown))      # (this row goes on in the next one)
                line = line[LONG:]
            shown.append(line)
        t.insert("1.0", "\n".join(shown) + ("\n\n… (only the first 256 KB are shown)" if cut else ""))
        t.configure(state="disabled")
        t.pack(fill="both", expand=True)
        self.text = t
        t.configure(selectbackground=p["acc"], selectforeground=p["on_acc"], inactiveselectbackground=p["acc"],
                    exportselection=False)
        # Drag = scroll. Hold (~0.45 s) then drag = mark text; a Copy button appears while text is marked.
        st = {"y": None, "y0": None, "sel": False, "job": None, "anchor": None}
        copy_btn = Button(bar, p, "Copy", icon="doc", kind="primary", font=app.f_small, height=50, width=120,
                          command=lambda: self._copy())
        self._copy_btn = copy_btn

        def show_copy():
            has = bool(t.tag_ranges("sel"))
            if has and not copy_btn.winfo_ismapped():
                copy_btn.pack(side="left", padx=(0, 8), before=bar.pack_slaves()[0])     # (first in line: narrow phones)
            elif not has and copy_btn.winfo_ismapped():
                copy_btn.pack_forget()

        def start_select():
            st["job"], st["sel"] = None, True
            t.tag_remove("sel", "1.0", "end")
            t.tag_add("sel", f"{st['anchor']} wordstart", f"{st['anchor']} wordend")   # the word under the finger
            st["word"] = (t.index(f"{st['anchor']} wordstart"), t.index(f"{st['anchor']} wordend"))
            app.click_sound("nav") if hasattr(app, "click_sound") else None
            show_copy()

        def down(e):
            st["y"] = st["y0"] = e.y
            st["anchor"] = t.index(f"@{e.x},{e.y}")
            st["job"] = app.root.after(450, start_select)
            return "break"

        def move(e):
            if st["sel"]:
                here = t.index(f"@{e.x},{e.y}")
                key = lambda i: tuple(int(x) for x in i.split("."))
                pts = sorted([st["word"][0], st["word"][1], here, t.index(f"{here} +1c")], key=key)
                t.tag_remove("sel", "1.0", "end")
                t.tag_add("sel", pts[0], pts[-1])          # grows from the held word, never cuts it
                show_copy()
            elif st["y"] is not None:
                if abs(e.y - st["y0"]) > 16 and st["job"]:
                    app.root.after_cancel(st["job"])          # it's a scroll, not a hold
                    st["job"] = None
                t.yview_scroll(st["y"] - e.y, "pixels")       # the text stays under the finger
                st["y"] = e.y
            return "break"

        def up(e):
            try:
                t.tk.call("tk::CancelRepeat")             # stop Tk's own drag-to-scroll timer
            except tk.TclError:
                pass
            if st["job"]:
                app.root.after_cancel(st["job"])
                st["job"] = None
                if abs(e.y - (st["y0"] or e.y)) <= 16 and not st["sel"]:
                    t.tag_remove("sel", "1.0", "end")         # a plain tap clears the marking
                    show_copy()
            st["y"], st["sel"] = None, False
            return "break"
        t.bind("<ButtonPress-1>", down)
        t.bind("<B1-Motion>", move)
        t.bind("<ButtonRelease-1>", up)
        t.bind("<Double-Button-1>", lambda e: "break")
        t.bind("<B1-Leave>", lambda e: "break")           # no auto-scroll when the finger slides off
        t.bind("<B1-Enter>", lambda e: "break")
        t.bind("<Triple-Button-1>", lambda e: "break")
        lines = text.count("\n") + 1
        tk.Label(bar, text=f"{lines} lines · {human_bytes(_size(self.path))}", bg=p["bg"], fg=p["mut"],
                 font=app.f_small).pack(side="left")
        self._mono = mono
        self.find_btn = Button(bar, p, "", icon="search", font=app.f_small, height=50, width=56, command=self.ask_find)
        self.find_btn.pack(side="right", padx=(0, 6))
        for label, d in (("A+", 2), ("A−", -2)):
            Button(bar, p, label, font=app.f_small, height=50, width=56,
                   command=lambda d=d: self._size(d)).pack(side="right", padx=(0, 6))

    def handle_key(self, e):
        """Typing searches the text: matches are marked, Enter jumps to the next one, Esc clears."""
        t = getattr(self, "text", None)
        if t is None:
            return False
        q = getattr(self, "query", "")
        go = {"Up": (-3, "units"), "Down": (3, "units"), "Prior": (-1, "pages"), "Next": (1, "pages"), "Home": 0, "End": 1}.get(e.keysym)
        if go is not None and not self.app.keynav._valid():      # (Tab marks the buttons; then the arrows are for those)
            t.yview_moveto(go) if isinstance(go, int) else t.yview_scroll(*go)
            return True
        if e.keysym == "BackSpace":
            if held_backspace(self, e, bool(q)) and not q:
                return True
            if not q:
                return False                       # no search: Backspace is the normal Back
            q = q[:-1]
        elif e.keysym == "Escape" and q:
            q = ""
        elif e.keysym in ("Return", "KP_Enter") and q:
            self._next_match()
            return True
        elif e.char and len(e.char) == 1 and e.char.isprintable() and not (e.state & 0x4) and (q or e.char != " "):
            q += e.char
        else:
            return False
        self.query = q
        self._mark_matches()
        return True

    def ask_find(self):
        """The magnifier: the same without a real keyboard. While something is marked it ends the search."""
        if getattr(self, "query", ""):
            self.query = ""
            self._mark_matches()
            return

        def find(text, dialog):
            dialog.close()
            self.query = text.strip()
            self._mark_matches()
        self.app.ask_text("Find in this text", "A word or a part of it", find, ok_label="Find")

    def _mark_matches(self):
        t, q, p = self.text, self.query, self.app.pal
        self.find_btn.kind = "primary" if q else "normal"
        self.find_btn.redraw()
        t.tag_remove("hit", "1.0", "end")
        t.tag_configure("hit", background=p["acc"], foreground=p["on_acc"])
        self.hits = []
        if q:                                    # (all in two calls: one letter can be there thousands of times)
            self.hits = [str(i) for i in t.tk.splitlist(t.tk.call(t, "search", "-all", "-nocase", "--", q, "1.0", "end"))][:MAX_HITS]
            if self.hits:
                t.tag_add("hit", *(x for pos in self.hits for x in (pos, f"{pos}+{len(q)}c")))
        self.hit_i = -1
        lab = getattr(self, "find_lbl", None)
        if lab is None:
            lab = self.find_lbl = tk.Label(self.box, bg=p["bg"], fg=p["ink"], font=self.app.f_small, anchor="w")
            lab.bind("<ButtonRelease-1>", lambda e: self._next_match())
        if q:
            n = f"{len(self.hits)}{'+' if len(self.hits) >= MAX_HITS else ''}"
            lab.configure(text=f"Find “{q}”: {n} found" + (" · tap here or Enter: next" if self.hits else "")
                          + ("" if self.app.phone else " · Esc ends"))
            if not lab.winfo_ismapped():
                lab.pack(fill="x", before=t)
            self._next_match()
        else:
            lab.pack_forget()

    def _next_match(self):
        if not getattr(self, "hits", None):
            return
        self.hit_i = (self.hit_i + 1) % len(self.hits)
        self.text.see(self.hits[self.hit_i])

    def _size(self, d):
        size = max(10, min(28, self.app.s["viewer_font"] + d))
        self.app.s.set("viewer_font", size)
        if getattr(self, "text", None) is not None:
            self.text.configure(font=(self._mono, -size))

    def _copy(self):
        t = getattr(self, "text", None)
        if t is None or not t.tag_ranges("sel"):
            return
        text = t.get("sel.first", "sel.last")
        first = int(t.index("sel.first").split(".")[0])
        rows = text.split("\n")
        text = "".join(r + ("" if i == len(rows) - 1 or first + i in self.joints else "\n") for i, r in enumerate(rows))
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(text)
        t.tag_remove("sel", "1.0", "end")
        self._copy_btn.pack_forget()
        self.app.toast(f"Copied {len(text)} characters")

    # ---------------- image
    def _image(self):
        app, p = self.app, self.app.pal
        self.box.update_idletasks()
        w = max(200, self.box.winfo_width() or app.root.winfo_width() - 20)
        h = max(150, self.box.winfo_height() or app.root.winfo_height() - 200)
        self.fit_size = (w, h)
        self.img = None
        cv = tk.Canvas(self.box, bg=p["bg"], highlightthickness=0)
        cv.pack(fill="both", expand=True)
        self.img_cv, self.zoomed = cv, False
        cv.captures_side = True
        cv.bind("<Configure>", lambda e: self._place_image())
        # tap: full size / fit; drag (when full size): move the picture around
        drag = {"x": 0, "y": 0, "moved": False}

        def down(e):
            drag.update(x=e.x, y=e.y, moved=False)
            cv.scan_mark(e.x, e.y)

        def move(e):
            if abs(e.x - drag["x"]) + abs(e.y - drag["y"]) > 12:
                drag["moved"] = True
            if self.zoomed:
                cv.scan_dragto(e.x, e.y, gain=1)

        def up(e):
            if not drag["moved"]:
                self._toggle_zoom()
        cv.bind("<ButtonPress-1>", down)
        cv.bind("<B1-Motion>", move)
        cv.bind("<ButtonRelease-1>", up)

        def ready(img, why):
            if img is None:
                cv.destroy()
                self._message(why)
                return
            self.img = img                     # keep a reference, or Tk drops the picture
            self._place_image()
        self._load(w, h, ready)

    def _load(self, w, h, ready):
        """A photo takes the Pi up to a second: it is opened in the background, under a wheel. ready(image, reason)"""
        app, cv = self.app, self.img_cv
        self.loading = True

        def wheel():                           # (not for the quick ones)
            if self.loading and self.wheel is None and cv.winfo_exists():
                self.wheel = Spinner(cv, app.pal, 34)
                self.wheel.place(relx=0.5, rely=0.5, anchor="center")

        def work():
            with _decoding:
                return None if self.gone else decode_image(self.path, w, h)

        def done(res):
            self.loading = False
            if self.wheel is not None:
                self.wheel.destroy()
                self.wheel = None
            if cv.winfo_exists():
                ready(*load_image(self.path, w, h, res))
        app.root.after(150, wheel)
        app.bg(work, done)

    def _place_image(self):
        cv = self.img_cv
        if self.img is None:
            return                             # still on its way
        cv.delete("all")
        cw, ch = cv.winfo_width(), cv.winfo_height()
        if self.zoomed:
            cv.create_image(0, 0, image=self.img, anchor="nw")
            cv.configure(scrollregion=(0, 0, self.img.width(), self.img.height()))
        else:
            cv.configure(scrollregion=(0, 0, cw, ch))
            cv.xview_moveto(0)
            cv.yview_moveto(0)
            cv.create_image(cw // 2, ch // 2, image=self.img, anchor="center")

    def _toggle_zoom(self):
        """Fit to the screen ↔ the picture's real pixels (bigger pictures only)."""
        if self.img is None or self.loading:
            return
        if not self.zoomed:
            # at most 4096 px a side: a 100 MP photo at full size would freeze the Pi or run it out of memory
            full = getattr(self, "full_img", None)
            if full is None and not getattr(self, "full_failed", False):
                def ready(img, why):
                    self.full_img, self.full_failed = img, img is None
                    self._toggle_zoom()
                self._load(4096, 4096, ready)
                return
            if full is None or (full.width() <= self.img.width() and full.height() <= self.img.height()):
                return                         # already shown at full size
            self.fit_img, self.img, self.zoomed = self.img, full, True
            self.app.toast("Full size: drag to move · tap to fit")
        else:
            self.img, self.zoomed = getattr(self, "fit_img", self.img), False
        self._place_image()

    def _siblings(self, bar):
        """‹ › to the previous / next picture in the same folder."""
        app, p = self.app, self.app.pal
        folder = os.path.dirname(self.path)
        try:
            names = sorted(n for n in os.listdir(folder)
                           if files.kind({"name": n, "dir": False}) == "image" and os.path.isfile(os.path.join(folder, n)))
        except OSError:
            return
        here = os.path.basename(self.path)
        if here not in names or len(names) < 2:
            return
        i = names.index(here)

        def show(j, direction):
            path = os.path.join(folder, names[j % len(names)])
            if app.stack:
                app.stack[-1] = ("viewer", {"path": path})
            app.go("viewer", push=False, direction=direction, path=path)
        Button(bar, p, "‹", font=app.f_bold, height=50, width=56, command=lambda: show(i - 1, -1)).pack(side="left")
        tk.Label(bar, text=f"{i + 1} / {len(names)}", bg=p["bg"], fg=p["mut"], font=app.f_small).pack(side="left", padx=6)
        Button(bar, p, "›", font=app.f_bold, height=50, width=56, command=lambda: show(i + 1, 1)).pack(side="left")

    # ---------------- audio / video
    def _media(self, bar):
        app, p = self.app, self.app.pal
        player = shutil.which("mpv")
        video = os.path.splitext(self.path)[1].lower() in (".mp4", ".mkv", ".webm", ".avi", ".mov")
        if app.preview:
            self._message("Preview: the video or song would play here (mpv).")
            return
        if not player:
            self._message("To play this inside Tapdeck, install the mpv player.")
            Button(self.box, p, "Install mpv", icon="update", kind="primary", font=app.f_bold, height=56, width=300,
                   command=self._install_mpv).pack(pady=8)
            return
        screen = tk.Frame(self.box, bg="#000000")
        screen.pack(fill="both", expand=True)
        if not video:
            tk.Label(screen, text="♪  " + os.path.basename(self.path), bg="#000000", fg=p["fg"],
                     font=app.f_bold).pack(expand=True)
        app.root.update_idletasks()
        argv = [player, "--really-quiet", "--keep-open=no", "--osc=yes", "--force-window=no"]
        if video and os.environ.get("DISPLAY"):
            # play inside Tapdeck's window (X11/XWayland); mpv's own touch controls work there
            argv += [f"--wid={screen.winfo_id()}", "--gpu-context=x11egl,x11", "--input-vo-keyboard=no"]
        elif not video:
            argv += ["--no-video"]
        argv.append(self.path)
        try:
            self.proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as exc:
            self._message(f"Can't start mpv: {exc}")
            return
        Button(bar, p, "Stop", icon="x", kind="danger", font=app.f_small, height=50, width=120,
               command=self.stop).pack(side="left")
        self._watch()

    def _install_mpv(self):
        app = self.app

        def start():
            if getattr(app, "_mpv_busy", False):  # (on the app: this page may be rebuilt while it runs)
                app.toast("Still installing mpv…")
                return
            app._mpv_busy = True
            app.toast("Installing mpv… this can take a few minutes")
            from .missing import install_script
            app.root_runner.run(install_script(["mpv"]), on_done=self._mpv_installed)
        if getattr(app, "_mpv_busy", False):
            start()
        elif app.update_running():
            app.toast("Something else is being installed. Try again when it is finished.")
        else:
            app.as_root("install mpv", None, None, then=start)

    def _mpv_installed(self, rc, out):
        app = self.app
        app._mpv_busy = False
        errors = [line for line in out.splitlines() if line.startswith("E:")]
        app.toast("mpv installed" if rc == 0 else (errors[-1][2:].strip() if errors else out.strip()[-90:])
                  or "mpv could not be installed")
        # you may be somewhere else by now: then leave that page (and what is typed there) alone
        if rc == 0 and app.overlay is None and app.stack and app.stack[-1][0] == "viewer":
            app.refresh()

    def _watch(self):
        if self.proc is None:
            return
        rc = self.proc.poll()
        if rc is not None:
            self.proc = None
            if self.box.winfo_exists():
                self._message("Finished." if rc == 0 else f"mpv couldn't play this file (error {rc}).")
            return
        self.app.root.after(500, self._watch)

    def stop(self):
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    # ---------------- shared
    def _message(self, text):
        p = self.app.pal
        for w in self.box.winfo_children():
            if isinstance(w, tk.Label) and getattr(w, "_msg", False):
                w.destroy()
        lab = tk.Label(self.box, text=text, bg=p["bg"], fg=p["mut"], font=self.app.f_body, wraplength=self.app.wrap(560),
                       justify="center")
        lab._msg = True
        lab.pack(expand=True, pady=20)

    def _open_app(self):
        self.stop()
        ok, msg = self.app.files_backend.open_default(self.path)
        self.app.toast(f"Opening {os.path.basename(self.path)}…" if ok else msg)


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


_decoding = threading.Lock()     # one photo at a time: some of them take hundreds of MB while they are opened


def decode_image(path, max_w, max_h):
    """The slow part of load_image, for a worker thread: (Pillow picture, "") or (None, reason; "" = plain Tk may
    still know it)."""
    ext = os.path.splitext(path)[1].lower()
    try:
        from PIL import Image, ImageTk  # noqa: F401
        with Image.open(path) as im:
            try:
                im.draft("RGB", (max_w, max_h))     # JPEG: decode at reduced size (big photos open fast)
            except Exception:
                pass
            try:                                # phones store upright photos sideways, with a note to turn them
                from PIL import ImageOps
                ImageOps.exif_transpose(im, in_place=True)      # (no second copy of a big picture)
            except Exception:                   # broken note: show it as it is
                pass
            im.thumbnail((max_w, max_h))
            return (im.convert("RGBA") if im.mode not in ("RGB", "RGBA") else im.copy()), ""
    except ImportError:
        if ext in PIL_EXT:
            return None, "Showing this picture needs Pillow: sudo apt install python3-pil python3-pil.imagetk"
    except Exception as exc:                    # broken or unsupported file
        if ext in PIL_EXT:
            return None, f"Can't show this picture ({exc})"
    if ext == ".svg":
        return None, "SVG pictures can't be shown here; use Open with app."
    return None, ""


def load_image(path, max_w, max_h, decoded=None):
    """(PhotoImage, "") fitted into max_w x max_h, or (None, reason). PNG/GIF work with plain Tk;
    JPEG and others need Pillow (python3-pil, python3-pil.imagetk). decoded: what decode_image said."""
    im, why = decoded or decode_image(path, max_w, max_h)
    if im is not None:
        from PIL import ImageTk
        return ImageTk.PhotoImage(im), ""
    if why:
        return None, why
    try:
        img = tk.PhotoImage(file=path)
    except tk.TclError as exc:
        return None, f"Can't show this picture ({exc})"
    f = max(1, -(-img.width() // max_w), -(-img.height() // max_h))     # whole-number shrink factor
    return (img.subsample(f) if f > 1 else img), ""


def page(app, path):
    app.current_page = ViewerPage(app, path)
    return app.current_page

