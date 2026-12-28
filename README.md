# OSCQuery for Blender

Control and read Blender properties live, from any program that speaks
[OSCQuery](https://github.com/Vidvox/OSCQueryProposal). Right-click a
property, choose **Expose over OSCQuery**, press **Start**: clients see its
address, type, range and value, change it, and follow it as it moves.

By Julien Bayle, [PRISM](https://www.prism.cnrs.fr/). GPL-3.0-or-later, copyright CNRS.

![The OSCQuery tab beside the 3D view, with the properties of a cube](images/blender.png)

## Install

Blender 4.2 or later. Download `oscquery-<version>.zip` from the releases of this
repository and leave it zipped. In Blender, **Edit > Preferences > Get
Extensions**, the arrow at the top right, **Install from Disk**, and pick it.

Tried in Blender 5.3.1 on macOS (Apple Silicon). Not tried on Windows.

## First steps

1. Select the default cube. In the Object properties, right-click **Location X**
   and choose **Expose All over OSCQuery**.
2. In the 3D viewport, press N, open the **OSCQuery** tab and press **Start**.
3. Open `http://localhost:7130` in a browser: the cube's location is there.
   Any OSCQuery client, given `localhost:7130`, can now move the cube.

Clients of this computer find it by its name, `blender`.

**Reach** is *This Computer* by default. *Local Network* lets every device of
the network find it, read and change what you exposed; it needs **Allow Online
Access** in the preferences.

## What is published

| Blender | OSCQuery |
|---|---|
| float, integer, vector of 2 to 4 | `f` or `i`, one per component, with a range |
| colour | `fff` or `ffff`, with `EXTENDED_TYPE` |
| boolean | `T` or `F` |
| text | `s` |
| menu | `s`, its choices in `RANGE` |
| custom property | the same, from its value |

- The range is the one Blender shows. Where Blender has none (a location), it
  is -10 to 10: change it under the list. It guides clients and limits nothing.
- Angles are in radians, as in Blender's Python.
- With **Auto Keying** on, each value received leaves a keyframe.
- Renaming an object keeps its address. The list is saved with the file.
- A property with a driver, or animated during playback, returns to its own value.

## Web pages

A page of another site, open in a browser of your computer or of its network,
neither reads nor changes anything: it is refused. Programs, and pages of this
computer and of its local network, are answered. There is no password: with
*Local Network*, every device of the network can write.

## Limits

- Opening a file never starts the server, by design.
- Values received during a render are applied when it ends.
- Matrices, pointers, multiple-choice menus and vectors of booleans as a whole
  are not published; the components of a boolean vector are, one by one.

## Tests

`pip install bpy`, then `python tests/test_addon.py`: Blender without its
window, and two OSCQuery clients on real sockets.

To make the zip: `blender --command extension build --source-dir oscquery`.

## Dependencies

Carried in `oscquery/wheels`, as published, with nothing to install:

| Package | Version | Licence |
|---|---|---|
| prism-oscquery | 0.7.0 | MIT |
| websockets | 17.4 | BSD-3-Clause |
| zeroconf | 0.154.0 | LGPL-2.1-or-later |
| ifaddr | 0.2.0 | MIT |

## License

GPL-3.0-or-later, as Blender itself: see [LICENSE](LICENSE). Copyright 2026
CNRS. Author: Julien Bayle, [PRISM](https://www.prism.cnrs.fr/).
