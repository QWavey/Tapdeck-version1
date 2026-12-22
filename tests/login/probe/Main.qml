// Tapdeck login theme for SDDM. Plain QtQuick + Controls so it loads on SDDM's Qt5 and Qt6 greeters.
// Uses SDDM's own objects: sddm (login/reboot/powerOff), userModel, sessionModel.
import QtQuick 2.15
import QtQuick.Controls 2.15

Rectangle {
    id: root
    width: 640
    height: 480
    color: "#17181b"
    property color accent: "#f2c200"
    property color tile: "#25272b"
    property color fg: "#ebe8e2"
    property color muted: "#8f9399"
    property int sessionIndex: sessionModel.lastIndex >= 0 ? sessionModel.lastIndex : 0

    Connections {
        target: sddm
        function onLoginFailed() {
            message.text = "Wrong password. Try again."
            password.text = ""
            password.forceActiveFocus()
        }
    }

    function doLogin() {
        message.text = ""
        sddm.login(user.text, password.text, root.sessionIndex)
    }

    Column {
        anchors.centerIn: parent
        width: Math.min(parent.width - 48, 520)
        spacing: Math.max(8, root.height / 60)

        Text {
            id: clock
            anchors.horizontalCenter: parent.horizontalCenter
            color: root.fg
            font.pixelSize: Math.max(40, root.height / 7)
            font.bold: true
            text: Qt.formatTime(new Date(), "hh:mm")
            Timer { interval: 1000; running: true; repeat: true
                    onTriggered: { clock.text = Qt.formatTime(new Date(), "hh:mm");
                                   date.text = Qt.formatDate(new Date(), "dddd, d MMMM") } }
        }
        Text {
            id: date
            anchors.horizontalCenter: parent.horizontalCenter
            color: root.muted
            font.pixelSize: Math.max(16, root.height / 26)
            text: Qt.formatDate(new Date(), "dddd, d MMMM")
        }
        Item { width: 1; height: root.height / 40 }

        TextField {
            id: user
            width: parent.width
            height: Math.max(52, root.height / 9)
            font.pixelSize: Math.max(18, root.height / 24)
            color: root.fg
            placeholderText: "User"
            text: userModel.lastUser
            background: Rectangle { radius: 12; color: root.tile; border.width: user.activeFocus ? 2 : 0; border.color: root.accent }
            KeyNavigation.tab: password
            onAccepted: password.forceActiveFocus()
        }
        TextField {
            id: password
            width: parent.width
            height: Math.max(52, root.height / 9)
            font.pixelSize: Math.max(18, root.height / 24)
            color: root.fg
            placeholderText: "Password"
            echoMode: TextInput.Password
            focus: true
            background: Rectangle { radius: 12; color: root.tile; border.width: password.activeFocus ? 2 : 0; border.color: root.accent }
            KeyNavigation.tab: loginButton
            onAccepted: root.doLogin()
        }
        Text {
            id: message
            width: parent.width
            color: "#f0524f"
            font.pixelSize: Math.max(14, root.height / 32)
            text: ""
        }
        Button {
            id: loginButton
            width: parent.width
            height: Math.max(60, root.height / 8)
            contentItem: Text { text: "Log in"; color: "#141414"; font.pixelSize: Math.max(20, root.height / 22); font.bold: true
                                horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
            background: Rectangle { radius: 14; color: loginButton.down ? "#d9ae00" : root.accent }
            onClicked: root.doLogin()
        }
        Row {
            width: parent.width
            spacing: 10
            Button {
                width: (parent.width - 10) / 2
                height: Math.max(48, root.height / 10)
                visible: sddm.canReboot
                contentItem: Text { text: "Restart"; color: root.fg; font.pixelSize: Math.max(16, root.height / 28)
                                    horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                background: Rectangle { radius: 12; color: parent.down ? "#2e3035" : root.tile }
                onClicked: sddm.reboot()
            }
            Button {
                width: (parent.width - 10) / 2
                height: Math.max(48, root.height / 10)
                visible: sddm.canPowerOff
                contentItem: Text { text: "Power off"; color: root.fg; font.pixelSize: Math.max(16, root.height / 28)
                                    horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                background: Rectangle { radius: 12; color: parent.down ? "#2e3035" : root.tile }
                onClicked: sddm.powerOff()
            }
        }
    }
    Component.onCompleted: password.forceActiveFocus()
}
