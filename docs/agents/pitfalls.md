# Coin, Qt, QML and FreeCAD pitfalls

Each of these has broken ShowRoom, or the projects it learned from,
before.

## Coin inside FreeCAD

- **Delayed paths: the root of most crashes in the 3D view.** Some nodes
  don't draw during the normal pass but queue a path to be drawn at the
  end of the frame: SoAnnotation, transparent shapes, FreeCAD's
  "selection on top". A `SoSceneTexture2` renders its scene with the
  view's own render action, so a path queued from inside it starts at
  the pass's scene instead of at the root of the view. Coin replays all
  queued paths from the root of the first one: the other queued nodes
  are lost (light gizmos and the catcher vanished) or FreeCAD crashes in
  `SoSeparator::GLRenderInPath` (seen when selecting a group, editing a
  sketch, dragging the parts of an assembly). The guards in 1.4.0:
  - ambient occlusion and the catcher sit in an SoAnnotation: drawn in
    the end-of-frame phase, where annotations draw at once;
  - transparency is forced off inside the passes;
  - the shadow casters are a copy without SoAnnotation nodes
    (`geometry_nodes(skip_annotations=True)`), because Coin's
    `SoShadowGroup` draws its maps in the middle of the frame;
  - the passes never contain FreeCAD's "on top" group or editing root;
  - effects pause around sketch editing and plane picking (`pauses.py`).
  Anything drawn in the middle of the frame must not contain an
  SoAnnotation.
- **SoSearchAction doesn't enter node kits** unless
  `SoBaseKit.setSearchingChildren(True)`. FreeCAD puts markers inside
  kits (the lock of an assembly's grounded joint is an SoAnnotation in
  an `SoShapeScale`): a search for annotations that skips kits misses it.
- **pivy: a search's paths die with the search.** The `SoPath` objects
  of `SoSearchAction.getPaths()` are empty once the action is garbage
  collected: read them while it is alive.
- **pivy multiple-value fields:** `SoMF*.getValues(start)` accepts only
  the start index (read the whole list and slice); `SoMFVec2f.getValues`
  returns a bare SwigPyObject, so don't read texture coordinates back.
- **Don't key a cache on `getNodeId()`.** It changes whenever anything
  below the node changes, preselection included: a cache keyed on it is
  rebuilt at every mouse move.
- **Don't drop a whole Part or assembly from a pass for one transparent
  part.** Copy only the groups above that part (`view_utils.without`).
- **A model copy doesn't follow FreeCAD.** A copy outside FreeCAD's
  scene doesn't see Sketcher's section clip plane, clipping planes or
  display modes: tried for real-time shadows, the part Sketcher cut away
  was drawn as a dark ghost. Shade FreeCAD's own geometry where the
  effect is on the model itself (Coin's `SoShadowGroup`).
- **No `SoOffscreenRenderer`.** `render()` returned false in a FreeCAD
  27.1 AppImage on Linux: no off-screen GL context. If ever used, check
  its result and fall back.
- **SoBumpMap is no use in FreeCAD**: drawn as a plain image, and on
  texture unit 1 the shadow shader turned the faces white. Relief is
  baked into the texture image instead.

## Shaders and scene textures

- **A pass inherits the GL state of the node that draws it.** Our passes
  are drawn from inside an SoAnnotation with blending on: any alpha other
  than 1 then changes the result. Start such scenes with an
  `SoTransparencyType` NONE override.
- **Eye depth can be zero or negative.** FreeCAD's orthographic camera
  often sits inside the model, so `-eye.z` is negative for what is in
  front of it. Never use "depth <= 0" to mean background; mark coverage
  separately and use a value like -1e30 for the background.
- **Half floats are too short for depth.** RGBA16F keeps about three
  digits and stops at 65504; FreeCAD works in millimetres. Use RGBA32F
  for anything that stores depth.
- **Scene textures are filtered.** Coin sets linear and maximum
  anisotropic filtering on an `SoSceneTexture2` (and mipmaps when the
  texture quality is above 0.5). Reads at scattered points mix texels:
  read with `texture2DLod(tex, uv, 0.0)` at texel centres
  (`GL_ARB_shader_texture_lod`, with a `texture2D` fallback).
- **Shader parameters are 32-bit floats.** `SoShaderParameter1f` keeps
  a float32: compare a new value with a relative tolerance (1e-5), not
  1e-9, or it is set again at every poll and every pass is redrawn even
  while the view is still.

- **An empty texture is not invisible.** A textured face whose texture
  has no image yet draws in its material colour: keep it in a switch that
  is off until the image is set.
- **`SoOffscreenRenderer.render()` can fail.** It returned false in a
  FreeCAD 27.1 AppImage on Linux: no off-screen GL context. Never rely on
  it; if used, check its result and fall back.
- **Don't change the graph from inside a redraw.** Transparent shapes
  and annotations are drawn at the end of the frame from saved paths; a
  graph reshaped in between leaves those paths pointing at the wrong
  children.
- **No Gui document observer** (`FreeCADGui.addDocumentObserver`): with
  `slotChangedObject` it breaks Python view providers, and it crashed
  FreeCAD when files were opened. Use the App observer (see
  `SceneFX/textures.py`).
- pivy has no Python classes for some nodes (the shadow nodes): create
  them from their type names and set fields through the generic field
  interface (`Utils/view_utils.new_node`, `set_field`).
- Changing a field notifies and redraws: compare before setting
  (`shadows._set_float`).

## Raw OpenGL through PySide6.QtOpenGL

- **Optional.** Debian and Ubuntu split it into `python3-pyside6.qtopengl`,
  which FreeCAD doesn't require: always keep a path without it.
- **Coin doesn't see what you change.** Save and restore everything:
  `glPushAttrib(GL_ALL_ATTRIB_BITS)` / `glPopAttrib`, plus the current
  program and both framebuffer bindings, which are not attribute state.
- **Creating a `QOpenGLFramebufferObject` changes the bound framebuffer.**
  Read the view's binding (`GL_DRAW_FRAMEBUFFER_BINDING`) before creating
  anything, and bind with `glBindFramebuffer` rather than `fbo.bind()`,
  which also changes what Qt thinks is current.
- **The view draws into Qt's framebuffer, not 0**, and may be
  multisampled (`GL_SAMPLES`): resolve with `glBlitFramebuffer` into a
  `CombinedDepthStencil` framebuffer before copying its depth.
- **PySide bindings with pointers don't work** (`glReadPixels`,
  `glGetIntegerv(pname, array)`, `glGenTextures`): use the one-argument
  `glGetIntegerv(pname)` and Qt's classes (`QOpenGLTexture`,
  `QOpenGLFramebufferObject`, `QOpenGLShaderProgram`).
- **Objects belong to a context.** Keep them per context and free them in
  `aboutToBeDestroyed`, making the context current on a temporary
  `QOffscreenSurface` (it has no surface by then); otherwise Qt warns
  that the texture was not destroyed.

## Qt and PySide

- **No Python exception may escape a Qt callback** (slot, timer, event
  filter): it can terminate the process. Guard the boundary and report to
  the Report view.
- **`QTimer.singleShot` with a bound method or lambda outlives its
  object.** After a reload it fires into a deleted wrapper. Use a `QTimer`
  parented to the main window or an owner.
- PySide6 enums are `enum.Enum`: use `.value`, not `int()`.
- FreeCAD imports PySide as `PySide`; import from there.

## QML

- **Never destroy a QML object from inside its own signal handler.** It
  calls `qFatal` and FreeCAD exits. Defer with `Qt.callLater`.
- A `MouseArea` that accepts presses takes an exclusive grab.
- `TapHandler.tapped` fires again on a double tap; use `singleTapped` and
  `doubleTapped` when both mean something.
- A popup that closes on focus loss must outlive the click on it.

## FreeCAD

- **`setEdit` nests an event loop**, and Part Design's sketch creation
  shows and hides objects (`Show.TempoVis`) while its dialog is open. Any
  effect that resyncs on visibility changes runs in the middle of it: keep
  that sync cheap and safe.
- A selection inside a Body is filed under the Body (`("Body", "Pad.")`).
- Objects inside a hidden Body or Part are not shown even if their own
  `Visibility` is true: walk `getParentGeoFeatureGroup()`.
- A shape's points from `tessellate` are in the shape's placement, not
  the document's: apply `getGlobalPlacement() * Placement.inverse()`.
- Workbench commands don't exist until their Gui module is imported.
- Prefer detection (`hasattr`) to version checks; FreeCAD versions differ.
- **Dragging the parts of an assembly** changes `Placement` at every
  step. Treat it like navigation (cheap or paused effects), and do the
  heavy sync once, when the parts stop.
- **An object with no faces can still be "transparent".** A visible
  sketch with Transparency 76 took a whole Body out of the ambient
  occlusion pass: check that an object draws faces before treating it
  as see-through.
