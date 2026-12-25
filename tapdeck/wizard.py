"""First-start setup wizard: a few quick choices (look, sounds, keyboard, startup), each step with
"Skip wizard". Shown once for new users; an update never shows it again (settings keep `welcomed`)."""
import tkinter as tk
import types

from . import anim, launchers, sound
from .settings import ACCENTS, LOOKS, THEMES
from .ui import Button, Segmented, Swatches, SwitchRow, draw_icon

STEPS = ("hello", "look", "sound", "keyboard", "startup", "done")


def run(app, i=0):
    steps = [s for s in STEPS if s != "keyboard" or not app.phone]      # (a phone needs the other one, PocketTerm OS has none)
    p = app.pal
    ov = app._open_overlay()

    def seen():
        app.s.set("welcomed", True)
        app.s.set("osk_asked", True)
    app.overlay_cancel = seen             # Esc or Backspace closes the wizard for good, like "Skip wizard"
    key = steps[i]
    box = tk.Frame(ov, bg=p["tile"], padx=20, pady=16)
    head = tk.Frame(box, bg=p["tile"])
    head.pack(fill="x")
    icon, title, text = {
        "hello": ("az", "Welcome to Tapdeck", f"{'Three' if app.phone else 'Four'} quick choices and you're set. "
                                              "Everything can be changed later in System."),
        "look": ("palette", "Look", "Pick a theme, an accent colour and a home page."),
        "sound": ("speaker", "Sounds", "A soft click when you tap" + ("." if app.phone else " or use the arrow keys.")),
        "keyboard": ("kbd", "On-screen keyboard", "Tapdeck has its own keyboard. The desktop's keyboard can pop up "
                                                  "over Tapdeck: keep it or turn it off?"),
        "startup": ("power", "Startup", "You still log in with user and password."),
        "done": ("star", "All set", "Drag down from the top" + ("" if app.phone else " (or press ↑ on the top row)") +
                 " for quick settings. " + ("Swipe up for all apps. " if app.launcher() else "") + "Hold an app to favourite it." + (
                     " In other programs, the small button at the right edge " + (
                         "opens the keyboard. The house on it leads back here." if app.float_keys.wanted() and
                         app.float_keys.available() else "leads back here.") if app.ptos else
                     "" if app.phone else " If Tapdeck ever hangs, press Ctrl+Alt+R: it restarts.")),
    }[key]
    cv = tk.Canvas(head, width=52, height=52, bg=p["tile"], highlightthickness=0)
    draw_icon(cv, icon, 2, 2, 48, p["ink"])
    cv.pack(side="left", padx=(0, 12))
    tk.Label(head, text=title, bg=p["tile"], fg=p["fg"], font=app.f_title, anchor="w").pack(side="left", fill="x")
    tk.Label(box, text=text, bg=p["tile"], fg=p["mut"], font=app.f_body, anchor="w", justify="left",
             wraplength=app.wrap(540)).pack(fill="x", pady=(8, 10))
    body = tk.Frame(box, bg=p["tile"])
    body.pack(fill="x")

    if key == "look":
        def theme(v):
            app._set("theme", v)          # rebuilds the window with the new colours ...
            run(app, i)                   # ... so open this step again
        Segmented(body, p, [(k, k.capitalize()) for k in THEMES], app.s["theme"], theme,
                  font=app.f_bold, height=52).pack(fill="x")

        theirs = LOOKS[app.s["launcher"]]["acc"] if app.s["launcher"] in LOOKS else None      # (as in Look & feel: first the one that goes with the home page)

        def accent(v):
            app.s.set("accent_own", v != "theme")
            app._set("accent", "yellow" if v == "theme" else v)
            run(app, i)
        Swatches(body, p, {**({"theme": theirs} if theirs else {}), **ACCENTS}, "theme" if theirs and not app.s.own_accent() else app.s["accent"], accent, size=46,
                 bg=p["tile"]).pack(anchor="w", pady=(10, 0))

        def home(v):                      # (seen when the wizard closes)
            app._set("launcher", v)
            run(app, i)
        tk.Label(body, text="Home page", bg=p["tile"], fg=p["mut"], font=app.f_small, anchor="w").pack(fill="x", pady=(8, 3))
        Segmented(body, p, launchers.NAMES, app.s["launcher"], home, font=app.f_small, height=46).pack(fill="x")
        tk.Label(body, text=launchers.WORDS[app.s["launcher"]], bg=p["tile"], fg=p["mut"], font=app.f_small, anchor="w", justify="left",
                 wraplength=app.wrap(540)).pack(fill="x", pady=(4, 0))
    elif key == "sound":
        def pick(v):
            app.s.set("tap_sound", v)
            if v != "off":
                sound.play(v)
        Segmented(body, p, [("off", "Off"), ("low", "Soft"), ("medium", "Medium"), ("high", "Loud")],
                  app.s["tap_sound"], pick, font=app.f_bold, height=52).pack(fill="x")
    elif key == "keyboard":
        app.s.set("osk_asked", True)      # the wizard asked: no separate question later
        seg = Segmented(body, p, [("keep", "Keep it"), ("off", "Turn it off")],
                        "off" if app.s["osk_disabled"] else "keep",
                        lambda v: app.set_system_osk(v == "keep", switch=back),
                        font=app.f_bold, height=52)
        # (it did not work: show how it is)
        back = types.SimpleNamespace(winfo_exists=seg.winfo_exists,
                                     set=lambda _on: seg.set_value("off" if app.s["osk_disabled"] else "keep"))
        seg.pack(fill="x")
    elif key == "startup":
        if not app.ptos:                              # (there it is the desktop: it always starts)
            login = SwitchRow(body, p, "Start Tapdeck at login", "starts by itself once you are logged in", app._autostart_on(),
                            lambda on: app._autostart(on) or login.switch.set(app._autostart_on()),
                            font=app.f_bold, small=app.f_small, height=58)
            login.pack(fill="x")
        SwitchRow(body, p, "Stay on top of everything", "full screen; steps aside for apps you open",
                  app.s["on_top"], lambda on: (app.s.set("on_top", on), app.apply_on_top()),
                  font=app.f_bold, small=app.f_small, height=58).pack(fill="x", pady=(4, 0))
        SwitchRow(body, p, "Install Tapdeck updates automatically", "in the background; you choose when to restart",
                  app.s["auto_install"], lambda on: app.s.set("auto_install", on),
                  font=app.f_bold, small=app.f_small, height=58).pack(fill="x", pady=(4, 0))

    dots = tk.Canvas(box, height=14, bg=p["tile"], highlightthickness=0)
    dots.pack(fill="x", pady=(12, 0))
    for j in range(len(steps)):
        dots.create_oval(4 + j * 20, 2, 14 + j * 20, 12, fill=p["acc"] if j == i else anim.mix(p["mut"], p["tile"], 0.35),
                         outline="")
    row = tk.Frame(box, bg=p["tile"])
    row.pack(fill="x", pady=(10, 0))
    last = i == len(steps) - 1

    def finish():
        seen()
        app.close_overlay()
    if not last:
        Button(row, p, "Skip wizard", command=finish, font=app.f_bold, height=58, width=150,
               bg=p["tile"]).pack(side="left")
    if i > 0:
        Button(row, p, "Back", command=lambda: run(app, i - 1), font=app.f_bold, height=58, width=110,
               bg=p["tile"]).pack(side="left", padx=(0 if last else 8, 0))
    go = Button(row, p, "Start using Tapdeck" if last else ("Let's go" if i == 0 else "Next"), kind="primary",
                font=app.f_bold, height=58, width=264 if last else 200, bg=p["tile"],
                command=finish if last else (lambda: run(app, i + 1)))
    go.pack(side="right")
    app._slide_in(box, relx=0.5, rely=0.5, anchor="center", relwidth=0.92)
    if getattr(app, "keynav", None) and not app.phone:
        app.keynav._set(go, sound=False)         # Enter goes on (and does not skip the wizard)
