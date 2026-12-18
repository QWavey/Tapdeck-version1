import argparse
import sys


def main():
    ap = argparse.ArgumentParser(prog="tapdeck", description="Touch launcher for the PocketTerm35")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--fullscreen", action="store_true", help="force full screen")
    g.add_argument("--windowed", action="store_true", help="force a 640x480 window")
    ap.add_argument("--preview", action="store_true",
                    help="try the UI on any PC with sample apps, Wi-Fi and Bluetooth data; changes nothing")
    args = ap.parse_args()
    try:
        import tkinter as tk
    except ImportError:
        sys.exit("Tkinter is missing. Install it: sudo apt install python3-tk")
    from .app import Tapdeck
    root = tk.Tk(className="Tapdeck")
    Tapdeck(root, args)
    root.mainloop()


if __name__ == "__main__":
    main()
