// Uses the login screen by touch only, with stand-ins for the objects SDDM provides.
// Run by tests/login/kali.sh:  qmltestrunner -input tests/login/tst_login.qml
import QtQuick 2.15
import QtTest 1.2

Item {
    id: host
    width: 640
    height: 480
    property var calls: []

    QtObject {
        id: sddm
        property bool canReboot: true
        property bool canPowerOff: true
        signal loginFailed()
        signal loginSucceeded()
        signal informationMessage(string message)
        function login(user, password, session) { host.calls.push("login " + user + "|" + password + "|" + session) }
        function reboot() { host.calls.push("reboot") }
        function powerOff() { host.calls.push("powerOff") }
    }
    ListModel {
        id: userModel
        property string lastUser: ""
        ListElement { name: "kali"; realName: "Kali" }
        ListElement { name: "flo"; realName: "Flo Example" }
    }
    ListModel {
        id: sessionModel
        property int lastIndex: 1
        ListElement { name: "Plasma (X11)" }
        ListElement { name: "GNOME" }
        ListElement { name: "Xfce Session" }
    }
    QtObject { id: keyboard; property bool capsLock: false; property var layouts: []; property int currentLayout: 0 }
    QtObject { id: config; property string background: "#17181b"; property string accent: "#f2c200" }

    Loader { id: loader; anchors.fill: parent }

    TestCase {
        name: "Login"
        when: windowShown
        property var page: loader.item

        function init() {
            host.calls = []
            userModel.lastUser = ""
            keyboard.capsLock = false
            loader.source = ""
            loader.source = "../../data/sddm-tapdeck/Main.qml"
            verify(page, "Main.qml loads")
            wait(50)
        }
        function item(name) {
            var it = findChild(page, name)
            verify(it, name)
            return it
        }
        function tap(name) { mouseClick(item(name)); wait(10) }
        // a page change makes new keys; they get their places only with the next frame
        function laidOut() { tryVerify(function() { return item("key:erase").x > 0 }) }
        function key(name) {
            tap("key:" + name)
            if (name === "page" || name === "shift")
                laidOut()
        }
        function open(name) { tap(name); wait(350) }    // the keyboard takes no keys right after it appeared
        function shot(name) { wait(150); grabImage(page).save("login-" + name + ".png") }
        // finger-sized and on the screen
        function fits(it, minimum) {
            var p = it.mapToItem(page, 0, 0)
            verify(p.x >= 0 && p.y >= 0 && p.x + it.width <= 640.5 && p.y + it.height <= 480.5, it.objectName + " on screen")
            verify(it.height >= minimum && it.width >= minimum, it.objectName + " " + it.width + "x" + it.height)
        }

        function test_touch_only_login() {
            shot("start")
            compare(page.typing, false)                 // the keyboard only comes when asked for
            var names = ["user", "password", "login", "session", "keyboard", "power"]
            for (var i = 0; i < names.length; i++)
                fits(item(names[i]), 52)
            open("user")
            compare(page.typing, true)
            fits(item("user"), 52)
            fits(item("password"), 52)
            var top = item("key:1").mapToItem(page, 0, 0).y
            verify(item("password").mapToItem(page, 0, 0).y + item("password").height <= top, "fields above the keyboard")
            "kali".split("").forEach(key)
            key("enter")                                // on to the password, not a login yet
            compare(host.calls.length, 0)
            key("shift"); key("p"); key("w"); key("page"); key("#"); key("shift"); key("\u20ac"); key("page")
            key("1"); key("2"); key("erase")
            compare(item("password").text, "Pw#\u20ac1")
            shot("keyboard")
            key("enter")
            compare(host.calls, ["login kali|Pw#\u20ac1|1"])
            compare(page.typing, false)
            compare(item("message").text, "Logging in\u2026")
            tap("login")
            compare(host.calls.length, 1)               // no second login while the first one runs
            sddm.loginFailed()
            compare(item("password").text, "")
            compare(item("message").text, "Wrong user name or password")
            shot("failed")
        }
        function test_every_ascii_character() {
            open("password")
            var want = {}, got = "", pages = [0, 1, 2]
            for (var c = 32; c < 127; c++)
                want[String.fromCharCode(c)] = true
            function sweep() {
                laidOut()
                for (var ch in want) {
                    var it = findChild(page, "key:" + ch)
                    if (it) {
                        fits(it, 48)
                        mouseClick(it)
                        got += item("password").text.slice(-1) === ch ? ch : ""
                        delete want[ch]
                    }
                }
            }
            sweep()
            for (var u = 65; u < 91; u++) {
                key("shift")
                key(String.fromCharCode(u + 32))
                compare(item("password").text.slice(-1), String.fromCharCode(u))
                delete want[String.fromCharCode(u)]
            }
            key("page"); sweep()
            shot("signs")
            key("shift"); sweep()
            compare(Object.keys(want).join(""), "")
            compare(got.length, 95 - 26)
        }
        function test_double_taps_hit_only_what_was_there() {
            item("user").text = "kali"
            tap("password"); tap("key:g")               // the keyboard only just appeared
            compare(item("password").text, "")
            wait(350)
            key("g")
            compare(item("password").text, "g")
            key("enter"); tap("power")                  // logs in; the button is now where the key was
            compare(host.calls, ["login kali|g|1"])
            compare(item("sheet").visible, false)
            open("password")
            key("hide"); tap("keyboard")
            compare(page.typing, false)
            wait(350)
            tap("power")
            compare(item("sheet").visible, true)
        }
        function test_two_thumbs() {
            open("password")
            var a = item("key:a"), l = item("key:l"), back = item("key:erase"), t = touchEvent(a)
            t.press(1, a).commit()
            t.stationary(1).press(2, l).commit()
            t.release(1, a).stationary(2).commit()
            t.release(2, l).commit()
            compare(item("password").text, "al")
            item("password").text = "abcdefghijkl"
            t.press(1, a).commit()
            t.stationary(1).press(2, back).commit()
            t.release(1, a).stationary(2).commit()      // the other thumb still erases
            wait(900)
            t.release(2, back).commit()
            var left = item("password").text.length
            verify(left < 11, "goes on erasing: " + left)
            wait(200)
            compare(item("password").text.length, left)
        }
        function test_shift_lock_and_erase_repeat() {
            open("password")
            key("shift"); key("shift")                  // twice quickly
            key("a"); key("b")
            key("shift"); key("c")
            compare(item("password").text, "ABc")
            var it = item("key:erase")
            mousePress(it)
            wait(900)
            mouseRelease(it)
            compare(item("password").text, "")
        }
        function test_lists() {
            tap("password")
            mouseClick(item("user"), item("user").width - 20, 20)       // the arrow in the field
            wait(50)
            shot("users")
            fits(item("row:1"), 52)
            tap("row:1")
            compare(item("user").text, "flo")
            page.typing = false
            tap("session")
            shot("sessions")
            tap("row:2")
            compare(item("session").text, "Xfce Session")
            item("password").text = "x"
            tap("login")
            compare(host.calls, ["login flo|x|2"])
        }
        function test_power_asks_first() {
            tap("power")
            tap("cancel")
            tap("power")
            shot("power")
            tap("row:0")
            compare(host.calls.length, 0)
            shot("power-confirm")
            tap("cancel")
            compare(host.calls.length, 0)
            tap("power"); tap("row:1"); tap("row:0")
            compare(host.calls, ["powerOff"])
            tap("power"); tap("row:0"); tap("row:0")
            compare(host.calls, ["powerOff", "reboot"])
        }
        function test_real_keys_and_hints() {
            userModel.lastUser = "kali"
            compare(item("user").text, "kali")
            page.focusOn(item("password"))
            keyClick("a"); keyClick("b")
            keyboard.capsLock = true
            compare(item("message").text, "Caps Lock is on")
            compare(item("password").input.echoMode, TextInput.Password)
            mouseClick(item("password"), item("password").width - 20, 20)
            compare(item("password").input.echoMode, TextInput.Normal)
            shot("caps-shown")
            keyClick(Qt.Key_Return)
            compare(host.calls, ["login kali|ab|1"])
        }
        function test_no_login_without_a_name() {
            item("password").text = "x"
            tap("login")
            compare(host.calls.length, 0)
            compare(item("message").text, "Enter your user name")
        }
    }
}
