"""Files: copy / move into another folder never overwrites and never puts a folder inside itself."""
import os
import sys
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
