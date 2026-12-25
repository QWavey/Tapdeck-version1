"""Launcher themes: other home pages to choose from. "tiles" is Tapdeck's own (page_home); here are

  cards   what is going on at a glance: clock, network, the last lines of the terminal, heat, then the apps
  thumb   a big clock, the favourites as large names, letters at the edge for the thumb
  glass   every group of apps is a folder on milky glass over the wallpaper
  dots    black, a clock of dots, round grey keys, one colour

Every surface is a picture of the wallpaper behind it (Tk knows no transparency), made with Pillow. Without
Pillow they are plain."""
import glob
import os
import time
import tkinter as tk
import tkinter.font as tkfont

from . import anim
from . import ui as _ui
from .settings import brightness
from .ui import Pressable, draw_icon, round_rect

try:
    from PIL import Image, ImageDraw, ImageEnhance, ImageOps, ImageTk
except ImportError:
    Image = None

NAMES = [("tiles", "Tiles"), ("cards", "Cards"), ("thumb", "List"), ("glass", "Folders"), ("dots", "Dots")]
WORDS = {"tiles": "Tapdeck's big square tiles", "cards": "Clock, Wi-Fi, terminal and heat at a glance, then your apps",
         "thumb": "A big clock, large names, letters at the edge for the thumb", "glass": "Every group of apps is a folder on milky glass",
         "dots": "Black, with a clock made of dots and round grey keys"}
# background colour, then spots of light: x, y, width, height (parts of the screen), colour
WALLS = {"cards": ("#101113", [(.85, .12, 1.5, .9, "#5a4712"), (.1, 1.0, 1.2, .6, "#23262d")]),
         "thumb": ("#081418", [(.95, .08, 1.9, 1.1, "#1f6f6b"), (.0, 1.0, 1.4, .8, "#0f2f3a")]),
         "glass": ("#101228", [(.5, .75, 2.4, 1.3, "#3a2560"), (.15, 1.0, 2.0, 1.0, "#a34a5e"), (.1, 1.08, 1.3, .6, "#f2a24a")]),
         "dots": ("#000000", [])}
COLOURS = {"term": ("#2b2d31", "#f2d36b"), "folder": ("#f2c200", "#17130a"), "wifi": ("#5b6ee1", "#ffffff"), "bt": ("#3a6df0", "#ffffff"),
           "update": ("#2fb5a5", "#ffffff"), "chart": ("#7b61c9", "#ffffff"), "form": ("#c77b30", "#ffffff"), "sliders": ("#6b7078", "#ffffff"),
           "image": ("#2f7fd6", "#ffffff"), "palette": ("#d6478b", "#ffffff"), "power": ("#d0433f", "#ffffff"), "door": ("#4f8f5a", "#ffffff"),
           "refresh": ("#3f8f9a", "#ffffff"), "bell": ("#e0a030", "#1c1400"), "diag": ("#5f9e4a", "#ffffff"), "info": ("#5c6f8a", "#ffffff"),
           "kbd": ("#6b7078", "#ffffff"), "setup": ("#8a6fd0", "#ffffff"), "search": ("#3b7a57", "#ffffff"), "az": ("#e8e6e1", "#22242a"), "star": ("#f4d47c", "#3a2c00")}
DOTS = {"0": "0111010001100111010111001100010111000000", "1": "001000110000100001000010000100011100", "2": "01110100010000100010001000100011111",
        "3": "11111000100010000010000011000101110", "4": "00010001100101010010111110001000010", "5": "11111100001111000001000011000101110",
        "6": "00110010001000011110100011000101110", "7": "11111000010001000100010000100001000", "8": "01110100011000101110100011000101110",
        "9": "01110100011000101111000010001001100", ":": "00000001000010000000001000010000000"}


def scale():
    """Real pixels per pixel of ours (PocketTerm OS on a very sharp screen, see appicons.py)."""
    return getattr(tk, "PTOS_SCALE", 1)


_count = [0]


def photo(app, img):
    kw = {}
    if hasattr(tk, "PTOS_SCALE"):
        _count[0] += 1
        kw["name"] = f"hd_wall{_count[0]}"
    return ImageTk.PhotoImage(img, master=app.root, **kw)


class Grounds:
    """The finished wallpapers of the pages opened last (with the panes on them), on a phone. Making one and handing it to the X server took
    0.1 s of the 0.17 s until a page moved. They stay with the server as long as some widget shows them: a canvas that nobody sees does"""
    MOST = 6

    def __init__(self, app):
        self.app, self.kept, self.canvas = app, {}, None
        self.pieces = {}                         # surfaces of buttons and cards, cut out of these pages

    def get(self, key):
        got = self.kept.pop(key, None)
        if got:
            self.kept[key] = got                 # (used last: at the end)
        return got

    def put(self, key, wall, pic):
        if self.canvas is None or not self.canvas.winfo_exists():
            self.kept, self.canvas = {}, tk.Canvas(self.app.root, width=1, height=1, highlightthickness=0)
        while len(self.kept) >= self.MOST:
            old = self.kept.pop(next(iter(self.kept)))
            self.canvas.delete(old[2])
        self.kept[key] = wall, pic, self.canvas.create_image(0, 0, image=pic)

    def clear(self):
        if self.canvas is not None and self.canvas.winfo_exists():
            self.canvas.delete("all")
        self.kept = {}


def paint_wall(kind, w, h, path=""):
    """The wallpaper as a picture of w x h."""
    if path:
        try:
            with Image.open(path) as img:
                img = img.convert("RGB")
            # (a little darker: the letters on it are white)
            return ImageEnhance.Brightness(ImageOps.fit(img, (w, h), Image.LANCZOS)).enhance(0.72)
        except Exception:                        # the file is gone or broken (Pillow raises all sorts): the theme's own
            pass
    base, spots = WALLS[kind]
    sw, sh = max(8, w // 4), max(8, h // 4)      # soft light needs no detail
    img = Image.new("RGB", (sw, sh), base)
    light = ImageOps.invert(Image.radial_gradient("L")).point(lambda v: max(0, v - 78) * 255 // 177)      # (0 at the edges, not only in the corners)
    for x, y, bw, bh, col in spots:
        size = max(2, int(bw * sw)), max(2, int(bh * sh))
        mask = Image.new("L", (sw, sh), 0)
        mask.paste(light.resize(size), (int(x * sw - size[0] / 2), int(y * sh - size[1] / 2)))
        img.paste(Image.new("RGB", (sw, sh), col), (0, 0), mask)
    return img.resize((w, h), Image.BICUBIC)


class Glass(Pressable):
    """A rounded surface over the wallpaper. paint(canvas, w, h, lit) draws what stands on it. disc: a round spot on it (x, y, size, colour, part), in the same picture.
    Under the finger it goes over softly, in a few steps (now: 0 at rest, 1 pressed): one that is only a place on the wallpaper gets the accent colour, a pane with things
    on it gets a little brighter. Everything round is made in one picture with what is below it: a second picture on top would cover the first one with its square"""
    lit_whole = True                             # False: only what paint() draws changes (an icon's own disc)
    now = 0.0

    def __init__(self, page, x, y, w, h, paint, command=None, r=28, fill=("#ffffff", .16), title=None, on_long=None, disc=None):
        self.page, self.pal, self.title = page, dict(page.app.pal, fg=page.white), title      # (the keyboard's ring is white here)
        self.box, self.r, self.fill, self.paint, self.disc = (x, y, w, h), r, fill, paint, disc
        self.steps = 4 if w * h < 24000 else 2   # (a big picture takes longer to make)
        self._pics = page.store()
        super().__init__(page.frame, command=command, width=w, height=h, bg=page.mean, on_long=on_long)
        self.place(x=x, y=y, width=w, height=h)

    def look(self):
        """(colour, how much of it) of the surface now"""
        (col, part), t = self.fill, self.now if self.command and self.lit_whole else 0
        if not t:
            return col, part
        if not part:
            return self.pal["acc"], .55 * t
        if col == "#ffffff" and part < .5:
            return col, part + .14 * t
        return anim.mix(col, "#000000" if brightness(col) > .5 else "#ffffff", .16 * t), part

    def surface(self):
        look = self.look()
        if look not in self._pics:
            self._pics[look] = self.page.surface(self.box, self.r, *look, disc=self.disc)
        return self._pics[look]

    def draw(self, pressed):
        w, h = self.winfo_width(), self.winfo_height()
        self.now = round(self.press_t * self.steps) / self.steps
        pic = self.surface()
        if pic:
            self.create_image(0, 0, image=pic, anchor="nw")
        elif self.look()[1]:
            round_rect(self, 0, 0, w, h, self.r, fill=anim.mix(self.page.mean, *self.look()), outline="")
        self.paint(self, w, h, self.now > .5)


class Entry:
    """Something on a home page: an app, or a part of Tapdeck."""

    def __init__(self, app, label, icon, command, item=None, page=None):
        self.app, self.label, self.icon, self.command, self.item = app, label, icon, command, item
        self.key = "app:" + item.id if item else "own:" + page if page else None        # its name in "home_icons"

    @property
    def colours(self):
        p = self.app.pal
        return {"term": ("#2b2d31", p["acc"]), "folder": (p["acc"], p["on_acc"])}.get(self.icon) or COLOURS.get(self.icon, ("#33363c", "#f2f0ea"))

    def held(self):
        self.app.app_menu(self.item) if self.item else self.app.own_menu(self)


class Launcher:
    """One home page. The frame is the page; self.live are the surfaces that show something that changes."""
    white, soft = "#ffffff", "#c9ccd2"
    frozen = False                               # the page is on its way out: it stays as it is
    at, rows, letters = None, (), ()             # (a key can come before the page has its size and is built)

    def __init__(self, app, kind, frame, folder=None, page=None):
        self.app, self.kind, self.frame, self.folder, self.page = app, kind, frame, folder, page
        self.stores, self.spots = [], []
        self.live, self.keep, self._seen = [], self.store(), None
        frame.bind("<Destroy>", lambda e: e.widget is frame and self.free(), add="+")
        self.wall, self.mean = None, WALLS[kind][0]
        self.size = None
        self.bg = tk.Canvas(frame, highlightthickness=0, bd=0, bg=self.mean)
        self.bg.place(x=0, y=0, relwidth=1, relheight=1)
        self.bg.bind("<ButtonRelease-1>", self._beside)
        frame.bind("<Configure>", self._fit, add="+")
        w, h = app.stage.winfo_width(), app.stage.winfo_height()
        if w > 100 and h > 100:
            self._build(w, h)

    def store(self):
        """A dict for pictures. All of them are freed together when the page goes, here on Tk's thread: Python's own
        clean-up may run in any thread, and a picture that goes there waits for Tk (which may wait for that thread)."""
        self.stores.append({})
        return self.stores[-1]

    lifted = None

    def free(self):
        self.spots = []                          # (key, cell) of the icons that can be moved
        for d in self.stores:
            d.clear()
        del self.stores[1:]
        self.live, self.rows, self.wall = [], [], None

    # ------------------------------------------------------------ the ground
    def _fit(self, e):
        if not self.frozen and e.widget is self.frame and e.width > 100 and e.height > 100 and (e.width, e.height) != self.size:
            # not right now: Tk is in the middle of laying out this very frame. Building the page lets waiting work run, that may be
            # a change to another page, and then Tk went on with a frame that was gone (the whole program crashed)
            if self._later:
                self.app.root.after_cancel(self._later)
            self._later = self.app.root.after(1, self._now, e.width, e.height)

    _later = None

    def _now(self, w, h):
        self._later = None
        if not self.frozen and self.frame.winfo_exists() and (w, h) != self.size:
            self._build(w, h)

    def _build(self, w, h):
        self.size = w, h
        for c in self.frame.winfo_children():
            if c is not self.bg:
                c.destroy()
        self.bg.delete("all")
        self.free()
        self.w, self.h = w, h
        app, bar = self.app, self.app.bar_h() if self.app.status_bar.winfo_ismapped() else 0
        path = app.wallpaper()
        if Image:
            z = scale()
            key = (self.kind, w, h + bar, path, z)
            if app.wall_cache.get("key") != key:
                app.wall_cache = {"key": key, "img": paint_wall(self.kind, round(w * z), round((h + bar) * z), path)}
            whole = app.wall_cache["img"]
            if self.folder is not None:
                whole = ImageEnhance.Brightness(whole).enhance(.55)
            self.ground = (key, self.kind_of_page(), app.nav_style()) if app.smooth and self.folder is None else None
            got = app.grounds.get(self.ground) if self.ground else None
            self.wall, self.done = (got[0], got[1]) if got else (whole.crop((0, round(bar * z), round(w * z), round((h + bar) * z))), None)
            if self.folder is None and app.wall_cache.get("mean"):
                self.mean, strip = app.wall_cache["mean"]
            else:
                self.mean, strip = "#%02x%02x%02x" % whole.resize((1, 1)).getpixel((0, 0)), photo(app, whole.crop((0, 0, round(w * z), round(bar * z)))) if bar else None
                if self.folder is None:
                    app.wall_cache["mean"] = self.mean, strip
            app.bar_picture(strip)
        self.keys_ground = self.wall             # (what the three buttons lie on)
        self.low = 0
        if app.nav_style() == "buttons" and not app.nav.winfo_ismapped():
            from .launcher_pages import KEYS_H
            self.low = KEYS_H + app.edge() // 4
            self.h = h - self.low
        fam = app.f_body[0]
        self.font = lambda px, *style: (fam, -max(8, round(px)), *style)
        self.mono = (tkfont.nametofont("TkFixedFont", app.root).actual("family"), -13)
        self.tall = h > w
        getattr(self, "_folder" if self.folder is not None else "_page" if self.page else "_" + self.kind)()
        self._lower_edge()
        if Image:                                # (last: panes that stand still are part of it)
            self.keep["bg"] = self.done or photo(app, self.wall)
            if self.ground and not self.done:
                app.grounds.put(self.ground, self.wall, self.keep["bg"])
            self.bg.tag_lower(self.bg.create_image(0, 0, image=self.keep["bg"], anchor="nw"))
        self.tick(first=True)

    done = ground = None
    row = None                                   # the letter under the finger. (It can come from beside the letters: a move without a press)

    def kind_of_page(self):
        """What makes the panes on the wallpaper different: they are kept by this"""
        return self.page

    def _lower_edge(self):
        """Three buttons on the wallpaper, or the line."""
        a = self.app
        if self.low:
            from .launcher_pages import KEYS, KEYS_H, draw_key, key_command
            cell = self.w / len(KEYS)
            for i, (icon, title) in enumerate(KEYS):
                def paint(c, w, h, lit, icon=icon):
                    draw_key(c, icon, w, h, a.pal["on_acc"] if lit else self.white, a.pal["acc"] if lit else None)
                g = Glass(self, round(i * cell), round(self.h), round(cell), KEYS_H, paint, key_command(a, icon), fill=("#ffffff", 0), title=title)
                g.command, g.lit_whole = key_command(a, icon), False
        elif self.tall and not a.nav.winfo_ismapped():
            self.bg.create_line(self.w / 2 - 66, self.h - 10, self.w / 2 + 66, self.h - 10, fill=self.soft, width=5, capstyle="round")

    def surface(self, box, r, colour, part, disc=None):
        """The wallpaper there under a layer of `colour`, with round corners. disc: see Glass. None without Pillow."""
        if not Image:
            return None
        pieces, key = self.app.grounds.pieces if self.ground else None, (self.ground, box, r, colour, part, disc)
        if pieces is not None and key in pieces:
            return pieces[key]
        z = scale()
        x, y, w, h = box
        w, h = max(1, w), max(1, h)
        size = max(1, round(w * z)), max(1, round(h * z))
        at = round(x * z), round(y * z)
        under = Image.new("RGB", size, self.mean)
        under.paste(self.wall.crop((at[0], at[1], min(self.wall.width, at[0] + size[0]), min(self.wall.height, at[1] + size[1]))))
        if part:
            over = Image.blend(under, Image.new("RGB", size, colour), part)
            under.paste(over, (0, 0), self.mask(size, min(r, w / 2, h / 2) * z))
        if disc:
            dx, dy, k, ink, much = disc
            at, k = (round(dx * z), round(dy * z)), round(k * z)
            spot = under.crop((*at, at[0] + k, at[1] + k))
            under.paste(Image.blend(spot, Image.new("RGB", spot.size, ink), much), at, self.mask((k, k), k / 2))
        pic = photo(self.app, under)
        if pieces is not None:
            if len(pieces) > 150:
                pieces.clear()
            pieces[key] = pic
        return pic

    def pane(self, x, y, w, h, r, fill):
        """A surface that stands still and carries others: it becomes part of the wallpaper."""
        x, y, w, h = (round(v) for v in (x, y, w, h))
        if Image and self.done:                  # (it is in there already)
            return
        if not Image:
            round_rect(self.bg, x, y, x + w, y + h, r, fill=anim.mix(self.mean, *fill), outline="")
            return
        z = scale()
        box = round(x * z), round(y * z), round((x + w) * z), round((y + h) * z)
        part = self.wall.crop(box)
        over = Image.blend(part, Image.new("RGB", part.size, fill[0]), fill[1])
        self.wall.paste(over, box[:2], self.mask(part.size, r * z))

    masks = {}                                   # (always the same few sizes)

    def mask(self, size, r):
        r = max(0, r)                            # (just after the phone was turned there may be no room at all for an icon)
        if (size, r) not in self.masks:
            if len(self.masks) > 60:
                self.masks.clear()
            self.masks[size, r] = self._mask(size, r)
        return self.masks[size, r]

    @staticmethod
    def _mask(size, r):
        big = 3 if max(size) < 700 else 2
        m = Image.new("L", (size[0] * big, size[1] * big), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0] * big - 1, size[1] * big - 1), r * big, fill=255)
        return m.resize(size, Image.LANCZOS)

    def _beside(self, e):
        """A tap beside an open folder closes it."""
        if self.folder is not None and not (Pressable.gestures and Pressable.gestures.was_drag()):
            self.app.back()

    # ------------------------------------------------------------ what stands on it
    def entries(self, n):
        """The favourites, then parts of Tapdeck, then the apps used last: n of them."""
        a = self.app
        by = {x.id: x for x in a.apps}
        apps = lambda ids: [Entry(a, by[i].name, by[i].icon, lambda x=by[i]: a.open_app(x), by[i]) for i in ids if i in by]  # noqa: E731
        own = [Entry(a, t, i, lambda p=p: a.go(p), page=p) for i, t, p in (
            ("folder", "Files", "files"), ("wifi", "Wi-Fi", "wifi"), ("bt", "Bluetooth", "bluetooth"), ("chart", "Monitor", "monitor"),
            ("update", "Update", "update"), ("form", "Forms", "forms"))]
        fav = apps(a.s["favourites"])
        got = fav[:max(1, n - 3)] + own[:3] + apps([i for i in a.s["recent"] if i not in a.s["favourites"]]) + own[3:]
        got += apps([x.id for x in a.apps if x.id not in a.s["favourites"] and x.id not in a.s["recent"]])
        # what you put somewhere yourself comes first, in your order; what you took away stays away
        there = {e.key: e for e in got + fav}
        mine = [there[k] for k in dict.fromkeys(a.s["home_icons"]) if k in there]
        off = set(a.s["home_off"]) | {e.key for e in mine}
        return (mine + [e for e in got if e.key not in off])[:n]

    def dock(self):
        a = self.app
        return [Entry(a, "Terminal", "term", a.open_terminal), Entry(a, "Search", "search", lambda: a.go("search")),
                Entry(a, "All apps", "az", lambda: a.go("all")), Entry(a, "System", "sliders", lambda: a.go("system"))]

    def icon(self, entry, x, y, w, size, r=None, label=True, fill=None, ink=None, grey=False, box_h=None):
        """An icon of `size` in the middle of a cell w wide, its name below."""
        app = self.app
        bg, fg = entry.colours
        bg, fg = fill or bg, ink or fg
        text = app.f_small
        h = box_h or size + (6 + 2 * app.root.tk.call("font", "metrics", text, "-linespace") if label else 0)
        r = size / 2 if r is None else r
        left = (w - size) / 2
        keep = self.store()

        at = round(x + left) - round(x)

        def paint(c, cw, _h, lit):
            t = c.now
            to = app.pal["acc"] if bg != app.pal["acc"] else anim.mix(bg, "#ffffff", .3)
            colour, off = anim.mix(bg, to, t), round(size * .05 * t)                       # under the finger: the accent, and a little smaller
            if Image:
                if t not in keep:
                    keep[t] = self.badge((round(x) + at + off, y + off, size - 2 * off, size - 2 * off), r * (1 - 2 * off / size), colour)
                c.create_image(at + off, off, image=keep[t], anchor="nw")
            else:
                round_rect(c, at + off, off, at + size - off, size - off, r, fill=colour, outline="")
            pic = keep.get("app")
            if pic:
                c.create_image(w / 2, size / 2, image=pic)
            elif entry.item:
                c.create_text(w / 2, size / 2, text=entry.label[:1].upper(), fill=app.pal["on_acc"] if lit else fg, font=self.font(size * .46, "bold"))
            else:
                k = size * .54
                draw_icon(c, entry.icon, (w - k) / 2, (size - k) / 2, k, app.pal["on_acc"] if lit else fg)
            if label:
                from .quick import two_lines_fit
                c.create_text(w / 2, size + 5, text=two_lines_fit(c, entry.label, text, w - 4), anchor="n", justify="center",
                              fill=self.white, font=text)
        cell = Glass(self, round(x), round(y), round(w), round(h), paint, entry.command, fill=("#ffffff", 0), title=entry.label,
                     on_long=entry.held if entry.item else None)
        cell.lit_whole = False
        if entry.item:
            def ready(pic):
                keep["app"] = pic
                cell.redraw()
            app.icons.show(cell, entry.icon and ("grey:" if grey else "") + entry.icon, round(size * .62), ready)
        return cell

    def badge(self, box, r, colour):
        x, y, w, h = box
        return self.surface((round(x), round(y), w, h), r, colour, 1)

    def icons(self, entries, x, y, w, cols, size, row_h, mine=False, **kw):
        cell = w / cols
        for i, e in enumerate(entries):
            c = self.icon(e, x + (i % cols) * cell, y + i // cols * row_h, cell, size, **kw)
            if mine:
                self.movable(c, e)

    # ------------------------------------------------------------ moving icons
    def movable(self, cell, entry):
        """Hold it, then drag it to its place. Held without moving: its menu."""
        self.spots.append((entry.key, cell))
        cell.on_long = lambda: self.lift(cell, entry)
        cell.held = entry.held                   # (what the key for holding does: keynav.py)
        cell.bind("<ButtonPress-1>", self.let_go, add="+")
        cell.bind("<B1-Motion>", lambda e: self.carry(cell, e), add="+")
        cell.bind("<ButtonRelease-1>", lambda e: self.drop(cell, entry, e), add="+")

    def let_go(self, e=None):
        """Something else took the finger while an icon was in it (the power button's window): back to its place."""
        up, self.lifted = self.lifted, None
        if up and up["cell"].winfo_exists():
            up["cell"].kb_focus = False
            up["cell"].place_configure(x=up["cell"].box[0], y=up["cell"].box[1])
            up["cell"].redraw()

    def on_back(self):
        """Back, a swipe from the edge, Esc: from a letter to the favourites."""
        if self.kind != "thumb" or self.folder is not None or self.page or self.at is None:
            return False
        self.at = None
        self.show_rail()
        self._names_soon()
        return True

    def lift(self, cell, entry):
        g = Pressable.gestures
        if g:
            g.start = None                       # no swipe any more, whatever this finger does now
        if Pressable.tap_hook:
            Pressable.tap_hook("mod")
        self.lifted = {"cell": cell, "from": None, "moved": False}
        tk.Misc.tkraise(cell)
        cell.kb_focus = True                     # (a ring: it is in your hand)
        cell.redraw()

    def carry(self, cell, e):
        up = self.lifted
        if not up or up["cell"] is not cell:
            return
        if up["from"] is None:
            up["from"] = e.x_root, e.y_root
        dx, dy = e.x_root - up["from"][0], e.y_root - up["from"][1]
        up["moved"] = up["moved"] or abs(dx) + abs(dy) > 14
        if up["moved"]:
            x, y, w, h = cell.box
            up["at"] = max(0, min(self.w - w, x + dx)), max(0, min(self.h - h, y + dy))
            cell.place_configure(x=up["at"][0], y=up["at"][1])
            self.make_room(up, cell)

    def make_room(self, up, cell):
        """The others go where they will be when the finger lifts"""
        if not getattr(self.app, "smooth", False) or not anim.ENABLED:
            return
        cells = [c for _, c in self.spots]
        x, y = up["at"][0] + cell.box[2] / 2, up["at"][1] + cell.box[3] / 2
        far = [(c.box[0] + c.box[2] / 2 - x) ** 2 + (c.box[1] + c.box[3] / 2 - y) ** 2 for c in cells]
        old, new = cells.index(cell), far.index(min(far))
        if new == up.get("over", old):
            return
        up["over"] = new
        order = [c for c in cells if c is not cell]
        order.insert(new, cell)
        if up.get("glide"):
            up["glide"].cancel()
        from . import smooth
        places = up.setdefault("places", {c: c.box[:2] for c in cells})
        moves = [(c, *places[c], *slot.box[:2]) for c, slot in zip(order, cells) if c is not cell and places[c] != slot.box[:2]]
        for c, _, _, a, b in moves:
            places[c] = a, b
        if moves:
            up["glide"] = smooth.Glide(self.app.root, moves, 170)

    def drop(self, cell, entry, e):
        self.carry(cell, e)                      # (the last step of the finger)
        up, self.lifted = self.lifted, None
        if not up or up["cell"] is not cell:
            return
        cell.kb_focus = False
        cell.redraw()
        if not up["moved"]:
            self.app.root.after_idle(entry.held)
            return
        x, y = up["at"][0] + cell.box[2] / 2, up["at"][1] + cell.box[3] / 2
        keys = [k for k, _ in self.spots]
        far = [(c.box[0] + c.box[2] / 2 - x) ** 2 + (c.box[1] + c.box[3] / 2 - y) ** 2 for _, c in self.spots]
        old, new = keys.index(entry.key), far.index(min(far))
        glide = getattr(self.app, "smooth", False) and anim.ENABLED
        if old == new and not (glide and up.get("glide")):
            cell.place_configure(x=cell.box[0], y=cell.box[1])
            return
        keys.insert(new, keys.pop(old))
        # (what does not fit on this screen keeps its place behind)
        self.app.s.set("home_icons", keys + [k for k in self.app.s["home_icons"] if k not in keys])
        if not glide:
            self.app.root.after_idle(self.app.refresh)
            return
        from . import smooth
        # it lands in its place; then the page is drawn once more, exactly the same, so nobody sees it
        smooth.Glide(self.app.root, [(cell, *up["at"], *self.spots[new][1].box[:2])], 150, lambda: self.frame.winfo_exists() and self.app.refresh())

    def dock_bar(self, r_icon, size=58, fill=("#ffffff", .16), **kw):
        """The four that are always there, at the lower edge."""
        h = size + 24
        y = self.h - h - 22 - self.app.edge() // 2
        if fill:
            self.pane(16, y, self.w - 32, h, 32, fill)
        self.icons(self.dock(), 22, y + 12, self.w - 44, 4, size, h, r=r_icon, label=False, **kw)
        return y

    def text(self, x, y, text, px, *style, anchor="nw", fill=None, on=None, **kw):
        return (on or self.bg).create_text(x, y, text=text, anchor=anchor, fill=fill or self.white, font=self.font(px, *style), **kw)

    def fit(self, text, px, room, *style):
        """The size of the letters, smaller when the text would be wider than `room`. (The font is another one on every system)"""
        wide = self.app.root.tk.call("font", "measure", self.font(px, *style), text)
        return px if wide <= room else px * room / wide * .99

    @staticmethod
    def date():
        return time.strftime("%A, ") + str(int(time.strftime("%d"))) + time.strftime(" %B")

    # ------------------------------------------------------------ cards
    def _cards(self):
        a, m, gap = self.app, 16, 12
        cols = 2 if self.tall else 4
        cw = (self.w - 2 * m - (cols - 1) * gap) // cols
        fill = ("#1b1c1f", .88)                 # (dark in every theme: the letters on it are white)
        docked = self.tall
        bottom = self.dock_bar(20, fill=("#000000", .45)) - 14 if docked else self.h - 8
        row_h = 62 + 6 + 2 * a.root.tk.call("font", "metrics", a.f_small, "-linespace") + 8
        rows = 1
        if self.tall:
            rows = max(1, min(3, int((bottom - 6 - 3 * 128 - 3 * gap) // row_h)))
        n = 3 if self.tall else 2
        ch = max(84, min(158, (bottom - 6 - rows * row_h - n * gap) // n))
        at = lambda c, r: (m + c * (cw + gap), 6 + r * (ch + gap))  # noqa: E731

        def card(c, r, paint, cmd, title, wide=1):
            g = Glass(self, *at(c, r), cw * wide + gap * (wide - 1), ch, paint, cmd, r=26, fill=fill, title=title)
            self.live.append(g)
        card(0, 0, self._p_clock, lambda: a.go("display"), "Clock")
        card(1, 0, self._p_net, lambda: a.go("wifi"), "Wi-Fi")
        if self.tall:
            card(0, 1, self._p_term, a.open_terminal, "Terminal", 2)
            card(0, 2, self._p_heat, lambda: a.go("monitor"), "Monitor")
            card(1, 2, self._p_update, lambda: a.go("update"), "Update")
        else:
            card(2, 0, self._p_heat, lambda: a.go("monitor"), "Monitor")
            card(3, 0, self._p_update, lambda: a.go("update"), "Update")
            card(0, 1, self._p_term, a.open_terminal, "Terminal", 4)
        y = at(0, n)[1] + 2
        per = 4 if self.tall else 8
        self.icons(self.entries(per * rows), m - 4, y, self.w - 2 * m + 8, per, 58, row_h, r=20, mine=True)

    def _p_clock(self, c, w, h, lit):
        px = min(h * .36, w * .27)
        self.text(16, h * .16, time.strftime("%H:%M"), px, on=c)
        day = self.text(17, h * .16 + px * 1.35, time.strftime("%a, ") + str(int(time.strftime("%d"))) + time.strftime(" %b"), 15, fill=self.soft, on=c)
        bat = self.app.status.get("battery")
        if bat is not None:
            low = self.text(17, h - 14, f"{bat} %" + (" · charging" if self.app.status.get("charging") else ""), 14, anchor="sw", fill="#5fd38a", on=c)
            if c.bbox(low)[1] < c.bbox(day)[3] + 2:
                c.delete(low)                    # (a low card has no room for it; the status bar shows it, too)

    def _p_net(self, c, w, h, lit):
        from .quick import clip_text
        st, f = self.app.status, self.font(16, "bold")
        on = bool(st.get("ssid"))
        self.text(16, 14, clip_text(c, st.get("ssid") or "Wi-Fi", f, w - 30), 16, "bold", on=c)
        self.text(16, 38, st.get("ip") or "not connected", 14, fill="#5fd38a" if on else self.soft, on=c)
        k = min(48, h - 68)
        if k > 16:
            draw_icon(c, "wifi", 16, h - k - 12, k, self.app.pal["acc"] if on else self.soft)

    def _p_heat(self, c, w, h, lit):
        temp, past = self.app.status.get("temp"), self.app.temps
        self.text(16, 14, "Processor", 14, fill=self.soft, on=c)
        col = "#f0524f" if (temp or 0) >= 75 else "#f2a200" if (temp or 0) >= 62 else "#5fd38a"
        self.text(16, 34, "–" if temp is None else f"{temp:.0f} °C", 25, "bold", fill=col, on=c)
        top, low = 76, h - 14
        if len(past) > 1 and low - top > 12:
            pts = []
            for i, v in enumerate(past):
                pts += [16 + i * (w - 32) / (len(past) - 1), low - (low - top) * max(0, min(1, (v - 30) / 55))]
            c.create_line(*pts, fill=col, width=2.5, smooth=True)

    def _p_update(self, c, w, h, lit):
        a, n = self.app, max(0, self.app.s["updates_available"])
        unknown = self.app.s["updates_available"] < 0
        job = a.update_job
        running = job and job.state == "running"
        self.text(16, 14, "Updates", 14, fill=self.soft, on=c)
        self.text(16, 34, f"{int(job.progress * 100)} %" if running else str(n) if n else "?" if unknown else "None", 25, "bold", fill=a.pal["acc"] if n or running else self.white, on=c)
        if h > 92:
            self.text(16, h - 14, "installing" if running else "ready to install" if n else "not checked yet" if unknown else "all up to date", 14, anchor="sw", fill=self.soft, on=c)

    def _p_term(self, c, w, h, lit):
        from .quick import clip_text
        a = self.app
        c.create_text(16, h - 12, text="Terminal · tap to go on" if a.sessions else "Terminal", anchor="sw", fill=self.soft, font=self.font(13))
        lines = []
        if a.sessions:
            s = a.sessions[min(a.term_cur, len(a.sessions) - 1)]
            with s.lock:
                lines = [x.rstrip() for x in s.screen.display if x.strip()]
        step = a.root.tk.call("font", "metrics", self.mono, "-linespace") + 2
        room = max(1, int((h - 48) // step))
        for i, line in enumerate(lines[-room:] or ["$ tap to open a shell"]):
            c.create_text(16, 14 + i * step, text=clip_text(c, line, self.mono, w - 32), anchor="nw", fill=anim.mix(self.app.pal["acc"], "#ffffff", .25), font=self.mono)

    # ------------------------------------------------------------ thumb
    def _thumb(self):
        a = self.app
        px = min(self.w * .23, self.h * .12) if self.tall else self.fit("00:00", self.h * .24, self.w * .42 - 28 - 18)       # (the names begin right of it)
        self.big = [self.text(28, 34 if self.tall else 26, "", px, tags="time"),
                    self.text(30, 0, "", 16, fill=self.soft)]
        self.letters = sorted({a.letter_of(x) for x in a.apps})
        # the letter under the thumb, None: the favourites. (Back from an app: the one you left it at)
        self.at = a.thumb_at if a.came_from and a.thumb_at in self.letters else None
        self.names = tk.Frame(self.frame, width=1, height=1, bg=self.mean)
        top = 34 + px * 2.55 + 44 if self.tall else 12
        self.area_ = (22 if self.tall else self.w * .42, top, self.w - (66 if self.tall else self.w * .42 + 44), self.h - top - (self.dock_h() if self.tall else 6))
        self.rows = []
        self._rail()
        if self.tall:
            self.dock_bar(29, size=50, fill=None)
        self.fixed = len(self.stores)            # (what follows belongs to the names)
        self._names()

    def dock_h(self):
        return 50 + 24 + 30 + self.app.edge() // 2

    _job = None

    def _names_soon(self):
        """The names of the letter that is under the thumb now: a quick slide over the letters does not show all of them"""
        a = self.app
        if not getattr(a, "smooth", False) or not anim.ENABLED:
            self._names()
            return

        def do():
            self._job = None
            if self.frame.winfo_exists():
                a.replace(self.frame, self._names, 110, (0, 0, round(self.area_[0] + self.area_[2]), round(self.area_[1] + self.area_[3])), lambda: self.rows)
        if self._job:
            a.root.after_cancel(self._job)
        self._job = a.root.after(12, do)

    def _names(self):
        for r in self.rows:
            r.destroy()
        for d in self.stores[self.fixed:]:       # their pictures: one slide over all letters would keep them all
            d.clear()
        del self.stores[self.fixed:]
        a, (x, y, w, h) = self.app, self.area_
        step = 58 if self.tall else 52
        n = max(2, int(h // step))
        if self.at is None:
            items = self.entries(min(n, 9))
        else:
            hit = [z for z in a.apps if a.letter_of(z) == self.at]
            items = [Entry(a, z.name, z.icon, lambda z=z: a.open_app(z), z) for z in hit[:n if len(hit) <= n else n - 1]]
            if len(hit) > n:
                items.append(Entry(a, f"{len(hit) - n + 1} more", "az", lambda l=self.at: a.go("all", letter=l)))
        a.thumb_at = self.at
        self.bg.itemconfigure(self.big[0], text=self.at if self.at else time.strftime("%H\n%M" if self.tall else "%H:%M"),
                              fill=a.pal["acc"] if self.at else self.white)
        self.rows = [self._name(e, x, y + i * step, w, step - 6) for i, e in enumerate(items)]
        self.spots = []
        if self.at is None:
            for e, cell in zip(items, self.rows):
                self.movable(cell, e)

    def arrow(self, dx, dy, cell):
        """An arrow key on the list: past its last name the next letter begins (and back), sideways goes from letter to letter. False: not ours"""
        if self.kind != "thumb" or self.folder is not None or self.page or cell not in self.rows or not self.letters:
            return False
        if dy and cell is not self.rows[-1 if dy > 0 else 0]:
            return False
        order = [None, *self.letters]            # (the favourites come first)
        i = order.index(self.at) + (dx or dy)
        if dy and not 0 <= i < len(order):
            return False                         # the bar below, the panel above
        self.at = order[i % len(order)]
        self._names()
        self.show_rail()
        if self.rows:
            self.frame.update_idletasks()        # (on the screen before the next press of a held key)
            self.app.keynav._set(self.rows[-1 if dy < 0 else 0])
        return True

    def _name(self, e, x, y, w, h, sub=""):
        from .quick import clip_text
        keep, k = self.store(), min(40, h - 4)
        f, s = self.font((20 if sub else 23) if self.tall else 20), self.font(13)

        def paint(c, cw, ch, lit):
            if keep.get("app"):
                c.create_image(k / 2, ch / 2, image=keep["app"])
            elif e.item:
                c.create_text(k / 2, ch / 2, text=e.label[:1].upper(), fill=self.white, font=self.font(18, "bold"))
            else:
                draw_icon(c, e.icon, k / 2 - 11, ch / 2 - 11, 22, self.white)
            c.create_text(k + 16, ch / 2 - (9 if sub else 0), text=clip_text(c, e.label, f, cw - k - 18), anchor="w", fill=self.white, font=f)
            if sub:
                c.create_text(k + 16, ch / 2 + 13, text=clip_text(c, sub, s, cw - k - 18), anchor="w", fill=self.soft, font=s)
        g = Glass(self, round(x), round(y), round(w), round(h), paint, e.command, fill=("#ffffff", 0), title=e.label, on_long=e.held if e.item else None, disc=(0, (h - k) / 2, k, "#ffffff", .16))
        if e.item:
            self.app.icons.show(g, e.icon, 26, lambda pic: (keep.update(app=pic), g.redraw()))
        return g

    def _rail(self):
        """The letters: slide the thumb along them."""
        x, y, w, h = self.w - 44, self.area_[1] - (60 if self.tall else 6), 44, 0
        h = self.h - y - (self.dock_h() + 4 if self.tall else 6)
        rail = tk.Canvas(self.frame, width=w, height=h, highlightthickness=0, bd=0, bg=self.mean)
        rail.captures_drag = rail.captures_side = True
        rail.place(x=x, y=y, width=w, height=h)
        self.keep["rail"] = self.surface((round(x), round(y), w, round(h)), 0, "#000000", 0)
        step = min(26, h / max(1, len(self.letters)))
        top = (h - step * len(self.letters)) / 2

        def show():
            rail.delete("all")
            if self.keep["rail"]:
                rail.create_image(0, 0, image=self.keep["rail"], anchor="nw")
            for i, l in enumerate(self.letters):
                on = l == self.at
                rail.create_text(w / 2 + 4, top + (i + .5) * step, text=l, fill=self.app.pal["acc"] if on else self.white,
                                 font=self.font(24 if on else min(15, step * .8), *(["bold"] if on else [])))

        def slide(e, new=False):
            i = max(0, min(len(self.letters) - 1, int((e.y - top) // step)))
            if not new and i == self.row:
                return                           # (a finger is never perfectly still)
            self.row = i
            l = self.letters[i] if self.letters else None
            if new and l == self.at:
                l = None                         # the same letter again: back to the favourites
            if l != self.at or new:
                self.at = l
                if Pressable.tap_hook:
                    Pressable.tap_hook("nav")
                show()
                self._names_soon()
        rail.bind("<ButtonPress-1>", lambda e: slide(e, True))
        rail.bind("<B1-Motion>", slide)
        self.show_rail = show
        show()

    # ------------------------------------------------------------ glass
    def folders(self):
        """(name, entries, what a tap on it does)"""
        a = self.app
        own = [Entry(a, t, i, lambda p=p: a.go(p)) for i, t, p in (
            ("wifi", "Wi-Fi", "wifi"), ("bt", "Bluetooth", "bluetooth"), ("chart", "Monitor", "monitor"), ("update", "Update", "update"),
            ("folder", "Files", "files"), ("form", "Command forms", "forms"), ("sliders", "System", "system"), ("search", "Search", "search"))]
        out = [("Tapdeck", own)]
        by = {x.id: x for x in a.apps}
        fav = [by[i] for i in a.s["favourites"] if i in by]
        if fav:
            out.append(("Favourites", [Entry(a, x.name, x.icon, lambda x=x: a.open_app(x), x) for x in fav]))
        for c in a.cats:
            out.append((c.label, [Entry(a, x.name, x.icon, lambda x=x: a.open_app(x), x) for x in c.apps]))
        return out

    def _glass(self):
        a, m = self.app, 16
        glass = ("#ffffff", .17)
        top = 8
        if self.tall:
            self.live.append(Glass(self, m, top, self.w - 2 * m, 118, self._p_top, lambda: a.go("monitor"), r=30, fill=glass, title="Clock"))
            top += 118 + 22
        bottom = self.dock_bar(18, fill=glass) - 12 if self.tall else self.h - 4
        cols = 3 if self.tall else 5
        cell = (self.w - 2 * m) / cols
        line = a.root.tk.call("font", "metrics", a.f_small, "-linespace")
        size = min(112, cell - 14)
        step = size + line + 18
        fit = max(1, int((bottom - top + 8) // step))
        if fit * step - 8 > bottom - top and fit == 1:
            size, step = bottom - top - line - 12, bottom - top
        all_ = self.folders()
        room = cols * fit
        for i, (name, items) in enumerate(all_[:room]):
            last = i == room - 1 and len(all_) > room       # no room for all: the last one leads to the list
            if last:
                name, items = f"{len(all_) - room + 1} more", []
            self._one_folder(name, items, m + i % cols * cell, top + i // cols * step, cell, size, line, last)

    def _one_folder(self, name, items, x, y, cell, size, line, last):
        from .quick import clip_text
        a, keep = self.app, self.store()
        r = size * .28
        pad, gap = size * .1, size * .06
        k = (size - 2 * pad - gap) / 2
        left = (cell - size) / 2
        first = items[:4]

        at, whole = round(x + left) - round(x), round(size)

        def paint(c, w, h, lit):
            t = c.now
            look, off = (anim.mix("#ffffff", a.pal["acc"], t), .18 + .32 * t), round(size * .03 * t)
            if Image:
                if ("box", t) not in keep:
                    keep["box", t] = self.surface((round(x) + at + off, round(y) + off, whole - 2 * off, whole - 2 * off), r * (1 - 2 * off / size), *look)
                c.create_image(at + off, off, image=keep["box", t], anchor="nw")
            else:
                round_rect(c, at + off, off, at + whole - off, whole - off, r, fill=anim.mix(self.mean, *look), outline="")
            for i, e in enumerate(first):
                px, py = left + pad + i % 2 * (k + gap), pad + i // 2 * (k + gap)
                pic = keep.get(i)
                if pic:
                    c.create_image(px + k / 2, py + k / 2, image=pic)
                    continue
                bg, fg = e.colours
                round_rect(c, px, py, px + k, py + k, k * .3, fill=bg, outline="")
                if e.item:
                    c.create_text(px + k / 2, py + k / 2, text=e.label[:1].upper(), fill=fg, font=self.font(k * .5, "bold"))
                else:
                    draw_icon(c, e.icon, px + k * .22, py + k * .22, k * .56, fg)
            if last:
                draw_icon(c, "az", left + size * .25, size * .25, size * .5, self.white)
            c.create_text(w / 2, size + 5, text=clip_text(c, name, a.f_small, w - 4), anchor="n", fill=self.white, font=a.f_small)
        go = (lambda: a.go("all")) if last else (lambda: a.go("folder", name=name)) if len(items) > 1 or name == "Tapdeck" else items[0].command
        g = Glass(self, round(x), round(y), round(cell), round(size + line + 8), paint, go, fill=("#ffffff", 0), title=name)
        g.lit_whole = False
        for i, e in enumerate(first):
            if e.item:
                a.icons.show(g, e.icon, round(k), lambda pic, i=i: (keep.update({i: pic}), g.redraw()))

    def _p_top(self, c, w, h, lit):
        st = self.app.status
        self.text(20, 14, time.strftime("%H:%M"), 46, on=c)
        self.text(22, h - 14, self.date(), 15, anchor="sw", fill=self.soft, on=c)
        facts = [st.get("ssid") or "no Wi-Fi"] + ([f"{st['temp']:.0f} °C"] if st.get("temp") is not None else []) + (
            [f"{st['battery']} %"] if st.get("battery") is not None else [])
        from .quick import clip_text
        c.create_text(w - 20, h / 2, text="\n".join(clip_text(c, x, self.font(15), w * .34) for x in facts), anchor="e", justify="right",
                      fill=self.white, font=self.font(15))

    def _folder(self):
        """An open folder: its apps on a pane of glass, a tap beside it closes it."""
        items = next((x for n, x in self.folders() if n == self.folder), [])
        cols = 3 if self.tall else 5
        w = min(self.w - 44, 620)
        x = (self.w - w) / 2
        size = 66 if self.tall else 56
        row_h = size + 6 + 2 * self.app.root.tk.call("font", "metrics", self.app.f_small, "-linespace") + 14
        rows = min(-(-len(items) // cols), max(1, int((self.h - 110) // row_h)))
        h = rows * row_h + 34
        y = max(58, (self.h - h) / 2)
        self.text(self.w / 2, y - 14, self.folder, 27, anchor="s")
        self.pane(x, y, w, h, 36, ("#ffffff", .17))
        more = len(items) > rows * cols
        shown = items[:rows * cols - (1 if more else 0)]
        if more:
            cat = next((c for c in self.app.cats if c.label == self.folder), None)
            shown.append(Entry(self.app, f"{len(items) - len(shown)} more", "az", lambda: self.app.go("category", key=cat.key) if cat else
                               self.app.go("system" if self.folder == "Tapdeck" else "favourites")))
        self.icons(shown, x + 8, y + 22, w - 16, cols, size, row_h, r=20)

    # ------------------------------------------------------------ dots
    def _dots(self):
        a = self.app
        grey = "#1c1d20"
        kw = dict(fill=grey, ink=self.white, grey=True)
        line = 2 * a.root.tk.call("font", "metrics", a.f_small, "-linespace")
        if self.tall:
            r = max(6, int((self.w - 48) / (5 * 6)) - 3)
            self.dot = (22, 26, r)
            y = 26 + 7 * (r + 3) + 16
            self.sub = self.text(24, y, "", 14, fill="#a6a9ae")
            y += 38
            bottom = self.h - 64 - 22 - 24 - a.edge() // 2
            row_h = 64 + 6 + line + 8
            k = min(158, (self.w - 60) // 2, max(70, bottom - y - 22 - row_h))
            for i, (paint, cmd, title) in enumerate(((self._p_round, lambda: a.go("monitor"), "Monitor"), (self._p_wifi, lambda: a.go("wifi"), "Wi-Fi"))):
                half = (self.w - 36) / 2
                self.live.append(Glass(self, round(18 + i * half + (half - k) / 2), y, k, k, paint, cmd, r=k / 2 if i == 0 else 38, fill=(grey, 1), title=title))
            y += k + 22
            rows = max(0, min(4, int((bottom - y) // row_h)))
            self.icons(self.entries(4 * rows), 12, y, self.w - 24, 4, 64, row_h, mine=True, **kw)
            for i, e in enumerate(self.dock()):
                cell = (self.w - 24) / 4
                self.icon(e, 12 + i * cell, bottom + 6, cell, 64, label=False, fill=a.pal["acc"] if i == 0 else grey,
                          ink=a.pal["on_acc"] if i == 0 else self.white)
            return
        r = 7
        self.dot = (22, 26, r)
        self.sub = self.text(24, 26 + 7 * (r + 3) + 14, "", 14, fill="#a6a9ae")
        wide = 5 * 6 * (r + 3)
        k = min(130, self.h - 26 - 7 * (r + 3) - 60)
        y = self.h - k - 14
        for i, (paint, cmd, title) in enumerate(((self._p_round, lambda: a.go("monitor"), "Monitor"), (self._p_wifi, lambda: a.go("wifi"), "Wi-Fi"))):
            self.live.append(Glass(self, 22 + i * (k + 14), y, k, k, paint, cmd, r=k / 2 if i == 0 else 32, fill=(grey, 1), title=title))
        x = 22 + max(wide, 2 * k + 14) + 6
        row_h = 58 + 6 + line + 4
        cols = max(2, int((self.w - x - 8) // 88))
        rows = max(1, int((self.h - 14) // row_h))
        self.icons(self.entries(cols * rows), x, 14, self.w - x - 8, cols, 58, row_h, mine=True, **kw)

    def _p_round(self, c, w, h, lit):
        st = self.app.status
        bat, temp = st.get("battery"), st.get("temp")
        big, small = (f"{bat}", "battery %") if bat is not None else ("–" if temp is None else f"{temp:.0f}", "°C")
        self.text(w / 2, h * .43, big, h * .27, "bold", anchor="center", fill=self.app.pal["acc"], on=c)
        self.text(w / 2, h * .68, small, 14, anchor="center", fill="#a6a9ae", on=c)

    def _p_wifi(self, c, w, h, lit):
        from .quick import clip_text
        ssid = self.app.status.get("ssid")
        k = h * .36
        draw_icon(c, "wifi", (w - k) / 2, h * .2, k, self.white if ssid else "#5b5e63")
        self.text(w / 2, h * .74, clip_text(c, ssid or "not connected", self.font(14), w - 20), 14, anchor="center", on=c)

    def _dot_clock(self):
        x0, y0, r = self.dot
        now = time.strftime("%H:%M")
        c = self.bg
        c.delete("dots")
        p, x = self.app.pal, x0
        if Image:
            z, big = scale(), 4
            w, h = round((len(now) * 6 - 1) * (r + 3)), 7 * (r + 3)
            img = Image.new("RGB", (round(w * z * big / 2) * 2, round(h * z * big / 2) * 2), self.mean if not self.app.wallpaper() else "#000000")
            if self.app.wallpaper():
                part = self.wall.crop((round(x0 * z), round(y0 * z), round((x0 + w) * z), round((y0 + h) * z)))
                img = part.resize(img.size)
            d, q = ImageDraw.Draw(img), z * big
            for n, ch in enumerate(now):
                for i in range(35):
                    a, b = (n * 6 + i % 5) * (r + 3), i // 5 * (r + 3)
                    on = DOTS[ch][i] == "1"
                    d.ellipse((a * q, b * q, (a + r) * q, (b + r) * q), fill=(p["acc"] if ch == ":" else "#ffffff") if on else "#202125")
            self.keep["dots"] = photo(self.app, img.resize((round(w * z), round(h * z)), Image.LANCZOS))
            c.create_image(x0, y0, image=self.keep["dots"], anchor="nw", tags="dots")
            return
        for ch in now:
            for i in range(35):
                a, b = x + i % 5 * (r + 3), y0 + i // 5 * (r + 3)
                on = DOTS[ch][i] == "1"
                c.create_oval(a, b, a + r, b + r, fill=(p["acc"] if ch == ":" else "#ffffff") if on else "#202125", outline="", tags="dots")
            x += 6 * (r + 3)

    # ------------------------------------------------------------ what changes
    def tick(self, first=False):
        """Called every few seconds and at every new reading: draws only what is different."""
        a = self.app
        st = a.status
        term = None
        if self.kind == "cards" and a.sessions:
            s = a.sessions[min(a.term_cur, len(a.sessions) - 1)]
            with s.lock:
                term = tuple(s.screen.display)
        seen = (time.strftime("%H:%M %d"), st.get("ssid"), st.get("ip"), st.get("temp") and round(st["temp"]), st.get("battery"), st.get("charging"),
                a.s["updates_available"], a.update_job and a.update_job.state, term)
        if (seen == self._seen and not first) or self.folder is not None or self.page or self.size is None:
            return
        clock = first or self._seen is None or seen[0] != self._seen[0]
        self._seen = seen
        if not first:
            for g in self.live:
                g.redraw()
        if clock and self.kind == "thumb":
            if self.at is None:
                self.bg.itemconfigure(self.big[0], text=time.strftime("%H\n%M" if self.tall else "%H:%M"))
                self.bg.coords(self.big[1], 30, self.bg.bbox(self.big[0])[3] + 4)
            elif first:                          # (a letter is not as high as the clock)
                self.bg.coords(self.big[1], 30, self.area_[1] - 34 if self.tall else self.bg.bbox(self.big[0])[3] + 4)
        if self.kind == "thumb":
            self.bg.itemconfigure(self.big[1], text=(self.date() if self.tall else time.strftime("%a, %d %b")) + (f" · {st['temp']:.0f} °C" if st.get("temp") is not None else ""))
        if clock and self.kind == "dots":
            self._dot_clock()
        if self.kind == "dots":
            self.bg.itemconfigure(self.sub, text="  ".join(time.strftime("%a %d %b").upper().split()) + (f"   ·   {st['temp']:.0f} °C" if st.get("temp") is not None else ""))


class AppCell(Pressable):
    """An app in the grid of all apps."""
    SIZE = 60

    def __init__(self, master, app, item, kind, bg):
        self.app, self.item, self.title, self.pal, self.kind = app, item, item.name, app.pal, kind
        self.pic = None
        line = app.root.tk.call("font", "metrics", app.f_small, "-linespace")
        super().__init__(master, command=lambda: app.open_app(item), on_long=lambda: app.app_menu(item), width=80, height=self.SIZE + 2 * line + 14, bg=bg)
        app.icons.show(self, item.icon and ("grey:" if kind == "dots" else "") + item.icon, 38, self._ready)

    def _ready(self, pic):
        self.pic = pic
        self.redraw()

    def draw(self, pressed):
        from .quick import two_lines_fit
        p, w, k = self.pal, self.winfo_width(), self.SIZE
        x = (w - k) / 2
        fill = anim.mix(p["tile2"], p["acc"], self.press_t)
        if self.kind == "dots":
            self.create_oval(x, 2, x + k, 2 + k, fill=fill, outline="")
        else:
            round_rect(self, x, 2, x + k, 2 + k, 22, fill=fill, outline="")
        if self.pic:
            self.create_image(w / 2, 2 + k / 2, image=self.pic)
        else:
            self.create_text(w / 2, 2 + k / 2, text=self.title[:1].upper(), fill=p["on_acc"] if self.press_t > .5 else p["ink"], font=(self.app.f_body[0], -25, "bold"))
        self.create_text(w / 2, k + 7, text=two_lines_fit(self, self.title, self.app.f_small, w - 4), anchor="n", justify="center",
                         fill=p["fg"], font=self.app.f_small)


def wide_enough(app):
    return app.stage.winfo_width() >= 380


def all_apps(app, kind):
    """All apps of the launcher themes: icons side by side; in "cards" every group on a card of its own."""
    p = app.pal
    app.header("All apps", "hold one: home page" if wide_enough(app) else str(len(app.apps)))
    f = app.scroll().inner
    wide = app.stage.winfo_width()
    cols = max(3, (wide - 24) // 98)
    if kind != "cards":
        grid = tk.Frame(f, bg=p["bg"])
        grid.pack(fill="x")
        for c in range(cols):
            grid.columnconfigure(c, weight=1, uniform="a")
        spot = iter(range(len(app.apps)))

        def build(item):
            i = next(spot)
            AppCell(grid, app, item, kind, p["bg"]).grid(row=i // cols, column=i % cols, sticky="nsew", pady=4)
        app.in_batches(grid, app.apps, build, lambda a: a.name, first=cols * 8)
        return

    def card(cat):
        box = tk.Frame(f, bg=p["bg"])
        box.pack(fill="x", pady=(0, 12))
        for upper in (True, False):              # a card with round corners: a cap above, a cap below
            cap = tk.Canvas(box, height=22, bg=p["bg"], highlightthickness=0)
            cap.bind("<Configure>", lambda e, c=cap, u=upper: (c.delete("all"), round_rect(
                c, 0, 0 if u else -60, e.width, 82 if u else 22, 22 / _ui.ROUND, fill=p["tile"], outline="")))
            if upper:
                cap.pack(fill="x")
                inner = tk.Frame(box, bg=p["tile"], padx=8)
                inner.pack(fill="x")
            else:
                cap.pack(fill="x")
        tk.Label(inner, text=cat.label, bg=p["tile"], fg=p["fg"], font=app.f_bold, anchor="w").pack(fill="x", padx=8, pady=(0, 8))
        grid = tk.Frame(inner, bg=p["tile"])
        grid.pack(fill="x")
        for c in range(cols):
            grid.columnconfigure(c, weight=1, uniform="a")
        for i, item in enumerate(cat.apps[:cols * 6]):
            AppCell(grid, app, item, kind, p["tile"]).grid(row=i // cols, column=i % cols, sticky="nsew")
        if len(cat.apps) > cols * 6:
            from .ui import Button
            Button(inner, p, f"All {len(cat.apps)}", command=lambda: app.go("category", key=cat.key), font=app.f_small, height=46, width=200,
                   bg=p["tile"]).pack(fill="x", padx=8)
    app.in_batches(f, app.cats, card, first=3)


class HomePicture(Pressable):
    """One home page to choose: its picture, its name below."""

    def __init__(self, master, app, kind, name, size, command):
        self.app, self.pal, self.title, self.size, self.on = app, app.pal, name, size, app.s["launcher"] == kind
        try:
            shape = "tall" if size[1] > size[0] else "wide"
            self.pic = tk.PhotoImage(master=app.root, file=os.path.join(os.path.dirname(__file__), "pictures", f"home-{kind}-{shape}.png"))
        except tk.TclError:
            self.pic = None
        super().__init__(master, command=command, width=size[0] + 16, height=size[1] + 46, bg=app.pal["bg"])
        self.bind("<Destroy>", lambda e: setattr(self, "pic", None), add="+")

    def draw(self, pressed):
        p, w, h = self.pal, self.winfo_width(), self.winfo_height()
        round_rect(self, 0, 0, w, h, 18, fill=anim.mix(p["acc"], p["acc_dn"], self.press_t) if self.on else anim.mix(p["tile"], p["acc"], .4 * self.press_t), outline="")
        if self.pic:
            self.create_image(w / 2, 8, image=self.pic, anchor="n")
        self.create_text(w / 2, h - 19, text=self.title, fill=p["on_acc"] if self.on else p["fg"], font=self.app.f_bold)


class LauncherMixin:
    """What the app needs of it."""
    grounds = None
    wall_cache = {}
    bar_pic = None
    temps = ()
    thumb_at = None              # the letter chosen last in the thumb list

    def launcher(self):
        kind = self.s["launcher"]
        return kind if kind in WALLS else None

    def page_homes(self):
        """The five home pages in pictures: a tap takes one."""
        self.header("Home page")
        f = self.scroll().inner
        size, cols = ((150, 280), 2) if self.tall() else ((190, 126), 3)
        for i, (kind, name) in enumerate(NAMES):
            HomePicture(f, self, kind, name, size, lambda k=kind: self._set_launcher(k)).grid(row=i // cols, column=i % cols, padx=4, pady=4)
        for c in range(cols):
            f.columnconfigure(c, weight=1)
        tk.Label(f, text=WORDS[self.s["launcher"]] + ".", bg=self.pal["bg"], fg=self.pal["mut"], font=self.f_small, justify="left", anchor="w",
                 wraplength=self.wrap(580)).grid(row=9, column=0, columnspan=cols, sticky="w", padx=8, pady=(4, 8))

    def page_folder(self, name):
        self.current_page = Launcher(self, self.launcher() or "glass", self.body, folder=name)

    def bar_picture(self, pic):
        """The wallpaper goes on behind the status bar."""
        if pic is not self.bar_pic:
            self.bar_pic = pic
            self._draw_status()

    def bare(self, page):
        """No bottom bar there: the home page of a launcher theme on an upright phone has a dock of its own."""
        from .launcher_pages import page_there
        return self.launcher() is not None and self.tall() and (page in ("home", "folder") or page in ("system", "search") and page_there(self))

    def show_nav(self, on):
        if on != bool(self.nav.winfo_manager()):
            if isinstance(getattr(self, "current_page", None), Launcher):
                self.current_page.frozen = True
            self.nav.pack(side="bottom", fill="x", before=self.stage) if on else self.nav.pack_forget()
            self.root.update_idletasks()

    def flick(self, e):
        """A swipe up on the home page of a launcher theme: all apps (from the lower edge: what is running). Returns what
        to do, or None: no such page. (There a finger that moves down pulls the quick settings.)"""
        if self.nav_style() == "buttons" and e.y_root - self.root.winfo_rooty() > self.root.winfo_height() - self.nav_h():
            return None                          # the three buttons are for taps
        if self.stack and self.stack[-1][0] in ("system", "search", "folder") and self.bare(self.stack[-1][0]) and self.overlay is None and not self.cover.open() and \
                e.y_root - self.root.winfo_rooty() > self.root.winfo_height() - 40:
            return self.home                     # from the line at the lower edge
        if self.launcher() is None or not self.stack or self.stack[-1][0] != "home" or self.overlay is not None or self.cover.open() or \
                not f"{e.widget}.".startswith(f"{self.body}.") or getattr(e.widget, "captures_drag", False):
            return None
        low = not self.nav.winfo_ismapped() and e.y_root - self.root.winfo_rooty() > self.root.winfo_height() - 40

        def act():
            if self.overlay is not None or self.cover.open() or not self.stack or self.stack[-1][0] != "home":
                return                           # (a menu opened under the resting finger)
            self.open_windows() if low else self.go("all")
        return act

    def own_menu(self, entry):
        """A part of Tapdeck on the home page was held."""
        self.sheet(entry.label, "On the home page. Hold and drag to move it.", [("Open", "primary", entry.command)] + self.home_acts(entry.key))

    def home_acts(self, key):
        """What the menus offer for an icon of the launcher themes' home pages."""
        on = self.stack and self.stack[-1][0] == "home"
        acts = [("First in Favourites" if self.launcher() == "glass" else "First on the home page", "normal", lambda: self._first(key))]
        if on:
            acts.append(("Not on the home page", "normal", lambda: self._off(key)))
            if self.launcher() == "glass":
                acts.pop()
                return acts
            keys = [k for k, _ in getattr(self.current_page, "spots", ())]
            if key in keys:                      # (without a finger to drag it)
                i = keys.index(key)
                acts += [(t, "normal", lambda d=d: self._shift(keys, i, i + d)) for t, d in (("Move back", -1), ("Move on", 1)) if 0 <= i + d < len(keys)]
            if self.s["home_icons"] or self.s["home_off"]:
                acts.append(("Usual icons and order", "normal", lambda: (self.s.set("home_icons", []), self.s.set("home_off", []), self.refresh())))
        return acts

    def _first(self, key):
        self.s.set("home_off", [k for k in self.s["home_off"] if k != key])
        if key.startswith("app:"):
            self.s.set("favourites", [key[4:]] + [i for i in self.s["favourites"] if i != key[4:]])
        self.s.set("home_icons", [key] + [k for k in self.s["home_icons"] if k != key])
        self.toast("It comes first now")
        self.refresh()

    def _shift(self, keys, i, j):
        keys = list(keys)
        keys.insert(j, keys.pop(i))
        self.s.set("home_icons", keys + [k for k in self.s["home_icons"] if k not in keys])
        self.refresh()

    def _to_home(self, key):
        """A new favourite: there is a place for it on the home page, also when you arranged the icons."""
        self.s.set("home_off", [k for k in self.s["home_off"] if k != key])
        if self.s["home_icons"]:
            self.s.set("home_icons", [key] + [k for k in self.s["home_icons"] if k != key])

    @staticmethod
    def letter_of(app):
        return app.name[:1].upper() if app.name[:1].isalpha() else "#"

    def _off(self, key):
        self.s.set("home_icons", [k for k in self.s["home_icons"] if k != key])
        self.s.set("home_off", [k for k in self.s["home_off"] if k != key] + [key])
        self.refresh()

    @staticmethod
    def ptos_wallpaper():
        return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "ptos", "wallpaper")

    def wallpaper(self):
        """The picture behind the launcher themes, "" = the theme's own. PocketTerm OS keeps the one you chose for the whole phone
        in a place of its own (a link), so Kali's desktop and Tapdeck show the same."""
        mine = self.s["wallpaper"]
        if mine == "own":
            return ""
        if not mine and self.ptos and os.path.exists(self.ptos_wallpaper()):
            return os.path.realpath(self.ptos_wallpaper())
        return mine

    def pick_wallpaper(self):
        """Look & feel: the theme's own, or one of your pictures."""
        def own():
            self.s.set("wallpaper", "own" if self.ptos and os.path.exists(self.ptos_wallpaper()) else "")
            self.toast("The theme's own wallpaper")

        def pick():
            depth = len(self.stack)

            def done(path, typed=False):
                del self.stack[depth:]
                page, kw = self.stack[-1]
                self.go(page, push=False, direction=-1, **kw)
                if path and os.path.isfile(path):
                    self.set_wallpaper(path)
            self.go("files", path=self._pictures(), pick={"title": "Wallpaper", "want": "picture", "done": done, "type": False})
        self.sheet("Wallpaper", "your picture" if self.wallpaper() else "the theme's own",
                   [("Choose a picture", "primary", pick)] + ([("The theme's own", "normal", own)] if self.wallpaper() else []))

    def _pictures(self):
        return next((path for label, path in self.files_backend.places() if label == "Pictures"), None)

    def set_wallpaper(self, path):
        """Keeps a copy that is turned the right way and no larger than the screen needs: a photo of 50 megapixels would
        have to be read again and again."""
        folder = os.path.dirname(self.s.path)
        need = round(1.2 * scale() * max(self.root.winfo_width(), self.root.winfo_height(), 800))

        def work():
            with Image.open(path) as img:
                img.draft("RGB", (2 * need, 2 * need))
                try:
                    img = ImageOps.exif_transpose(img)
                except Exception:                # (broken notes in the photo: then as it lies)
                    pass
                img = img.convert("RGB")
            img.thumbnail((2 * need, 2 * need), Image.LANCZOS)
            os.makedirs(folder, exist_ok=True)
            new = os.path.join(folder, f"wallpaper-{int(time.time() * 1000)}.jpg")
            img.save(new, quality=90)
            return new

        def done(new):
            if not isinstance(new, str):
                self.toast("This is no picture that can be a wallpaper")
                return
            self.s.set("wallpaper", new)
            if self.ptos:
                link = self.ptos_wallpaper()
                try:
                    os.makedirs(os.path.dirname(link), exist_ok=True)
                    if os.path.lexists(link + ".new"):
                        os.remove(link + ".new")
                    os.symlink(new, link + ".new")
                    os.replace(link + ".new", link)
                except (OSError, NotImplementedError):
                    pass                         # (then only Tapdeck shows it)
            for old in glob.glob(os.path.join(glob.escape(folder), "wallpaper-*.jpg")):
                if old != new:
                    try:
                        os.remove(old)
                    except OSError:
                        pass
            self.toast("Wallpaper set")
            if self.stack and self.stack[-1][0] in ("home", "folder") and self.launcher():
                self.refresh()
        if Image is None:
            self.toast("Wallpapers need Pillow: sudo apt install python3-pil.imagetk")
            return
        self.bg(work, done)
