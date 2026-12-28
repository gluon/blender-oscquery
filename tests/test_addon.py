# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: GPL-3.0-or-later
"""The add-on in Blender's own Python module, with a real client on real sockets.

    python tests/test_addon.py

A client on its own thread reads and writes while this thread plays Blender's
main loop, which the module does not have: pump() calls tick() as the timer does.
"""

import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)] + [str(w) for w in (ROOT / "oscquery/wheels").glob("*.whl")]

import bpy                                              # noqa: E402
import oscquery                                         # noqa: E402
from oscquery import live                               # noqa: E402
from oscquery.model import Unsupported                  # noqa: E402
from prism_oscquery.net import OscQueryClient           # noqa: E402

passed = 0


def check(what, value):
    global passed
    print(("PASS  " if value else "FAIL  ") + what, flush=True)
    if not value:
        live.stop()
        sys.exit(1)
    passed += 1


def pump(until=lambda: False, seconds=1.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        live.current.tick()
        if until():
            return True
        time.sleep(1 / 60)
    return until()


def tree(path=""):
    with urllib.request.urlopen(f"http://127.0.0.1:{live.current.server.http_port}{path}", timeout=3) as reply:
        return json.load(reply)


def curves(action):                                     # layers since Blender 4.4
    return action.layers[0].strips[0].channelbags[0].fcurves if hasattr(action, "layers") else action.fcurves


def near(a, b, by=1e-5):
    return a is not None and len(a) == len(b) and all(abs(x - y) < by for x, y in zip(a, b))


bpy.ops.wm.read_factory_settings()
oscquery.register()
scene, cube = bpy.context.scene, bpy.data.objects["Cube"]
material = bpy.data.materials["Material"]
cube["speed"] = 0.25
cube.id_properties_ui("speed").update(min=0.0, max=2.0, soft_min=0.0, soft_max=2.0)
cube["count"], cube["label"], cube["on"] = 3, "hello", True

oscquery.expose(scene, cube, "location")
oscquery.expose(scene, cube, "rotation_euler", 2)
for name in ('["speed"]', '["count"]', '["label"]', '["on"]', "hide_render", "display_type", "color"):
    oscquery.expose(scene, cube, name)
oscquery.expose(scene, bpy.data.lights["Light"], "energy")
oscquery.expose(scene, scene, "frame_current")
scene.oscquery.http_port, scene.oscquery.osc_port = 7130, 7131

for path, why in (("data", "pointer"), ("lock_location", "a vector of booleans"), ("matrix_world", "a matrix")):
    try:
        oscquery.expose(scene, cube, path)
        check(f"{why} is refused", False)
    except Unsupported as error:
        check(f"{why} is refused: {error}", True)

check("it starts", bpy.ops.oscquery.start() == {"FINISHED"})
A = "/object/Cube"
doc = tree()
check("the tree lists what was exposed, and nothing else",
      set(doc["CONTENTS"]) == {"object", "pointlight", "scene"} or print(list(doc["CONTENTS"])))
check("location: fff with the default range, Blender having none",
      tree(A + "/location")["TYPE"] == "fff" and tree(A + "/location")["RANGE"][0] == {"MIN": -10.0, "MAX": 10.0})
check("a custom property keeps its range", tree(A + "/speed")["RANGE"] == [{"MIN": 0.0, "MAX": 2.0}])
check("an enum gives its names", "WIRE" in tree(A + "/display_type")["RANGE"][0]["VALS"])
check("a colour is one", tree(A + "/color")["EXTENDED_TYPE"][0] == "color.rgb.r")
check("one component of a vector", tree(A + "/rotation_euler/2")["DESCRIPTION"] == "Cube / Euler Rotation Z (radians)"
      or print(tree(A + "/rotation_euler/2")["DESCRIPTION"]))

heard, other_heard = [], []
client = OscQueryClient(host="127.0.0.1", port=7130, name="a")
other = OscQueryClient(host="127.0.0.1", port=7130, name="b")
client.on_change(lambda address, values: heard.append((address, values)))
other.on_change(lambda address, values: other_heard.append((address, values)))
client.start(), other.start()
check("two clients connect", pump(lambda: client.parameters and other.parameters, 5))
pump(seconds=0.5)

seen = []
main = threading.get_ident()
apply = oscquery.model.Property.set
oscquery.model.Property.set = lambda self, values: (seen.append(threading.get_ident()), apply(self, values))[1]
other_heard.clear(), heard.clear()
client.set(A + "/location", 1.1, 2.0, 3.0)
PORT = client.port if hasattr(client, "port") else scene.oscquery.http_port


def page(origin):
    """What a web page of this origin gets from the server."""
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}/", headers={"Origin": origin})
    try:
        return urllib.request.urlopen(request, timeout=3).status
    except urllib.error.HTTPError as e:
        return e.code


check("a page of another site is refused", page("http://example.org") == 403)
check("a page of this computer is answered", page("http://localhost:8017") == 200)
check("a client moves the cube", pump(lambda: near(cube.location, (1.1, 2, 3)), 2))
check("on Blender's main thread", set(seen) == {main})
check("the other client hears it", pump(lambda: any(a == A + "/location" and near(v, (1.1, 2, 3)) for a, v in other_heard), 2))
check("the one that wrote does not", not any(a == A + "/location" for a, v in heard) or print(heard))
for address, value, read in ((A + "/rotation_euler/2", 1.5, lambda: abs(cube.rotation_euler[2] - 1.5) < 1e-5),
                             (A + "/speed", 1.25, lambda: cube["speed"] == 1.25), (A + "/count", 7, lambda: cube["count"] == 7),
                             (A + "/label", "été", lambda: cube["label"] == "été"), (A + "/on", False, lambda: cube["on"] is False),
                             (A + "/hide_render", True, lambda: cube.hide_render),
                             (A + "/display_type", "WIRE", lambda: cube.display_type == "WIRE")):
    client.set(address, value)
    check(f"{address} = {value!r}", pump(read, 2))
client.set(A + "/color", 0.1, 0.2, 0.3, 1.0)
check("a colour is written", pump(lambda: near(cube.color, (0.1, 0.2, 0.3, 1.0)), 2))

heard.clear()
cube.location.x = 5.0
check("a change made in Blender reaches the client", pump(lambda: near(client.get(A + "/location"), (5, 2, 3)), 2))
cube.keyframe_insert("location", frame=1), setattr(cube, "location", (9, 9, 9)), cube.keyframe_insert("location", frame=10)
scene.frame_set(10)
check("so does an animation", pump(lambda: near(client.get(A + "/location"), (9, 9, 9)), 2))

light = bpy.data.lights["Light"]
driver = cube.driver_add('["speed"]')
driver.driver.expression = "0.5"
bpy.context.view_layer.update()
pump(seconds=0.3)
client.set(A + "/speed", 1.9)
pump(seconds=0.3)
bpy.context.view_layer.update()
check("a driven property goes back to its driver, and the client that wrote it knows",
      pump(lambda: near(client.get(A + "/speed"), (cube["speed"],)) and abs(cube["speed"] - 0.5) < 1e-5, 2) or print(client.get(A + "/speed"), cube["speed"]))

scene.tool_settings.use_keyframe_insert_auto = True
scene.frame_set(42)
client.set(A + "/rotation_euler/2", 0.7)
check("with Auto Keying, a write leaves a keyframe",
      pump(lambda: any(k.co.x == 42 for c in curves(cube.animation_data.action)
                       if c.data_path == "rotation_euler" for k in c.keyframe_points), 2))
scene.tool_settings.use_keyframe_insert_auto = False

cube.name = "Box"
check("renaming the object keeps the address", pump(lambda: tree(A + "/location")["DESCRIPTION"].startswith("Box"), 2))
energy = "/pointlight/Light/energy"
bpy.data.lights.remove(light)
check("a removed light leaves the tree", pump(lambda: "pointlight" not in tree()["CONTENTS"], 2))
oscquery.expose(scene, cube, "scale")
check("a property exposed while serving appears", pump(lambda: "/object/Box/scale" in client.parameters, 3))

bpy.ops.oscquery.stop()
client.close(), other.close()
check("it stops, and frees its port", live.current is None and bpy.ops.oscquery.start() == {"FINISHED"})
path = "/tmp/oscquery_test.blend"
bpy.ops.wm.save_as_mainfile(filepath=path)
bpy.ops.wm.open_mainfile(filepath=path)
check("opening a file stops the server", live.current is None)
check("and the file kept the list", len(bpy.context.scene.oscquery.items) >= 11 or print(len(bpy.context.scene.oscquery.items)))

scene = bpy.context.scene
for i in range(200):
    empty = bpy.data.objects.new(f"E{i}", None)
    scene.collection.objects.link(empty)
    oscquery.expose(scene, empty, "location")
bpy.ops.oscquery.start()
times = []
for i in range(200):
    for o in range(200):
        bpy.data.objects[f"E{o}"].location.x = i
    t = time.perf_counter(); live.current.tick(); times.append(time.perf_counter() - t)
print(f"      200 vectors moving at each frame: {sorted(times)[100] * 1000:.1f} ms per tick (median)")
live.stop()
oscquery.unregister()
print(f"{passed} checks passed on Blender {bpy.app.version_string}, Python {sys.version.split()[0]}")
