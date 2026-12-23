import argparse
import sys


def main():
    ap = argparse.ArgumentParser(prog="tapdeck", description="Touch launcher for the PocketTerm35")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--fullscreen", action="store_true", help="force full screen")
    g.add_argument("--windowed", action="store_true", help="force a 640x480 window")
    ap.add_argument("--preview", action="store_true",
                    help="try the UI on any PC with sample apps, Wi-Fi and Bluetooth data; changes nothing")
    ap.add_argument("--doctor", action="store_true", help="print what Tapdeck detects on this machine and exit")
    ap.add_argument("--restart", action="store_true",
                    help="end the running Tapdeck (even a frozen one) and start a new one (Ctrl+Alt+R)")
    args = ap.parse_args()
    if args.restart:
        from .rescue import restart_running
        restart_running()
        return
    if args.doctor:
        from .doctor import main as doctor
        doctor()
        return
    # Tk gets the processor back from a busy thread after 0.5 ms, not after 5: it gives it away at every single call
    sys.setswitchinterval(0.0005)
    if not args.preview:
        from . import catalog
        args.menu = catalog.read_ahead()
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
