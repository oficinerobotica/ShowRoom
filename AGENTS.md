# Working on ShowRoom with an AI coding assistant

ShowRoom is a FreeCAD addon that presents models in the live 3D view:
lights with gizmos, real-time shadows, a shadow catcher, ambient
occlusion, appearance and textures, a turntable, a dynamic grid. It is
written entirely in Python on FreeCAD's Coin scene graph, with Qt Quick
(QML) panels, and needs no change to FreeCAD itself.

These files tell an assistant, or a new contributor, how code here is
written, how the interface behaves, and what has already gone wrong.
They describe ShowRoom 1.4.0. `main` is the published version; work in
progress lives on other branches (`textures`, `panels`) and reaches
`main` with a release.

Read this file first, then the guide for the task at hand:

| Task | Read |
|---|---|
| Any change | [workflow](docs/agents/workflow.md), [code style](docs/agents/code-style.md) |
| New module, moving code, scene graph work | [architecture](docs/agents/architecture.md) |
| Anything a user sees or touches | [UI and UX](docs/agents/ui-ux.md) |
| Coin, Qt, QML, FreeCAD API work | [pitfalls](docs/agents/pitfalls.md) |
| Before you say "done" | [testing and checks](docs/agents/testing.md) |

Deeper records: `CHANGELOG.md` (what changed and why, per version), the
module docstrings of `SceneFX/` (each effect explains its own design and
the crashes it avoids).

## The rules that matter most

1. **Never crash FreeCAD.** A display effect is optional; FreeCAD and the
   user's work are not. Prefer an effect that quietly turns itself off,
   with a line in the Report view, to one that can take FreeCAD down.
2. **Addon, not fork.** Never require a change to FreeCAD. A new effect
   adds its own nodes beside FreeCAD's and doesn't reshape FreeCAD's
   nodes. The shadows, the shadow catcher and ambient occlusion draw from
   FreeCAD's nodes held in a second parent ("mirrors"): every crash this
   caused, and the guard against it, is in
   [pitfalls](docs/agents/pitfalls.md); keep those guards. Put back
   anything borrowed; leave no trace when an effect is switched off or
   ShowRoom is removed.
3. **Qt Quick first.** New interface is QML in `dtpanels/qml`. QtWidgets
   only where FreeCAD requires a widget (a task dialog's form, a
   preferences page), kept as thin as possible.
4. **The interface never waits.** Every control shows hover, press and
   its new state at once; heavy work (bakes, scene syncs) follows on a
   later event-loop turn.
5. **Short, self-explanatory code.** Names over comments; comments only
   for what the code cannot say (usually *why*). No magic numbers. Fewer
   lines when it costs no clarity. New modules fully typed (the existing
   code is not yet, see [code style](docs/agents/code-style.md)).
6. **Priorities when they conflict:** stability, then performance, then
   readability, then Pythonic idiom. If an optimisation costs readability
   or lines, present the trade-off and let the maintainer decide.
7. **The maintainer runs git.** Hand changes over as patches made with
   `git format-patch`, one per topic, with the one-line command to apply
   them (`git am`). The maintainer applies, tries them in FreeCAD and
   only then pushes: never push, and never put a push in the commands.
   No version bump and no release unless the maintainer asks.
8. **A fix that didn't work is reverted** before the next attempt. Never
   stack speculative fixes; find the cause first (see
   [testing](docs/agents/testing.md), "Chasing a crash").
9. **Say what was and wasn't verified.** Headless tests are not a running
   FreeCAD, and FreeCAD with software rendering (llvmpipe) is not the
   maintainer's graphics card; say which one you used.
10. **Talk to the maintainer in Italian.** Code, comments, commit
    messages, the changelog and the README are in English. Text the
    public reads (issues, pull requests, release notes) is calm and plain.
