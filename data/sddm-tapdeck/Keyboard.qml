// On-screen keyboard: five rows, every printable ASCII character plus the usual accented letters.
// Keys act on touch-down and each finger counts on its own, so fast typing with two thumbs works.
import QtQuick 2.15

Rectangle {
    id: kb
    property var look
    property bool ready: true             // false: it only just appeared, the tap was meant for what was there
    property bool german: false           // Z and Y swapped
    property int page: 0                  // 0 letters, 1 signs, 2 more signs
    property int shift: 0                 // 0 off, 1 for the next letter, 2 locked
    signal typed(string text)
    signal erase()
    signal enter()
    signal hide()

    color: look.bg

    readonly property var chars: page === 0
        ? [german ? "qwertzuiop" : "qwertyuiop", "asdfghjkl", german ? "yxcvbnm" : "zxcvbnm"]
        : page === 1 ? ["@#$%&*-+()", "!\"':;/?=_~", "[]{}<>\\"]
                     : ["|^`\u20ac\u00a3\u00a7\u00b0\u00b5\u00b2\u00b3",
                        "\u00e4\u00f6\u00fc\u00df\u00e9\u00e8\u00e0\u00e7\u00f1\u00e5",
                        "\u00c4\u00d6\u00dc\u00c9\u00c8\u00c0\u00c7"]
    readonly property var rows: [
        letters("1234567890", 1),
        letters(chars[0], 1),
        letters(chars[1], 10 / chars[1].length),
        [{ act: "shift", w: 1.5 }].concat(letters(chars[2], 1), [{ act: "erase", w: 1.5 }]),
        [{ act: "page", w: 1.5 }, { t: ",", w: 1 }, { t: " ", w: 3.4 }, { t: ".", w: 1 },
         { act: "hide", w: 1.2 }, { act: "enter", w: 1.9 }]
    ]
    readonly property real unit: width / 10           // each row is 10 units wide
    readonly property real rowHeight: height / rows.length

    function letters(text, w) {
        return text.split("").map(function(ch) { return { t: ch, w: w } })
    }
    function shown(key) {
        if (key.act === "page")
            return page === 0 ? "?123" : "abc"
        if (key.act === "enter")
            return "Log in"
        if (key.act === "shift" && page > 0)
            return page === 1 ? "more" : "?123"
        return key.t ? (page === 0 && shift > 0 ? key.t.toUpperCase() : key.t) : ""
    }
    function keyAt(x, y) {                            // "row:column"; there are no gaps between keys
        var r = Math.max(0, Math.min(rows.length - 1, Math.floor(y / rowHeight)))
        var left = 0
        for (var c = 0; c < rows[r].length - 1; c++) {
            left += rows[r][c].w * unit
            if (x < left)
                break
        }
        return r + ":" + c
    }

    // ---- fingers
    property var fingers: ({})                        // touch point id -> key
    property string held: "|"                         // the same as text, so that bindings see changes
    property real lastShift: 0

    function press(id, x, y) {
        if (!ready)
            return
        var at = keyAt(x, y).split(":")
        var key = rows[at[0]][at[1]]
        fingers[id] = at.join(":")
        refresh()
        if (key.t) {
            typed(shown(key))
            if (shift === 1)
                shift = 0
        } else if (key.act === "shift") {
            if (page > 0) {
                page = 3 - page
            } else {                                  // tapped twice quickly: stays on
                var now = Date.now()
                shift = shift === 2 ? 0 : shift === 1 ? (now - lastShift < 400 ? 2 : 0) : 1
                lastShift = now
            }
        } else if (key.act === "page") {
            page = page === 0 ? 1 : 0
            shift = 0
        } else if (key.act === "erase") {
            erase()
            again.interval = 450
            again.start()
        }
    }
    function release(id) {
        var at = (fingers[id] || "0:0").split(":")
        var act = rows[at[0]][at[1]] ? rows[at[0]][at[1]].act : ""
        delete fingers[id]
        refresh()
        if (act === "erase")                          // another finger may lift while this one still erases
            again.stop()
        if (act === "enter")                          // on release: the key moves away under the finger
            enter()
        else if (act === "hide")
            hide()
    }
    function refresh() {
        held = "|" + Object.keys(fingers).map(function(id) { return fingers[id] }).join("|") + "|"
    }
    function reset() {
        page = shift = 0
        fingers = {}
        again.stop()
        refresh()
    }
    Timer {
        id: again
        repeat: true
        onTriggered: { interval = 70; kb.erase() }
    }

    // ---- keys
    Column {
        Repeater {
            model: kb.rows.length
            Row {
                id: line
                readonly property int row: index
                Repeater {
                    model: kb.rows[line.row]
                    Item {
                        id: cell
                        objectName: "key:" + (modelData.act || modelData.t)
                        readonly property bool down: kb.held.indexOf("|" + line.row + ":" + index + "|") >= 0
                        readonly property bool gold: modelData.act === "enter" || (modelData.act === "shift" && kb.shift > 0)
                        readonly property string icon: modelData.act === "erase" || modelData.act === "hide" ? modelData.act
                            : modelData.act === "shift" && kb.page === 0 ? (kb.shift === 2 ? "lock" : "shift") : ""
                        readonly property color ink: gold || down ? look.accentText : look.fg
                        width: modelData.w * kb.unit
                        height: kb.rowHeight
                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: 2 * look.u
                            radius: 9 * look.u
                            color: cell.down ? (cell.gold ? look.accentDown : look.accent)
                                 : cell.gold ? look.accent : look.tile
                            opacity: modelData.act && !cell.gold && !cell.down ? 0.7 : 1
                        }
                        Text {
                            anchors.centerIn: parent
                            visible: cell.icon === ""
                            text: kb.shown(modelData)
                            textFormat: Text.PlainText
                            color: cell.ink
                            font.family: look.font
                            font.pixelSize: (modelData.t ? 24 : 18) * look.u
                            font.bold: cell.gold
                        }
                        Icon {
                            anchors.centerIn: parent
                            visible: cell.icon !== ""
                            width: 28 * look.u; height: width
                            name: cell.icon
                            color: cell.ink
                        }
                    }
                }
            }
        }
    }
    MultiPointTouchArea {                             // also gets the mouse
        anchors.fill: parent
        onPressed: function(points) {
            for (var i = 0; i < points.length; i++)
                kb.press(points[i].pointId, points[i].x, points[i].y)
        }
        onReleased: function(points) {
            for (var i = 0; i < points.length; i++)
                kb.release(points[i].pointId)
        }
        onCanceled: kb.reset()
    }
}
