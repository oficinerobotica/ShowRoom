// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2025-2026 OficineRobotica
// A line of explanatory text, with an optional button under it (p.button, p.action).
import QtQuick

Item {
    property var p
    property var th
    implicitHeight: note.implicitHeight + Math.round(8 * th.s)
                    + (btn.visible ? btn.height + Math.round(6 * th.s) : 0)
    width: parent ? parent.width : 0
    Text {
        id: note
        y: Math.round(4 * th.s)
        width: parent.width
        text: p.label
        color: th.muted
        wrapMode: Text.WordWrap
        font.pixelSize: Math.round(11 * th.s); font.family: th.family
    }
    Rectangle {
        id: btn
        visible: (p.button || "").length > 0
        anchors.left: parent.left
        y: note.y + note.implicitHeight + Math.round(6 * th.s)
        width: bt.implicitWidth + Math.round(20 * th.s); height: Math.round(26 * th.s)
        radius: Math.round(6 * th.s)
        color: ma.containsMouse ? th.accent : th.field
        Text { id: bt; anchors.centerIn: parent; text: p.button || ""; color: ma.containsMouse ? th.accentText : th.text; font.pixelSize: Math.round(12 * th.s); font.family: th.family }
        MouseArea { id: ma; cursorShape: Qt.PointingHandCursor; anchors.fill: parent; hoverEnabled: true; onClicked: bridge.trigger(p.action) }
    }
}
