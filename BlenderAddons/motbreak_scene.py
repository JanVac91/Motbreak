bl_info = {
    "name": "BIN Studio - Scena player + mostro",
    "author": "CarlVercetti & Claude",
    "version": (1, 0, 0),
    "blender": (3, 0, 0),
    "location": "View3D > Sidebar > BIN Studio > Scena player + mostro",
    "description": "Estensione di PS2 BIN Animation Studio: player e mostro nella stessa scena, ognuno con il suo bin, "
                   "animazioni in Play sincronizzato, posizione e rotazione del mostro con degli slider",
    "category": "Animation",
}

# ============================================================
# SCENA PLAYER + MOSTRO  (estensione di motbreak_studio.py, va installata insieme)
#
#  - Player = armatura e bin del pannello "Bin principale" di BIN Studio (con tutte le sue modifiche e il
#    salvataggio). Qui si sceglie solo QUALE armatura e' il player (altrimenti BIN Studio usa quella selezionata).
#  - Mostro = una seconda armatura con il suo bin e la sua animazione, sulla stessa timeline.
#  - Il mostro si modifica in Blender; il salvataggio nel bin dei mostri non c'e' ancora.
#  - Non modifica motbreak_studio.py: all'attivazione sostituisce in quel modulo due funzioni
#    (_get_active_armature e apply_mot_bytes) con versioni che le avvolgono, e le rimette a posto alla disattivazione.
# ============================================================

import json
import math
import os
import sys

import bpy
from bpy.props import (BoolProperty, CollectionProperty, FloatProperty, IntProperty, PointerProperty,
                       StringProperty)
from bpy.types import Operator, Panel, PropertyGroup
from mathutils import Matrix, Vector

_SCENE_BASE_KEY   = "bs_scene_base"      # posa di partenza dell'oggetto mostro {"loc", "rot"}
_SCENE_OFFSET_KEY = "bs_scene_offset"    # ritardo gia' applicato ai keyframe dell'azione del mostro

MON_ENTRIES = None                       # animazioni del bin del mostro
_ORIG = {}                               # funzioni originali di motbreak_studio


def _studio():
    ms = sys.modules.get("motbreak_studio")
    if ms is None:
        import importlib
        ms = importlib.import_module("motbreak_studio")
    return ms


def _props(context=None):
    return (context or bpy.context).scene.bin_scene


# ---------------------------------------------------------------- utilita' sulle azioni

def _fcurves_of(action, arm):
    if hasattr(action, "fcurves"):
        try:
            return list(action.fcurves)
        except Exception:
            pass
    out = []
    slot = getattr(arm.animation_data, "action_slot", None) if arm and arm.animation_data else None
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            cb = strip.channelbag(slot) if (slot is not None and hasattr(strip, "channelbag")) else None
            if cb is not None:
                out.extend(cb.fcurves)
    return out


def _action_of(arm):
    return arm.animation_data.action if arm and arm.animation_data and arm.animation_data.action else None


def _shift_action(arm, action, delta):
    """Sposta nel tempo tutti i keyframe (e le maniglie) dell'azione di 'delta' frame."""
    if not delta:
        return
    for fc in _fcurves_of(action, arm):
        for kp in fc.keyframe_points:
            kp.co[0] += delta
            kp.handle_left[0] += delta
            kp.handle_right[0] += delta
        fc.update()


def _set_cycles(arm, on):
    """Loop dell'anteprima: modificatore Cycles su ogni curva (non tocca i keyframe)."""
    action = _action_of(arm)
    if not action:
        return
    for fc in _fcurves_of(action, arm):
        have = [m for m in fc.modifiers if m.type == 'CYCLES']
        if on and not have:
            fc.modifiers.new('CYCLES')
        elif not on:
            for m in have:
                fc.modifiers.remove(m)


def _player_arm():
    return _ORIG["get_arm"]() if "get_arm" in _ORIG else None


def _sync_range(context):
    """Timeline unica: dal frame piu' basso di partenza al frame finale piu' lungo tra player e mostro."""
    p = _props(context)
    starts, ends = [0], [1]
    for arm in (_studio()._get_active_armature(), p.mon_arm):
        act = _action_of(arm)
        if act:
            fr = act.frame_range
            starts.append(int(math.floor(fr[0])))
            ends.append(int(math.ceil(fr[1])))
    sc = context.scene
    sc.frame_start = min(starts)
    sc.frame_end = max(ends)


# ---------------------------------------------------------------- posizione e rotazione del mostro

def _scene_base(obj):
    raw = obj.get(_SCENE_BASE_KEY)
    if raw:
        d = json.loads(raw)
        return Vector(d["loc"]), Matrix(d["rot"])
    loc = obj.location.copy()
    rot = obj.matrix_basis.to_quaternion().to_matrix()
    obj[_SCENE_BASE_KEY] = json.dumps({"loc": list(loc), "rot": [list(r) for r in rot]})
    return loc, rot


def _apply_mon_transform(self, context):
    obj = self.mon_arm
    if obj is None or getattr(context.scene, "bin_studio_loading", False):
        return
    loc, rot = _scene_base(obj)
    obj.location = loc + Vector((self.mon_x, self.mon_y, self.mon_z))
    R = Matrix.Rotation(self.mon_rot, 3, 'Z') @ rot
    if obj.rotation_mode == 'QUATERNION':
        obj.rotation_quaternion = R.to_quaternion()
    elif obj.rotation_mode == 'AXIS_ANGLE':
        ax, ang = R.to_quaternion().to_axis_angle()
        obj.rotation_axis_angle = (ang, ax.x, ax.y, ax.z)
    else:
        obj.rotation_euler = R.to_euler(obj.rotation_mode)


def _mon_arm_changed(self, context):
    if self.mon_arm is not None:
        _scene_base(self.mon_arm)
        _apply_mon_transform(self, context)
        _mon_apply_loaded_state(context)


def _mon_offset_changed(self, context):
    obj, act = self.mon_arm, _action_of(self.mon_arm)
    if obj is None or act is None:
        return
    old = int(act.get(_SCENE_OFFSET_KEY, 0))
    if old != self.mon_offset:
        _shift_action(obj, act, self.mon_offset - old)
        act[_SCENE_OFFSET_KEY] = int(self.mon_offset)
        _sync_range(context)
        context.scene.frame_set(context.scene.frame_current)


def _loop_changed(self, context):
    if getattr(context.scene, "bin_studio_loading", False):
        return
    _set_cycles(_studio()._get_active_armature(), self.ply_loop)
    _set_cycles(self.mon_arm, self.mon_loop)
    context.scene.frame_set(context.scene.frame_current)


def _mon_apply_loaded_state(context):
    """Dopo aver caricato un'animazione sul mostro: ritardo, loop, timeline unica."""
    p = _props(context)
    act = _action_of(p.mon_arm)
    if act is not None:
        if p.mon_offset and int(act.get(_SCENE_OFFSET_KEY, 0)) != p.mon_offset:
            _shift_action(p.mon_arm, act, p.mon_offset)
            act[_SCENE_OFFSET_KEY] = int(p.mon_offset)
        _set_cycles(p.mon_arm, p.mon_loop)
    _sync_range(context)


def _on_mon_row_selection(self, context):
    if getattr(context.scene, "bin_studio_loading", False):
        return
    try:
        bpy.ops.binscene.mon_load_row()
    except Exception as e:
        print("[BIN Scena] Errore caricamento animazione del mostro:", e)


def _poll_armature(_self, obj):
    return obj.type == 'ARMATURE'


# ---------------------------------------------------------------- proprieta'

class BINSceneProps(PropertyGroup):
    ply_arm: PointerProperty(
        name="Player", type=bpy.types.Object, poll=_poll_armature,
        description="Armatura del player: e' quella che usano il bin principale e tutti i comandi di modifica "
                    "di BIN Studio (se vuoto, resta l'armatura selezionata)")
    mon_arm: PointerProperty(
        name="Mostro", type=bpy.types.Object, poll=_poll_armature, update=_mon_arm_changed,
        description="Armatura del mostro")
    mon_bin_path: StringProperty(name="Bin del mostro", subtype='FILE_PATH',
                                 description="Bin del mostro (emNN) o di un altro personaggio")
    mon_rows: CollectionProperty(type=bpy.types.PropertyGroup)       # sostituito sotto con BINRowItem
    mon_index: IntProperty(default=0, update=_on_mon_row_selection)
    mon_x: FloatProperty(name="X", default=0.0, min=-100.0, max=100.0, step=10, update=_apply_mon_transform,
                         description="Spostamento del mostro (X del mondo)")
    mon_y: FloatProperty(name="Y", default=0.0, min=-100.0, max=100.0, step=10, update=_apply_mon_transform,
                         description="Spostamento del mostro (Y del mondo)")
    mon_z: FloatProperty(name="Z", default=0.0, min=-100.0, max=100.0, step=10, update=_apply_mon_transform,
                         description="Spostamento del mostro (altezza)")
    mon_rot: FloatProperty(name="Rotazione", default=0.0, subtype='ANGLE', unit='ROTATION',
                           min=-math.pi * 2, max=math.pi * 2, update=_apply_mon_transform,
                           description="Rotazione del mostro attorno all'asse verticale")
    mon_offset: IntProperty(name="Ritardo mostro", default=0, min=0, max=600, update=_mon_offset_changed,
                            description="Frame di ritardo con cui parte l'animazione del mostro (il player parte a 0). "
                                        "La timeline di Blender non parte prima di 0, quindi non si puo' anticipare il mostro")
    ply_loop: BoolProperty(name="Loop player", default=False, update=_loop_changed,
                           description="Ripete l'animazione del player (solo anteprima, non cambia il .bin)")
    mon_loop: BoolProperty(name="Loop mostro", default=False, update=_loop_changed,
                           description="Ripete l'animazione del mostro (solo anteprima)")


# ---------------------------------------------------------------- operatori

class BINSCENE_OT_mon_load_bin(Operator):
    bl_idname = "binscene.mon_load_bin"
    bl_label  = "Analizza bin del mostro"

    def execute(self, context):
        global MON_ENTRIES
        ms = _studio()
        p = _props(context)
        path = bpy.path.abspath(p.mon_bin_path)
        if not os.path.isfile(path):
            self.report({'ERROR'}, "Seleziona un file .bin valido per il mostro.")
            return {'CANCELLED'}
        result = ms.read_bin_entries(path)
        if not result:
            self.report({'ERROR'}, "Nessuna animazione trovata in questo .bin.")
            return {'CANCELLED'}
        MON_ENTRIES = result[0]
        context.scene.bin_studio_loading = True
        try:
            p.mon_rows.clear()
            for e in MON_ENTRIES:
                item = p.mon_rows.add()
                ms._set_row(item, e)
            p.mon_index = 0
        finally:
            context.scene.bin_studio_loading = False
        self.report({'INFO'}, f"Mostro: {len(MON_ENTRIES)} animazioni")
        if p.mon_arm is not None:
            bpy.ops.binscene.mon_load_row()
        return {'FINISHED'}


class BINSCENE_OT_mon_load_row(Operator):
    bl_idname = "binscene.mon_load_row"
    bl_label  = "Carica animazione del mostro"

    def execute(self, context):
        ms = _studio()
        sc = context.scene
        p = _props(context)
        arm = p.mon_arm
        if arm is None:
            self.report({'ERROR'}, "Scegli l'armatura del mostro.")
            return {'CANCELLED'}
        if arm == ms._get_active_armature():
            self.report({'ERROR'}, "Player e mostro sono la stessa armatura.")
            return {'CANCELLED'}
        if not MON_ENTRIES or not p.mon_rows:
            self.report({'ERROR'}, "Analizza prima il bin del mostro.")
            return {'CANCELLED'}
        idx = max(0, min(p.mon_index, len(MON_ENTRIES) - 1))
        entry = MON_ENTRIES[idx]
        sc.bin_studio_loading = True
        try:
            ok, max_frame = _ORIG["apply"](entry["bytes"], arm, entry.get("node_starts"))
        finally:
            sc.bin_studio_loading = False
        if not ok:
            self.report({'ERROR'}, "Caricamento fallito")
            return {'CANCELLED'}
        _apply_mon_transform(p, context)
        _mon_apply_loaded_state(context)
        sc.frame_current = sc.frame_start
        self.report({'INFO'}, f"[mostro] {entry['label']}: {max_frame} frames")
        return {'FINISHED'}


class BINSCENE_OT_mon_step(Operator):
    bl_idname = "binscene.mon_step"
    bl_label  = "Step mostro"
    delta: IntProperty(default=1)

    def execute(self, context):
        p = _props(context)
        n = len(p.mon_rows)
        if not n:
            return {'CANCELLED'}
        p.mon_index = (p.mon_index + self.delta) % n
        return {'FINISHED'}


def _zero_sliders(context):
    p = _props(context)
    context.scene.bin_studio_loading = True      # un solo aggiornamento alla fine
    try:
        p.mon_x = p.mon_y = p.mon_z = 0.0
        p.mon_rot = 0.0
    finally:
        context.scene.bin_studio_loading = False
    _apply_mon_transform(p, context)


class BINSCENE_OT_mon_reset(Operator):
    bl_idname = "binscene.mon_reset"
    bl_label  = "Azzera posizione"
    bl_description = "Riporta il mostro alla posizione e alla rotazione di partenza"

    def execute(self, context):
        _zero_sliders(context)
        return {'FINISHED'}


class BINSCENE_OT_mon_set_base(Operator):
    bl_idname = "binscene.mon_set_base"
    bl_label  = "Fissa posizione attuale"
    bl_description = ("Se hai spostato il mostro a mano nel viewport: prende la posizione attuale come punto di "
                      "partenza e azzera gli slider")

    def execute(self, context):
        obj = _props(context).mon_arm
        if obj is None:
            return {'CANCELLED'}
        if _SCENE_BASE_KEY in obj:
            del obj[_SCENE_BASE_KEY]
        _scene_base(obj)
        _zero_sliders(context)
        return {'FINISHED'}


class BINSCENE_OT_play(Operator):
    bl_idname = "binscene.play"
    bl_label  = "Play sincronizzato"
    bl_description = "Riporta la timeline all'inizio e fa partire insieme l'animazione del player e quella del mostro"

    def execute(self, context):
        sc = context.scene
        if context.screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
            return {'FINISHED'}
        _sync_range(context)
        sc.frame_current = sc.frame_start
        bpy.ops.screen.animation_play()
        return {'FINISHED'}


# ---------------------------------------------------------------- pannello

class BINSCENE_PT_scene(Panel):
    bl_label = "Scena player + mostro"
    bl_idname = "BINSCENE_PT_scene"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "BIN Studio"
    bl_parent_id = "BINSTUD_PT_panel"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        p = _props(context)
        studio_rows = context.scene.bin_studio.rows
        layout = self.layout

        box = layout.box()
        box.label(text="Player (bin principale)", icon='ARMATURE_DATA')
        box.prop(p, "ply_arm", text="Armatura")
        box.prop(p, "ply_loop", text="Loop")
        if not studio_rows:
            box.label(text="Carica il bin del player in 'Bin principale'", icon='INFO')

        box = layout.box()
        box.label(text="Mostro", icon='GHOST_ENABLED')
        box.prop(p, "mon_arm", text="Armatura")
        box.prop(p, "mon_bin_path", text="")
        box.operator("binscene.mon_load_bin", text="Analizza bin del mostro", icon='FILE_REFRESH')
        if p.mon_rows:
            box.template_list("BINSTUDIO_UL_rows", "mon", p, "mon_rows", p, "mon_index", rows=6)
            row = box.row(align=True)
            row.operator("binscene.mon_step", text="Prev", icon='TRIA_LEFT').delta = -1
            row.operator("binscene.mon_step", text="Next", icon='TRIA_RIGHT').delta = 1
        box.prop(p, "mon_loop", text="Loop")
        box.prop(p, "mon_offset")

        col = box.column(align=True)
        col.label(text="Posizione e rotazione del mostro:")
        col.prop(p, "mon_x")
        col.prop(p, "mon_y")
        col.prop(p, "mon_z")
        col.prop(p, "mon_rot")
        row = box.row(align=True)
        row.operator("binscene.mon_reset", text="Azzera", icon='LOOP_BACK')
        row.operator("binscene.mon_set_base", text="Fissa attuale", icon='PINNED')

        playing = context.screen.is_animation_playing
        layout.operator("binscene.play", text="Stop" if playing else "Play sincronizzato",
                        icon='PAUSE' if playing else 'PLAY')
        layout.label(text="Il mostro si modifica in Blender; il salvataggio nel bin dei mostri non c'e' ancora",
                     icon='INFO')


# ---------------------------------------------------------------- aggancio a motbreak_studio

def _install_hooks():
    ms = _studio()
    if "apply" in _ORIG:
        return
    _ORIG["apply"] = ms.apply_mot_bytes
    _ORIG["get_arm"] = ms._get_active_armature

    def get_arm():
        try:
            ply = bpy.context.scene.bin_scene.ply_arm
        except Exception:
            ply = None
        if ply is not None and ply.type == 'ARMATURE':
            return ply                  # il player e' quello scelto, non quello selezionato
        return _ORIG["get_arm"]()

    def apply(data, arm, node_starts=None):
        res = _ORIG["apply"](data, arm, node_starts)
        try:
            ctx = bpy.context
            p = ctx.scene.bin_scene
            if res and res[0] and arm is not None and arm != p.mon_arm:     # caricamento sul player
                if p.ply_loop:
                    _set_cycles(arm, True)
                if p.mon_arm is not None:
                    _sync_range(ctx)
        except Exception as e:                  # un errore qui non deve rompere l'anteprima di BIN Studio
            print("[BIN Scena] hook apply_mot_bytes:", e)
        return res

    ms.apply_mot_bytes = apply
    ms._get_active_armature = get_arm


def _remove_hooks():
    if "apply" not in _ORIG:
        return
    ms = _studio()
    ms.apply_mot_bytes = _ORIG.pop("apply")
    ms._get_active_armature = _ORIG.pop("get_arm")


classes = [
    BINSceneProps,
    BINSCENE_OT_mon_load_bin,
    BINSCENE_OT_mon_load_row,
    BINSCENE_OT_mon_step,
    BINSCENE_OT_mon_reset,
    BINSCENE_OT_mon_set_base,
    BINSCENE_OT_play,
    BINSCENE_PT_scene,
]


def register():
    ms = _studio()
    BINSceneProps.__annotations__["mon_rows"] = CollectionProperty(type=ms.BINRowItem)
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.bin_scene = PointerProperty(type=BINSceneProps)
    _install_hooks()


def unregister():
    _remove_hooks()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    del bpy.types.Scene.bin_scene


if __name__ == "__main__":
    register()
