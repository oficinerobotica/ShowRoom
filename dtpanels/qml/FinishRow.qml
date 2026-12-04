// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2025-2026 OficineRobotica
// Finish: one tile per look (p.looks: {name, label, tip, gloss, clear, metal}), each a small
// sphere drawn in the colour of the part (bridge.values[p.colorParam]). The value is the name
// of the finish, "" when the sliders were moved by hand; the line under the tiles says what
// the hovered or chosen finish does (p.special when there is none).
import QtQuick

Item {
    id: row
    property var p
    property var th
    property string value: { var v = bridge.values[p.name]; return v === undefined ? "" : v }
    property color base: { var c = bridge.values[p.colorParam]; return c === undefined ? th.muted : c }
    property int hovered: -1
    property real gap: Math.round(4 * th.s)
    property real tile: Math.floor((width - (p.looks.length - 1) * gap) / Math.max(1, p.looks.length))
    implicitHeight: col.implicitHeight + Math.round(8 * th.s)
    width: parent ? parent.width : 0

    function tipOf(i) { return i >= 0 && i < p.looks.length ? p.looks[i].tip : "" }
    // Canvas gradients take CSS colour strings
    function css(c, a) { return "rgba(" + Math.round(c.r * 255) + "," + Math.round(c.g * 255) + "," + Math.round(c.b * 255) + "," + a + ")" }
    function chosen() { for (var i = 0; i < p.looks.length; ++i) if (p.looks[i].name === value) return i; return -1 }

    Column {
        id: col
        y: Math.round(4 * th.s)
        width: parent.width
        spacing: Math.round(6 * th.s)
        Text {
            text: p.label
            color: th.text
            font.pixelSize: Math.round(12 * th.s); font.family: th.family
        }
        Row {
            spacing: row.gap
            Repeater {
                model: p.looks
                Rectangle {
                    id: tileBox
                    property bool sel: modelData.name === row.value
                    width: row.tile; height: Math.round(52 * th.s)
                    radius: Math.round(6 * th.s)
                    color: sel ? th.card : (ma.pressed ? th.line : (ma.containsMouse ? th.field : "transparent"))
                    border.width: sel || activeFocus ? Math.max(1, Math.round(1.5 * th.s)) : 1
                    border.color: sel || activeFocus ? th.accent : th.line
                    activeFocusOnTab: true
                    Keys.onSpacePressed: bridge.setValue(p.name, modelData.name)
                    Keys.onReturnPressed: bridge.setValue(p.name, modelData.name)
                    Canvas {
                        id: sphere
                        property color tint: row.base
                        onTintChanged: requestPaint()
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: Math.round(5 * th.s)
                        width: Math.round(26 * th.s); height: width
                        opacity: 1.0 - 0.6 * modelData.clear
                        onPaint: {
                            var ctx = getContext("2d"), r = width / 2
                            ctx.reset()
                            var body = ctx.createRadialGradient(r * 0.8, r * 0.7, 0, r, r, r)
                            body.addColorStop(0, row.css(Qt.lighter(tint, 1.15), 1))
                            body.addColorStop(0.5, row.css(tint, 1))
                            body.addColorStop(1, row.css(Qt.darker(tint, 2.6), 1))
                            ctx.fillStyle = body
                            ctx.beginPath(); ctx.arc(r, r, r, 0, 2 * Math.PI); ctx.fill()
                            if (modelData.gloss > 0) {     // the highlight: wide and faint to small and bright
                                var spot = modelData.metal ? Qt.lighter(tint, 1.9) : Qt.rgba(1, 1, 1, 1)
                                var size = r * (1.1 - 0.85 * modelData.gloss)
                                var hl = ctx.createRadialGradient(r * 0.68, r * 0.6, 0, r * 0.68, r * 0.6, size)
                                hl.addColorStop(0, row.css(spot, 0.25 + 0.7 * modelData.gloss))
                                hl.addColorStop(1, row.css(spot, 0))
                                ctx.fillStyle = hl
                                ctx.beginPath(); ctx.arc(r, r, r, 0, 2 * Math.PI); ctx.fill()
                            }
                        }
                    }
                    Text {
                        anchors.bottom: parent.bottom
                        anchors.bottomMargin: Math.round(4 * th.s)
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: modelData.label
                        color: tileBox.sel ? th.accent : th.text
                        font.pixelSize: Math.round(10 * th.s); font.family: th.family; font.bold: tileBox.sel
                        elide: Text.ElideRight
                    }
                    MouseArea {
                        id: ma
                        anchors.fill: parent
                        hoverEnabled: true
                        onContainsMouseChanged: row.hovered = containsMouse ? index : (row.hovered === index ? -1 : row.hovered)
                        onClicked: bridge.setValue(p.name, modelData.name)
                    }
                }
            }
        }
        Text {      // always two lines high: a height that followed the text moved the panel under the mouse
            width: parent.width
            height: twoLines.implicitHeight
            text: row.hovered >= 0 ? row.tipOf(row.hovered)
                  : (row.chosen() >= 0 ? row.tipOf(row.chosen()) : p.special)
            color: th.muted
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
            font.pixelSize: Math.round(11 * th.s); font.family: th.family
            Text { id: twoLines; visible: false; text: "X\nX"; font: parent.font }
        }
    }
}
