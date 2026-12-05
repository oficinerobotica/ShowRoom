// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// Feature timeline of a Part Design Body along the bottom of the 3D view
// (dtpanels/timeline.py): one tile per feature, the Tip marker can be
// dragged to roll the model back.
import QtQuick

Item {
    id: root
    property var th: timeline.theme
    property real s: th.s
    property int tile: Math.round(26 * s)
    property int gap: Math.round(4 * s)
    property int pad: Math.round(7 * s)
    property int captionWidth: Math.round(130 * s)
    // as wide as the features need; the Python side caps it to the view
    property int wantedWidth: 4 + 2 * pad + captionWidth + pad + Math.max(count * pitch - gap, tile)
    onWantedWidthChanged: timeline.setWantedWidth(wantedWidth)
    Component.onCompleted: timeline.setWantedWidth(wantedWidth)
    // double click by hand: a click selects, and the new selection rebuilds
    // the tiles, so a tile's own handler never sees the second click
    property int lastTap: -1
    property double lastTapTime: 0
    property int pitch: tile + gap
    property int count: timeline.items.length
    // features at or after this slot are rolled back
    property int slot: timeline.tip >= 0 ? timeline.tip + 1 : (hasSolid() ? 0 : count)
    property bool dragging: false
    property int dragSlot: slot
    property int shownSlot: dragging ? dragSlot : slot
    property string hovered: ""

    function hasSolid() {
        for (var i = 0; i < count; ++i)
            if (timeline.items[i].kind === "solid") return true
        return false
    }
    function tapped(index) {
        var now = Date.now()
        if (index === lastTap && now - lastTapTime < Qt.styleHints.mouseDoubleClickInterval) {
            lastTap = -1
            timeline.edit(index)
            return
        }
        lastTap = index
        lastTapTime = now
        timeline.select(index)
    }
    function slotAt(xInList) {
        return Math.max(0, Math.min(count, Math.round((xInList + list.contentX) / pitch)))
    }

    Connections {
        target: timeline
        function onChanged() { Qt.callLater(function() { list.positionViewAtIndex(Math.max(timeline.tip, 0), ListView.Contain) }) }
    }

    // soft shadow
    Rectangle {
        x: card.x - 1; y: card.y + 3
        width: card.width + 2; height: card.height + 2
        radius: card.radius + 2
        color: Qt.rgba(0.08, 0.1, 0.13, 0.16)
    }
    Rectangle {
        id: card
        x: 2; y: 0
        width: root.width - 4; height: root.height - 4
        radius: Math.round(9 * s)
        color: Qt.rgba(Qt.color(th.window).r, Qt.color(th.window).g, Qt.color(th.window).b, 0.94)
        border.width: 1
        border.color: th.line

        Text {
            id: caption
            x: root.pad
            anchors.verticalCenter: parent.verticalCenter
            width: root.captionWidth
            elide: Text.ElideRight
            color: root.hovered ? th.text : th.muted
            font.pixelSize: Math.round(12 * s); font.family: th.family
            font.bold: !root.hovered
            text: root.hovered ? root.hovered : timeline.title + "  ·  " + root.count
        }

        ListView {
            id: list
            x: caption.x + caption.width + root.pad
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - x - root.pad
            height: root.tile
            orientation: ListView.Horizontal
            spacing: root.gap
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: timeline.items

            // the track the features sit on
            Rectangle {
                parent: list.contentItem
                z: -1
                x: 0; y: list.height / 2 - 1
                width: Math.max(list.contentWidth, list.width); height: 2
                color: th.line
            }

            delegate: Item {
                id: cell
                width: root.tile; height: root.tile
                property var f: modelData
                property bool rolledBack: index >= root.shownSlot

                Rectangle {
                    anchors.fill: parent
                    radius: Math.round(6 * s)
                    color: f.selected ? Qt.rgba(Qt.color(th.accent).r, Qt.color(th.accent).g, Qt.color(th.accent).b, 0.25)
                                      : (hover.hovered ? th.card : Qt.color(th.window))
                    border.width: f.selected ? 2 : 1
                    border.color: f.selected ? th.accent : (hover.hovered ? th.muted : th.line)
                }
                Image {
                    anchors.centerIn: parent
                    width: Math.round((f.kind === "solid" ? 18 : 14) * s); height: width
                    sourceSize.width: 64; sourceSize.height: 64
                    source: f.icon
                    opacity: cell.rolledBack || f.suppressed ? 0.3 : 1.0
                }
                // suppressed: crossed out
                Rectangle {
                    visible: f.suppressed
                    anchors.centerIn: parent
                    width: parent.width * 1.1; height: Math.max(2, Math.round(2 * s))
                    rotation: -45
                    color: th.muted
                }
                // failed recompute: red underline
                Rectangle {
                    visible: f.failed
                    anchors.bottom: parent.bottom; anchors.bottomMargin: 3
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: parent.width - 10; height: Math.max(2, Math.round(3 * s)); radius: height / 2
                    color: th.bad
                }

                HoverHandler {
                    id: hover
                    cursorShape: Qt.ArrowCursor
                    onHoveredChanged: {
                        if (hovered) root.hovered = f.label + (f.suppressed ? "  (suppressed)" : "") + (f.failed ? "  (failed)" : "")
                        else if (root.hovered.indexOf(f.label) === 0) root.hovered = ""
                    }
                }
                TapHandler {
                    acceptedButtons: Qt.LeftButton
                    onTapped: root.tapped(index)
                }
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    onTapped: { timeline.select(index); timeline.menu(index) }
                }
            }

            WheelHandler {
                onWheel: function(event) {
                    var d = event.angleDelta.y !== 0 ? event.angleDelta.y : event.angleDelta.x
                    list.contentX = Math.max(0, Math.min(list.contentWidth - list.width, list.contentX - d))
                }
            }
        }

        // the Tip marker, after the last feature that counts
        Item {
            id: marker
            z: 5
            width: Math.round(10 * s)
            height: list.height + Math.round(8 * s)
            y: list.y - Math.round(4 * s)
            x: list.x + root.shownSlot * root.pitch - root.gap / 2 - list.contentX - width / 2
            visible: x + width / 2 >= list.x - 1 && x + width / 2 <= list.x + list.width + 1

            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.max(2, Math.round(3 * s)); height: parent.height
                radius: width / 2
                color: th.accent
            }
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: parent.top
                width: parent.width; height: width; radius: width / 2
                color: th.accent
                border.width: 1; border.color: Qt.color(th.window)
            }
            MouseArea {
                anchors.fill: parent
                anchors.margins: -Math.round(4 * s)
                cursorShape: Qt.SizeHorCursor
                hoverEnabled: true
                onEntered: root.hovered = "Drag to roll the model back or forward"
                onExited: if (!root.dragging) root.hovered = ""
                onPressed: function(mouse) { root.dragSlot = root.slot; root.dragging = true }
                onPositionChanged: function(mouse) {
                    if (root.dragging)
                        root.dragSlot = root.slotAt(mapToItem(list, mouse.x, mouse.y).x)
                }
                onReleased: {
                    var target = root.dragSlot
                    root.dragging = false
                    root.hovered = ""
                    if (target !== root.slot) timeline.rollTo(target)
                }
                onCanceled: root.dragging = false
            }
        }
    }
}
