# Architecture

## Packages

```
InitGui.py, Init.py   workbench registration; heavy setup deferred until
                      the workbench is activated
create_*.py           commands and the document objects they create
                      (scene folder, lights, effects, textures, settings)
showroom_toolbars.py  toolbar and menu registry
CoinLights/           light objects: directional, spot, point, rigs
Gizmos/               on-screen light handles and their interaction
HelperTools/          dynamic grid
SceneFX/              the effects in the 3D view
  view_rig.py         keeps every view of a document in line with its
                      lights and scene settings (see its docstring)
  shadows.py          real-time shadows (Coin's SoShadowGroup)
  shadow_catcher.py   shadow on an invisible ground
  ambient_occlusion.py
  view_depth_ao.py    experimental: ambient occlusion from the view's own
                      depth, raw OpenGL through PySide6.QtOpenGL
  navigation.py       what the effects do while the view moves
  pauses.py           effects paused around sketch editing, plane picking
  textures.py, texture_faces.py, texture_store.py, relief_maps.py
                      textures on bodies and on single faces, their files,
                      relief baked into the image
  turntable.py, autoscene.py
SpaceNav/             SpaceMouse: rotate around the selection, locks
Utils/                prefs, view_utils (scene graph helpers), resource
                      paths            (imports nothing else of ShowRoom)
dtpanels/             QML panels: bridge, models, overlay, floating panel,
                      property editor, preferences window, qml/
tools/                developer tools: icon generator, the generators of
                      the bundled textures and normal maps
tests/                headless tests: not there yet, to be added with the
                      first module that has pure logic to test
```

- `Utils` imports nothing else of ShowRoom. `view_rig` is the one place
  that composes the effects. A few effects share helpers today (the
  shadows and the catcher build their passes with the node helpers of
  `ambient_occlusion`; `pauses` and `turntable` ask `navigation`); keep
  such links one-way and few.
- A new effect is a package or module in `SceneFX/` with a small public
  surface (`sync(...)`, `forget_except(...)`), called from `view_rig`.
- Pure computation is kept apart from FreeCAD and Coin, in modules that
  import neither, so it can be tested headlessly.

## The scene graph

`view_rig.sync_document` is idempotent: it looks at what the document
holds now and what each view holds now, and fixes the difference. It runs
again, a moment later, whenever something that matters may have changed.
There is no other bookkeeping to keep in step.

What `view_rig` maintains in each view:

```
scene root
 +- view lights group
 +- [our lights without shadows]   here while shadows are on ...
 +- [ShadowGroup]                  only while shadows are on
 |    +- shadow casting lights
 |    +- SoFCUnifiedSelection      FreeCAD's root of all view providers
 |         +- [our lights without shadows]   ... here otherwise
 |         +- view providers ...
 +- [ambient occlusion]            SoAnnotation, only while it is on
 +- [shadow catcher]               SoAnnotation, only while it is on
```

- **Mirrors.** Per document, `view_rig._mirrors` keeps two groups that
  hold the view providers' roots a second time: `ao` (the depth pass of
  ambient occlusion, transparent objects left out) and `casters` (the
  shadow maps and the catcher, SoAnnotation nodes left out). Where a
  group must lose a node, `view_utils.without` copies only the groups
  above it and shares the rest. They are refreshed by `sync_document`
  and by a poll every `WATCH_INTERVAL_MS` (`_watch`).
- **End of the frame.** Ambient occlusion and the catcher sit in an
  SoAnnotation, so they are drawn after everything else, where nothing
  inside them can queue a delayed path (see [pitfalls](pitfalls.md)).
- **Pauses.** Sketch editing and plane picking pause the effects
  (`pauses.py`); dragging the parts of an assembly counts as navigation,
  and shadows are synced once when the parts stop.
- **Add beside, don't reach inside.** A new effect adds its own nodes at
  the top of the view's scene and finds them again by name. It doesn't
  traverse, measure or re-parent FreeCAD's view-provider nodes from
  Python, and doesn't add another mirror: if it can't avoid it, it copies
  the guards of the existing ones.
- **Read the document, not the view.** Geometry an effect needs (shapes,
  bounding boxes, placements) comes from the document objects, triangulated
  coarsely with `Shape.tessellate`, which reuses the view's mesh.
- **Nothing off screen, if it can be helped.** Prefer baking on the CPU
  (numpy) into a plain `SoTexture2`. `SoOffscreenRenderer` is not used
  (it fails on some systems). Ambient occlusion and the shadow catcher
  use `SoSceneTexture2`, always under an SoAnnotation and with the
  guards listed in [pitfalls](pitfalls.md).
- **An effect that is off leaves no node.** Switching it off removes its
  nodes; switching it on adds them again.

## Patterns to reuse

- **Rebuild and compare, not incremental mutation:** compute a key of
  what an effect depends on (a "signature" stored in an `SoInfo` node);
  redo the work only when the key changes. Values that change often
  (the radius and intensity of ambient occlusion) are shader parameters
  set in place, not part of the key: a rebuild means new framebuffers
  and shaders compiled again.
- **Deferred work through timers parented to the main window** (or an
  owner), never a static `QTimer.singleShot` on a bound method.
- **Coarse while dragging, fine when settled:** changes closer together
  than a short interval get a cheap result now and a full one once they
  stop.
- **Feature detection, not version numbers:** a property or method
  FreeCAD lacks is skipped (`getattr`/`hasattr`), so one code path serves
  several FreeCAD versions.
- **Reload-safe:** new long-lived objects (observers, timers) need a
  teardown path and must survive the module being reloaded.

## Where to put things

- A new effect: `SceneFX/`, called from `view_rig`, its settings as scene
  folder properties, its controls in the scene panel model.
- A new panel or control: `dtpanels/qml` and its model, reached through
  the bridge.
- A constraint the code works around: one paragraph in the module's
  docstring, and an entry in [pitfalls](pitfalls.md) if it can bite
  elsewhere.
