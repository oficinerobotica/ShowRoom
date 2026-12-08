// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// Feature timeline of a Part Design Body along the bottom of the 3D view
// (dtpanels/timeline.py): one tile per feature, the Tip marker can be
// dragged to roll the model back, the edges make the bar wider; it
// slides in and out (timeline.visible, timeline.animMs); the pin
// chooses between always there and hiding when the mouse leaves.
// A feature that uses sketches carries a counter: a click on it opens them in a
// box above the bar (the widget grows upwards while it is open, timeline.setAbove).
import QtQuick

Item {
    id: root
    // slides up and fades in when the bar comes, down and out when it goes
    opacity: timeline.visible ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: timeline.animMs; easing.type: Easing.OutCubic } }
    transform: Translate {
        y: timeline.visible ? 0 : root.height
        Behavior on y { NumberAnimation { duration: timeline.animMs; easing.type: Easing.OutCubic } }
    }
    property var th: timeline.theme
    property real s: th.s
    property int tile: Math.round(timeline.tile * s)
    property int gap: Math.round(4 * s)
    property int pad: Math.round(7 * s)
    property int edge: Math.round(6 * s)
    property int captionWidth: Math.round(120 * s)
    property int pitch: tile + gap
    property int count: features.count
    // features at or after this slot are rolled back
    property int slot: timeline.tip >= 0 ? timeline.tip + 1 : (hasSolid() ? 0 : count)
    property bool dragging: false
    property int dragSlot: slot
    property int shownSlot: dragging ? dragSlot : slot
    property string hovered: ""
    property int hintIndex: -1
    property int buttonSize: Math.round(Math.min(tile, 26 * s))
    property string shownBody: ""
    property int shownTip: -2
    // double click by hand, so that it survives a redraw between the clicks
    property int lastTap: -1
    property double lastTapTime: 0
    // the group of sketches open above the bar: the name of its feature
    property string openName: ""
    property int openRow: -1
    property var openSketches: []
    property int skTile: Math.round(tile * 0.85)
    property int above: openRow >= 0 ? openSketches.length * (skTile + gap) + 2 * pad + Math.round(8 * s) : 0
    onAboveChanged: timeline.setAbove(above)

    function toggleGroup(row) {
        var item = timeline.items[row]
        openName = (item && openName !== item.name) ? item.name : ""
        findOpen()
    }
    // the open group follows its feature through redraws; gone: closed
    function findOpen() {
        var items = timeline.items
        for (var i = 0; i < items.length; ++i) {
            if (openName !== "" && items[i].name === openName && items[i].count > 0) {
                openRow = i
                openSketches = items[i].sketches
                return
            }
        }
        openName = ""
        openRow = -1
        openSketches = []
    }

    function hasSolid() {
        for (var i = 0; i < count; ++i)
            if (features.get(i).kind === "solid") return true
        return false
    }
    // ``index`` is the feature's place in the Body (timeline.items[].feature)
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
    function scrollTo(x) {
        var low = -list.leftMargin, high = list.contentWidth + list.rightMargin - list.width
        list.contentX = Math.max(low, Math.min(Math.max(high, low), x))
    }
    // scroll just enough to see the Tip marker
    function showTip() {
        var at = slot * pitch - gap / 2 - list.contentX
        if (at > list.width - pitch / 2) scrollTo(list.contentX + at - list.width + pitch)
        else if (at < pitch / 2) scrollTo(list.contentX + at - pitch)
    }
    // the tiles are updated in place: the view keeps its scroll and its tiles
    function sync() {
        var items = timeline.items
        while (features.count > items.length) features.remove(features.count - 1)
        for (var i = 0; i < items.length; ++i) {
            var flat = {}       // the sketches stay out of the ListModel
            for (var key in items[i]) if (key !== "sketches") flat[key] = items[i][key]
            if (i < features.count) features.set(i, flat)
            else features.append(flat)
        }
        if (timeline.title !== shownBody) openName = ""
        findOpen()
        if (timeline.title !== shownBody || timeline.tip !== shownTip) {
            shownBody = timeline.title
            shownTip = timeline.tip
            Qt.callLater(showTip)
        }
    }
    ListModel { id: features }
    Connections {
        target: timeline
        function onChanged() { root.sync() }
        function onCloseGroup() { root.openName = ""; root.findOpen() }
    }
    Component.onCompleted: sync()

    // soft shadow
    Rectangle {
        x: card.x - 1; y: card.y + 3
        width: card.width + 2; height: card.height + 2
        radius: card.radius + 2
        color: Qt.rgba(0.08, 0.1, 0.13, 0.16)
    }
    Rectangle {
        id: card
        x: 2; y: root.above
        width: root.width - 4; height: root.height - root.above - 4
        radius: Math.round(9 * s)
        color: Qt.rgba(Qt.color(th.window).r, Qt.color(th.window).g, Qt.color(th.window).b, 0.94)
        border.width: 1
        border.color: th.line

        Text {
            id: caption
            x: root.pad
            anchors.verticalCenter: list.verticalCenter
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
            y: root.pad
            width: steps.x - x - root.pad
            height: root.tile
            orientation: ListView.Horizontal
            spacing: root.gap
            // room for the Tip marker before the first and after the last tile
            leftMargin: root.gap
            rightMargin: root.pitch
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: features

            // the track the features sit on
            Rectangle {
                parent: list.contentItem
                z: -1
                x: -list.leftMargin; y: list.height / 2 - 1
                width: Math.max(list.contentWidth + list.leftMargin + list.rightMargin, list.width); height: 2
                color: th.line
            }

            delegate: Item {
                id: cell
                width: root.tile; height: root.tile
                property bool rolledBack: index >= root.shownSlot

                Rectangle {
                    anchors.fill: parent
                    radius: Math.round(6 * s)
                    color: model.selected ? Qt.rgba(Qt.color(th.accent).r, Qt.color(th.accent).g, Qt.color(th.accent).b, 0.25)
                                          : (hover.hovered ? th.card : Qt.color(th.window))
                    border.width: model.selected ? 2 : 1
                    border.color: model.selected ? th.accent : (hover.hovered ? th.muted : th.line)
                }
                Image {
                    anchors.centerIn: parent
                    width: Math.round(root.tile * (model.kind === "solid" ? 0.7 : 0.55)); height: width
                    sourceSize.width: 64; sourceSize.height: 64
                    source: model.icon
                    opacity: cell.rolledBack || model.suppressed ? 0.3 : 1.0
                }
                // suppressed: crossed out
                Rectangle {
                    visible: model.suppressed
                    anchors.centerIn: parent
                    width: parent.width * 1.1; height: Math.max(2, Math.round(2 * s))
                    rotation: -45
                    color: th.muted
                }
                // failed recompute: red underline
                Rectangle {
                    visible: model.failed
                    anchors.bottom: parent.bottom; anchors.bottomMargin: 3
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: parent.width - 10; height: Math.max(2, Math.round(3 * s)); radius: height / 2
                    color: th.bad
                }

                HoverHandler {
                    id: hover
                    cursorShape: Qt.ArrowCursor
                    onHoveredChanged: {
                        if (hovered) {
                            root.hovered = model.label + (model.op === "add" ? "  · adds" : model.op === "sub" ? "  · removes" : "") + (model.suppressed ? "  (suppressed)" : "") + (model.failed ? "  (failed)" : "")
                            root.hintIndex = model.feature
                            timeline.hint(model.feature)
                        } else {
                            if (root.hovered.indexOf(model.label) === 0) root.hovered = ""
                            if (root.hintIndex === model.feature) {
                                root.hintIndex = -1
                                timeline.hint(-1)
                            }
                        }
                    }
                }
                TapHandler {
                    acceptedButtons: Qt.LeftButton
                    onTapped: root.tapped(model.feature)
                }
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    onTapped: { timeline.select(model.feature); timeline.menu(model.feature) }
                }
            }

            WheelHandler {
                onWheel: function(event) {
                    var d = event.angleDelta.y !== 0 ? event.angleDelta.y : event.angleDelta.x
                    root.scrollTo(list.contentX - d)
                }
            }
        }

        // the sketches a feature uses: a counter on the top edge of its tile, a click
        // opens them above the bar (drawn here, not in the list, which clips)
        Repeater {
            model: features
            Rectangle {
                property bool isOpen: root.openRow === index
                property real centre: list.x + index * root.pitch - list.contentX + root.tile / 2
                visible: model.count > 0 && centre >= list.x && centre <= list.x + list.width
                width: arrow.width + countText.implicitWidth + Math.round(9 * s)
                height: Math.round(11 * s); radius: height / 2
                x: centre - width / 2
                y: list.y - Math.round(7 * s)
                z: 6
                color: isOpen ? th.accent : (badge.hovered ? th.card : Qt.color(th.window))
                border.width: 1; border.color: isOpen ? th.accent : th.muted
                // a small arrow: up opens the sketches above, down closes them
                Canvas {
                    id: arrow
                    property bool down: parent.isOpen
                    property color ink: parent.isOpen ? th.accentText : th.text
                    onDownChanged: requestPaint()
                    onInkChanged: requestPaint()
                    width: Math.round(6 * s); height: Math.round(4 * s)
                    x: Math.round(3 * s)
                    anchors.verticalCenter: parent.verticalCenter
                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.reset()
                        ctx.strokeStyle = ink
                        ctx.lineWidth = Math.max(1, 1.3 * s)
                        ctx.beginPath()
                        if (down) { ctx.moveTo(0.5, 0.5); ctx.lineTo(width / 2, height - 0.5); ctx.lineTo(width - 0.5, 0.5) }
                        else { ctx.moveTo(0.5, height - 0.5); ctx.lineTo(width / 2, 0.5); ctx.lineTo(width - 0.5, height - 0.5) }
                        ctx.stroke()
                    }
                }
                Text {
                    id: countText
                    anchors.verticalCenter: parent.verticalCenter
                    x: arrow.x + arrow.width + Math.round(2 * s)
                    text: model.count
                    color: parent.isOpen ? th.accentText : th.text
                    font.pixelSize: Math.round(9 * s); font.family: th.family; font.bold: true
                }
                HoverHandler {
                    id: badge
                    cursorShape: Qt.PointingHandCursor
                    onHoveredChanged: {
                        if (hovered) root.hovered = parent.isOpen ? "Click to hide the sketches"
                            : (model.count === 1 ? "1 sketch: click to show it" : model.count + " sketches: click to show them")
                        else if (root.hovered.indexOf("sketch") > 0) root.hovered = ""
                    }
                }
                TapHandler {       // the tap is the counter's alone: the feature is not selected
                    acceptedButtons: Qt.LeftButton
                    gesturePolicy: TapHandler.WithinBounds
                    grabPermissions: PointerHandler.CanTakeOverFromAnything
                    onTapped: root.toggleGroup(index)
                }
            }
        }

        // scroll bar under the tiles, when they don't all fit
        Item {
            id: scroller
            x: list.x; width: list.width
            y: list.y + list.height + Math.round(3 * s)
            height: Math.max(4, Math.round(5 * s))
            visible: list.visibleArea.widthRatio < 0.999
            Rectangle {
                anchors.fill: parent; radius: height / 2
                color: th.line; opacity: 0.5
            }
            Rectangle {
                id: thumb
                x: list.visibleArea.xPosition * scroller.width
                width: Math.max(list.visibleArea.widthRatio * scroller.width, 2 * height)
                height: parent.height; radius: height / 2
                color: thumbArea.pressed || thumbArea.containsMouse ? th.accent : th.muted
            }
            MouseArea {
                id: thumbArea
                anchors.fill: parent
                anchors.topMargin: -3; anchors.bottomMargin: -3
                hoverEnabled: true
                property real grab: 0
                function follow(x) {
                    var total = list.contentWidth + list.leftMargin + list.rightMargin
                    root.scrollTo((x - grab) / scroller.width * total - list.leftMargin)
                }
                onPressed: function(mouse) {
                    var inThumb = mouse.x >= thumb.x && mouse.x <= thumb.x + thumb.width
                    grab = inThumb ? mouse.x - thumb.x : thumb.width / 2
                    follow(mouse.x)
                }
                onPositionChanged: function(mouse) { if (pressed) follow(mouse.x) }
            }
        }

        // the Tip marker, after the last feature that counts
        Item {
            id: marker
            z: 5
            width: Math.round(10 * s)
            height: list.height + Math.round(6 * s)
            y: list.y - Math.round(4 * s)
            x: list.x + root.shownSlot * root.pitch - root.gap / 2 - list.contentX - width / 2
            visible: x + width / 2 >= list.x && x + width / 2 <= list.x + list.width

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

        // one solid feature back / forward
        Row {
            id: steps
            x: card.width - width - root.pad - root.edge / 2
            anchors.verticalCenter: list.verticalCenter
            spacing: Math.round(3 * s)
            Repeater {
                model: [{ d: -1, glyph: "\u2039", tip: "Roll back one feature" },
                        { d: 1, glyph: "\u203A", tip: "Roll forward one feature" }]
                Rectangle {
                    width: root.buttonSize; height: root.buttonSize
                    radius: Math.round(6 * s)
                    color: stepTap.pressed ? th.line : (stepHover.hovered ? th.card : "transparent")
                    border.width: 1
                    border.color: stepHover.hovered ? th.muted : th.line
                    Text {
                        anchors.centerIn: parent
                        anchors.verticalCenterOffset: -Math.round(1 * s)
                        text: modelData.glyph
                        color: th.text
                        font.pixelSize: Math.round(18 * s); font.family: th.family; font.bold: true
                    }
                    HoverHandler {
                        id: stepHover
                        cursorShape: Qt.ArrowCursor
                        onHoveredChanged: root.hovered = hovered ? modelData.tip : ""
                    }
                    TapHandler { id: stepTap; onTapped: timeline.step(modelData.d) }
                }
            }
            // pinned: the bar stays; not pinned: it hides when the mouse leaves
            Rectangle {
                width: root.buttonSize; height: root.buttonSize
                radius: Math.round(6 * s)
                color: pinTap.pressed ? th.line : (pinHover.hovered ? th.card : "transparent")
                border.width: 1
                border.color: pinHover.hovered ? th.muted : th.line
                Image {
                    anchors.centerIn: parent
                    width: Math.round(root.buttonSize * 0.65); height: width
                    sourceSize.width: 48; sourceSize.height: 48
                    source: timeline.pinIcon
                }
                function tip() {
                    return timeline.pinned ? "Pinned: the bar stays (click to let it hide)"
                                           : "Hides when the mouse leaves, comes back at the bottom edge (click to pin)"
                }
                HoverHandler {
                    id: pinHover
                    cursorShape: Qt.ArrowCursor
                    onHoveredChanged: root.hovered = hovered ? parent.tip() : ""
                }
                TapHandler {
                    id: pinTap
                    onTapped: { timeline.togglePin(); root.hovered = "" }
                }
            }
        }

        // the left and right edges make the bar wider or narrower (it stays centred)
        Repeater {
            model: [-1, 1]
            MouseArea {
                property int side: modelData
                property real startX: 0
                property real startWidth: 0
                x: side < 0 ? 0 : card.width - width
                width: root.edge; height: card.height
                z: 10
                cursorShape: Qt.SizeHorCursor
                onPressed: function(mouse) {
                    startX = mapToGlobal(mouse.x, 0).x
                    startWidth = root.width
                }
                onPositionChanged: function(mouse) {
                    if (pressed)
                        timeline.resizeTo(Math.round(startWidth + 2 * side * (mapToGlobal(mouse.x, 0).x - startX)))
                }
                onReleased: timeline.keepWidth()
            }
        }
    }

    // the open group: its sketches in a box above their feature
    Rectangle {
        id: group
        visible: root.openRow >= 0
        z: 20
        property real tileX: card.x + list.x + root.openRow * root.pitch - list.contentX
        width: root.skTile + 2 * root.pad
        height: Math.max(0, root.above - Math.round(8 * s))
        x: Math.max(card.x, Math.min(card.x + card.width - width, tileX + (root.tile - width) / 2))
        y: 0
        radius: Math.round(8 * s)
        color: Qt.rgba(Qt.color(th.window).r, Qt.color(th.window).g, Qt.color(th.window).b, 0.96)
        border.width: 1; border.color: th.line
        // the stem down to the feature
        Rectangle {
            width: Math.max(2, Math.round(2 * s)); height: Math.round(8 * s) + 1
            x: Math.max(0, Math.min(group.width - width, group.tileX + root.tile / 2 - group.x - width / 2))
            y: group.height - 1
            color: th.line
        }
        Column {
            x: root.pad; y: root.pad
            spacing: root.gap
            Repeater {
                model: root.openSketches
                Item {
                    width: root.skTile; height: root.skTile
                    property bool rolledBack: root.openRow >= root.shownSlot
                    Rectangle {
                        anchors.fill: parent
                        radius: Math.round(5 * s)
                        color: modelData.selected ? Qt.rgba(Qt.color(th.accent).r, Qt.color(th.accent).g, Qt.color(th.accent).b, 0.25)
                                                  : (skHover.hovered ? th.card : Qt.color(th.window))
                        border.width: modelData.selected ? 2 : 1
                        border.color: modelData.selected ? th.accent : (skHover.hovered ? th.muted : th.line)
                    }
                    Image {
                        anchors.centerIn: parent
                        width: Math.round(root.skTile * 0.6); height: width
                        sourceSize.width: 64; sourceSize.height: 64
                        source: modelData.icon
                        opacity: parent.rolledBack ? 0.3 : 1.0
                    }
                    Rectangle {
                        visible: modelData.failed
                        anchors.bottom: parent.bottom; anchors.bottomMargin: 3
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: parent.width - 8; height: Math.max(2, Math.round(3 * s)); radius: height / 2
                        color: th.bad
                    }
                    HoverHandler {
                        id: skHover
                        onHoveredChanged: {
                            if (hovered) {
                                root.hovered = modelData.label + (modelData.failed ? "  (failed)" : "")
                                root.hintIndex = modelData.feature
                                timeline.hint(modelData.feature)
                            } else {
                                if (root.hovered.indexOf(modelData.label) === 0) root.hovered = ""
                                if (root.hintIndex === modelData.feature) {
                                    root.hintIndex = -1
                                    timeline.hint(-1)
                                }
                            }
                        }
                    }
                    TapHandler {
                        acceptedButtons: Qt.LeftButton
                        onTapped: root.tapped(modelData.feature)
                    }
                    TapHandler {
                        acceptedButtons: Qt.RightButton
                        onTapped: { timeline.select(modelData.feature); timeline.menu(modelData.feature) }
                    }
                }
            }
        }
    }
}
