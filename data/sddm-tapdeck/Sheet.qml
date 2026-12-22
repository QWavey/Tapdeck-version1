// A list to pick from, over the dimmed login screen. A tap next to it or Cancel closes it.
import QtQuick 2.15

FocusScope {
    id: sheet
    property var look
    property string title: ""
    property var rows: []                 // [{text, danger, off}]
    property var picked: null             // called with the row number
    signal closed()

    visible: false

    function open(title, rows, picked) {
        sheet.title = title
        sheet.rows = rows
        sheet.picked = picked
        visible = true
        forceActiveFocus()
    }
    function close() {
        visible = false
        closed()
    }
    Keys.onEscapePressed: close()

    Rectangle {
        anchors.fill: parent
        color: "#000000"
        opacity: 0.6
        MouseArea { anchors.fill: parent; onClicked: sheet.close() }
    }
    Rectangle {
        anchors.centerIn: parent
        width: Math.min(parent.width - 32 * look.u, 520 * look.u)
        height: content.height + 32 * look.u
        radius: 16 * look.u
        color: look.bg
        border.width: look.u
        border.color: look.tileDown
        MouseArea { anchors.fill: parent }           // a tap between the rows does not close it
        Column {
            id: content
            x: 16 * look.u
            y: 16 * look.u
            width: parent.width - 32 * look.u
            spacing: 10 * look.u
            Text {
                text: sheet.title
                color: look.fg
                font.family: look.font
                font.pixelSize: 22 * look.u
                font.bold: true
            }
            ListView {
                width: parent.width
                height: Math.min(contentHeight, 270 * look.u)
                spacing: 8 * look.u
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: sheet.rows
                delegate: TapButton {
                    objectName: "row:" + index
                    look: sheet.look
                    width: ListView.view.width
                    text: modelData.text
                    danger: modelData.danger === true
                    enabled: modelData.off !== true
                    onTapped: {
                        var fn = sheet.picked      // it may open the next sheet: close this one first
                        var row = index
                        sheet.close()
                        fn(row)
                    }
                }
            }
            TapButton {
                objectName: "cancel"
                look: sheet.look
                width: parent.width
                text: "Cancel"
                onTapped: sheet.close()
            }
        }
    }
}
