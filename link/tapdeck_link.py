"""Tapdeck Link: see and control the PocketTerm35 from a PC (Windows, Linux, macOS).

Finds PocketTerms that share their screen (Tapdeck → System → Share screen) on the local
network, or connects to an address you type. Mouse, wheel and keyboard go to the
PocketTerm. Needs only Python 3 with Tk (python.org installers include it)."""
import json
import os
import socket
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rfb  # noqa: E402

BEACON_PORT = 47035
BG, TILE, FG, MUT, ACC = "#17181b", "#25272b", "#ebe8e2", "#8f9399", "#f2c200"
FONT = ("Segoe UI", 11) if sys.platform == "win32" else ("DejaVu Sans", 11)
BOLD = (FONT[0], 11, "bold")
TITLE = (FONT[0], 16, "bold")


class Discovery(threading.Thread):
    """Collects UDP beacons: {"tapdeck": 1, "name", "port", "version"}."""

    def __init__(self):
        super().__init__(daemon=True)
        self.found = {}          # ip -> (info, last_seen)

    def run(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("", BEACON_PORT))
        except OSError:
            return
        while True:
            try:
                data, (ip, _) = s.recvfrom(2048)
                info = json.loads(data.decode("utf-8"))
                if info.get("tapdeck") == 1:
                    self.found[ip] = (info, time.time())
            except (OSError, ValueError):
                continue

    def current(self):
        now = time.time()
        return [(ip, info) for ip, (info, seen) in sorted(self.found.items()) if now - seen < 8]


class LinkApp:
    def __init__(self, root):
        self.root = root
        root.title("Tapdeck Link")
        root.configure(bg=BG)
        root.minsize(420, 300)
        self.client = None
        self.disc = Discovery()
        self.disc.start()
        self.home()

    # ---------------- connect screen
    def clear(self):
        for w in self.root.winfo_children():
            w.destroy()

    def home(self, message=""):
        self.clear()
        self.root.geometry("520x420")
        f = tk.Frame(self.root, bg=BG, padx=18, pady=14)
        f.pack(fill="both", expand=True)
        tk.Label(f, text="Tapdeck Link", bg=BG, fg=FG, font=TITLE, anchor="w").pack(fill="x")
        tk.Label(f, text="On the PocketTerm: Tapdeck → System → Share screen. It appears here by itself when "
                         "both are on the same network (or the PC joined the PocketTerm's hotspot).",
                 bg=BG, fg=MUT, font=FONT, wraplength=470, justify="left", anchor="w").pack(fill="x", pady=(4, 10))
        if message:
            tk.Label(f, text=message, bg=BG, fg="#f0524f", font=BOLD, wraplength=470, justify="left",
                     anchor="w").pack(fill="x", pady=(0, 8))
        self.list = tk.Frame(f, bg=BG)
        self.list.pack(fill="x")
        tk.Label(f, text="Or connect to an address", bg=BG, fg=MUT, font=FONT, anchor="w").pack(fill="x", pady=(12, 2))
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x")
        self.addr = tk.Entry(row, font=FONT, bg=TILE, fg=FG, insertbackground=ACC, relief="flat")
        self.addr.pack(side="left", fill="x", expand=True, ipady=6)
        self.addr.insert(0, "192.168.")
        self._btn(row, "Connect", lambda: self.ask_password(self.addr.get().strip())).pack(side="left", padx=(8, 0))
        self._list_token = object()          # only the newest start screen keeps refreshing
        self._refresh_list(self._list_token)

    def _btn(self, parent, text, cmd, primary=True):
        return tk.Button(parent, text=text, command=cmd, font=BOLD, relief="flat", cursor="hand2",
                         bg=ACC if primary else TILE, fg="#141414" if primary else FG,
                         activebackground="#d9ae00", padx=14, pady=6)

    def _refresh_list(self, token):
        if token is not self._list_token or not self.list.winfo_exists() or self.client:
            return
        for w in self.list.winfo_children():
            w.destroy()
        devs = self.disc.current()
        if not devs:
            tk.Label(self.list, text="Looking for PocketTerms…", bg=BG, fg=MUT, font=FONT, anchor="w").pack(fill="x")
        for ip, info in devs:
            r = tk.Frame(self.list, bg=TILE, padx=10, pady=8)
            r.pack(fill="x", pady=3)
            tk.Label(r, text=info.get("name", ip), bg=TILE, fg=FG, font=BOLD, anchor="w").pack(side="left")
            tk.Label(r, text=f"  {ip} · Tapdeck {info.get('version', '?')}", bg=TILE, fg=MUT, font=FONT).pack(side="left")
            self._btn(r, "Connect", lambda ip=ip, port=info.get("port", 5900): self.ask_password(f"{ip}:{port}")).pack(side="right")
        self.root.after(1500, self._refresh_list, token)

    def ask_password(self, address):
        if not address:
            return
        host, _, port = address.partition(":")
        win = tk.Toplevel(self.root, bg=BG, padx=16, pady=14)
        win.title("Password")
        win.transient(self.root)
        tk.Label(win, text=f"Screen-sharing password shown on the PocketTerm ({host})", bg=BG, fg=FG,
                 font=FONT).pack(anchor="w")
        pw = tk.Entry(win, show="•", font=FONT, bg=TILE, fg=FG, insertbackground=ACC, relief="flat")
        pw.pack(fill="x", pady=8, ipady=5)
        pw.focus_set()

        def go(e=None):
            p = pw.get()
            win.destroy()
            self.connect(host, int(port or 5900), p)
        pw.bind("<Return>", go)
        self._btn(win, "Connect", go).pack(anchor="e")

    # ---------------- viewer
    def connect(self, host, port, password):
        self.clear()
        tk.Label(self.root, text=f"Connecting to {host}…", bg=BG, fg=FG, font=BOLD).pack(expand=True)

        def work():
            try:
                c = rfb.RFBClient(host, port, password, on_update=self._dirty, on_close=self._closed)
            except (OSError, rfb.RFBError) as exc:
                msg = str(exc)
                self.root.after(0, lambda: self.home(f"Could not connect: {msg}"))
                return
            self.root.after(0, lambda: self.viewer(c))
        threading.Thread(target=work, daemon=True).start()

    def viewer(self, client):
        self.client = client
        self.zoom = 2 if client.width <= 800 and self.root.winfo_screenheight() > 2 * client.height + 120 else 1
        self.clear()
        bar = tk.Frame(self.root, bg=TILE, padx=8, pady=4)
        bar.pack(fill="x")
        tk.Label(bar, text=f"{client.name}  {client.width}×{client.height}", bg=TILE, fg=FG, font=BOLD).pack(side="left")
        self._btn(bar, "Disconnect", self.disconnect, primary=False).pack(side="right")
        self._btn(bar, "Screenshot", self.screenshot, primary=False).pack(side="right", padx=4)
        self.zbtn = self._btn(bar, f"Zoom {self.zoom}×", self.toggle_zoom, primary=False)
        self.zbtn.pack(side="right")
        self.canvas = tk.Canvas(self.root, bg="#000", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.img_item = self.canvas.create_image(0, 0, anchor="nw")
        self.photo = None
        self._size_window()
        self.buttons = 0
        c = self.canvas
        for seq, b in (("<ButtonPress-1>", 1), ("<ButtonPress-2>", 2), ("<ButtonPress-3>", 4)):
            c.bind(seq, lambda e, b=b: self._mouse(e, press=b))
        for seq, b in (("<ButtonRelease-1>", 1), ("<ButtonRelease-2>", 2), ("<ButtonRelease-3>", 4)):
            c.bind(seq, lambda e, b=b: self._mouse(e, release=b))
        c.bind("<Motion>", self._mouse)
        c.bind("<MouseWheel>", self._wheel)
        c.bind("<Button-4>", lambda e: self._wheel(e, up=True))
        c.bind("<Button-5>", lambda e: self._wheel(e, up=False))
        self.root.bind("<KeyPress>", lambda e: self._key(e, True))
        self.root.bind("<KeyRelease>", lambda e: self._key(e, False))
        c.focus_set()
        self.dirty = True
        threading.Thread(target=client.run, daemon=True).start()
        self._draw_loop()

    def _size_window(self):
        c = self.client
        self.root.geometry(f"{c.width * self.zoom}x{c.height * self.zoom + 44}")

    def toggle_zoom(self):
        self.zoom = 1 if self.zoom == 2 else 2
        self.zbtn.configure(text=f"Zoom {self.zoom}×")
        self._size_window()
        self.dirty = True

    def _dirty(self, *a):
        self.dirty = True

    def _draw_loop(self):
        if not self.client:
            return
        if self.dirty:
            self.dirty = False
            c = self.client
            fb = bytes(c.fb)
            rgb = bytearray(c.width * c.height * 3)
            rgb[0::3], rgb[1::3], rgb[2::3] = fb[2::4], fb[1::4], fb[0::4]
            img = tk.PhotoImage(data=b"P6 %d %d 255\n" % (c.width, c.height) + bytes(rgb), format="PPM")
            self.photo = img.zoom(self.zoom) if self.zoom > 1 else img
            self.canvas.itemconfigure(self.img_item, image=self.photo)
        self.root.after(50, self._draw_loop)     # up to 20 frames per second

    def _pos(self, e):
        return e.x / self.zoom, e.y / self.zoom

    def _mouse(self, e, press=0, release=0):
        if not self.client:
            return
        self.buttons = (self.buttons | press) & ~release
        x, y = self._pos(e)
        try:
            self.client.pointer(x, y, self.buttons)
        except OSError:
            pass

    def _wheel(self, e, up=None):
        if up is None:
            up = e.delta > 0
        x, y = self._pos(e)
        bit = 8 if up else 16
        try:
            self.client.pointer(x, y, self.buttons | bit)
            self.client.pointer(x, y, self.buttons)
        except OSError:
            pass

    def _key(self, e, down):
        if not self.client:
            return
        ks = e.keysym_num
        if 0 < ks < 0x10000 or ks >= 0x1000000:
            try:
                self.client.key(ks, down)
            except OSError:
                pass
        return "break"

    def screenshot(self):
        if not self.photo:
            return
        path = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG image", "*.png")],
                                            initialfile=time.strftime("pocketterm-%Y%m%d-%H%M%S.png"))
        if path:
            img = self.photo.subsample(self.zoom) if self.zoom > 1 else self.photo
            img.write(path, format="png")

    def disconnect(self):
        c, self.client = self.client, None
        if c:
            c.close()
        self.root.unbind("<KeyPress>")
        self.root.unbind("<KeyRelease>")
        self.home()

    def _closed(self, reason):
        def back():
            if self.client:
                self.client = None
                self.root.unbind("<KeyPress>")
                self.root.unbind("<KeyRelease>")
                self.home(f"Connection ended: {reason}")
        self.root.after(0, back)


def main():
    root = tk.Tk()
    LinkApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
