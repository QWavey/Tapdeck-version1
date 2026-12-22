"""App icons: finding them like the desktops do, rendering, the cache, and the pictures in the rows."""
import argparse
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import appicons, catalog, preview  # noqa: E402

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False
try:
    from PIL import Image
except ImportError:
    Image = None

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect width="16" height="16" fill="#f00"/></svg>'


def png(size):
    return preview._png(size, size, [b"\x10\x80\xf0" * size] * size)


def width(data):
    return int.from_bytes(data[16:20], "big")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        env = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": os.path.join(self.dir, "cache")})
        env.start()
        self.addCleanup(env.stop)
        self.root = os.path.join(self.dir, "icons")

    def put(self, path, content=b""):
        path = os.path.join(self.root, *path.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(content.encode() if isinstance(content, str) else content)
        return path

    def make_theme(self, name, inherits="", sizes=(16, 32, 48, 64), scalable=True):
        folders = [f"{s}x{s}/apps" for s in sizes] + (["scalable/apps"] if scalable else [])
        text = f"[Icon Theme]\nName={name}\nInherits={inherits}\nDirectories={','.join(folders)}\n"
        for s in sizes:
            text += f"\n[{s}x{s}/apps]\nSize={s}\nContext=Applications\nType=Fixed\n"
        if scalable:
            text += "\n[scalable/apps]\nSize=48\nMinSize=8\nMaxSize=512\nType=Scalable\n"
        self.put(f"{name}/index.theme", text)

    def loader(self, *names, theme="Main"):
        return appicons.Loader(names, roots=[self.root], theme=theme, pixmaps=os.path.join(self.dir, "pixmaps"))

    def assertFound(self, loader, name, size, want):
        got = loader.find(name, size)
        self.assertEqual(got and os.path.relpath(got, self.root).replace(os.sep, "/"), want)


class FindTests(Base):
    def test_desktop_entry_icon(self):
        d = os.path.join(self.dir, "apps")
        os.makedirs(d)
        for name, icon in (("a", "Icon=foo\n"), ("b", "")):
            with open(os.path.join(d, name + ".desktop"), "w") as fh:
                fh.write(f"[Desktop Entry]\nType=Application\nName={name}\nExec={name}\n{icon}")
        self.assertEqual([a.icon for a in catalog.load_apps([d])], ["foo", ""])

    def test_size_choice(self):
        self.make_theme("Main")
        for s in (16, 32, 48, 64):
            self.put(f"Main/{s}x{s}/apps/foo.png")
        self.put("Main/scalable/apps/foo.svg")
        ld = self.loader("foo")
        self.assertFound(ld, "foo", 36, "Main/48x48/apps/foo.png")      # closest, but not smaller
        self.assertFound(ld, "foo", 32, "Main/32x32/apps/foo.png")
        self.assertFound(ld, "foo", 90, "Main/scalable/apps/foo.svg")   # all too small: vector
        os.remove(os.path.join(self.root, "Main", "scalable", "apps", "foo.svg"))
        self.assertFound(self.loader("foo"), "foo", 90, "Main/64x64/apps/foo.png")

    def test_inheritance_then_hicolor_then_pixmaps(self):
        self.make_theme("Main", inherits="Parent,Gone")
        self.make_theme("Parent", inherits="Main")                      # a loop must not hang
        self.make_theme("hicolor")
        self.make_theme("Other")
        self.put("Parent/48x48/apps/one.png")
        self.put("hicolor/48x48/apps/one.png")
        self.put("hicolor/48x48/apps/two.png")
        self.put("Other/48x48/apps/four.png")
        self.put("../pixmaps/three.xpm")
        ld = self.loader("one", "two", "three", "four")
        self.assertEqual(ld.chain(), ["Main", "Parent", "hicolor"])
        self.assertFound(ld, "one", 36, "Parent/48x48/apps/one.png")
        self.assertFound(ld, "two", 36, "hicolor/48x48/apps/two.png")
        self.assertFound(ld, "two.png", 36, "hicolor/48x48/apps/two.png")
        self.assertFound(ld, "three", 36, "../pixmaps/three.xpm")
        self.assertIsNone(ld.find("four", 36))                          # a theme nobody asked for
        self.assertIsNone(ld.find("", 36))

    def test_hicolor_without_index_file(self):
        self.put("hicolor/64x64/apps/foo.png")
        self.put("hicolor/scalable/apps/bar.svg")
        ld = self.loader("foo", "bar", theme="")
        self.assertFound(ld, "foo", 36, "hicolor/64x64/apps/foo.png")
        self.assertFound(ld, "bar", 36, "hicolor/scalable/apps/bar.svg")

    def test_absolute_path(self):
        path = self.put("my app/logo.png", png(8))
        self.assertEqual(self.loader().find(path, 36), path)
        self.assertEqual(self.loader().find(path[:-4], 36), path)
        self.assertIsNone(self.loader().find(path + "x", 36))

    def test_folders_are_listed_once_for_all_apps(self):
        self.make_theme("Main")
        names = [f"app{i}" for i in range(50)]
        for n in names:
            self.put(f"Main/48x48/apps/{n}.png")
        ld = self.loader(*names)
        with mock.patch.object(appicons.os, "listdir", side_effect=os.listdir) as listed:
            for n in names:
                self.assertIsNotNone(ld.find(n, 36))
        self.assertEqual(listed.call_count, 5)                          # one per folder of the theme

    def test_current_theme(self):
        conf = os.path.join(self.dir, "conf")
        xf = os.path.join(conf, "xfce4", "xfconf", "xfce-perchannel-xml")
        os.makedirs(xf)
        with open(os.path.join(conf, "kdeglobals"), "w") as fh:
            fh.write("[General]\nTheme=no\n\n[Icons]\nTheme=breeze-dark\n")
        with open(os.path.join(xf, "xsettings.xml"), "w") as fh:
            fh.write('<property name="ThemeName" type="string" value="no"/>\n'
                     '<property name="IconThemeName" type="string" value="Flat-Remix"/>')
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": conf}):
            for desk, want in (("KDE", "breeze-dark"), ("XFCE", "Flat-Remix")):
                with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desk}):
                    self.assertEqual(appicons.current_theme(), want)
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME"}), \
                    mock.patch.object(appicons.os, "name", "posix"), \
                    mock.patch.object(appicons, "run_user", lambda *a, **k: (0, "'Yaru'")):
                self.assertEqual(appicons.current_theme(), "Yaru")


class LoadTests(Base):
    def setUp(self):
        super().setUp()
        self.make_theme("Main")

    def cached(self):
        return appicons._listdir(os.path.join(self.dir, "cache", "tapdeck", "icons"))

    @unittest.skipUnless(Image, "needs Pillow")
    def test_scaled_and_cached(self):
        path = self.put("Main/64x64/apps/foo.png", png(64))
        self.assertEqual(width(self.loader("foo").load([("foo", 36)])[("foo", 36)]), 36)
        self.assertEqual(len(self.cached()), 1)
        with mock.patch.object(appicons.Loader, "_render", side_effect=AssertionError("rendered again")):
            self.assertEqual(width(self.loader("foo").load([("foo", 36)])[("foo", 36)]), 36)
        os.utime(path, (1, 1))                                          # the icon was replaced by an update
        self.loader("foo").load([("foo", 36)])
        self.assertEqual(len(self.cached()), 2)

    @unittest.skipUnless(Image, "needs Pillow")
    def test_half_written_cache_file_is_made_again(self):
        self.put("Main/64x64/apps/foo.png", png(64))
        self.loader("foo").load([("foo", 36)])
        path = os.path.join(self.dir, "cache", "tapdeck", "icons", self.cached()[0])
        with open(path, "r+b") as fh:
            fh.truncate(40)
        self.assertEqual(width(self.loader("foo").load([("foo", 36)])[("foo", 36)]), 36)

    def test_broken_files_do_not_cost_the_others_their_picture(self):
        self.put("Main/48x48/apps/bad.png", b"not a picture")
        self.put("Main/scalable/apps/worse.svg", b"<svg")
        self.put("Main/48x48/apps/good.png", png(48))
        res = self.loader("bad", "worse", "good").load([("bad", 36), ("worse", 36), ("gone", 36), ("good", 36)])
        self.assertEqual([k[0] for k, v in res.items() if v], ["good"])

    def test_without_pillow(self):
        self.put("Main/64x64/apps/foo.png", png(64))
        with mock.patch.dict(sys.modules, {"PIL": None}):
            res = self.loader("foo").load([("foo", 36)])
        self.assertEqual(width(res[("foo", 36)]), 64)                   # Tk shrinks it later
        self.assertEqual(self.cached(), [])

    def test_svg_is_rendered_once(self):
        self.put("Main/scalable/apps/foo.svg", SVG)
        done = mock.Mock(returncode=0, stdout=png(36))
        with mock.patch.object(appicons.shutil, "which", lambda n: "/usr/bin/" + n), \
                mock.patch.object(appicons.subprocess, "run", return_value=done) as run:
            for _ in range(2):
                self.assertEqual(self.loader("foo").load([("foo", 36)])[("foo", 36)], png(36))
        self.assertEqual(run.call_count, 1)

    def test_svg_without_rsvg_uses_one_helper_for_all(self):
        for n in ("a", "b"):
            self.put(f"Main/scalable/apps/{n}.svg", SVG)
        with mock.patch.object(appicons.shutil, "which", lambda n: None), \
                mock.patch.object(appicons, "gdk_render", side_effect=lambda jobs: [png(36), None][:len(jobs)]) as helper:
            res = self.loader("a", "b").load([("a", 36), ("b", 36)])
        self.assertEqual(helper.call_count, 1)
        self.assertTrue(res[("a", 36)])
        self.assertIsNone(res[("b", 36)])

    @unittest.skipUnless(shutil.which("rsvg-convert"), "needs rsvg-convert")
    def test_real_rsvg(self):
        self.put("Main/scalable/apps/foo.svg", SVG)
        self.assertEqual(width(self.loader("foo").load([("foo", 36)])[("foo", 36)]), 36)

    def test_real_gdkpixbuf_helper(self):
        import subprocess
        py = shutil.which("python3")
        check = "import gi; gi.require_version('GdkPixbuf', '2.0'); from gi.repository import GdkPixbuf"
        if os.name != "posix" or not py or subprocess.run([py, "-c", check], capture_output=True).returncode:
            self.skipTest("needs python3-gi")
        good, bad = self.put("good.png", png(64)), self.put("bad.png", b"no")
        res = appicons.gdk_render([(bad, 36), (good, 36)])
        self.assertIsNone(res[0])
        self.assertEqual(width(res[1]), 36)


@unittest.skipUnless(os.path.isfile("/usr/share/icons/hicolor/index.theme"), "needs installed icon themes")
class InstalledThemeTests(unittest.TestCase):
    def test_real_index_files(self):
        ld = appicons.Loader([], theme="Adwaita")
        self.assertIn(("48x48/apps", 48, False), ld._folders("hicolor"))
        self.assertTrue([f for f in ld._folders("hicolor") if f[0] == "scalable/apps" and f[2]])
        self.assertEqual(ld.chain()[-1], "hicolor")
        if os.path.isfile("/usr/share/icons/Adwaita/index.theme"):
            self.assertEqual(ld.chain()[0], "Adwaita")


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class RowTests(Base):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": os.path.join(self.dir, "config")})
        env.start()
        self.addCleanup(env.stop)
        from tapdeck.app import Tapdeck
        self.tk = tk.Tk()
        self.errors = []
        self.tk.report_callback_exception = lambda *a: self.errors.append(a[1])
        self.app = Tapdeck(self.tk, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.addCleanup(self.app.shutdown)
        self.app.s.set("welcomed", True)
        self.app.s.set("animations", False)
        self.app.is_away = lambda: False                 # the test window may not get the focus

    def pump(self, seconds):
        self.tk.after(int(seconds * 1000), self.tk.quit)
        self.tk.mainloop()

    def wait(self, cond, seconds=15):
        for _ in range(int(seconds * 20)):
            if cond():
                return
            self.pump(0.05)
        self.fail("timed out")

    def rows(self):
        from tapdeck.ui import Row
        out = {}

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, Row):
                    out[c.title] = c
                walk(c)
        walk(self.app.body)
        return out

    def drawn(self, row):
        return "image" in [row.type(i) for i in row.find_all()]

    def loaded(self):
        return not self.app.icons.waiting and not self.app.icons._busy

    def test_rows_get_pictures_and_keep_them_after_a_rebuild(self):
        app = self.app
        app.go("all", direction=0)
        self.assertIsNone(self.rows()["GIMP"].picture)                   # first the default icon
        self.wait(lambda: len(self.rows()) == len(app.apps) and self.loaded())
        self.assertTrue(self.drawn(self.rows()["GIMP"]))
        self.assertFalse(self.drawn(self.rows()["nmap"]), "no icon: the terminal icon")
        pics, names = dict(app.icons.pics), len(self.tk.tk.splitlist(self.tk.tk.call("image", "names")))
        app._set("theme", "light" if app.s["theme"] != "light" else "dark")        # destroys all widgets
        row = self.rows()["GIMP"]
        self.assertIs(row.picture, pics[("tapdeck-paint", 36)], "there at once, the same picture")
        self.pump(0.5)
        self.assertTrue(self.drawn(row))
        self.assertEqual(len(self.tk.tk.splitlist(self.tk.tk.call("image", "names"))), names)
        self.assertEqual(self.errors, [])

    def test_real_loader_small_png_without_pillow_and_broken_picture(self):
        app = self.app
        self.make_theme("Main")
        self.put("Main/64x64/apps/good.png", png(64))
        self.put("Main/64x64/apps/bad.png", appicons.PNG_START + b"rubbish" + appicons.PNG_END)
        app.icon_loader = lambda names: self.loader(*names)
        app.icons.reset(["good", "bad"])
        got = []
        with mock.patch.dict(sys.modules, {"PIL": None}):
            for n in ("good", "bad", "gone"):
                app.icons.show(app.body, n, 36, lambda img, n=n: got.append((n, img.width())))
            self.wait(self.loaded)
        self.assertEqual(got, [("good", 32)])
        self.assertIn(("bad", 36), app.icons.pics)                      # remembered: not tried again
        self.assertEqual(self.errors, [])

    def test_page_left_before_its_pictures_are_ready(self):
        app = self.app
        app.go("all", direction=0)
        app.go("system", direction=0)
        self.wait(self.loaded)
        self.assertEqual(app.icons.pics, {}, "nothing is rendered for rows that are gone")
        self.assertEqual(self.errors, [])

    def test_app_page_shows_the_picture(self):
        app = self.app
        app.go("app", app_id="vlc", direction=0)
        self.wait(lambda: app.icons.get("tapdeck-play", 40))
        app.go("app", app_id="htop", direction=0)                       # has none
        self.pump(0.2)
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
