// Line icons drawn here, so the login screen needs no icon theme and no special font.
import QtQuick 2.15

Canvas {
    id: icon
    property string name: ""
    property color color: "white"
    onNameChanged: requestPaint()
    onColorChanged: requestPaint()
    onWidthChanged: requestPaint()

    onPaint: {
        var c = getContext("2d")
        c.reset()
        c.scale(width / 24, height / 24)          // drawn on a 24x24 grid
        c.strokeStyle = c.fillStyle = icon.color
        c.lineWidth = 2
        c.lineCap = c.lineJoin = "round"

        function line(points) {
            c.beginPath()
            c.moveTo(points[0], points[1])
            for (var i = 2; i < points.length; i += 2)
                c.lineTo(points[i], points[i + 1])
            c.stroke()
        }
        if (name === "down") {
            line([6, 9, 12, 15, 18, 9])
        } else if (name === "power") {
            c.beginPath()
            c.arc(12, 13, 8, -Math.PI / 2 + 0.7, Math.PI * 1.5 - 0.7)
            c.stroke()
            line([12, 3, 12, 11])
        } else if (name === "eye" || name === "eyeoff") {
            c.beginPath()
            c.moveTo(2, 12)
            c.quadraticCurveTo(12, 1, 22, 12)
            c.quadraticCurveTo(12, 23, 2, 12)
            c.stroke()
            c.beginPath()
            c.arc(12, 12, 3, 0, Math.PI * 2)
            c.stroke()
            if (name === "eyeoff")
                line([4, 20, 20, 4])
        } else if (name === "keyboard" || name === "hide") {
            var y = name === "hide" ? 3 : 6
            c.strokeRect(2, y, 20, 12)
            for (var x = 6; x <= 18; x += 4)
                c.fillRect(x - 1, y + 3, 2, 2)
            line([8, y + 9, 16, y + 9])
            if (name === "hide")
                line([9, 19, 12, 22, 15, 19])
        } else if (name === "erase") {
            line([8, 5, 22, 5, 22, 19, 8, 19, 2, 12, 8, 5])
            line([12, 9, 17, 15])
            line([17, 9, 12, 15])
        } else if (name === "shift" || name === "lock") {
            line([12, 3, 3, 12, 8, 12, 8, 17, 16, 17, 16, 12, 21, 12, 12, 3])
            if (name === "lock")
                line([8, 21, 16, 21])
        }
    }
}
