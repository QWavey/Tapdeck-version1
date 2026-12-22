// A flat, finger-sized button. Also reachable with Tab and pressed with Enter or Space.
import QtQuick 2.15

Rectangle {
    id: button
    property var look
    property string text: ""
    property string icon: ""
    property string trailing: ""          // icon at the right edge
    property bool primary: false
    property bool danger: false
    signal tapped()

    readonly property bool down: area.pressed
    readonly property color ink: primary ? look.accentText : danger ? look.danger : look.fg

    implicitHeight: 56 * look.u
    radius: 12 * look.u
    opacity: enabled ? 1 : 0.4
    color: primary ? (down ? look.accentDown : look.accent) : (down ? look.tileDown : look.tile)
    border.width: activeFocus ? 2 * look.u : 0
    border.color: primary ? look.fg : look.accent
    activeFocusOnTab: enabled
    Keys.onReturnPressed: tapped()
    Keys.onEnterPressed: tapped()
    Keys.onSpacePressed: tapped()

    Icon {
        id: lead
        visible: button.icon !== ""
        name: button.icon
        color: button.ink
        width: 28 * look.u; height: width
        anchors.verticalCenter: parent.verticalCenter
        x: button.text === "" ? (button.width - width) / 2 : 16 * look.u
    }
    Text {
        anchors.fill: parent
        anchors.leftMargin: (button.icon !== "" ? 56 : 16) * look.u
        anchors.rightMargin: (button.trailing !== "" ? 48 : 16) * look.u
        verticalAlignment: Text.AlignVCenter
        horizontalAlignment: button.trailing !== "" || button.icon !== "" ? Text.AlignLeft : Text.AlignHCenter
        elide: Text.ElideRight
        text: button.text
        textFormat: Text.PlainText
        color: button.ink
        font.family: look.font
        font.pixelSize: (button.primary ? 22 : 18) * look.u
        font.bold: button.primary
    }
    Icon {
        visible: button.trailing !== ""
        name: button.trailing
        color: look.muted
        width: 24 * look.u; height: width
        anchors.verticalCenter: parent.verticalCenter
        anchors.right: parent.right
        anchors.rightMargin: 16 * look.u
    }
    MouseArea {
        id: area
        anchors.fill: parent
        onClicked: button.tapped()
    }
}
