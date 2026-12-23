// Tapdeck login screen for SDDM. Only plain QtQuick (which SDDM itself needs), so no other Qt module can be
// missing; it runs in SDDM's Qt5 and Qt6 greeters. Everything works by touch at 640x480.
// SDDM provides: sddm (login/reboot/powerOff), userModel, sessionModel, keyboard, config (theme.conf).
import QtQuick 2.15

Rectangle {
    id: root
    width: 640
    height: 480
    color: skin.bg

    property bool typing: false           // the on-screen keyboard is open
    property bool busy: false
    property string error: ""
    property int session: sessionModel.lastIndex >= 0 ? sessionModel.lastIndex : 0
    property var target: password         // the field the on-screen keyboard writes to
    onTypingChanged: swap.restart()

    Look {
        id: skin
        u: Math.min(root.width / 640, root.height / 480)
        bg: config.background || "#17181b"
        accent: config.accent || "#f2c200"
    }

    function login() {
        if (busy)
            return
        if (user.text.trim() === "") {
            error = "Enter your user name"
            focusOn(user)
            return
        }
        error = ""
        busy = true
        unstick.restart()
        sddm.login(user.text.trim(), password.text, session)
    }
    function focusOn(field) {
        target = field
        field.input.forceActiveFocus()
    }
    function hostLayoutIsGerman() {
        var all = keyboard.layouts, now = all ? all[keyboard.currentLayout] : null
        return !!now && ["de", "at", "ch"].indexOf(now.shortName) >= 0
    }
    function pickUser() {
        var rows = []
        for (var i = 0; i < users.count; i++) {
            var u = users.itemAt(i)
            rows.push({ text: u.full && u.full !== u.login ? u.full + "  (" + u.login + ")" : u.login })
        }
        sheet.open("User", rows, function(i) {
            user.text = users.itemAt(i).login
            password.text = ""
            root.error = ""
        })
    }
    function pickSession() {
        var rows = []
        for (var i = 0; i < sessions.count; i++)
            rows.push({ text: sessions.itemAt(i).title })
        sheet.open("Desktop", rows, function(i) { root.session = i })
    }
    function pickPower() {
        sheet.open("Power", [{ text: "Restart", off: !sddm.canReboot }, { text: "Power off", off: !sddm.canPowerOff }],
                   function(i) {
            var off = i === 1
            sheet.open(off ? "Power off now?" : "Restart now?",
                       [{ text: off ? "Yes, power off" : "Yes, restart", danger: true }],
                       function() { if (off) sddm.powerOff(); else sddm.reboot() })
        })
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            root.busy = false
            root.error = "Wrong user name or password"
            password.text = ""
            root.focusOn(password)
        }
        function onLoginSucceeded() { unstick.stop() }
        function onInformationMessage(message) { root.error = message }
    }
    // If SDDM never answers, the button must not stay blocked.
    Timer { id: unstick; interval: 20000; onTriggered: root.busy = false }
    // The keyboard and the buttons take each other's place: the second half of a double tap must not press what
    // has just appeared under the finger. (A timer: the clock can be set while this page is open.)
    Timer { id: swap; interval: 300 }
    // Qt's own on-screen keyboard (SDDM's default InputMethod) stays away; this theme has one that fits.
    Connections {
        target: Qt.inputMethod
        function onVisibleChanged() { if (Qt.inputMethod.visible) Qt.inputMethod.hide() }
    }

    // SDDM's lists, readable from the functions above
    Repeater {
        id: users
        model: userModel
        Item { property string login: model.name || ""; property string full: model.realName || "" }
    }
    Repeater {
        id: sessions
        model: sessionModel
        Item { property string title: model.name || "" }
    }

    MouseArea { anchors.fill: parent; onClicked: root.typing = false }

    Text {
        id: clock
        property date now: new Date()
        x: root.typing ? 14 * skin.u : (root.width - width) / 2
        y: (root.typing ? 6 : 10) * skin.u
        text: Qt.formatTime(now, "hh:mm")
        color: skin.fg
        font.family: skin.font
        font.pixelSize: (root.typing ? 28 : 92) * skin.u
        font.bold: true
        Timer { interval: 1000; running: true; repeat: true; onTriggered: clock.now = new Date() }
    }
    Text {
        visible: !root.typing
        anchors.horizontalCenter: parent.horizontalCenter
        y: 116 * skin.u
        text: clock.now.toLocaleDateString(Qt.locale(), "dddd, d MMMM")
        color: skin.muted
        font.family: skin.font
        font.pixelSize: 20 * skin.u
    }

    Item {
        id: form
        readonly property real gap: (root.typing ? 6 : 8) * skin.u
        width: (root.typing ? 616 : 560) * skin.u
        height: root.height
        anchors.horizontalCenter: parent.horizontalCenter

        TapField {
            id: user
            objectName: "user"
            look: skin
            width: parent.width
            height: (root.typing ? 54 : 56) * skin.u
            y: (root.typing ? 48 : 156) * skin.u
            hint: "User name"
            icon: "down"
            text: userModel.lastUser
            onTapped: { root.target = user; root.typing = true }
            onIconTapped: root.pickUser()
            onAccepted: root.focusOn(password)
        }
        TapField {
            id: password
            objectName: "password"
            look: skin
            width: parent.width
            height: user.height
            y: user.y + user.height + form.gap
            hint: "Password"
            secret: true
            icon: secret ? "eye" : "eyeoff"
            onTapped: { root.target = password; root.typing = true }
            onIconTapped: secret = !secret
            onAccepted: root.login()
        }
        Text {
            id: message
            objectName: "message"
            readonly property bool caps: keyboard.capsLock === true
            // under the fields; next to the small clock while the keyboard is open
            x: root.typing ? 110 * skin.u : 0
            y: root.typing ? 0 : password.y + password.height
            width: parent.width - x
            height: (root.typing ? 48 : 34) * skin.u
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            textFormat: Text.PlainText
            text: root.busy ? "Logging in\u2026" : root.error || (caps ? "Caps Lock is on" : "")
            color: root.busy ? skin.muted : root.error ? skin.danger : skin.accent
            font.family: skin.font
            font.pixelSize: 17 * skin.u
        }
        TapButton {
            id: go
            objectName: "login"
            look: skin
            visible: !root.typing
            width: parent.width
            height: 64 * skin.u
            y: message.y + message.height
            primary: true
            text: "Log in"
            enabled: !root.busy
            onTapped: root.login()
        }
        Row {
            visible: !root.typing
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 16 * skin.u
            spacing: 10 * skin.u
            TapButton {
                objectName: "session"
                look: skin
                width: 372 * skin.u
                visible: sessions.count > 0
                text: sessions.count > root.session ? sessions.itemAt(root.session).title : ""
                trailing: "down"
                onTapped: root.pickSession()
            }
            TapButton {
                objectName: "keyboard"
                look: skin
                width: 84 * skin.u
                icon: "keyboard"
                onTapped: {
                    if (swap.running)
                        return
                    root.typing = true
                    root.focusOn(user.text === "" ? user : password)
                }
            }
            TapButton {
                objectName: "power"
                look: skin
                width: 84 * skin.u
                icon: "power"
                onTapped: if (!swap.running) root.pickPower()
            }
        }
    }

    Keyboard {
        id: osk
        look: skin
        visible: root.typing
        ready: !swap.running
        onVisibleChanged: reset()
        german: root.hostLayoutIsGerman()
        width: Math.min(root.width, 640 * skin.u * 1.4) - 12 * skin.u
        height: 306 * skin.u
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 4 * skin.u
        onTyped: function(text) { root.target.put(text) }
        onErase: root.target.erase(true)
        onHide: root.typing = false
        onEnter: {
            if (root.target === user) {
                root.focusOn(password)
            } else {
                root.typing = false
                root.login()
            }
        }
    }
    Sheet {
        id: sheet
        objectName: "sheet"
        look: skin
        anchors.fill: parent
        onClosed: root.focusOn(user.text === "" ? user : password)
    }
    Keys.onEscapePressed: typing = false

    Component.onCompleted: focusOn(user.text === "" ? user : password)
}
