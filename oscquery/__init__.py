# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: GPL-3.0-or-later
"""Expose Blender properties over OSCQuery."""

import bpy
from bpy.app.handlers import persistent
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty,
                       PointerProperty, StringProperty)

from . import live
from .model import Property, Unsupported, address_of


class OSCQUERY_PG_item(bpy.types.PropertyGroup):
    block: PointerProperty(type=bpy.types.ID, name="Data-block")
    path: StringProperty(name="Property")
    index: IntProperty(name="Component", default=-1, min=-1)
    address: StringProperty(name="Address", description="OSC address of the property")
    low: FloatProperty(name="Min", description="Lowest value shown to clients. It does not limit the property")
    high: FloatProperty(name="Max", description="Highest value shown to clients. It does not limit the property",
                        default=1.0)
    enabled: BoolProperty(name="Publish", default=True)


class OSCQUERY_PG_settings(bpy.types.PropertyGroup):
    device_name: StringProperty(name="Name", description="Name clients see on the network", default="blender")
    http_port: IntProperty(name="HTTP Port", default=7130, min=1, max=65535)
    osc_port: IntProperty(name="OSC Port", default=7131, min=1, max=65535)
    listen: EnumProperty(name="Reach", items=[
        ("LOCAL", "This Computer", "Only programs on this computer can connect"),
        ("NETWORK", "Local Network", "Any device on the network can read and change the exposed properties"),
    ])
    items: CollectionProperty(type=OSCQUERY_PG_item)
    active: IntProperty()


def expose(scene, block, path, index=-1):
    """Add a property to the list. Raises Unsupported, or ValueError if it is there."""
    prop = Property(block, path, index)
    if prop.whole and (prop.kind not in ("INT", "FLOAT") or prop.size > 4):
        raise Unsupported(f"{prop.label}: expose its components one by one")
    settings = scene.oscquery
    if any(i.block == block and i.path == path and i.index == index for i in settings.items):
        raise ValueError(f"{prop.label} is already exposed")
    base = address = address_of(block, path, index)
    taken, n = {i.address for i in settings.items}, 2
    while address in taken:
        address, n = f"{base}_{n}", n + 1
    item = settings.items.add()
    item.block, item.path, item.index, item.address = block, path, index, address
    if prop.soft:
        item.low, item.high = prop.range
    settings.active = len(settings.items) - 1
    return item


class OSCQUERY_OT_start(bpy.types.Operator):
    bl_idname, bl_label = "oscquery.start", "Start"
    bl_description = "Serve the exposed properties over OSCQuery"

    def execute(self, context):
        settings = context.scene.oscquery
        network = settings.listen == "NETWORK"
        if network and not bpy.app.online_access:
            self.report({"ERROR"}, "Allow Online Access in Preferences > System, or choose This Computer")
            return {"CANCELLED"}
        try:
            live.start(context.scene, "" if network else "localhost", announce=True)  # on this computer: to its own programs only
        except (OSError, ValueError) as error:
            self.report({"ERROR"}, f"Not started: {error}")
            return {"CANCELLED"}
        return {"FINISHED"}


class OSCQUERY_OT_stop(bpy.types.Operator):
    bl_idname, bl_label, bl_description = "oscquery.stop", "Stop", "Stop serving"

    def execute(self, context):
        live.stop()
        return {"FINISHED"}


class OSCQUERY_OT_expose(bpy.types.Operator):
    bl_idname, bl_label = "oscquery.expose", "Expose over OSCQuery"
    bl_description = "Let OSCQuery clients read and change this property"
    bl_options = {"REGISTER", "UNDO"}
    whole: BoolProperty(options={"SKIP_SAVE", "HIDDEN"})

    @classmethod
    def poll(cls, context):
        return context.property is not None

    def execute(self, context):
        block, path, index = context.property
        try:
            expose(context.scene, block, path, -1 if self.whole else index)
        except ValueError as error:
            self.report({"WARNING"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


class OSCQUERY_OT_remove(bpy.types.Operator):
    bl_idname, bl_label = "oscquery.remove", "Remove"
    bl_description, bl_options = "Stop exposing this property", {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.oscquery
        settings.items.remove(settings.active)
        settings.active = max(0, min(settings.active, len(settings.items) - 1))
        return {"FINISHED"}


class OSCQUERY_UL_items(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index):
        row = layout.row(align=True)
        failed = item.block is None or (live.current and item.address in live.current.errors)
        name = "/".join(item.address.split("/")[-2:])   # the panel is narrow: the whole address is under the list
        row.label(text=name, icon="ERROR" if failed else "NONE")
        row.prop(item, "enabled", text="")


class OSCQUERY_PT_panel(bpy.types.Panel):
    bl_label, bl_idname = "OSCQuery", "OSCQUERY_PT_panel"
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "OSCQuery"

    def draw(self, context):
        layout, settings = self.layout, context.scene.oscquery
        layout.use_property_split, layout.use_property_decorate = True, False
        running = live.current
        layout.operator("oscquery.stop" if running else "oscquery.start", icon="PAUSE" if running else "PLAY",
                        depress=bool(running))
        if running:
            layout.label(text=f"http://localhost:{running.server.http_port}")
        elif live.last_error:
            layout.label(text=live.last_error, icon="ERROR")
        column = layout.column()
        column.enabled = not running
        for name in ("device_name", "listen", "http_port", "osc_port"):
            column.prop(settings, name)
        if not settings.items:
            layout.label(text="Right-click a property to expose it")
            return
        row = layout.row()
        row.template_list("OSCQUERY_UL_items", "", settings, "items", settings, "active")
        row.column().operator("oscquery.remove", icon="REMOVE", text="")
        if settings.active < len(settings.items):
            item = settings.items[settings.active]
            layout.prop(item, "address", text="")
            if running and item.address in running.errors:
                layout.label(text=running.errors[item.address], icon="ERROR")
            column = layout.column(align=True)
            column.prop(item, "low")
            column.prop(item, "high")


def draw_menu(self, context):
    if context.property is None:
        return
    _, _, index = context.property
    self.layout.separator()
    self.layout.operator("oscquery.expose", icon="LINKED")
    if index >= 0:
        self.layout.operator("oscquery.expose", text="Expose All over OSCQuery").whole = True


@persistent
def on_load(*_):
    live.stop()                                     # a file is never served because it was opened


classes = (OSCQUERY_PG_item, OSCQUERY_PG_settings, OSCQUERY_OT_start, OSCQUERY_OT_stop, OSCQUERY_OT_expose,
           OSCQUERY_OT_remove, OSCQUERY_UL_items, OSCQUERY_PT_panel)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.oscquery = PointerProperty(type=OSCQUERY_PG_settings)
    bpy.types.UI_MT_button_context_menu.append(draw_menu)
    bpy.app.handlers.load_pre.append(on_load)


def unregister():
    live.stop()
    bpy.app.handlers.load_pre.remove(on_load)
    bpy.types.UI_MT_button_context_menu.remove(draw_menu)
    del bpy.types.Scene.oscquery
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
