// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// Feature timeline of a Part Design Body along the bottom of the 3D view
// (dtpanels/timeline.py): one icon per feature on a line that is coloured
// up to the Tip; the Tip marker can be dragged to roll the model back. The
// bar is as wide as its features need, up to the width the edges were
// dragged to; past that it scrolls (wheel, drag, a thin bar on hover).
// It slides in and out (timeline.visible, timeline.animMs); not pinned, it
// leaves a small tab with the Body's name (timeline.pill).
// A feature that uses sketches carries a counter: a click on it opens them in a
// box above the bar (the widget grows upwards while it is open, timeline.setAbove).
import QtQuick

Item {
    id: root
    property var th: timeline.theme
    property real s: th.s
    property int tile: Math.round(timeline.tile * s)
    property int gap: Math.round(4 * s)
    property int pad: Math.round(5 * s)         // inside the card, around the tiles
    property int roomTop: Math.round(3 * s)     // over the card: the counters stick out
    property int edge: Math.round(4 * s)
    property int captionWidth: Math.round(126 * s)
    property int pitch: tile + gap
    property int count: features.count
    // features at or after this slot are rolled back
    property int slot: timeline.tip >= 0 ? timeline.tip + 1 : (hasSolid() ? 0 : count)
    property bool dragging: false
    property int dragSlot: slot
    property int shownSlot: dragging ? dragSlot : slot
    property string hovered: ""
    property int hintIndex: -1
    property int buttonSize: Math.round(timeline.tile * 0.8 * s)
    property string shownBody: ""
    property int shownTip: -2
    // double click by hand, so that it survives a redraw between the clicks
    property int lastTap: -1
    property double lastTapTime: 0
    // the group of sketches open above the bar: the name of its feature
    property string openName: ""
    property int openRow: -1
    property var openSketches: []
    property int rowHeight: Math.round(Math.max(20, timeline.tile * 0.8) * s)
    property int boxPad: Math.round(3 * s)
    property int above: openRow >= 0 ? openSketches.length * rowHeight + 2 * boxPad + Math.round(6 * s) : 0
    onAboveChanged: timeline.setAbove(above)
    // the width that shows every feature, and the tab left when hidden
    property int natural: 4 + pad + captionWidth + 2 * gap + list.leftMargin + list.rightMargin
                          + Math.max(0, count * pitch - gap) + 2 * gap + steps.width + pad
    property int pillWidth: pill.width + 8
    onNaturalChanged: timeline.setSizes(natural, pillWidth)
    onPillWidthChanged: timeline.setSizes(natural, pillWidth)
    // the tint of a hovered button or tile
    function tint(alpha) {
        var c = Qt.color(th.text)
        return Qt.tint(th.window, Qt.rgba(c.r, c.g, c.b, alpha))
    }
    function faded(colour, alpha) {
        var c = Qt.color(colour)
        return Qt.rgba(c.r, c.g, c.b, alpha)
    }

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
    // is there a solid feature before (-1) or after (+1) the Tip?
    function solidBeside(side) {
        var tip = timeline.tip
        for (var i = 0; i < count; ++i)
            if (features.get(i).kind === "solid" && (side < 0 ? i < tip : i > tip)) return true
        return false
    }
    property bool canBack: count >= 0 && timeline.tip >= 0 && solidBeside(-1)
    property bool canForward: count >= 0 && solidBeside(1)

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
    Component.onCompleted: { sync(); timeline.setSizes(natural, pillWidth) }
    FontMetrics { id: rowFont; font.pixelSize: Math.round(11.5 * s); font.family: th.family }

    // ---------------------------------------------------------------- the bar
    Item {
        id: bar
        anchors.fill: parent
        // slides up and fades in when the bar comes, down and out when it goes
        opacity: timeline.visible ? 1 : 0
        visible: opacity > 0.01
        Behavior on opacity { NumberAnimation { duration: timeline.animMs; easing.type: Easing.OutCubic } }
        transform: Translate {
            y: timeline.visible ? 0 : root.height
            Behavior on y { NumberAnimation { duration: timeline.animMs; easing.type: Easing.OutCubic } }
        }

        // soft shadow: two faint layers, no hard edge under the bar
        Rectangle {
            x: card.x - 2; y: card.y + 1
            width: card.width + 4; height: card.height + 3
            radius: card.radius + 2
            color: Qt.rgba(0.08, 0.1, 0.13, 0.05)
        }
        Rectangle {
            x: card.x - 1; y: card.y + 1
            width: card.width + 2; height: card.height + 1
            radius: card.radius + 1
            color: Qt.rgba(0.08, 0.1, 0.13, 0.08)
        }
        Rectangle {
            id: card
            x: 2; y: root.above + root.roomTop
            width: root.width - 4; height: root.tile + 2 * root.pad
            radius: Math.round(8 * s)
            color: th.window
            border.width: 1
            border.color: th.line

            HoverHandler { id: barHover }

            // the Body, or the name of what the mouse is on
            Row {
                id: caption
                x: root.pad + Math.round(2 * s)
                anchors.verticalCenter: list.verticalCenter
                spacing: Math.round(6 * s)
                Image {
                    id: bodyIcon
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.round(16 * s); height: width
                    sourceSize.width: 48; sourceSize.height: 48
                    source: timeline.bodyIcon
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.min(implicitWidth, root.captionWidth - bodyIcon.width - 2 * caption.spacing
                                    - (countText.visible ? countText.implicitWidth : 0))
                    elide: Text.ElideRight
                    color: th.text
                    font.pixelSize: Math.round(12 * s); font.family: th.family; font.bold: true
                    text: root.hovered ? root.hovered : timeline.title
                }
                Text {
                    id: countText
                    visible: !root.hovered
                    anchors.verticalCenter: parent.verticalCenter
                    color: th.muted
                    font.pixelSize: Math.round(11 * s); font.family: th.family
                    text: root.count
                }
            }

            ListView {
                id: list
                x: root.pad + root.captionWidth + 2 * root.gap
                y: root.pad
                width: steps.x - x - 2 * root.gap
                height: root.tile
                orientation: ListView.Horizontal
                spacing: root.gap
                // room for the Tip marker before the first and after the last tile
                leftMargin: Math.round(6 * s)
                rightMargin: Math.round(8 * s)
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: features
                onContentXChanged: wake.restart()

                // the line the features sit on, coloured up to the Tip
                Rectangle {
                    parent: list.contentItem
                    z: -2
                    x: -list.leftMargin; y: list.height / 2 - height / 2
                    width: Math.max(list.contentWidth + list.leftMargin + list.rightMargin, list.width)
                    height: Math.max(2, Math.round(2 * s))
                    color: th.line
                }
                Rectangle {
                    parent: list.contentItem
                    z: -1
                    x: -list.leftMargin; y: list.height / 2 - height / 2
                    width: Math.max(0, root.shownSlot * root.pitch - root.gap / 2 + list.leftMargin)
                    height: Math.max(2, Math.round(2 * s))
                    color: th.accent
                }

                delegate: Item {
                    id: cell
                    width: root.tile; height: root.tile
                    property bool rolledBack: index >= root.shownSlot

                    // no frame: a tint under the mouse, the accent when selected
                    Rectangle {
                        anchors.fill: parent
                        radius: Math.round(5 * s)
                        color: model.selected ? Qt.tint(th.window, root.faded(th.accent, 0.18))
                                              : (hover.hovered ? root.tint(0.08) : Qt.color(th.window))
                        border.width: model.selected ? Math.max(1, Math.round(1.5 * s)) : 0
                        border.color: th.accent
                    }
                    Image {
                        anchors.centerIn: parent
                        width: Math.round(root.tile * (model.kind === "solid" ? 0.67 : 0.55)); height: width
                        sourceSize.width: 64; sourceSize.height: 64
                        source: model.icon
                        opacity: cell.rolledBack || model.suppressed ? 0.38 : 1.0
                    }
                    // suppressed: crossed out
                    Rectangle {
                        visible: model.suppressed
                        anchors.centerIn: parent
                        width: parent.width * 0.8; height: Math.max(2, Math.round(2 * s))
                        radius: height / 2
                        rotation: -40
                        color: th.muted
                    }
                    // failed recompute: a red dot in the corner
                    Rectangle {
                        visible: model.failed
                        anchors.right: parent.right; anchors.bottom: parent.bottom
                        width: Math.round(8 * s); height: width; radius: width / 2
                        color: th.bad
                        border.width: Math.max(1, Math.round(1.5 * s)); border.color: Qt.color(th.window)
                    }

                    HoverHandler {
                        id: hover
                        cursorShape: Qt.ArrowCursor
                        onHoveredChanged: {
                            if (hovered) {
                                root.hovered = model.label
                                root.hintIndex = model.feature
                                timeline.hint(model.feature)
                            } else {
                                if (root.hovered === model.label) root.hovered = ""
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
            Timer { id: wake; interval: 900 }

            // more features on that side: the edge of the list fades out
            Rectangle {
                x: list.x; y: list.y; z: 4
                width: Math.round(14 * s); height: list.height
                visible: list.contentX > -list.leftMargin + 1
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: th.window }
                    GradientStop { position: 1; color: root.faded(th.window, 0) }
                }
            }
            Rectangle {
                x: list.x + list.width - width; y: list.y; z: 4
                width: Math.round(14 * s); height: list.height
                visible: list.contentX < list.contentWidth + list.rightMargin - list.width - 1
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: root.faded(th.window, 0) }
                    GradientStop { position: 1; color: th.window }
                }
            }

            // the sketches a feature uses: a small counter on the top edge of its
            // tile, a click opens them above the bar (drawn here: the list clips)
            Repeater {
                model: features
                Rectangle {
                    property bool isOpen: root.openRow === index
                    property real centre: list.x + index * root.pitch - list.contentX + root.tile / 2
                    visible: model.count > 0 && centre >= list.x && centre <= list.x + list.width
                    width: Math.max(Math.round(13 * s), countLabel.implicitWidth + Math.round(6 * s))
                    height: Math.round(11 * s); radius: Math.round(3 * s)
                    x: centre - width / 2
                    y: list.y - Math.round(6 * s)
                    z: 6
                    color: isOpen ? th.accent : Qt.color(th.window)
                    border.width: 1
                    border.color: isOpen ? th.accent : (badge.hovered ? th.muted : th.line)
                    Text {
                        id: countLabel
                        anchors.centerIn: parent
                        text: model.count
                        color: parent.isOpen ? th.accentText : (badge.hovered ? th.text : th.muted)
                        font.pixelSize: Math.round(8 * s); font.family: th.family; font.bold: true
                    }
                    HoverHandler { id: badge; cursorShape: Qt.PointingHandCursor }
                    TapHandler {       // the tap is the counter's alone: the feature is not selected
                        acceptedButtons: Qt.LeftButton
                        gesturePolicy: TapHandler.WithinBounds
                        grabPermissions: PointerHandler.CanTakeOverFromAnything
                        onTapped: root.toggleGroup(index)
                    }
                }
            }

            // a thin scroll bar under the tiles: only when they don't all fit,
            // and only while the mouse is on the bar or the list moves
            Item {
                id: scroller
                property bool needed: list.visibleArea.widthRatio < 0.999
                property bool awake: barHover.hovered || thumbArea.pressed || wake.running || list.moving
                x: list.x; width: list.width
                y: list.y + list.height + Math.max(1, Math.round(1 * s))
                height: Math.max(2, Math.round(3 * s))
                opacity: needed && awake ? 1 : 0
                visible: opacity > 0.01
                Behavior on opacity { NumberAnimation { duration: 160 } }
                Rectangle {
                    id: thumb
                    x: list.visibleArea.xPosition * scroller.width
                    width: Math.max(list.visibleArea.widthRatio * scroller.width, 4 * height)
                    height: parent.height; radius: height / 2
                    color: thumbArea.pressed || thumbArea.containsMouse ? th.accent : th.muted
                    opacity: thumbArea.pressed || thumbArea.containsMouse ? 1 : 0.6
                }
                MouseArea {
                    id: thumbArea
                    anchors.fill: parent
                    anchors.topMargin: -2; anchors.bottomMargin: -4
                    enabled: scroller.needed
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
                width: Math.round(8 * s)
                height: list.height + Math.round(5 * s)
                y: list.y - Math.round(3 * s)
                x: list.x + root.shownSlot * root.pitch - root.gap / 2 - list.contentX - width / 2
                visible: x + width / 2 >= list.x && x + width / 2 <= list.x + list.width

                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.max(2, Math.round(2 * s)); height: parent.height
                    radius: width / 2
                    color: th.accent
                }
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: parent.top
                    width: parent.width; height: width; radius: width / 2
                    color: th.accent
                    border.width: Math.max(1, Math.round(1.5 * s)); border.color: Qt.color(th.window)
                }
                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -Math.round(4 * s)
                    cursorShape: Qt.SizeHorCursor
                    onPressed: function(mouse) { root.dragSlot = root.slot; root.dragging = true }
                    onPositionChanged: function(mouse) {
                        if (root.dragging)
                            root.dragSlot = root.slotAt(mapToItem(list, mouse.x, mouse.y).x)
                    }
                    onReleased: {
                        var target = root.dragSlot
                        root.dragging = false
                        if (target !== root.slot) timeline.rollTo(target)
                    }
                    onCanceled: root.dragging = false
                }
            }

            // the Tip: to the first solid feature, one back, one forward, to the end;
            // then the pin
            Row {
                id: steps
                x: card.width - width - root.pad
                anchors.verticalCenter: list.verticalCenter
                spacing: root.gap
                Rectangle {
                    width: stepRow.width + 2 * Math.round(2 * s)
                    height: root.buttonSize + 2 * Math.round(2 * s)
                    radius: Math.round(6 * s)
                    color: root.tint(0.05)
                    Row {
                        id: stepRow
                        x: Math.round(2 * s); y: x
                        Repeater {
                            model: [{ d: -2, bar: true }, { d: -1, bar: false },
                                    { d: 1, bar: false }, { d: 2, bar: true }]
                            Rectangle {
                                property bool usable: modelData.d < 0 ? root.canBack : root.canForward
                                width: root.buttonSize; height: root.buttonSize
                                radius: Math.round(4 * s)
                                color: usable && stepHover.hovered ? (stepTap.pressed ? root.tint(0.14) : Qt.color(th.window))
                                                                   : "transparent"
                                opacity: usable ? 1 : 0.35
                                Canvas {
                                    id: glyph
                                    anchors.centerIn: parent
                                    width: Math.round(root.buttonSize * 0.58); height: width
                                    property color ink: th.text
                                    onInkChanged: requestPaint()
                                    onWidthChanged: requestPaint()
                                    onPaint: {
                                        var c = getContext("2d"), w = width, back = modelData.d < 0
                                        function px(f) { return back ? w * f : w * (1 - f) }
                                        c.reset()
                                        c.strokeStyle = ink
                                        c.lineWidth = Math.max(1.2, 1.6 * s)
                                        c.lineCap = "round"; c.lineJoin = "round"
                                        c.beginPath()
                                        var tipX = modelData.bar ? 0.45 : 0.35, armX = modelData.bar ? 0.75 : 0.65
                                        c.moveTo(px(armX), w * 0.2); c.lineTo(px(tipX), w * 0.5); c.lineTo(px(armX), w * 0.8)
                                        if (modelData.bar) { c.moveTo(px(0.22), w * 0.2); c.lineTo(px(0.22), w * 0.8) }
                                        c.stroke()
                                    }
                                }
                                HoverHandler { id: stepHover; cursorShape: Qt.ArrowCursor }
                                TapHandler {
                                    id: stepTap
                                    onTapped: if (parent.usable) timeline.step(modelData.d)
                                }
                            }
                        }
                    }
                }
                // pinned: the bar stays; not pinned: it hides when the mouse leaves
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: root.buttonSize; height: root.buttonSize
                    radius: Math.round(4 * s)
                    color: timeline.pinned ? Qt.tint(th.window, root.faded(th.accent, 0.16))
                                           : (pinHover.hovered ? root.tint(0.08) : "transparent")
                    Image {
                        anchors.centerIn: parent
                        width: Math.round(root.buttonSize * 0.65); height: width
                        sourceSize.width: 48; sourceSize.height: 48
                        source: timeline.pinIcon
                    }
                    HoverHandler { id: pinHover; cursorShape: Qt.ArrowCursor }
                    TapHandler { onTapped: timeline.togglePin() }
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

        // the open group: the names of its sketches in a box above their feature
        Rectangle {
            id: group
            visible: root.openRow >= 0
            z: 20
            property real tileCentre: card.x + list.x + root.openRow * root.pitch - list.contentX + root.tile / 2
            property real widest: {
                var w = 0
                for (var i = 0; i < root.openSketches.length; ++i)
                    w = Math.max(w, rowFont.advanceWidth(root.openSketches[i].label))
                return w
            }
            width: Math.ceil(widest) + Math.round(14 * s) + Math.round(19 * s) + 2 * root.boxPad
            height: root.openSketches.length * root.rowHeight + 2 * root.boxPad
            x: Math.max(card.x, Math.min(card.x + card.width - width, tileCentre - width / 2))
            y: 0
            radius: Math.round(6 * s)
            color: Qt.color(th.window)
            border.width: 1; border.color: th.line
            // the point down to the feature: a turned square under the box
            Rectangle {
                id: point
                z: -1
                width: Math.round(8 * s); height: width
                rotation: 45
                x: Math.max(group.radius, Math.min(group.width - width - group.radius,
                                                   group.tileCentre - group.x - width / 2))
                y: group.height - height / 2 - 1
                color: Qt.color(th.window)
                border.width: 1; border.color: th.line
            }
            Rectangle {     // opens the box's bottom edge where the point leaves it
                property real half: point.width * 0.7071 - 1.5
                x: point.x + point.width / 2 - half; width: 2 * half
                y: group.height - 1; height: 1
                color: Qt.color(th.window)
            }
            Column {
                x: root.boxPad; y: root.boxPad
                Repeater {
                    model: root.openSketches
                    Item {
                        width: group.width - 2 * root.boxPad; height: root.rowHeight
                        property bool rolledBack: root.openRow >= root.shownSlot
                        Rectangle {
                            anchors.fill: parent
                            radius: Math.round(4 * s)
                            color: modelData.selected ? Qt.tint(th.window, root.faded(th.accent, 0.18))
                                                      : (skHover.hovered ? root.tint(0.08) : "transparent")
                            border.width: modelData.selected ? Math.max(1, Math.round(1.5 * s)) : 0
                            border.color: th.accent
                        }
                        Image {
                            id: skIcon
                            x: Math.round(5 * s)
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.round(14 * s); height: width
                            sourceSize.width: 48; sourceSize.height: 48
                            source: modelData.icon
                            opacity: parent.rolledBack ? 0.45 : 1.0
                        }
                        Text {
                            x: skIcon.x + skIcon.width + Math.round(6 * s)
                            anchors.verticalCenter: parent.verticalCenter
                            text: modelData.label
                            color: modelData.failed ? th.bad : th.text
                            opacity: parent.rolledBack ? 0.6 : 1.0
                            font: rowFont.font
                        }
                        HoverHandler {
                            id: skHover
                            onHoveredChanged: {
                                if (hovered) {
                                    root.hovered = modelData.label
                                    root.hintIndex = modelData.feature
                                    timeline.hint(modelData.feature)
                                } else {
                                    if (root.hovered === modelData.label) root.hovered = ""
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

    // ------------------------------------------- hidden: a tab with the Body
    Rectangle {
        x: pill.x - 1; y: pill.y + 1
        width: pill.width + 2; height: pill.height + 1
        radius: pill.radius + 1
        color: Qt.rgba(0.08, 0.1, 0.13, 0.1)
        opacity: pill.opacity
        visible: pill.visible
    }
    Rectangle {
        id: pill
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom; anchors.bottomMargin: 4
        width: pillRow.width + Math.round(14 * s)
        height: Math.round(22 * s)
        radius: Math.round(5 * s)
        color: th.window
        border.width: 1; border.color: th.line
        opacity: timeline.pill ? 1 : 0
        visible: opacity > 0.01
        Behavior on opacity { NumberAnimation { duration: timeline.animMs; easing.type: Easing.OutCubic } }
        Row {
            id: pillRow
            anchors.centerIn: parent
            spacing: Math.round(5 * s)
            Image {
                anchors.verticalCenter: parent.verticalCenter
                width: Math.round(13 * s); height: width
                sourceSize.width: 48; sourceSize.height: 48
                source: timeline.bodyIcon
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, Math.round(160 * s))
                elide: Text.ElideRight
                text: timeline.title
                color: th.text
                font.pixelSize: Math.round(11 * s); font.family: th.family; font.bold: true
            }
            Canvas {
                anchors.verticalCenter: parent.verticalCenter
                width: Math.round(8 * s); height: Math.round(5 * s)
                property color ink: th.muted
                onInkChanged: requestPaint()
                onPaint: {
                    var c = getContext("2d")
                    c.reset()
                    c.strokeStyle = ink
                    c.lineWidth = Math.max(1.2, 1.5 * s)
                    c.lineCap = "round"; c.lineJoin = "round"
                    c.beginPath()
                    c.moveTo(0.75, height - 0.75); c.lineTo(width / 2, 0.75); c.lineTo(width - 0.75, height - 0.75)
                    c.stroke()
                }
            }
        }
    }
}
