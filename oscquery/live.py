# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: GPL-3.0-or-later
"""The server, and what passes between it and Blender.

The server has its own thread and Blender's data belongs to the main one. A
value a client writes waits in a queue until tick(), on the main thread,
applies it and tells the server the value Blender holds: the client that wrote
it hears back only if Blender kept another one (a limit, a driver).
"""

from __future__ import annotations

import logging
import queue
import time

import bpy
from prism_oscquery.net import OscQueryServer

from .model import Property, Unsupported

log = logging.getLogger("oscquery")
RATE = 60.0


def _flat(value) -> tuple:
    return value if isinstance(value, tuple) else (value,)


class Live:
    def __init__(self, scene, listen: str, announce: bool):
        settings = scene.oscquery
        self.scene_name = scene.name
        self.server = OscQueryServer(settings.device_name, settings.http_port, settings.osc_port,
                                     listen=listen, announce=announce, rate=RATE)
        self.writes = queue.SimpleQueue()
        self.last_write = 0
        self.published = {}         # address -> what it was declared from, to see that it changed
        self.values = {}            # address -> last value read in Blender
        self.errors = {}            # address -> why it is not published
        self.server.on_write(self.writes.put, defer=True)
        self._declare(settings)
        self.server.start()

    def close(self) -> None:
        self.server.close()

    # -- on Blender's main thread ------------------------------------------------

    def tick(self) -> None:
        scene = bpy.data.scenes.get(self.scene_name)
        if scene is None:
            raise RuntimeError(f"the scene {self.scene_name} is gone")
        if bpy.app.is_job_running("RENDER"):
            return                  # changing data while Blender renders can crash it: writes wait
        properties = self._declare(scene.oscquery)
        written = self._apply(scene, properties)
        for address, prop in properties.items():
            value = prop.get()
            if value != self.values.get(address):
                self.values[address] = value
                if address not in written:
                    self._send(address, value)
        if written:
            _redraw()

    def _declare(self, settings) -> dict:
        """Publish the list of the panel, and only what changed in it."""
        wanted, properties = {}, {}
        self.errors.clear()
        for item in settings.items:
            if item.block is None or not item.enabled:
                continue
            try:
                prop = Property(item.block, item.path, item.index)
                if item.address in properties:
                    raise Unsupported("another property has this address")
                wanted[item.address] = (item.block.name, item.path, item.index, item.low, item.high, prop.names)
                properties[item.address] = prop
            except (Unsupported, KeyError, ValueError, AttributeError, IndexError) as error:
                self.errors[item.address] = str(error)
        if wanted == self.published:
            return properties
        with self.server.batch():
            for address in [a for a, what in self.published.items() if wanted.get(a) != what]:
                self.server.remove(address)
                self.values.pop(address, None)
                del self.published[address]
            for address, what in wanted.items():
                if address in self.published:
                    continue
                try:
                    properties[address].add_to(self.server, address, what[3], what[4])
                except (Unsupported, ValueError) as error:
                    self.errors[address] = str(error)
                    del properties[address]
                    continue
                self.published[address] = what
                self.values[address] = properties[address].get()
        return properties

    def _apply(self, scene, properties) -> set:
        """The writes that came since the last tick, the last one of each address."""
        latest = {}
        while True:
            try:
                write = self.writes.get_nowait()
            except queue.Empty:
                break
            self.last_write = write.number
            latest[write.address] = write
        for address, write in latest.items():
            prop = properties.get(address)
            if prop is None:
                continue
            try:
                prop.set(write.values)
                if scene.tool_settings.use_keyframe_insert_auto:
                    prop.keyframe()
            except (TypeError, ValueError, AttributeError, RuntimeError) as error:
                log.warning("%s: %s", address, error)
            held = prop.get()
            self.values[address] = held
            self.server.applied(write, *_flat(held))
        return set(latest)

    def _send(self, address, value) -> None:
        try:
            self.server.set(address, *_flat(value), after=self.last_write)
        except (KeyError, ValueError) as error:
            log.warning("%s: %s", address, error)


def _redraw() -> None:
    manager = bpy.context.window_manager
    for window in manager.windows if manager else ():
        for area in window.screen.areas:
            if area.type in {"VIEW_3D", "PROPERTIES", "NODE_EDITOR", "GRAPH_EDITOR", "DOPESHEET_EDITOR"}:
                area.tag_redraw()


current: Live | None = None
last_error = ""


def start(scene, listen: str, announce: bool) -> None:
    global current, last_error
    stop()
    last_error = ""
    current = Live(scene, listen, announce)
    if not bpy.app.timers.is_registered(_timer):
        bpy.app.timers.register(_timer, persistent=True)


def stop() -> None:
    global current
    if bpy.app.timers.is_registered(_timer):
        bpy.app.timers.unregister(_timer)
    if current is not None:
        current.close()
        current = None


def _timer():
    global current, last_error
    if current is None:
        return None
    began = time.perf_counter()
    try:
        current.tick()
    except Exception as error:                      # a timer that raises is dropped without a word
        log.exception("stopped")
        last_error = str(error)
        failed, current = current, None
        failed.close()
        return None
    return max(0.001, 1 / RATE - (time.perf_counter() - began))
