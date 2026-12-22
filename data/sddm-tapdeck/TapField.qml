// A text field with a button at its right end.
import QtQuick 2.15

Rectangle {
    id: field
    property var look
    property string hint: ""
    property string icon: ""
    property bool secret: false
    property alias text: input.text
    property alias input: input
    signal tapped()
    signal iconTapped()
    signal accepted()

    implicitHeight: 56 * look.u
    radius: 12 * look.u
    color: look.tile
    border.width: input.activeFocus ? 2 * look.u : 0
    border.color: look.accent

    function put(text) {                  // from the on-screen keyboard
        erase(false)
        input.insert(input.cursorPosition, text)
    }
    function erase(back) {                // the selection, or with back the character before the cursor
        if (input.selectionStart !== input.selectionEnd)
            input.remove(input.selectionStart, input.selectionEnd)
        else if (back && input.cursorPosition > 0)
            input.remove(input.cursorPosition - 1, input.cursorPosition)
    }

    Text {
        anchors.fill: input
        verticalAlignment: Text.AlignVCenter
        visible: input.text === ""
        text: field.hint
        color: look.muted
        font: input.font
    }
    TextInput {
        id: input
        anchors.fill: parent
        anchors.leftMargin: 18 * look.u
        anchors.rightMargin: 64 * look.u
        verticalAlignment: TextInput.AlignVCenter
        clip: true
        activeFocusOnTab: true
        color: look.fg
        selectionColor: look.accent
        selectedTextColor: look.accentText
        font.family: look.font
        font.pixelSize: 22 * look.u
        echoMode: field.secret ? TextInput.Password : TextInput.Normal
        passwordCharacter: "\u25cf"
        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData
        onAccepted: field.accepted()
    }
    // Takes the tap instead of TextInput: that would also call up Qt's own keyboard (SDDM turns it on by
    // default), a second one that covers the fields on 480 lines.
    MouseArea {
        anchors.fill: parent
        onPressed: function(mouse) {
            input.forceActiveFocus()
            input.cursorPosition = input.positionAt(mouse.x - input.x, input.height / 2)
            field.tapped()
        }
    }
    Rectangle {
        width: 56 * look.u
        height: parent.height
        anchors.right: parent.right
        radius: field.radius
        color: iconArea.pressed ? look.tileDown : "transparent"
        Icon {
            anchors.centerIn: parent
            width: 28 * look.u; height: width
            name: field.icon
            color: look.muted
        }
        MouseArea {
            id: iconArea
            anchors.fill: parent
            onClicked: field.iconTapped()
        }
    }
}
