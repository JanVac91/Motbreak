bl_info = {
    "name": "OB Pose to Pose",
    "author": "CarlVercetti & Claude",
    "version": (1, 0, 0),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar (N) > OB Pose",
    "description": "Salva due o piu' pose del rig e crea il movimento che porta da una all'altra (con curva a scelta)",
    "category": "Animation",
}

"""
OB Pose to Pose
===============
Piazzi delle pose sulla timeline e il tool crea il movimento che porta da una all'altra.

1. Metti il rig nella posa che vuoi (Pose Mode) e premi "Salva posa": viene memorizzata la posa di tutte le
   ossa (posizione, rotazione, scala) e un frame di destinazione (modificabile). Ripeti per ogni posa.
2. Per ogni posa scegli la curva con cui ci si arriva dalla precedente (lineare, ease in, ease out, ease in/out).
3. Scegli le ossa: tutte, solo quelle selezionate, oppure a gruppi (braccio SX/DX, gamba SX/DX, torso...).
4. "Crea movimento": scrive le chiavi tra la prima e l'ultima posa nell'action del rig (ne crea una se non c'e').
   Le chiavi delle ossa scelte dentro l'intervallo vengono sostituite; fuori dall'intervallo e per le altre
   ossa l'animazione resta com'e'. Annullabile con Ctrl+Z.

Le rotazioni sono interpolate sulla via piu' corta (slerp) e riscritte nella modalita' di rotazione
dell'osso (Euler XYZ per le animazioni Outbreak), quindi non fanno il giro lungo.
"""

import json
import math
import re

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, IntProperty, PointerProperty,
                       StringProperty)
from bpy.types import Operator, Panel, PropertyGroup, UIList
from mathutils import Quaternion

__version__ = "1.0.0"

# gruppi di ossa (nomi Outbreak NodeN)
GROUPS = [
    ("arm_l", "Braccio SX", [12, 13, 14, 15]),
    ("arm_r", "Braccio DX", [16, 17, 18, 19]),
    ("leg_l", "Gamba SX", [4, 5, 6]),
    ("leg_r", "Gamba DX", [7, 8, 9]),
    ("torso", "Torso", [10, 11]),
    ("hip", "Bacino e posizione", [1, 2, 3]),
    ("head", "Testa", [20, 21]),
    ("face", "Faccia", [22, 23, 24, 25, 26, 27]),
    ("hands", "Mani e dita", [28, 29, 30, 31, 32, 33, 34, 35]),
]

CURVES = [
    ('LINEAR', "Lineare", "Velocita' costante"),
    ('EASE_IN', "Ease in", "Parte piano e accelera"),
    ('EASE_OUT', "Ease out", "Parte veloce e rallenta"),
    ('EASE_IN_OUT', "Ease in/out", "Parte piano, accelera, rallenta"),
]


def ease(kind, t):
    if kind == 'EASE_IN':
        return t * t
    if kind == 'EASE_OUT':
        return 1.0 - (1.0 - t) * (1.0 - t)
    if kind == 'EASE_IN_OUT':
        return t * t * (3.0 - 2.0 * t)
    return t


# ----------------------------------------------------------------------------
# Rig e pose
# ----------------------------------------------------------------------------
def find_rig(context, s):
    if s.rig is not None and s.rig.type == 'ARMATURE':
        return s.rig
    ob = context.object
    if ob is not None and ob.type == 'ARMATURE':
        return ob
    for n in ("Node0", "Node2"):
        o = bpy.data.objects.get(n)
        if o is not None and o.type == 'ARMATURE':
            return o
    for o in bpy.data.objects:
        if o.type == 'ARMATURE':
            return o
    return None


def capture(rig):
    data = {}
    for pb in rig.pose.bones:
        q = pb.matrix_basis.to_quaternion()
        data[pb.name] = [list(pb.location), [q.w, q.x, q.y, q.z], list(pb.scale)]
    return data


def apply_pose(rig, data):
    for name, (loc, q, scl) in data.items():
        pb = rig.pose.bones.get(name)
        if pb is None:
            continue
        pb.location = loc
        qq = Quaternion(q)
        if pb.rotation_mode == 'QUATERNION':
            pb.rotation_quaternion = qq
        elif pb.rotation_mode != 'AXIS_ANGLE':
            pb.rotation_euler = qq.to_euler(pb.rotation_mode)
        pb.scale = scl


def _action_fcurves(action, rig=None):
    if hasattr(action, "fcurves"):
        try:
            return list(action.fcurves)
        except Exception:
            pass
    out = []
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for cb in getattr(strip, "channelbags", []):
                out.extend(cb.fcurves)
    return out


def _find_fc(action, path, idx):
    for fc in _action_fcurves(action):
        if fc.data_path == path and fc.array_index == idx:
            return fc
    return None


def _ensure_fc(rig, action, path, idx, group):
    fc = _find_fc(action, path, idx)
    if fc is not None:
        return fc
    if hasattr(action, "fcurve_ensure_for_datablock"):                # Blender 4.4+
        return action.fcurve_ensure_for_datablock(rig, path, index=idx, group_name=group)
    return action.fcurves.new(path, index=idx, action_group=group)


def _fix_slot(ad, action):
    if not hasattr(ad, "action_slot"):
        return
    try:
        if ad.action_slot is None:
            suitable = list(getattr(ad, "action_suitable_slots", []))
            if suitable:
                ad.action_slot = suitable[0]
            elif len(getattr(action, "slots", [])):
                ad.action_slot = action.slots[0]
    except Exception:
        pass


def chosen_bones(s, rig):
    names = [pb.name for pb in rig.pose.bones]
    if s.scope == 'ALL':
        return names
    if s.scope == 'SELECTED':
        return [pb.name for pb in rig.pose.bones if pb.bone.select]
    pick = set()
    for key, _label, nodes in GROUPS:
        if getattr(s, "grp_" + key):
            pick.update("Node%d" % n for n in nodes)
    return [n for n in names if n in pick]


def sorted_poses(s):
    return sorted(((p.frame, i) for i, p in enumerate(s.poses)))


def create_motion(context, rig, s, bones):
    """Scrive le chiavi. -> (numero ossa, numero chiavi per canale, frame iniziale, frame finale)"""
    order = sorted(range(len(s.poses)), key=lambda i: (s.poses[i].frame, i))
    poses = [(s.poses[i].frame, json.loads(s.poses[i].data), s.poses[i].curve) for i in order]
    frames_seen = [p[0] for p in poses]
    if len(set(frames_seen)) != len(frames_seen):
        raise ValueError("Due pose hanno lo stesso frame")
    step = max(1, s.step)
    ad = rig.animation_data_create()
    action = ad.action
    if action is None:
        action = bpy.data.actions.new("PoseToPose")
        ad.action = action
    # frame campionati: per ogni tratto, da fa a fb a passo 'step' (fb sempre incluso)
    samples = [(poses[0][0], 0, 0.0)]                      # (frame, indice tratto, t)
    for i in range(len(poses) - 1):
        fa, fb = poses[i][0], poses[i + 1][0]
        f = fa + step
        while f < fb:
            samples.append((f, i, (f - fa) / float(fb - fa)))
            f += step
        samples.append((fb, i, 1.0))
    f0, f1 = poses[0][0], poses[-1][0]
    nb = 0
    for bn in bones:
        pb = rig.pose.bones.get(bn)
        if pb is None or any(bn not in p[1] for p in poses):
            continue
        mode = pb.rotation_mode
        vals = {"loc": [[], [], []], "rot": [[] for _ in range(4 if mode == 'QUATERNION' else 3)], "scl": [[], [], []]}
        prev = None
        for fr, seg, t in samples:
            A, B, curve = poses[seg][1][bn], poses[seg + 1][1][bn], poses[seg + 1][2]
            e = ease(curve, t) if fr != f0 else 0.0
            for k in range(3):
                vals["loc"][k].append((fr, A[0][k] + (B[0][k] - A[0][k]) * e))
                vals["scl"][k].append((fr, A[2][k] + (B[2][k] - A[2][k]) * e))
            qa, qb = Quaternion(A[1]), Quaternion(B[1])
            if qa.dot(qb) < 0.0:
                qb = Quaternion((-qb.w, -qb.x, -qb.y, -qb.z))        # via piu' corta
            q = qa.slerp(qb, e)
            if mode == 'QUATERNION':
                for k in range(4):
                    vals["rot"][k].append((fr, q[k]))
            elif mode == 'AXIS_ANGLE':
                continue
            else:
                eu = q.to_euler(mode, prev) if prev is not None else q.to_euler(mode)
                prev = eu
                for k in range(3):
                    vals["rot"][k].append((fr, eu[k]))
        rotprop = "rotation_quaternion" if mode == 'QUATERNION' else "rotation_euler"
        for prop, key in (("location", "loc"), (rotprop, "rot"), ("scale", "scl")):
            for idx, series in enumerate(vals[key]):
                if not series:
                    continue
                path = 'pose.bones["%s"].%s' % (bn, prop)
                fc = _ensure_fc(rig, action, path, idx, bn)
                while True:                           # si rilegge l'elenco a ogni rimozione (i riferimenti restano validi)
                    old = next((k for k in fc.keyframe_points if f0 - 1e-4 <= k.co.x <= f1 + 1e-4), None)
                    if old is None:
                        break
                    fc.keyframe_points.remove(old)
                for fr, v in series:
                    kp = fc.keyframe_points.insert(fr, v, options={'FAST'})
                    kp.interpolation = 'BEZIER'
                    kp.handle_left_type = 'AUTO_CLAMPED'
                    kp.handle_right_type = 'AUTO_CLAMPED'
                fc.update()
        nb += 1
    _fix_slot(ad, action)
    sc = context.scene
    sc.frame_start = min(sc.frame_start, f0)
    sc.frame_end = max(sc.frame_end, f1)
    return nb, len(samples), f0, f1


# ----------------------------------------------------------------------------
# Dati
# ----------------------------------------------------------------------------
class OBP_Pose(PropertyGroup):
    name: StringProperty(name="Nome", default="Posa")
    frame: IntProperty(name="Frame", default=1, description="Frame in cui il rig raggiunge questa posa")
    curve: EnumProperty(name="Curva", items=CURVES, default='EASE_IN_OUT',
                        description="Curva con cui si arriva a questa posa dalla precedente")
    data: StringProperty(default="")


class OBP_Settings(PropertyGroup):
    rig: PointerProperty(name="Rig", type=bpy.types.Object, poll=lambda self, o: o.type == 'ARMATURE',
                         description="Armatura da usare. Vuoto: quella selezionata (o Node0 / Node2)")
    poses: CollectionProperty(type=OBP_Pose)
    index: IntProperty(default=0)
    scope: EnumProperty(name="Ossa", default='ALL',
                        items=[('ALL', "Tutte", "Tutte le ossa del rig"),
                               ('SELECTED', "Selezionate", "Solo le ossa selezionate in Pose Mode"),
                               ('GROUPS', "Gruppi", "Solo i gruppi spuntati")])
    step: IntProperty(name="Passo (frame)", default=1, min=1, max=20,
                      description="Una chiave ogni N frame tra una posa e l'altra (1 = piu' fluido)")
    grp_arm_l: BoolProperty(name="Braccio SX", default=True)
    grp_arm_r: BoolProperty(name="Braccio DX", default=True)
    grp_leg_l: BoolProperty(name="Gamba SX", default=True)
    grp_leg_r: BoolProperty(name="Gamba DX", default=True)
    grp_torso: BoolProperty(name="Torso", default=True)
    grp_hip: BoolProperty(name="Bacino e posizione", default=True)
    grp_head: BoolProperty(name="Testa", default=True)
    grp_face: BoolProperty(name="Faccia", default=False)
    grp_hands: BoolProperty(name="Mani e dita", default=False)


# ----------------------------------------------------------------------------
# Operatori
# ----------------------------------------------------------------------------
class OBP_OT_add(Operator):
    bl_idname = "obp.add"
    bl_label = "Salva posa"
    bl_description = ("Memorizza la posa attuale del rig come nuova posa. Il frame di destinazione e' quello attuale "
                      "se libero, altrimenti 20 frame dopo l'ultima posa (si cambia dopo)")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.obp
        rig = find_rig(context, s)
        if rig is None:
            self.report({'ERROR'}, "Nessuna armatura")
            return {'CANCELLED'}
        used = {p.frame for p in s.poses}
        fr = context.scene.frame_current
        if fr in used:
            fr = max(used) + 20
        p = s.poses.add()
        p.name = "Posa %d" % len(s.poses)
        p.frame = fr
        p.data = json.dumps(capture(rig))
        s.index = len(s.poses) - 1
        return {'FINISHED'}


class OBP_OT_update(Operator):
    bl_idname = "obp.update"
    bl_label = "Aggiorna dal rig"
    bl_description = "Sostituisce la posa selezionata con la posa attuale del rig (nome, frame e curva restano)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.obp
        rig = find_rig(context, s)
        if rig is None or not (0 <= s.index < len(s.poses)):
            return {'CANCELLED'}
        s.poses[s.index].data = json.dumps(capture(rig))
        return {'FINISHED'}


class OBP_OT_show(Operator):
    bl_idname = "obp.show"
    bl_label = "Mostra sul rig"
    bl_description = "Mette il rig nella posa selezionata (se c'e' un'animazione attiva, il frame successivo la ricalcola)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.obp
        rig = find_rig(context, s)
        if rig is None or not (0 <= s.index < len(s.poses)):
            return {'CANCELLED'}
        apply_pose(rig, json.loads(s.poses[s.index].data))
        context.view_layer.update()
        return {'FINISHED'}


class OBP_OT_remove(Operator):
    bl_idname = "obp.remove"
    bl_label = "Togli posa"
    bl_description = "Toglie la posa selezionata (o tutte)"
    bl_options = {'REGISTER', 'UNDO'}
    clear: BoolProperty(default=False, options={'SKIP_SAVE'})

    def execute(self, context):
        s = context.scene.obp
        if self.clear:
            s.poses.clear()
            s.index = 0
        elif 0 <= s.index < len(s.poses):
            s.poses.remove(s.index)
            s.index = max(0, min(s.index, len(s.poses) - 1))
        return {'FINISHED'}


class OBP_OT_move(Operator):
    bl_idname = "obp.move"
    bl_label = "Sposta"
    bl_description = "Sposta la posa nella lista (l'ordine nel tempo e' dato dal frame)"
    bl_options = {'INTERNAL'}
    direction: IntProperty(default=1, options={'SKIP_SAVE'})

    def execute(self, context):
        s = context.scene.obp
        i, j = s.index, s.index + self.direction
        if not (0 <= i < len(s.poses) and 0 <= j < len(s.poses)):
            return {'CANCELLED'}
        s.poses.move(i, j)
        s.index = j
        return {'FINISHED'}


class OBP_OT_create(Operator):
    bl_idname = "obp.create"
    bl_label = "Crea movimento"
    bl_description = ("Scrive nell'action del rig le chiavi che portano da una posa alla successiva. Sostituisce le "
                      "chiavi delle ossa scelte dentro l'intervallo; il resto non cambia")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.obp
        rig = find_rig(context, s)
        if rig is None:
            self.report({'ERROR'}, "Nessuna armatura")
            return {'CANCELLED'}
        if len(s.poses) < 2:
            self.report({'ERROR'}, "Servono almeno due pose")
            return {'CANCELLED'}
        bones = chosen_bones(s, rig)
        if not bones:
            self.report({'ERROR'}, "Nessun osso scelto (controlla 'Ossa')")
            return {'CANCELLED'}
        try:
            nb, ns, f0, f1 = create_motion(context, rig, s, bones)
        except Exception as e:                     # noqa
            self.report({'ERROR'}, "Non riuscito: %s" % e)
            return {'CANCELLED'}
        context.scene.frame_set(context.scene.frame_current)
        self.report({'INFO'}, "Movimento creato: %d ossa, frame %d - %d (%d chiavi per canale)" % (nb, f0, f1, ns))
        return {'FINISHED'}


# ----------------------------------------------------------------------------
# Pannello
# ----------------------------------------------------------------------------
class OBP_UL_poses(UIList):
    bl_idname = "OBP_UL_poses"

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.prop(item, "name", text="", emboss=False, icon='POSE_HLT')
        sub = row.row(align=True)
        sub.alignment = 'RIGHT'
        sub.label(text="f%d" % item.frame)


class OBP_PT_panel(Panel):
    bl_label = "OB Pose to Pose"
    bl_idname = "OBP_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "OB Pose"

    def draw(self, context):
        lay = self.layout
        s = context.scene.obp
        rig = find_rig(context, s)
        lay.prop(s, "rig")
        if rig is None:
            lay.label(text="Scegli o seleziona un'armatura", icon='INFO')
        row = lay.row()
        row.template_list("OBP_UL_poses", "", s, "poses", s, "index", rows=4)
        col = row.column(align=True)
        col.operator("obp.add", text="", icon='ADD')
        col.operator("obp.remove", text="", icon='REMOVE')
        col.separator()
        col.operator("obp.move", text="", icon='TRIA_UP').direction = -1
        col.operator("obp.move", text="", icon='TRIA_DOWN').direction = 1
        col.separator()
        col.operator("obp.remove", text="", icon='X').clear = True
        if 0 <= s.index < len(s.poses):
            p = s.poses[s.index]
            box = lay.box()
            box.prop(p, "frame")
            box.prop(p, "curve", text="Curva")
            r = box.row(align=True)
            r.operator("obp.show", icon='HIDE_OFF')
            r.operator("obp.update", icon='FILE_REFRESH')
        else:
            lay.label(text="Metti il rig in una posa e premi +", icon='INFO')

        lay.separator()
        lay.prop(s, "scope", expand=True)
        if s.scope == 'GROUPS':
            col = lay.column(align=True)
            for key, label, _n in GROUPS:
                col.prop(s, "grp_" + key, text=label)
        lay.prop(s, "step")
        frames = sorted(p.frame for p in s.poses)
        if len(frames) >= 2:
            lay.label(text="%d pose, frame %d - %d" % (len(frames), frames[0], frames[-1]))
        r = lay.row()
        r.enabled = len(s.poses) >= 2
        r.operator("obp.create", icon='KEYFRAME')


classes = (OBP_Pose, OBP_Settings, OBP_OT_add, OBP_OT_update, OBP_OT_show, OBP_OT_remove, OBP_OT_move,
           OBP_OT_create, OBP_UL_poses, OBP_PT_panel)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.obp = PointerProperty(type=OBP_Settings)


def unregister():
    del bpy.types.Scene.obp
    for c in reversed(classes):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
