"""Files: copy / move into another folder never overwrites and never puts a folder inside itself."""
import errno
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.parse
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import files  # noqa: E402


class PasteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        os.makedirs(os.path.join(self.d, "a", "sub"))
        os.makedirs(os.path.join(self.d, "b"))
        with open(os.path.join(self.d, "a", "notes.txt"), "w") as fh:
            fh.write("hi")

    def tearDown(self):
        self.tmp.cleanup()

    def test_copy_twice_gets_new_names(self):
        src, b = os.path.join(self.d, "a", "notes.txt"), os.path.join(self.d, "b")
        self.assertEqual(files.paste("copy", src, b), (True, os.path.join(b, "notes.txt")))
        self.assertEqual(files.paste("copy", src, b), (True, os.path.join(b, "notes (2).txt")))
        self.assertTrue(os.path.exists(src))

    def test_move_and_folder_rules(self):
        a, b = os.path.join(self.d, "a"), os.path.join(self.d, "b")
        self.assertFalse(files.paste("copy", a, os.path.join(a, "sub"))[0])      # not into itself
        self.assertFalse(files.paste("move", os.path.join(a, "notes.txt"), a)[0])  # already there
        ok, new = files.paste("move", a, b)
        self.assertTrue(ok)
        self.assertTrue(os.path.isfile(os.path.join(new, "notes.txt")))
        self.assertFalse(os.path.exists(a))
        self.assertFalse(files.paste("copy", a, b)[0])                            # gone

    def test_free_name_dotfile(self):
        open(os.path.join(self.d, "b", ".bashrc"), "w").close()
        self.assertEqual(files.free_name(os.path.join(self.d, "b"), ".bashrc"), ".bashrc (2)")


    def test_mount_of_plugged_drive(self):
        m = os.path.join(self.d, "mounts")
        with open(m, "w") as fh:
            fh.write("/dev/mmcblk0p2 / ext4 rw 0 0\n/dev/sdb1 /media/kali/MY\\040STICK vfat rw 0 0\n")
        self.assertEqual(files.mount_of("sdb", m), "/media/kali/MY STICK")
        self.assertIsNone(files.mount_of("sdc", m))


    def test_file_search_index(self):
        os.makedirs(os.path.join(self.d, ".hidden"))
        open(os.path.join(self.d, ".hidden", "notes-secret.txt"), "w").close()
        deep = os.path.join(self.d, "1", "2", "3", "4")
        os.makedirs(deep)
        open(os.path.join(deep, "notes-deep.txt"), "w").close()
        idx = files.index_names(self.d)
        names = [n for n, _ in files.find_names(idx, "notes")]
        self.assertEqual(names, ["notes.txt"])                 # hidden folders and very deep ones skipped
        self.assertEqual(files.find_names(idx, "n"), [])        # one letter: too vague


POSIX = os.name == "posix"
ROOT = POSIX and os.geteuid() == 0


class Base(unittest.TestCase):
    """Two folders, `a` with things in it and `b`. other_drive(): a rename from a to b is refused, as between drives."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = os.path.realpath(self.tmp.name)
        self.a, self.b = self.p("a"), self.p("b")
        self.w("a/one.txt", "one")
        self.w("a/sub/two.txt", "two")
        os.mkdir(self.b)

    def tearDown(self):
        self.tmp.cleanup()

    def p(self, rel):
        return os.path.join(self.d, *rel.split("/"))

    def w(self, rel, text="x"):
        os.makedirs(os.path.dirname(self.p(rel)), exist_ok=True)
        with open(self.p(rel), "w") as fh:
            fh.write(text)
        return self.p(rel)

    def r(self, *parts):
        with open(os.path.join(*parts)) as fh:
            return fh.read()

    def link(self, target, rel, folder=False):
        try:
            os.symlink(target, self.p(rel), target_is_directory=folder)
        except (OSError, NotImplementedError):
            self.skipTest("no links here")
        return self.p(rel)

    def tree(self, top):
        return sorted(os.path.relpath(os.path.join(c, n), top).replace(os.sep, "/")
                      for c, ds, fs in os.walk(top) for n in ds + fs)

    def other_drive(self, to=None):
        real, to = os.rename, to or self.b

        def rename(src, dst):
            if os.path.dirname(dst).startswith(to) and not os.path.dirname(src).startswith(to):
                raise OSError(errno.EXDEV, "Invalid cross-device link")
            real(src, dst)
        return mock.patch("tapdeck.files.os.rename", rename)


class CompleteOrNothing(Base):
    def test_drive_runs_full(self):
        """The copy stops half way: no half file, no hidden rest, the source untouched."""
        def full(src, dst, **k):
            with open(dst, "w") as fh:
                fh.write("ha")
            raise OSError(errno.ENOSPC, "No space left on device")
        for mode in ("copy", "move"):
            for src in ("a/one.txt", "a"):
                with self.subTest(mode=mode, src=src), self.other_drive(), \
                        mock.patch("tapdeck.files.shutil.copy2", full):
                    self.assertEqual(files.paste(mode, self.p(src), self.b), (False, "No space left on device"))
                    self.assertEqual(os.listdir(self.b), [])
                    self.assertEqual(self.tree(self.a), ["one.txt", "sub", "sub/two.txt"])
                    self.assertEqual(self.r(self.a, "one.txt"), "one")

    def test_a_drive_without_rights_and_dates(self):
        def no_rights(src, dst, **k):
            shutil.copyfile(src, dst)
            raise PermissionError(errno.EPERM, "Operation not permitted")
        with mock.patch("tapdeck.files.shutil.copy2", no_rights):
            for src in ("a", "a/one.txt"):
                self.assertEqual(files.paste("copy", self.p(src), self.b)[0], True)
        self.assertEqual((self.r(self.b, "one.txt"), self.r(self.b, "a/one.txt")), ("one", "one"))

    def test_real_name_only_when_complete(self):
        seen, real = [], shutil.copy2

        def copy2(src, dst, **k):
            seen.append(os.listdir(self.b))
            return real(src, dst, **k)
        with mock.patch("tapdeck.files.shutil.copy2", copy2):
            self.assertTrue(files.paste("copy", self.a, self.b)[0])
        self.assertTrue(seen and all(n.startswith(".tapdeck-") for names in seen for n in names), seen)
        self.assertEqual(os.listdir(self.b), ["a"])

    def test_name_taken_during_the_copy(self):
        real = shutil.copy2

        def copy2(src, dst, **k):
            self.w("b/one.txt", "someone else's")
            return real(src, dst, **k)
        with mock.patch("tapdeck.files.shutil.copy2", copy2):
            ok, new = files.paste("copy", self.p("a/one.txt"), self.b)
        self.assertEqual((ok, os.path.basename(new)), (True, "one (2).txt"))
        self.assertEqual(self.r(self.b, "one.txt"), "someone else's")

    def test_unexpected_error_cleans_up_too(self):
        with mock.patch("tapdeck.files.shutil.copy2", side_effect=RecursionError("too deep")):
            self.assertEqual(files.paste("copy", self.a, self.b), (False, "too deep"))
        self.assertEqual(os.listdir(self.b), [])


class NamesOnTheDrive(Base):
    def test_only_the_case_differs(self):
        """README and readme (or two folders) on a drive that ignores case: the first copy stays, a move deletes nothing."""
        real_list = os.listdir
        same = lambda f: os.path.basename(f).lower() in [n.lower() for n in real_list(os.path.dirname(f))]
        for names, inner in ((("README", "readme"), ""), (("Docs", "docs"), "/x.txt")):
            src = self.p("a/sub/" + names[0].lower() + "-both")
            for n in names:
                self.w(f"a/sub/{os.path.basename(src)}/{n}{inner}", "same size")
            for mode in ("copy", "move"):
                with self.subTest(names=names, mode=mode), self.other_drive(), \
                        mock.patch("tapdeck.files.os.listdir", lambda d: list(names) if d == src else real_list(d)), \
                        mock.patch("tapdeck.files.os.path.lexists", lambda f: os.path.isdir(os.path.dirname(f)) and same(f)):
                    ok, msg = files.paste(mode, src, self.b)
                self.assertEqual(ok, "partly")
                self.assertIn("1 item could not be copied (" + files.TWIN_NAMES, msg)
                self.assertEqual("original was kept" in msg, mode == "move")
                self.assertEqual(self.r(src, *(names[0] + inner).split("/")), "same size")
                self.assertEqual(self.r(src, *(names[1] + inner).split("/")), "same size")
                self.assertEqual(self.r(self.b, os.path.basename(src), *(names[0] + inner).split("/")), "same size")

    def test_name_the_drive_cant_store(self):
        """Said before the copy, not after it."""
        real = os.mkdir

        def mkdir(f, *a):
            if os.path.basename(f) == "one.txt":
                raise OSError(errno.EINVAL, os.strerror(errno.EINVAL), "x/10:30.pcap")
            real(f, *a)
        with self.other_drive(), mock.patch("tapdeck.files.os.mkdir", mkdir), mock.patch("tapdeck.files._copy") as copy:
            for mode in ("copy", "move"):
                self.assertEqual(files.paste(mode, self.p("a/one.txt"), self.b), (False, files.CANT_STORE))
            copy.assert_not_called()
        self.assertEqual(os.listdir(self.b), [])
        self.assertEqual(files._why(OSError(errno.EINVAL, "Not a normal file", "a:b")), "Not a normal file")
        self.assertEqual(files._why(OSError(errno.EINVAL, os.strerror(errno.EINVAL), "ab")), os.strerror(errno.EINVAL))


class StoppedCopies(Base):
    def start(self, mode, src):
        """A copy that waits in the middle of a file. Returns (go on, thread, result)."""
        go_on, inside, res, real = threading.Event(), threading.Event(), [], shutil.copy2

        def copy2(s, d, **k):
            real(s, d, **k)
            inside.set()
            go_on.wait(20)
        for m in (self.other_drive(), mock.patch("tapdeck.files.shutil.copy2", copy2)):
            m.start()
            self.addCleanup(m.stop)
        t = threading.Thread(target=lambda: res.append(files.paste(mode, src, self.b)), daemon=True)
        t.start()
        self.addCleanup(t.join, 20)
        self.addCleanup(go_on.set)
        self.assertTrue(inside.wait(20))
        return go_on, t, res

    def test_tapdeck_closes(self):
        for src in ("a", "a/one.txt"):
            with self.subTest(src=src):
                go_on, t, res = self.start("move", self.p(src))
                self.assertTrue(files.busy())
                files.stop_copies(wait=0.05)            # stuck in a big file: removed from outside
                self.assertEqual(os.listdir(self.b), [])
                go_on.set()
                t.join(20)
                self.assertIs(res[0][0], False)
                self.assertFalse(files.busy())
                self.assertEqual(os.listdir(self.b), [], "and it does not come back")
                self.assertEqual(self.tree(self.a), ["one.txt", "sub", "sub/two.txt"])

    def test_no_real_name_after_the_stop(self):
        real = files._to_disk

        def stopped(done):
            real(done)
            for stop in files._jobs.values():
                stop.set()
        with self.other_drive(), mock.patch("tapdeck.files._to_disk", stopped):
            self.assertEqual(files.paste("move", self.a, self.b), (False, "The copy was stopped"))
        self.assertEqual(os.listdir(self.b), [])
        self.assertEqual(self.tree(self.a), ["one.txt", "sub", "sub/two.txt"])

    def test_leftovers(self):
        me = os.getpid()
        alive, dead, own = ".tapdeck-11-1.part", ".tapdeck-22-7.part", f".tapdeck-{me}-3.part"
        for n in (alive, own, ".tapdeck-22-7.part.txt", "tapdeck-22-7.part"):
            self.w("b/" + n)
        self.w(f"b/{dead}/sub/x")
        before = sorted(os.listdir(self.b))
        root = os.path.realpath(self.d)
        real = os.listdir
        with mock.patch("tapdeck.files._alive", lambda pid: pid in (11, 33)), \
                mock.patch("tapdeck.rescue._is_tapdeck", lambda pid: pid == 11), \
                mock.patch("tapdeck.files.os.listdir", lambda d: ["11", "33"] if d == "/proc" else real(d)):
            for mounts in ([], [(root, "ext4"), (self.b, "fuse.sshfs")]):      # unknown, or a share
                with mock.patch("tapdeck.files._mounts", lambda: mounts):
                    self.assertEqual(files.clean_leftovers(self.b), 0)
            self.assertEqual(sorted(os.listdir(self.b)), before)
            with mock.patch("tapdeck.files._mounts", lambda: [(root, "fuse.sshfs"), (self.b, "vfat")]):
                with mock.patch.dict(files._jobs, {os.path.join("other", "way", own): threading.Event()}):
                    self.assertEqual(files.clean_leftovers(self.b), 1)
                self.assertTrue(os.path.exists(self.p("b/" + own)), "this one is still being copied")
                self.assertEqual(files.clean_leftovers(self.b), 1)
        self.assertEqual(sorted(os.listdir(self.b)), sorted([alive, ".tapdeck-22-7.part.txt", "tapdeck-22-7.part"]))
        self.assertEqual(files.clean_leftovers(self.p("missing")), 0)

    @unittest.skipUnless(POSIX, "process numbers (Linux)")
    def test_alive(self):
        import subprocess
        child = subprocess.Popen([sys.executable, "-c", ""])
        child.wait()
        self.assertTrue(files._alive(os.getpid()))
        self.assertFalse(files._alive(child.pid))


class MoveBetweenDrives(Base):
    def test_folder_arrives_and_original_goes(self):
        with self.other_drive():
            self.assertEqual(files.paste("move", self.a, self.b), (True, self.p("b/a")))
        self.assertFalse(os.path.exists(self.a))
        self.assertEqual(self.tree(self.b), ["a", "a/one.txt", "a/sub", "a/sub/two.txt"])

    def test_not_on_the_drive_yet(self):
        """Writing it out fails, or it arrived short: the original stays, the copy goes."""
        with self.other_drive(), mock.patch("tapdeck.files._to_disk", side_effect=OSError(errno.EIO, "I/O error")):
            self.assertEqual(files.paste("move", self.a, self.b), (False, "I/O error"))

        def short(src, dst, **k):
            open(dst, "w").close()
        with self.other_drive(), mock.patch("tapdeck.files.shutil.copy2", short):
            ok, msg = files.paste("move", self.p("a/one.txt"), self.b)
        self.assertFalse(ok)
        self.assertIn("did not arrive whole", msg)
        self.assertEqual(os.listdir(self.b), [])
        self.assertEqual(self.r(self.a, "one.txt"), "one")

    def test_only_what_was_copied_is_deleted(self):
        real = files._to_disk

        def meanwhile(done):
            real(done)
            self.w("a/sub/new.txt", "came later")
            self.w("a/one.txt", "changed later")
        with self.other_drive(), mock.patch("tapdeck.files._to_disk", meanwhile):
            ok, msg = files.paste("move", self.a, self.b)
        self.assertEqual(ok, "partly")
        self.assertIn("could not be removed", msg)
        self.assertEqual(self.tree(self.a), ["one.txt", "sub", "sub/new.txt"])
        self.assertEqual(self.r(self.b, "a", "one.txt"), "one")

    def test_no_start_when_the_original_cant_go(self):
        """No permission or write-protected: nothing is copied, not even for a folder deep inside."""
        real = os.access
        for locked in (self.a, self.p("a/sub")):
            with self.subTest(locked=locked), self.other_drive(), mock.patch(
                    "tapdeck.files.os.access", lambda f, m: False if f == locked else real(f, m)), \
                    mock.patch("tapdeck.files._copy") as copy:
                src = self.p("a/one.txt") if locked == self.a else self.a
                ok, msg = files.paste("move", src, self.b)
                self.assertFalse(ok)
                self.assertIn("You may not remove", msg)
                copy.assert_not_called()
        self.assertEqual(os.listdir(self.b), [])

    def test_only_another_drive_means_copy(self):
        for no in (errno.EACCES, errno.EPERM, errno.EBUSY, errno.EROFS):
            with self.subTest(no=no), mock.patch("tapdeck.files.os.rename", side_effect=OSError(no, "no")), \
                    mock.patch("tapdeck.files._copy") as copy:
                self.assertEqual(files.paste("move", self.a, self.b), (False, "no"))
                copy.assert_not_called()

    def test_whole_drive_stays(self):
        real = os.path.ismount
        for drive in (self.a, self.p("a/sub")):
            with self.subTest(drive=drive), self.other_drive(), \
                    mock.patch("tapdeck.files.os.path.ismount", lambda f: f == drive or real(f)):
                self.assertFalse(files.paste("move", self.a, self.b)[0])
                self.assertFalse(files.delete(self.a)[0])
        self.assertEqual(self.tree(self.a), ["one.txt", "sub", "sub/two.txt"])
        self.assertEqual(os.listdir(self.b), [])

    def test_original_that_wont_go(self):
        real = os.unlink

        def unlink(f, *a, **k):
            if os.path.dirname(str(f)) == self.a:
                raise OSError(errno.EPERM, "Operation not permitted")
            return real(f, *a, **k)
        with self.other_drive(), mock.patch("tapdeck.files.os.unlink", unlink):
            ok, msg = files.paste("move", self.p("a/one.txt"), self.b)
        self.assertEqual(ok, "partly", "the copy is whole: it stays, and the message says so")
        self.assertEqual((self.r(self.a, "one.txt"), self.r(self.b, "one.txt")), ("one", "one"))


class Links(Base):
    def test_drive_without_links(self):
        self.link("one.txt", "a/link")
        for mode in ("copy", "move"):
            with self.subTest(mode=mode), self.other_drive(), \
                    mock.patch("tapdeck.files.os.symlink", side_effect=OSError(errno.EPERM, "Operation not permitted")):
                ok, msg = files.paste(mode, self.a, self.b)
            self.assertEqual(ok, "partly")
            self.assertIn("1 item could not be copied (links don't work on this drive)", msg)
            self.assertEqual("original was kept" in msg, mode == "move")
            self.assertEqual(self.r(self.a, "sub", "two.txt"), "two")
        self.assertEqual(sorted(os.listdir(self.b)), ["a", "a (2)"])
        self.assertEqual(self.tree(self.p("b/a")), ["one.txt", "sub", "sub/two.txt"])

    def test_into_itself_through_a_link(self):
        way = self.link(self.p("a/sub"), "way", folder=True)
        for mode in ("copy", "move"):
            self.assertEqual(files.paste(mode, self.a, way), (False, "A folder can't go inside itself"))
        self.assertEqual(self.tree(self.a), ["one.txt", "sub", "sub/two.txt"])
        same = self.link(self.a, "same", folder=True)
        self.assertEqual(files.paste("move", self.p("a/one.txt"), same), (False, "It is already here"))
        # the link itself may move into the folder it points to
        self.assertTrue(files.paste("move", way, self.p("a/sub"))[0])
        self.assertTrue(os.path.islink(self.p("a/sub/way")))

    def test_link_moves_as_link_to_another_drive(self):
        way = self.link(self.a, "way", folder=True)
        with self.other_drive():
            self.assertEqual(files.paste("move", way, self.b), (True, self.p("b/way")))
        self.assertTrue(os.path.islink(self.p("b/way")))
        self.assertFalse(os.path.lexists(way))
        self.assertEqual(self.tree(self.a), ["one.txt", "sub", "sub/two.txt"], "what it points to stays")

    def test_link_without_target_keeps_its_name(self):
        lost = self.link(self.p("missing"), "b/one.txt")
        self.assertEqual(files.free_name(self.b, "one.txt"), "one (2).txt")
        ok, new = files.paste("copy", self.p("a/one.txt"), self.b)
        self.assertEqual((ok, os.path.basename(new)), (True, "one (2).txt"))
        self.assertFalse(os.path.exists(self.p("missing")), "nothing was written through the link")
        self.assertFalse(files.rename(new, "one.txt")[0])
        self.assertTrue(os.path.islink(lost))
        self.assertTrue(files.paste("copy", lost, self.a)[0])          # and it can be copied and moved itself
        self.assertTrue(os.path.islink(self.p("a/one (2).txt")))
        self.assertTrue(files.paste("move", lost, self.p("a/sub"))[0])

    def test_delete_link_keeps_target(self):
        self.assertTrue(files.delete(self.link(self.a, "way", folder=True))[0])
        self.assertEqual(self.r(self.a, "one.txt"), "one")


class Rename(Base):
    def test_only_the_case_changes(self):
        """On a drive that ignores case (the lookup is faked, for Linux)."""
        src = self.w("b/PHOTO.JPG", "pic")
        real_exists, real_stat = os.path.lexists, os.lstat
        low = lambda f: src if f == self.p("b/photo.jpg") and os.listdir(self.b) == ["PHOTO.JPG"] else f
        with mock.patch("tapdeck.files.os.path.lexists", lambda f: real_exists(low(f))), \
                mock.patch("tapdeck.files.os.lstat", lambda f, **k: real_stat(low(f), **k)):
            self.assertEqual(files.rename(src, "photo.jpg"), (True, self.p("b/photo.jpg")))
        self.assertEqual(os.listdir(self.b), ["photo.jpg"])
        self.assertEqual(self.r(self.b, "photo.jpg"), "pic")

    def test_case_change_that_fails_goes_back(self):
        src, real, n = self.w("b/PHOTO.JPG", "pic"), os.rename, []

        def rename(a, b):
            n.append(1)
            if len(n) == 2:
                raise OSError(errno.EIO, "I/O error")
            real(a, b)
        with mock.patch("tapdeck.files._same_entry", return_value=True), \
                mock.patch("tapdeck.files.os.path.lexists", lambda f: f == self.p("b/photo.jpg")), \
                mock.patch("tapdeck.files.os.rename", rename):
            self.assertEqual(files.rename(src, "photo.jpg"), (False, "I/O error"))
        self.assertEqual(os.listdir(self.b), ["PHOTO.JPG"])

    def test_same_name_and_taken_name(self):
        one = self.p("a/one.txt")
        self.assertEqual(files.rename(one, "one.txt"), (True, one))
        self.assertFalse(files.rename(one, "sub")[0])
        try:
            os.link(one, self.p("a/hard.txt"))
        except OSError:
            return
        self.assertFalse(files.rename(one, "hard.txt")[0], "a hard link is a name of its own")


class Trash(Base):
    def setUp(self):
        super().setUp()
        self.t = self.p("data/Trash")
        for m in (mock.patch.dict(os.environ, {"XDG_DATA_HOME": self.p("data")}),
                  mock.patch("tapdeck.files.shutil.which", lambda n: None)):
            m.start()
            self.addCleanup(m.stop)

    def test_same_name_twice(self):
        for text in ("first", "second"):
            self.assertEqual(files.trash(self.w("a/x.txt", text)), (True, ""))
        self.assertEqual(self.tree(self.t), ["files", "files/x.txt", "files/x.txt.2", "info",
                                             "info/x.txt.2.trashinfo", "info/x.txt.trashinfo"])
        self.assertEqual(self.r(self.t, "files", "x.txt.2"), "second")
        self.assertIn("Path=" + urllib.parse.quote(self.p("a/x.txt")), self.r(self.t, "info", "x.txt.trashinfo"))

    def test_other_drive_asks_and_copies_nothing(self):
        with self.other_drive(self.t), mock.patch("tapdeck.files._copy") as copy:
            self.assertEqual(files.trash(self.a), (None, "This drive has no trash"))
            copy.assert_not_called()
        self.assertEqual(self.tree(self.t), ["files", "info"], "no entry for something that is not there")
        self.assertEqual(self.tree(self.a), ["one.txt", "sub", "sub/two.txt"])
        self.assertEqual(files.delete(self.a), (True, ""))
        self.assertEqual(sorted(os.listdir(self.d)), ["b", "data"])

    def test_refused(self):
        real = os.access
        with mock.patch("tapdeck.files.os.access", lambda f, m: False if f == self.a else real(f, m)):
            ok, msg = files.trash(self.p("a/one.txt"))
        self.assertIs(ok, False)
        self.assertIn("You may not remove it", msg)
        with mock.patch("tapdeck.files.os.rename", side_effect=OSError(errno.EACCES, "Permission denied")):
            self.assertEqual(files.trash(self.a), (False, "Permission denied"))
        with mock.patch("tapdeck.files.os.path.ismount", lambda f: f == self.a):
            self.assertEqual(files.trash(self.a), (False, files.WHOLE_DRIVE))
        self.assertEqual(self.tree(self.t), ["files", "info"])
        self.assertEqual(self.r(self.a, "one.txt"), "one")

    def test_drive_inside_stays(self):
        """A share or stick connected somewhere in the folder must not go to the trash with it."""
        table = self.w("mounts", "/dev/sda1 / ext4 rw 0 0\nhost:/x %s fuse.sshfs rw 0 0\n"
                       % self.p("a/sub/my share").replace("\\", "\\134").replace(" ", "\\040"))
        with mock.patch("tapdeck.files.MOUNTS", table):
            self.assertEqual(files._mounts(), [("/", "ext4"), (self.p("a/sub/my share"), "fuse.sshfs")])
            for do in (files.trash, files.delete):
                self.assertEqual(do(self.a), (False, "A drive is connected inside this folder (my share)"))
            self.assertEqual(self.tree(self.a), ["one.txt", "sub", "sub/two.txt"])
            self.assertEqual(files.trash(self.p("a/one.txt")), (True, ""))
        with mock.patch("tapdeck.files._mounts", lambda: [(self.a, "ext4")]):      # mounted a second time
            self.assertEqual(files.delete(self.a), (False, files.WHOLE_DRIVE))

    def test_gio_busy_is_no_reason_to_go_on(self):
        with mock.patch("tapdeck.files.shutil.which", lambda n: n), \
                mock.patch("tapdeck.files.run_user", return_value=(124, "gio timed out")):
            self.assertIs(files.trash(self.a)[0], False)
        self.assertTrue(os.path.exists(self.a))

    @unittest.skipUnless(sys.platform == "linux", "names that aren't UTF-8 (Linux)")
    def test_old_latin1_name(self):
        raw = os.path.join(os.fsencode(self.a), b"gr\xfc\xdfe.txt")
        open(raw, "w").close()
        name = os.fsdecode(raw)
        self.assertTrue(files.paste("copy", name, self.b)[0])
        self.assertEqual(files.trash(name), (True, ""))
        info = os.listdir(os.path.join(self.t, "info"))
        with open(os.path.join(self.t, "info", info[0]), encoding="utf-8") as fh:
            self.assertIn("gr%FC%DFe.txt", fh.read())


@unittest.skipUnless(POSIX, "real permissions and pipes (Linux)")
class RealLinux(Base):
    @unittest.skipIf(ROOT, "root may do everything")
    def test_real_permissions(self):
        os.chmod(self.p("a/sub"), 0o555)         # (the temp folder's clean-up copes with that)
        with self.other_drive():
            self.assertFalse(files.paste("move", self.a, self.b)[0])
            self.assertFalse(files.paste("move", self.p("a/sub/two.txt"), self.b)[0])
        self.assertEqual(os.listdir(self.b), [])
        self.assertEqual(files.paste("copy", self.a, self.b), (True, self.p("b/a")))      # copying is fine
        os.chmod(self.p("b/a/sub"), 0o755)
        # a read-only folder in an unfinished copy goes away as well
        real, listdir = shutil.copy2, os.listdir

        def full(src, dst, **k):
            if src.endswith("z.txt"):
                raise OSError(errno.ENOSPC, "full")
            return real(src, dst, **k)
        self.w("a/z.txt")
        with mock.patch("tapdeck.files.shutil.copy2", full), \
                mock.patch("tapdeck.files.os.listdir", lambda d: sorted(listdir(d))):
            self.assertFalse(files.paste("copy", self.a, self.b)[0])
        self.assertEqual(os.listdir(self.b), ["a"])

    def test_pipe_is_not_read(self):
        os.mkfifo(self.p("a/pipe"))
        self.assertFalse(files.paste("copy", self.p("a/pipe"), self.b)[0])
        self.assertEqual(files.paste("copy", self.a, self.b)[0], "partly")
        self.assertEqual(self.tree(self.p("b/a")), ["one.txt", "sub", "sub/two.txt"])


class DriveTests(Base):
    def test_drives_before_leftover_folders(self):
        for d in ("a-leftover", "stick1", "stick2"):
            os.makedirs(self.p("media/" + d))
        media = f"/media/{os.environ.get('USER') or os.path.basename(files.home())}"
        real_dir, real_list = os.path.isdir, os.listdir
        here = lambda f: self.p("media") + f[len(media):] if str(f).startswith(media) else f
        with mock.patch("tapdeck.files.os.path.isdir", lambda f: real_dir(here(f))), \
                mock.patch("tapdeck.files.os.listdir", lambda f: real_list(here(f))), \
                mock.patch("tapdeck.files.os.path.ismount", lambda f: "stick" in f), \
                mock.patch("tapdeck.files.shutil.which", lambda n: None):
            self.assertEqual([n for n, _ in files.places()][-3:], ["stick1", "stick2", "a-leftover"])

    def eject(self, answers):
        calls = []

        def run(argv, timeout=20):
            calls.append((argv[0], timeout))
            return answers[argv[0]]
        with mock.patch("tapdeck.files.shutil.which", lambda n: n), mock.patch("tapdeck.files.run_user", run):
            return files.eject("/media/kali/STICK"), calls

    def test_eject_still_writing(self):
        (ok, msg), calls = self.eject({"gio": (124, "gio timed out")})
        self.assertFalse(ok)
        self.assertIn("don't unplug it yet", msg)
        self.assertEqual([c[0] for c in calls], ["gio"], "no other tool is tried on top")
        self.assertGreaterEqual(calls[0][1], 300)
        (ok, msg), _ = self.eject({"gio": (1, "no"), "findmnt": (0, "/dev/sda1\n"), "udisksctl": (124, "")})
        self.assertIn("don't unplug it yet", msg)

    def test_eject_while_something_is_open(self):
        long = ("Error unmounting /dev/sda1: GDBus.Error:org.freedesktop.UDisks2.Error.DeviceBusy: "
                "Error unmounting /dev/sda1: target is busy")
        ok, msg = self.eject({"gio": (1, "no"), "findmnt": (0, "/dev/sda1"), "udisksctl": (1, long)})[0]
        self.assertFalse(ok)
        self.assertIn("still open", msg)
        self.assertLessEqual(len(msg), 110, "the page cuts it there")
        # unmounted, but the second partition of the stick is not
        run = lambda argv, timeout=20: {"gio": (1, "no"), "findmnt": (0, "/dev/sda1")}.get(argv[0]) or \
            ((0, "") if argv[1] == "unmount" else (1, "Error.DeviceBusy: /dev/sda2 is mounted"))
        with mock.patch("tapdeck.files.shutil.which", lambda n: n), mock.patch("tapdeck.files.run_user", run):
            ok, msg = files.eject("/media/kali/STICK")
        self.assertFalse(ok)
        self.assertIn("Another part", msg)

    def test_eject_says_what_gio_said(self):
        self.assertEqual(self.eject({"gio": (1, "gio: busy"), "findmnt": (1, "")})[0], (False, "gio: busy"))
        self.assertEqual(self.eject({"gio": (1, "no"), "findmnt": (0, "/dev/sda1"), "udisksctl": (0, "")})[0], (True, ""))


if __name__ == "__main__":
    unittest.main()
