bl_info = {
    "name": "MOT Animation Tweaker",
    "author": "CarlVercetti & Claude",
    "version": (4, 9, 0),
    "blender": (3, 0, 0),
    "location": "View3D > Sidebar > MOT Tweaker",
    "description": "Tweak .mot animations (Outbreak o qualsiasi scheletro) with motion scaling, facial controls and foot lock",
    "category": "Animation",
}

import json
import math
import os
import re
import time

import bpy
from bpy_extras.io_utils import ExportHelper, ImportHelper
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty,
                       IntProperty, PointerProperty, StringProperty)
from bpy.types import Panel, Operator, PropertyGroup, GizmoGroup
from mathutils import Euler, Matrix, Quaternion, Vector

_suppress_update = False

# Mappa delle ossa per gruppo di Scaling
BODY_GROUPS = {
    "torso": ["Node10", "Node11"],
    "hip":   ["Node2", "Node3"],
    "head":  ["Node20", "Node21"],
    "face":  ["Node22", "Node23", "Node24", "Node25", "Node26", "Node27"],
    "arms":  ["Node12", "Node13", "Node14", "Node15", "Node16", "Node17", "Node18", "Node19"],
    "legs":  ["Node4", "Node5", "Node6", "Node7", "Node8", "Node9"],
}

# Intensita' per singolo arto: si moltiplica con quella del gruppo (Braccia / Gambe)
SIDE_SCALE = {
    "scale_arm_l": ["Node12", "Node13", "Node14", "Node15"],
    "scale_arm_r": ["Node16", "Node17", "Node18", "Node19"],
    "scale_leg_l": ["Node4", "Node5", "Node6"],
    "scale_leg_r": ["Node7", "Node8", "Node9"],
}

# ============================================================
# TWEAK GROUPS
# ============================================================

TWEAK_GROUPS = {

    # -- CONTROLLI FACCIALI --
    "eyebrows_rot_y": [
        {"bone": "Node23", "prop": "rotation_euler", "axis": 1, "weight": 1.0},
        {"bone": "Node25", "prop": "rotation_euler", "axis": 1, "weight": 1.0},
    ],
    "eyebrows_curve": [
        {"bone": "Node23", "prop": "rotation_euler", "axis": 2, "weight":  1.0},
        {"bone": "Node25", "prop": "rotation_euler", "axis": 2, "weight": -1.0},
    ],
    "eyes_closed": [
        {"bone": "Node24", "prop": "rotation_euler", "axis": 0, "weight": 1.0},
        {"bone": "Node26", "prop": "rotation_euler", "axis": 0, "weight": 1.0},
    ],
    "jaw_open": [
        {"bone": "Node27", "prop": "rotation_euler", "axis": 0, "weight": 1.0},
    ],

    # -- BARICENTRO / ALTEZZA COMPLETO --
    "low_center": [
        {"bone": "Node2", "prop": "location",       "axis": 1, "weight":  1.0},
        {"bone": "Node4", "prop": "rotation_euler", "axis": 0, "weight":  0.3},
        {"bone": "Node7", "prop": "rotation_euler", "axis": 0, "weight":  0.3},
        {"bone": "Node5", "prop": "rotation_euler", "axis": 0, "weight": -0.5},
        {"bone": "Node8", "prop": "rotation_euler", "axis": 0, "weight": -0.5},
    ],
    "node2_height_only": [{"bone": "Node2", "prop": "location", "axis": 1, "weight": 1.0}],
    "hip_pitch": [{"bone": "Node3", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "twist_hip": [
        {"bone": "Node3",  "prop": "rotation_euler", "axis": 2, "weight":  1.0},
        {"bone": "Node10", "prop": "rotation_euler", "axis": 2, "weight": -0.8},
        {"bone": "Node4",  "prop": "rotation_euler", "axis": 2, "weight": -0.8},
        {"bone": "Node7",  "prop": "rotation_euler", "axis": 2, "weight": -0.8},
    ],
    "spine_flex": [{"bone": "Node11", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "hunch": [
        {"bone": "Node10", "prop": "rotation_euler", "axis": 0, "weight":  1.0},
        {"bone": "Node11", "prop": "rotation_euler", "axis": 0, "weight":  0.8},
        {"bone": "Node12", "prop": "rotation_euler", "axis": 0, "weight": -0.3},
        {"bone": "Node16", "prop": "rotation_euler", "axis": 0, "weight": -0.3},
        {"bone": "Node20", "prop": "rotation_euler", "axis": 0, "weight": -0.7},
        {"bone": "Node21", "prop": "rotation_euler", "axis": 0, "weight": -0.5},
    ],
    "lean": [
        {"bone": "Node10", "prop": "rotation_euler", "axis": 2, "weight":  1.0},
        {"bone": "Node11", "prop": "rotation_euler", "axis": 2, "weight":  0.7},
        {"bone": "Node20", "prop": "rotation_euler", "axis": 2, "weight": -0.7},
    ],
    "leg_stance": [
        {"bone": "Node4", "prop": "rotation_euler", "axis": 2, "weight":  1.0},
        {"bone": "Node7", "prop": "rotation_euler", "axis": 2, "weight": -1.0},
    ],
    "legs_rot_z": [
        {"bone": "Node4", "prop": "rotation_euler", "axis": 2, "weight": 1.0},
        {"bone": "Node7", "prop": "rotation_euler", "axis": 2, "weight": 1.0},
    ],
    "thighs_pitch": [
        {"bone": "Node4", "prop": "rotation_euler", "axis": 0, "weight": 1.0},
        {"bone": "Node7", "prop": "rotation_euler", "axis": 0, "weight": 1.0},
    ],
    "step_height": [
        {"bone": "Node4", "prop": "rotation_euler", "axis": 0, "weight":  1.0},
        {"bone": "Node7", "prop": "rotation_euler", "axis": 0, "weight":  1.0},
        {"bone": "Node5", "prop": "rotation_euler", "axis": 0, "weight": -0.6},
        {"bone": "Node8", "prop": "rotation_euler", "axis": 0, "weight": -0.6},
    ],
    "shoulder_l_x": [{"bone": "Node12", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "shoulder_l_y": [{"bone": "Node12", "prop": "rotation_euler", "axis": 1, "weight": 1.0}],
    "shoulder_l_z": [{"bone": "Node12", "prop": "rotation_euler", "axis": 2, "weight": 1.0}],
    "arm_l_x": [{"bone": "Node13", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "arm_l_y": [{"bone": "Node13", "prop": "rotation_euler", "axis": 1, "weight": 1.0}],
    "arm_l_z": [{"bone": "Node13", "prop": "rotation_euler", "axis": 2, "weight": 1.0}],
    "elbow_l_flex": [{"bone": "Node14", "prop": "rotation_euler", "axis": 1, "weight": 1.0}],
    "wrist_l_x": [{"bone": "Node15", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "wrist_l_y": [{"bone": "Node15", "prop": "rotation_euler", "axis": 1, "weight": 1.0}],
    "wrist_l_z": [{"bone": "Node15", "prop": "rotation_euler", "axis": 2, "weight": 1.0}],
    "thigh_l_x": [{"bone": "Node4", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "thigh_l_y": [{"bone": "Node4", "prop": "rotation_euler", "axis": 1, "weight": 1.0}],
    "thigh_l_z": [{"bone": "Node4", "prop": "rotation_euler", "axis": 2, "weight": 1.0}],
    "knee_l_flex":  [{"bone": "Node5", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "foot_pitch_l": [{"bone": "Node6", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "foot_y_l": [{"bone": "Node6", "prop": "rotation_euler", "axis": 1, "weight": 1.0}],
    "foot_z_l": [{"bone": "Node6", "prop": "rotation_euler", "axis": 2, "weight": 1.0}],
    "shoulder_r_x": [{"bone": "Node16", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "shoulder_r_y": [{"bone": "Node16", "prop": "rotation_euler", "axis": 1, "weight": -1.0}],
    "shoulder_r_z": [{"bone": "Node16", "prop": "rotation_euler", "axis": 2, "weight": -1.0}],
    "arm_r_x": [{"bone": "Node17", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "arm_r_y": [{"bone": "Node17", "prop": "rotation_euler", "axis": 1, "weight": -1.0}],
    "arm_r_z": [{"bone": "Node17", "prop": "rotation_euler", "axis": 2, "weight": -1.0}],
    "elbow_r_flex": [{"bone": "Node18", "prop": "rotation_euler", "axis": 1, "weight": 1.0}],
    "wrist_r_x": [{"bone": "Node19", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "wrist_r_y": [{"bone": "Node19", "prop": "rotation_euler", "axis": 1, "weight": -1.0}],
    "wrist_r_z": [{"bone": "Node19", "prop": "rotation_euler", "axis": 2, "weight": -1.0}],
    "thigh_r_x": [{"bone": "Node7", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "thigh_r_y": [{"bone": "Node7", "prop": "rotation_euler", "axis": 1, "weight": -1.0}],
    "thigh_r_z": [{"bone": "Node7", "prop": "rotation_euler", "axis": 2, "weight": -1.0}],
    "knee_r_flex":  [{"bone": "Node8", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "foot_pitch_r": [{"bone": "Node9", "prop": "rotation_euler", "axis": 0, "weight": 1.0}],
    "foot_y_r": [{"bone": "Node9", "prop": "rotation_euler", "axis": 1, "weight": -1.0}],
    "foot_z_r": [{"bone": "Node9", "prop": "rotation_euler", "axis": 2, "weight": -1.0}],
    "shoulder_width": [
        {"bone": "Node12", "prop": "rotation_euler", "axis": 1, "weight":  0.5},
        {"bone": "Node16", "prop": "rotation_euler", "axis": 1, "weight": -0.5},
    ],
    "arm_spread": [
        {"bone": "Node13", "prop": "rotation_euler", "axis": 2, "weight":  1.0},
        {"bone": "Node17", "prop": "rotation_euler", "axis": 2, "weight": -1.0},
    ],
    "arm_forward": [
        {"bone": "Node13", "prop": "rotation_euler", "axis": 0, "weight":  1.0},
        {"bone": "Node17", "prop": "rotation_euler", "axis": 0, "weight":  1.0},
    ],
    "elbow_flex": [
        {"bone": "Node14", "prop": "rotation_euler", "axis": 1, "weight":  1.0},
        {"bone": "Node18", "prop": "rotation_euler", "axis": 1, "weight": -1.0},
    ],
    "head_tilt": [
        {"bone": "Node21", "prop": "rotation_euler", "axis": 0, "weight":  1.0},
        {"bone": "Node20", "prop": "rotation_euler", "axis": 0, "weight":  0.4},
    ],
    "head_turn": [
        {"bone": "Node21", "prop": "rotation_euler", "axis": 2, "weight":  1.0},
        {"bone": "Node20", "prop": "rotation_euler", "axis": 2, "weight":  0.5},
    ],
}

# ============================================================
# COSTANTI E COMPATIBILITA' (Blender 3.x - 5.x)
# ============================================================

BACKUP_KEY = "mot_tweaker_backup"
FOOT_KEY = "mot_tweaker_foot_backup"
OB_LEG_LEN = 97.0   # bacino -> caviglia del rig Outbreak (unita' del gioco)
WORLD_UP = Vector((0.0, 0.0, 1.0))
BONE_RE = re.compile(r'^pose\.bones\["([^"]+)"\]\.(location|rotation_euler|rotation_quaternion)$')
EULER_MODES = ('XYZ', 'XZY', 'YXZ', 'YZX', 'ZXY', 'ZYX')


def rot3(m):
    return m.to_3x3().normalized()


def _action_fcurves(action, arm=None):
    """Tutte le fcurve dell'action (Blender 3.x - 4.x: action.fcurves; 5.x: layers/slot)."""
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


def _find_fc(action, arm, path, idx):
    if hasattr(action, "fcurves"):
        try:
            return action.fcurves.find(path, index=idx)
        except Exception:
            pass
    for fc in _action_fcurves(action, arm):
        if fc.data_path == path and fc.array_index == idx:
            return fc
    return None


def _ensure_fc(arm, action, path, idx, group):
    fc = _find_fc(action, arm, path, idx)
    if fc is not None:
        return fc
    if hasattr(action, "fcurve_ensure_for_datablock"):  # Blender 4.4+
        return action.fcurve_ensure_for_datablock(arm, path, index=idx, group_name=group)
    return action.fcurves.new(path, index=idx, action_group=group)


def _split_key(key):
    path, a = key.rsplit("[", 1)
    return path, int(a.rstrip("]"))


def _bone_of(path):
    m = BONE_RE.match(path)
    return m.group(1) if m else ""


# ============================================================
# MAPPATURA OSSA (modalita' universale)
# ============================================================
# nodo Outbreak -> nomi possibili dell'osso (confronto "normalizzato")
NODE_MAP = [
    ("Node3",  "Bacino (rotazione)", None, ["hips", "pelvis", "hip"]),
    ("Node4",  "Coscia SX",         "L",  ["upleg", "thigh", "upperleg", "femur"]),
    ("Node5",  "Ginocchio SX",      "L",  ["leg", "shin", "calf", "lowerleg", "knee", "tibia"]),
    ("Node6",  "Piede SX",          "L",  ["foot", "ankle"]),
    ("Node7",  "Coscia DX",         "R",  ["upleg", "thigh", "upperleg", "femur"]),
    ("Node8",  "Ginocchio DX",      "R",  ["leg", "shin", "calf", "lowerleg", "knee", "tibia"]),
    ("Node9",  "Piede DX",          "R",  ["foot", "ankle"]),
    ("Node10", "Busto inferiore",   None, ["spine", "spine01", "lowerback", "abdomen", "waist"]),
    ("Node11", "Busto superiore",   None, ["spine2", "spine03", "spine3", "upperchest", "chest",
                                           "spine02", "spine1"]),
    ("Node12", "Spalla SX",         "L",  ["shoulder", "clavicle", "collar", "clav"]),
    ("Node13", "Braccio SX",        "L",  ["arm", "upperarm", "uparm", "humerus"]),
    ("Node14", "Avambraccio SX",    "L",  ["forearm", "lowerarm", "elbow"]),
    ("Node15", "Polso SX",          "L",  ["hand", "wrist"]),
    ("Node16", "Spalla DX",         "R",  ["shoulder", "clavicle", "collar", "clav"]),
    ("Node17", "Braccio DX",        "R",  ["arm", "upperarm", "uparm", "humerus"]),
    ("Node18", "Avambraccio DX",    "R",  ["forearm", "lowerarm", "elbow"]),
    ("Node19", "Polso DX",          "R",  ["hand", "wrist"]),
    ("Node20", "Collo",             None, ["neck", "neck01", "neck1"]),
    ("Node21", "Testa",             None, ["head"]),
]
ROLE_DEFS = ([("Node1", "Radice (movimento orizzontale)"),
              ("Node2", "Bacino (posizione / altezza)")]
             + [(n, label) for n, label, _s, _b in NODE_MAP]
             + [("Node23", "Sopracciglio SX"), ("Node24", "Palpebra SX"),
                ("Node25", "Sopracciglio DX"), ("Node26", "Palpebra DX"),
                ("Node27", "Mascella")])
PREFIXES = ("mixamorig", "bip001", "bip01", "ccbase", "def")


def norm_name(name):
    n = name.split(":")[-1].split("|")[-1].lower()
    n = re.sub(r"[^a-z0-9]", "", n)
    for p in PREFIXES:
        if n.startswith(p) and len(n) > len(p):
            n = re.sub(r"^\d+", "", n[len(p):])
            break
    return n


def side_variants(base, side):
    if side is None:
        return [base]
    w = "left" if side == "L" else "right"
    s = side.lower()
    return [w + base, base + w, base + s, s + base]


def auto_map(arm):
    """{nodo: nome osso} usando i nomi noti. Node2 (posizione) usa lo stesso osso del bacino."""
    lookup = {}
    for b in arm.data.bones:
        lookup.setdefault(norm_name(b.name), b.name)
    used, result = set(), {}
    for node, _label, side, bases in NODE_MAP:
        found = ""
        for base in bases:
            for cand in side_variants(base, side):
                bn = lookup.get(cand)
                if bn and bn not in used:
                    found = bn
                    break
            if found:
                break
        if found:
            used.add(found)
        result[node] = found
    result["Node2"] = result.get("Node3", "")
    # radice opzionale (solo se esiste un osso chiaramente chiamato cosi'); altrimenti il cedimento
    # orizzontale del blocco piedi usa l'osso del bacino
    result["Node1"] = next((lookup[k] for k in ("root", "reference", "origin") if k in lookup
                            and lookup[k] not in used), "")
    return result


def _poll_armature(_self, obj):
    return obj.type == 'ARMATURE'


class MOTRoleItem(PropertyGroup):
    node: StringProperty()
    label: StringProperty()
    bone: StringProperty(name="Osso")


def fill_roles(props, arm):
    props.roles.clear()
    found = auto_map(arm) if arm else {}
    for node, label in ROLE_DEFS:
        it = props.roles.add()
        it.node = node
        it.label = label
        it.bone = found.get(node, "")


def _get_arm(props=None):
    if props is not None and props.arm_obj and props.arm_obj.type == 'ARMATURE':
        return props.arm_obj
    arm = bpy.data.objects.get("Node2") or bpy.data.objects.get("Node0") or bpy.data.objects.get("Node1")
    if arm and arm.type == 'ARMATURE':
        return arm
    for obj in bpy.data.objects:
        if obj.type == 'ARMATURE':
            return obj
    return None


def _universal(props):
    return props.rig_mode == 'UNIVERSAL'


def _role_bone(props, arm, node):
    """Nome dell'osso per un ruolo (None se non indicato / non presente)."""
    if _universal(props):
        for it in props.roles:
            if it.node == node and it.bone and it.bone in arm.data.bones:
                return it.bone
        return None
    return node if node in arm.data.bones else None


def _char_frame(hip, head, lthigh, rthigh, up=None):
    """Matrice 3x3 con colonne (sinistra, alto, avanti) del personaggio."""
    body_up = (head - hip).normalized()
    if up is None or up.dot(body_up) < 0.7:
        up = body_up
    up = up.normalized()
    left = lthigh - rthigh
    left = (left - left.dot(up) * up).normalized()
    fwd = left.cross(up).normalized()
    return Matrix((left, up, fwd)).transposed()


def _make_ctx(props, arm):
    """Contesto della modalita' universale: ruoli, sistema del personaggio, scala rispetto a Outbreak."""
    roles = {it.node: it.bone for it in props.roles if it.bone and it.bone in arm.data.bones}
    Mw = arm.matrix_world.to_3x3()
    bones = arm.data.bones

    def hw(n):
        return arm.matrix_world @ bones[n].head_local

    F, L = None, None
    try:
        if all(k in roles for k in ("Node3", "Node4", "Node7")):
            hip, lt, rt = hw(roles["Node3"]), hw(roles["Node4"]), hw(roles["Node7"])
            top = next((roles[n] for n in ("Node21", "Node20", "Node11", "Node10") if n in roles), None)
            head = hw(top) if top else hip + WORLD_UP
            F = _char_frame(hip, head, lt, rt, WORLD_UP)
            if "Node6" in roles and "Node9" in roles:
                ank = (hw(roles["Node6"]) + hw(roles["Node9"])) * 0.5
                L = (hip - ank).dot(F.col[1])
    except Exception:
        F, L = None, None
    if F is None:
        left = Vector((1.0, 0.0, 0.0))
        F = Matrix((left, WORLD_UP, left.cross(WORLD_UP))).transposed()
    if not L or L <= 1e-6:
        L = OB_LEG_LEN * (sum(Mw.to_scale()) / 3.0)
    return {"roles": roles, "F": F, "Mw": Mw, "Mn": Mw.normalized(), "unit": L / OB_LEG_LEN}


def _char_axes_arm(props, arm):
    """(alto, avanti) del personaggio nello spazio dell'armatura."""
    if not _universal(props):
        return Vector((0.0, 1.0, 0.0)), Vector((0.0, 0.0, 1.0))
    ctx = _make_ctx(props, arm)
    inv = ctx["Mw"].inverted()
    return (inv @ ctx["F"].col[1]).normalized(), (inv @ ctx["F"].col[2]).normalized()


# ============================================================
# BACKUP / RESTORE
# ============================================================
def _normalize_action(arm, action):
    """Universale: ogni gruppo location / rotazione di un osso riceve tutti i canali
    e gli stessi keyframe (valori invariati), cosi' si puo' comporre la rotazione."""
    groups = {}
    for fc in _action_fcurves(action, arm):
        m = BONE_RE.match(fc.data_path)
        if m:
            groups.setdefault((m.group(1), m.group(2)), {})[fc.array_index] = fc
    for (bone, prop), chans in groups.items():
        pb = arm.pose.bones.get(bone)
        if pb is None:
            continue
        n = 4 if prop == "rotation_quaternion" else 3
        frames = sorted({round(kp.co[0], 4) for fc in chans.values() for kp in fc.keyframe_points})
        if not frames:
            continue
        for i in range(n):
            fc = chans.get(i)
            if (fc is not None and len(fc.keyframe_points) == len(frames)
                    and all(abs(kp.co[0] - f) < 1e-4 for kp, f in zip(fc.keyframe_points, frames))):
                continue
            base = getattr(pb, prop)[i]
            vals = [fc.evaluate(f) if (fc is not None and len(fc.keyframe_points)) else base for f in frames]
            if fc is None:
                fc = _ensure_fc(arm, action, f'pose.bones["{bone}"].{prop}', i, bone)
            existing = {round(kp.co[0], 4) for kp in fc.keyframe_points}
            for f, v in zip(frames, vals):
                if f not in existing:
                    fc.keyframe_points.insert(f, v, options={'FAST'})
            fc.update()


def _backup_action(action, arm, universal=False):
    if BACKUP_KEY in action:
        return
    if universal:
        _normalize_action(arm, action)
    backup = {}
    for fc in _action_fcurves(action, arm):
        key = f"{fc.data_path}[{fc.array_index}]"
        backup[key] = [
            (kp.co[1], kp.handle_left[1], kp.handle_right[1])
            for kp in fc.keyframe_points
        ]
    action[BACKUP_KEY] = json.dumps(backup)


_STATE = {"foot_wanted": False, "foot_busy": False, "skipped": 0, "gizmos": 0, "gizmo_err": "", "last": "", "error": ""}   # curve non ripristinate perche' il numero di keyframe e' cambiato dopo il backup


def _restore_action(action, arm):
    if BACKUP_KEY not in action:
        return False
    backup = json.loads(action[BACKUP_KEY])
    _STATE["skipped"] = 0
    for fc in _action_fcurves(action, arm):
        key = f"{fc.data_path}[{fc.array_index}]"
        if key in backup:
            orig_data = backup[key]
            if len(fc.keyframe_points) != len(orig_data):
                _STATE["skipped"] += 1      # il backup e' per posizione: non si puo' applicare, meglio non toccare
                continue
            for i, kp in enumerate(fc.keyframe_points):
                if i < len(orig_data):
                    co_y, hl_y, hr_y = orig_data[i]
                    kp.co[1] = co_y
                    kp.handle_left[1] = hl_y
                    kp.handle_right[1] = hr_y
            fc.update()
    del action[BACKUP_KEY]
    return True


def _get_bone_scale_factor(bone_name, props):
    for group_name, bones in BODY_GROUPS.items():
        if bone_name in bones:
            prop_key = f"scale_{group_name}"
            if hasattr(props, prop_key):
                f = getattr(props, prop_key)
                for side_key, nodes in SIDE_SCALE.items():       # intensita' del singolo braccio / gamba
                    if bone_name in nodes and hasattr(props, side_key):
                        f *= getattr(props, side_key)
                return f
    return 1.0


def _slider_totals(props):
    """{(nodo, prop, asse): somma slider*peso}"""
    tot = {}
    for group_key, entries in TWEAK_GROUPS.items():
        if not hasattr(props, group_key):
            continue
        v = getattr(props, group_key)
        if v == 0.0:
            continue
        for e in entries:
            k = (e["bone"], e["prop"], e["axis"])
            tot[k] = tot.get(k, 0.0) + v * e["weight"]
    return tot


# ============================================================
# APPLICAZIONE DEGLI SLIDER
# ============================================================
LEG_NODES = set(BODY_GROUPS["legs"])
SMOOTH_SIGMA = 2.0   # frame: larghezza della finestra di levigatura (un passo dura decine di frame)


def _smooth_series(xs, ys, strength, tol):
    """Toglie i micro movimenti: regressione quadratica locale (gaussiana) che non appiattisce i picchi
    del passo; la correzione si applica solo dove lo scostamento e' entro la tolleranza (piena fino a
    'tol', poi sfuma fino a 2*tol; oltre resta il valore originale)."""
    n = len(ys)
    if n < 4 or strength <= 0.0 or tol <= 0.0:
        return list(ys)
    # la finestra segue la distanza tra i keyframe: con chiavi radi (una ogni 3-4 frame) una finestra
    # fissa di pochi frame non conterrebbe abbastanza punti e non cambierebbe nulla
    gaps = sorted(xs[i + 1] - xs[i] for i in range(n - 1) if xs[i + 1] - xs[i] > 1e-6)
    med = gaps[len(gaps) // 2] if gaps else 1.0
    sigma = max(SMOOTH_SIGMA, 1.2 * med)
    rad = 2.5 * sigma
    out, lo = [], 0
    for i in range(n):
        x0 = xs[i]
        while xs[lo] < x0 - rad:
            lo += 1
        S = [0.0] * 5
        T = [0.0] * 3
        cnt, j = 0, lo
        while j < n and xs[j] <= x0 + rad:
            dx = xs[j] - x0
            w = math.exp(-0.5 * (dx / sigma) ** 2)
            y = ys[j]
            p = 1.0
            for k in range(5):
                S[k] += w * p
                if k < 3:
                    T[k] += w * p * y
                p *= dx
            cnt += 1
            j += 1
        sm = ys[i]
        if cnt >= 4:
            det = (S[0] * (S[2] * S[4] - S[3] * S[3]) - S[1] * (S[1] * S[4] - S[3] * S[2])
                   + S[2] * (S[1] * S[3] - S[2] * S[2]))
            if abs(det) > 1e-9:
                sm = (T[0] * (S[2] * S[4] - S[3] * S[3]) - S[1] * (T[1] * S[4] - S[3] * T[2])
                      + S[2] * (T[1] * S[3] - S[2] * T[2])) / det
            elif S[0] > 1e-12:
                sm = T[0] / S[0]
        r = ys[i] - sm
        ar = abs(r)
        w = 1.0 if ar <= tol else max(0.0, 2.0 - ar / tol)
        out.append(ys[i] - strength * w * r)
    return out


def _smooth_on(props):
    return props.leg_smooth > 0.0 and props.leg_smooth_tol > 0.0


# ============================================================
# INTERVALLO DA / A FRAME (con transizioni morbide)
# ============================================================
def _smoothstep(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


def _mask_w(props, x):
    """Quanto vale il tweak al frame x: 0 fuori dall'intervallo, 1 dentro, rampa morbida ai bordi."""
    if not props.use_range:
        return 1.0
    a, tin = float(props.range_from), float(props.range_in)
    if tin > 0:
        w = _smoothstep((x - a) / tin)
    else:
        w = 1.0 if x >= a else 0.0
    if props.range_use_end:
        b, tout = float(props.range_to), float(props.range_out)
        if tout > 0:
            w = min(w, _smoothstep((b - x) / tout))
        elif x > b:
            w = 0.0
    return w


def _mask_key_frames(props):
    """Frame in cui servono keyframe perche' le transizioni siano morbide anche con keyframe radi."""
    if not props.use_range:
        return []
    xs = set()
    a, tin = props.range_from, props.range_in
    if tin > 0:
        xs.update(int(round(a + tin * k / 8.0)) for k in range(9))
    else:
        xs.update((a - 1, a))
    if props.range_use_end:
        b, tout = props.range_to, props.range_out
        if tout > 0:
            xs.update(int(round(b - tout * k / 8.0)) for k in range(9))
        else:
            xs.update((b, b + 1))
    return sorted(xs)


def _bez_pt(p0, p1, p2, p3, t):
    u = 1.0 - t
    return u * u * u * p0 + 3.0 * u * u * t * p1 + 3.0 * u * t * t * p2 + t * t * t * p3


def _key_index(fc, x):
    for i, kp in enumerate(fc.keyframe_points):
        if abs(kp.co[0] - x) < 1e-4:
            return i
    return -1


def _insert_exact(fc, x):
    """Aggiunge un keyframe al frame x senza cambiare la forma della curva (split di Bezier).
    Ritorna True se ha aggiunto un keyframe."""
    kps = fc.keyframe_points
    n = len(kps)
    if n == 0:
        return False
    xs = [kp.co[0] for kp in kps]
    if any(abs(k - x) < 0.25 for k in xs):
        return False
    if x < xs[0] or x > xs[-1]:
        # fuori dalle chiavi: estrapolazione costante/lineare, il valore resta quello valutato
        kp = kps.insert(x, fc.evaluate(x), options={'FAST'})
        fc.update()
        return kp is not None
    i = max(j for j in range(n - 1) if xs[j] < x)
    k0, k1 = kps[i], kps[i + 1]
    x0, x1 = k0.co[0], k1.co[0]
    interp = k0.interpolation
    split = None
    if interp == 'BEZIER':
        P = [(k0.co[0], k0.co[1]), (k0.handle_right[0], k0.handle_right[1]),
             (k1.handle_left[0], k1.handle_left[1]), (k1.co[0], k1.co[1])]
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            if _bez_pt(P[0][0], P[1][0], P[2][0], P[3][0], mid) < x:
                lo = mid
            else:
                hi = mid
        t = 0.5 * (lo + hi)

        def lerp(p, q):
            return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
        A, B, C = lerp(P[0], P[1]), lerp(P[1], P[2]), lerp(P[2], P[3])
        D, E = lerp(A, B), lerp(B, C)
        F = lerp(D, E)
        split = (A, C, D, E, F[1])
        y = F[1]
    else:
        y = fc.evaluate(x)
    old = []
    for k in (k0, k1):
        old.append((tuple(k.handle_left), tuple(k.handle_right)))
    kps.insert(x, y, options={'FAST'})
    # i riferimenti ai keyframe possono non valere piu' dopo l'inserimento: li ritrovo per frame
    n0, nn, n1 = _key_index(fc, x0), _key_index(fc, x), _key_index(fc, x1)
    if min(n0, nn, n1) < 0:
        fc.update()
        return True
    K0, KN, K1 = kps[n0], kps[nn], kps[n1]
    for k, (hl, hr) in ((K0, old[0]), (K1, old[1])):
        k.handle_left_type = 'FREE'
        k.handle_right_type = 'FREE'
        k.handle_left[0], k.handle_left[1] = hl
        k.handle_right[0], k.handle_right[1] = hr
    KN.interpolation = interp
    KN.co[1] = y
    if split:
        A, C, D, E, _y = split
        KN.handle_left_type = 'FREE'
        KN.handle_right_type = 'FREE'
        KN.handle_left[0], KN.handle_left[1] = D
        KN.handle_right[0], KN.handle_right[1] = E
        K0.handle_right[0], K0.handle_right[1] = A
        K1.handle_left[0], K1.handle_left[1] = C
    fc.update()
    return True


def _prepare_mask_keys(props, action, arm):
    """Se mancano keyframe nelle transizioni li aggiunge (sulla curva originale) e rifa' il backup."""
    xs = _mask_key_frames(props)
    if not xs:
        return
    fcs = [fc for fc in _action_fcurves(action, arm)
           if BONE_RE.match(fc.data_path) and len(fc.keyframe_points) >= 2]

    def missing(fc):
        ks = [kp.co[0] for kp in fc.keyframe_points]
        return any(ks[0] < x < ks[-1] and not any(abs(k - x) < 0.25 for k in ks) for x in xs)
    if not any(missing(fc) for fc in fcs):
        return
    _restore_action(action, arm)   # torna all'originale (il backup verra' rifatto con le nuove chiavi)
    for fc in fcs:
        ks = [kp.co[0] for kp in fc.keyframe_points]
        for x in xs:
            if ks[0] < x < ks[-1]:
                _insert_exact(fc, x)


def _reapply_legacy(props, action, arm, backup):
    """Modalita' Outbreak: identica al comportamento originale (offset sui canali Euler)."""
    totals_by_fcurve = {}

    for group_key, group_entries in TWEAK_GROUPS.items():
        if not hasattr(props, group_key):
            continue

        slider_val = getattr(props, group_key)
        if slider_val == 0.0:
            continue

        for entry in group_entries:
            bone_name = entry["bone"]
            prop      = entry["prop"]
            axis      = entry["axis"]
            weight    = entry["weight"]

            mult = 10.0 if prop == "location" else 1.0
            delta = slider_val * weight * mult

            data_path = f'pose.bones["{bone_name}"].{prop}'
            fc_key = (data_path, axis)

            totals_by_fcurve[fc_key] = totals_by_fcurve.get(fc_key, 0.0) + delta

    for bk_key, orig_data in backup.items():
        try:
            data_path, axis = _split_key(bk_key)
        except ValueError:
            continue

        fc = _find_fc(action, arm, data_path, axis)
        if not fc or len(fc.keyframe_points) == 0:
            continue
        if len(fc.keyframe_points) != len(orig_data):
            continue      # keyframe aggiunti o tolti dopo il backup: la curva non si tocca

        bone_name = ""
        if 'pose.bones["' in data_path:
            bone_name = data_path.split('pose.bones["')[1].split('"]')[0]

        scale_factor = _get_bone_scale_factor(bone_name, props)
        total_delta = totals_by_fcurve.get((data_path, axis), 0.0)

        first_frame_orig_y = orig_data[0][0]

        n_keys = min(len(fc.keyframe_points), len(orig_data))
        new_vals = [first_frame_orig_y + (orig_data[i][0] - first_frame_orig_y) * scale_factor + total_delta
                    for i in range(n_keys)]
        if (_smooth_on(props) and bone_name in LEG_NODES and data_path.endswith(".rotation_euler")):
            xs = [fc.keyframe_points[i].co[0] for i in range(n_keys)]
            new_vals = _smooth_series(xs, new_vals, props.leg_smooth, math.radians(props.leg_smooth_tol))

        for i, kp in enumerate(fc.keyframe_points):
            if i >= len(orig_data):
                continue

            orig_y, orig_hl_y, orig_hr_y = orig_data[i]

            hl_offset = orig_y - orig_hl_y
            hr_offset = orig_hr_y - orig_y

            new_val = new_vals[i]
            t_hl = new_val - (hl_offset * scale_factor)
            t_hr = new_val + (hr_offset * scale_factor)

            w = _mask_w(props, kp.co[0])
            if w >= 1.0:
                kp.co[1]           = new_val
                kp.handle_left[1]  = t_hl
                kp.handle_right[1] = t_hr
            else:   # fuori dall'intervallo / in transizione: miscela con l'originale
                kp.co[1]           = orig_y + w * (new_val - orig_y)
                kp.handle_left[1]  = orig_hl_y + w * (t_hl - orig_hl_y)
                kp.handle_right[1] = orig_hr_y + w * (t_hr - orig_hr_y)

        fc.update()


def _write_values(chans, new, scale, props=None):
    """chans: {asse: (fc, dati_originali)}, new: {asse: [valori]}; maniglie come nel codice originale.
    Con l'intervallo attivo i valori vengono miscelati con l'originale secondo il peso del frame."""
    for a, (fc, data) in chans.items():
        for i, kp in enumerate(fc.keyframe_points):
            if i >= len(data) or i >= len(new[a]):
                continue
            orig_y, hl, hr = data[i]
            v = new[a][i]
            t_hl = v - (orig_y - hl) * scale
            t_hr = v + (hr - orig_y) * scale
            w = _mask_w(props, kp.co[0]) if props is not None else 1.0
            if w >= 1.0:
                kp.co[1], kp.handle_left[1], kp.handle_right[1] = v, t_hl, t_hr
            else:
                kp.co[1] = orig_y + w * (v - orig_y)
                kp.handle_left[1] = hl + w * (t_hl - hl)
                kp.handle_right[1] = hr + w * (t_hr - hr)
        fc.update()


def _reapply_universal(props, action, arm, backup):
    """Modalita' universale: i delta sono rotazioni / spostamenti nello spazio del personaggio
    (sinistra, alto, avanti), applicati all'osso mappato qualunque sia il suo orientamento."""
    ctx = _make_ctx(props, arm)
    roles, F, Mw, Mn = ctx["roles"], ctx["F"], ctx["Mw"], ctx["Mn"]
    bones = arm.data.bones

    nodes_of = {}
    for n, b in roles.items():
        nodes_of.setdefault(b, []).append(n)

    rot_tot, loc_tot = {}, {}
    for (node, prop, axis), val in _slider_totals(props).items():
        b = roles.get(node)
        if not b:
            continue
        if prop == "rotation_euler":
            rot_tot.setdefault(b, [0.0, 0.0, 0.0])[axis] += val
        else:
            loc_tot.setdefault(b, [0.0, 0.0, 0.0])[axis] += val * 10.0 * ctx["unit"]

    groups = {}
    for key, data in backup.items():
        try:
            path, a = _split_key(key)
        except ValueError:
            continue
        m = BONE_RE.match(path)
        if not m:
            continue
        fc = _find_fc(action, arm, path, a)
        if fc is None or len(fc.keyframe_points) == 0 or len(fc.keyframe_points) != len(data):
            continue
        groups.setdefault((m.group(1), m.group(2)), {})[a] = (fc, data)

    for (bone, prop), chans in groups.items():
        pb = arm.pose.bones.get(bone)
        if pb is None:
            continue
        scale = 1.0
        for nd in nodes_of.get(bone, []):
            s = _get_bone_scale_factor(nd, props)
            if s != 1.0 or nd in sum(BODY_GROUPS.values(), []):
                scale = s
                break
        cnt = min(len(fc.keyframe_points) for fc, _d in chans.values())
        cnt = min([cnt] + [len(d) for _fc, d in chans.values()])
        full = len(chans) == (4 if prop == "rotation_quaternion" else 3)

        if prop == "location":
            new = {}
            for a, (fc, data) in chans.items():
                first = data[0][0]
                new[a] = [first + (data[i][0] - first) * scale for i in range(cnt)]
            vec = loc_tot.get(bone)
            if vec and full and any(abs(x) > 1e-9 for x in vec):
                v_w = F @ Vector(vec)
                v_arm = Mw.inverted() @ v_w
                v_loc = rot3(bones[bone].matrix_local).inverted() @ v_arm
                for a in range(3):
                    new[a] = [x + v_loc[a] for x in new[a]]
            _write_values(chans, new, scale, props)
            continue

        # rotazioni: composizione solo sul set di canali attivo (rotation_mode)
        mode = pb.rotation_mode
        active = "rotation_quaternion" if mode == 'QUATERNION' else "rotation_euler"
        Rd = None
        deltas = rot_tot.get(bone)
        if deltas and full and prop == active and any(abs(x) > 1e-9 for x in deltas):
            Rw = Mn @ rot3(bones[bone].matrix_local)
            Rd = Matrix.Identity(3)
            for a in range(3):
                if abs(deltas[a]) > 1e-9:
                    axis_local = Rw.transposed() @ F.col[a]
                    Rd = Matrix.Rotation(deltas[a], 3, axis_local) @ Rd

        if prop == "rotation_euler":
            order = mode if mode in EULER_MODES else 'XYZ'
            new = {a: [] for a in chans}
            prev = None
            for i in range(cnt):
                vals = {}
                for a, (fc, data) in chans.items():
                    first = data[0][0]
                    vals[a] = first + (data[i][0] - first) * scale
                if Rd is not None:
                    e0 = [vals[0], vals[1], vals[2]]
                    e = (Rd @ Euler(e0, order).to_matrix()).to_euler(order, Euler(prev or e0, order))
                    vals = {0: e.x, 1: e.y, 2: e.z}
                    prev = [e.x, e.y, e.z]
                else:
                    prev = None
                for a in chans:
                    new[a].append(vals[a])
            if _smooth_on(props) and (set(nodes_of.get(bone, [])) & LEG_NODES):
                for a, (fc, _d) in chans.items():
                    xs = [fc.keyframe_points[i].co[0] for i in range(cnt)]
                    new[a] = _smooth_series(xs, new[a], props.leg_smooth, math.radians(props.leg_smooth_tol))
            _write_values(chans, new, scale, props)
        else:  # rotation_quaternion
            new = {a: [] for a in chans}
            if not full:
                for a, (fc, data) in chans.items():
                    first = data[0][0]
                    new[a] = [first + (data[i][0] - first) * scale for i in range(cnt)]
                _write_values(chans, new, scale, props)
                continue
            q0 = Quaternion([chans[a][1][0][0] for a in range(4)])
            qd = Rd.to_quaternion() if Rd is not None else None
            prev = None
            for i in range(cnt):
                q = Quaternion([chans[a][1][i][0] for a in range(4)])
                if abs(scale - 1.0) > 1e-9:
                    rel = q0.inverted() @ q
                    if rel.w < 0:
                        rel.negate()
                    axis, ang = rel.to_axis_angle()
                    q = q0 @ Quaternion(axis, ang * scale) if ang > 1e-9 else q0.copy()
                if qd is not None:
                    q = qd @ q
                if prev is not None and q.dot(prev) < 0:
                    q.negate()
                prev = q.copy()
                for a in range(4):
                    new[a].append(q[a])
            if _smooth_on(props) and (set(nodes_of.get(bone, [])) & LEG_NODES):
                tol_q = math.radians(props.leg_smooth_tol) * 0.5   # componente quaternione ~ mezzo angolo
                for a, (fc, _d) in chans.items():
                    xs = [fc.keyframe_points[i].co[0] for i in range(cnt)]
                    new[a] = _smooth_series(xs, new[a], props.leg_smooth, tol_q)
                for i in range(cnt):
                    nrm = math.sqrt(sum(new[a][i] ** 2 for a in range(4))) or 1.0
                    for a in range(4):
                        new[a][i] /= nrm
            if props.use_range:
                xs0 = [chans[0][0].keyframe_points[i].co[0] for i in range(cnt)]
                for i in range(cnt):
                    w = _mask_w(props, xs0[i])
                    if w >= 1.0:
                        continue
                    o = [chans[a][1][i][0] for a in range(4)]
                    if sum(o[a] * new[a][i] for a in range(4)) < 0:
                        for a in range(4):
                            new[a][i] = -new[a][i]
                    for a in range(4):
                        new[a][i] = o[a] + w * (new[a][i] - o[a])
                    nrm = math.sqrt(sum(new[a][i] ** 2 for a in range(4))) or 1.0
                    for a in range(4):
                        new[a][i] /= nrm
            for a, (fc, data) in chans.items():
                for i, kp in enumerate(fc.keyframe_points):
                    if i < cnt:
                        kp.co[1] = new[a][i]
                        kp.handle_left_type = 'AUTO_CLAMPED'
                        kp.handle_right_type = 'AUTO_CLAMPED'
                fc.update()


def _reapply_all_tweaks(props):
    global _suppress_update
    if _suppress_update:
        return

    arm = _get_arm(props)
    if not arm or not arm.animation_data or not arm.animation_data.action:
        return

    action = arm.animation_data.action
    had_floor = FLOOR_KEY in action
    had_post = (LOOP_KEY in action) or (FOOT_KEY in action)
    _STATE["had_foot"] = FOOT_KEY in action
    _STATE["had_loop"] = LOOP_KEY in action
    if FOOT_KEY in action and props.foot_keep:
        _STATE["foot_wanted"] = True
    _STATE["last"] = ""
    _STATE["error"] = ""
    try:
        _reapply_inner(props, arm, action, had_floor, had_post)
    except Exception as e:           # un errore qui farebbe sembrare gli slider "morti": lo mostro nel pannello
        import traceback
        traceback.print_exc()
        _STATE["error"] = f"{type(e).__name__}: {e}"


def _reapply_inner(props, arm, action, had_floor, had_post):
    _undo_post(arm, action)          # loop e blocco piedi vanno rifatti dopo aver cambiato gli slider
    universal = _universal(props)
    if not universal:
        _apply_flip_state(props, arm, action)      # prima del backup: il "valore originale" e' quello specchiato
    if props.use_range:
        _prepare_mask_keys(props, action, arm)
    _backup_action(action, arm, universal)

    backup = json.loads(action[BACKUP_KEY])
    stale = 0
    for key, data in backup.items():
        try:
            path, a = _split_key(key)
        except ValueError:
            continue
        fc = _find_fc(action, arm, path, a)
        if fc is not None and len(fc.keyframe_points) != len(data):
            stale += 1
    props.backup_stale = stale > 0
    if universal:
        _reapply_universal(props, action, arm, backup)
    else:
        _reapply_legacy(props, action, arm, backup)
        _level_feet(props, arm, action)

    notes = []
    if had_floor:
        if props.floor_auto and props.floor_valid:
            ok, _lvl, msg = _apply_floor(props, arm, action)
            notes.append("pavimento riapplicato" if ok else "pavimento NON riapplicato: " + msg)
        else:
            notes.append("pavimento annullato (premi Applica pavimento)")
    if had_post:
        keep = _STATE["foot_wanted"] and props.foot_keep and _STATE.get("had_foot")
        if keep:
            _schedule_foot_relock(props)
        if _STATE.get("had_loop"):
            notes.append("loop annullato: rifallo")
        if not keep and _STATE.get("had_foot"):
            notes.append("blocco piedi annullato: rifallo")
        elif keep:
            notes.append("piedi: blocco in ricalcolo")
    _STATE["last"] = ", ".join(notes)


_FOOT_TIMER = {"on": False, "t": 0.0, "scene": ""}


def _schedule_foot_relock(props):
    """Rifa il blocco piedi circa mezzo secondo dopo l'ultima modifica (cosi' trascinare lo slider resta fluido)."""
    _FOOT_TIMER["t"] = time.time()
    try:
        _FOOT_TIMER["scene"] = props.id_data.name
    except Exception:
        _FOOT_TIMER["scene"] = bpy.context.scene.name
    if not _FOOT_TIMER["on"]:
        _FOOT_TIMER["on"] = True
        bpy.app.timers.register(_foot_relock_tick, first_interval=0.25)


def _foot_relock_tick():
    if time.time() - _FOOT_TIMER["t"] < 0.5:
        return 0.1
    _FOOT_TIMER["on"] = False
    try:
        scene = bpy.data.scenes.get(_FOOT_TIMER["scene"])
        props = scene.mot_tweaker if scene else None
        arm = _get_arm(props) if props else None
        action = arm.animation_data.action if arm and arm.animation_data else None
        if (props and action and _STATE["foot_wanted"] and props.foot_keep and FOOT_KEY not in action):
            _STATE["foot_busy"] = True
            try:
                with bpy.context.temp_override(scene=scene):
                    r = bpy.ops.mot_tweaker.lock_feet()
            finally:
                _STATE["foot_busy"] = False
            _STATE["last"] = "piedi bloccati di nuovo" if 'FINISHED' in r else "blocco piedi NON rifatto (vedi messaggio)"
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                area.tag_redraw()
    except Exception as e:      # noqa: un errore qui non deve fermare gli slider
        _STATE["foot_busy"] = False
        _STATE["error"] = f"blocco piedi: {type(e).__name__}: {e}"
    return None


def _update_callback(self, context):
    _reapply_all_tweaks(self)


# ============================================================
# BLOCCO PIEDI (IK a due ossa)
# ============================================================
def basis_from_pose(Rr, Rrp, Rpp, Rpose):
    """Rotazione di basis dell'osso data la sua rotazione di posa (spazio armatura).
    Rr: rest dell'osso, Rrp: rest del padre, Rpp: posa del padre."""
    return Rr.transposed() @ Rrp @ Rpp.transposed() @ Rpose


def solve_leg(H, K0, A0, TB, Rth_A, Rkn_A, Rft_A, Rft_B, strength, fwd):
    """Ritorna (Rth, Rkn, Rft): rotazioni di posa (spazio armatura) per portare la caviglia
    verso il bersaglio mantenendo la direzione originale del ginocchio. None se degenere."""
    T = A0.lerp(TB, strength)
    L1 = (K0 - H).length
    L2 = (A0 - K0).length
    if L1 < 1e-6 or L2 < 1e-6:
        return None
    v = T - H
    d = v.length
    if d < 1e-6:
        return None
    dirv = v / d
    dmax = (L1 + L2) * 0.9995
    dmin = abs(L1 - L2) + 1e-4 * (L1 + L2)
    dc = min(max(d, dmin), dmax)
    a = (L1 * L1 - L2 * L2 + dc * dc) / (2.0 * dc)
    h = math.sqrt(max(L1 * L1 - a * a, 0.0))
    kv = K0 - H
    pole = kv - kv.dot(dirv) * dirv
    if pole.length < 1e-5 * L1:
        pole = fwd - fwd.dot(dirv) * dirv
    if pole.length < 1e-8:
        return None
    pole.normalize()
    K = H + dirv * a + pole * h
    Teff = H + dirv * dc
    D1 = (K0 - H).normalized().rotation_difference((K - H).normalized()).to_matrix()
    Rth = D1 @ Rth_A
    old2 = D1 @ (A0 - K0).normalized()
    D2 = old2.rotation_difference((Teff - K).normalized()).to_matrix()
    Rkn = D2 @ D1 @ Rkn_A
    Rft = Rft_A.to_quaternion().slerp(Rft_B.to_quaternion(), strength).to_matrix()
    return Rth, Rkn, Rft


def pelvis_yield(items, iters=40):
    """Spostamento minimo del bacino perche' ogni piede sia raggiungibile.
    items: [(anca, bersaglio, portata_max)]. Proiezioni alternate su sfere: converge se esiste
    un punto che le soddisfa tutte."""
    d = Vector((0.0, 0.0, 0.0))
    for _ in range(iters):
        moved = False
        for H, T, R in items:
            v = T - (H + d)
            dist = v.length
            if dist > R + 1e-9:
                d += v * (1.0 - R / dist)
                moved = True
        if not moved:
            break
    return d


class _FK:
    """Cinematica diretta della catena radice -> piede leggendo le fcurve dell'action."""

    def __init__(self, arm, action, names):
        self.arm = arm
        self.names = names
        self.fcs = {(fc.data_path, fc.array_index): fc for fc in _action_fcurves(action, arm)}
        bones = arm.data.bones
        self.rest = {n: bones[n].matrix_local.copy() for n in names}
        self.rest_inv = {n: m.inverted() for n, m in self.rest.items()}
        self.rest_rot = {n: rot3(m) for n, m in self.rest.items()}
        self.parent = {n: (bones[n].parent.name if bones[n].parent else None) for n in names}

    def _v(self, path, i, f, default):
        fc = self.fcs.get((path, i))
        return fc.evaluate(f) if (fc is not None and len(fc.keyframe_points)) else default

    def rotation(self, name, f):
        pb = self.arm.pose.bones[name]
        base = f'pose.bones["{name}"].'
        mode = pb.rotation_mode
        if mode == 'QUATERNION':
            q = Quaternion([self._v(base + "rotation_quaternion", i, f, pb.rotation_quaternion[i])
                            for i in range(4)])
            q.normalize()
            return q.to_matrix()
        if mode == 'AXIS_ANGLE':
            return Matrix.Identity(3)
        order = mode if mode in EULER_MODES else 'XYZ'
        return Euler([self._v(base + "rotation_euler", i, f, pb.rotation_euler[i])
                      for i in range(3)], order).to_matrix()

    def poses(self, f):
        pose = {}
        for n in self.names:
            pb = self.arm.pose.bones[n]
            base = f'pose.bones["{n}"].'
            loc = Vector([self._v(base + "location", i, f, pb.location[i]) for i in range(3)])
            B = Matrix.Translation(loc) @ self.rotation(n, f).to_4x4()
            p = self.parent[n]
            pose[n] = (pose[p] @ self.rest_inv[p] @ self.rest[n] @ B) if p else (self.rest[n] @ B)
        return pose

    def to_basis(self, name, Rpp, Rpose):
        p = self.parent[name]
        Rrp = self.rest_rot[p] if p else Matrix.Identity(3)
        return basis_from_pose(self.rest_rot[name], Rrp, Rpp, Rpose)


def _swap_to_orig(arm, action, backup, bone_filter):
    """Rimette temporaneamente i valori originali sulle curve delle ossa in bone_filter."""
    saved = {}
    for key, data in backup.items():
        try:
            path, a = _split_key(key)
        except ValueError:
            continue
        if _bone_of(path) not in bone_filter:
            continue
        fc = _find_fc(action, arm, path, a)
        if fc is None or len(fc.keyframe_points) != len(data):
            continue
        saved[key] = [(kp.co[1], kp.handle_left[1], kp.handle_right[1]) for kp in fc.keyframe_points]
        for i, kp in enumerate(fc.keyframe_points):
            if i < len(data):
                kp.co[1], kp.handle_left[1], kp.handle_right[1] = data[i]
        fc.update()
    return saved


def _strip_low_center(props, arm, action, with_location=False):
    """Toglie temporaneamente dalle curve cio' che lo slider 'Altezza / Baricentro' ha aggiunto alle gambe
    (piegatura di coscia e ginocchio) e, con with_location, anche l'abbassamento di Node2 (suo e di
    'Altezza Node2 Isolato'). Il blocco piedi calcola cosi' i punti dove i piedi devono restare come sono
    nell'animazione originale: il bacino scende e le gambe si piegano da sole (IK), il personaggio non vola
    e non affonda nel pavimento. Ritorna lo stato da rimettere con _swap_back."""
    saved = {}
    entries = []
    v = getattr(props, "low_center", 0.0)
    if v != 0.0:
        entries += [(e, v) for e in TWEAK_GROUPS.get("low_center", [])
                    if e["prop"] == "rotation_euler" or (with_location and e["prop"] == "location")]
    v2 = getattr(props, "node2_height_only", 0.0)
    if with_location and v2 != 0.0:
        entries += [(e, v2) for e in TWEAK_GROUPS.get("node2_height_only", []) if e["prop"] == "location"]
    if getattr(props, "low_center", 0.0) != 0.0 and LEVEL_KEY in action:
        # anche la correzione dei piedi aggiunta da _level_feet: senza piegatura non serve
        for key, deltas in json.loads(action[LEVEL_KEY]).items():
            try:
                path, a = _split_key(key)
            except ValueError:
                continue
            fc = _find_fc(action, arm, path, a)
            if fc is None or len(fc.keyframe_points) != len(deltas):
                continue
            if key not in saved:
                saved[key] = [(kp.co[1], kp.handle_left[1], kp.handle_right[1]) for kp in fc.keyframe_points]
            for kp, d in zip(fc.keyframe_points, deltas):
                kp.co[1] -= d
                kp.handle_left[1] -= d
                kp.handle_right[1] -= d
            fc.update()
    for e, val in entries:
        path = f'pose.bones["{e["bone"]}"].{e["prop"]}'
        fc = _find_fc(action, arm, path, e["axis"])
        if fc is None:
            continue
        d = val * e["weight"] * (10.0 if e["prop"] == "location" else 1.0)
        key = f"{path}[{e['axis']}]"
        if key not in saved:
            saved[key] = [(kp.co[1], kp.handle_left[1], kp.handle_right[1]) for kp in fc.keyframe_points]
        for kp in fc.keyframe_points:
            kp.co[1] -= d
            kp.handle_left[1] -= d
            kp.handle_right[1] -= d
        fc.update()
    return saved


def _level_feet(props, arm, action):
    """Dopo 'Altezza / Baricentro': rimette i piedi (Node6/9) in modo che la loro orientazione nel mondo resti
    quella che avrebbero senza la piegatura di coscia e ginocchio. Cosi' le punte non si inclinano e non
    affondano nel pavimento. Calcolo esatto sulla catena (qualunque rotazione, non solo l'asse X)."""
    if LEVEL_KEY in action:
        del action[LEVEL_KEY]
    if getattr(props, "low_center", 0.0) == 0.0:
        return
    levels = {}
    legs, _labels, chain, _pelvis = _find_legs(props, arm)
    if not legs:
        return
    fk = _FK(arm, action, chain)
    for th, kn, ft in legs:
        base = f'pose.bones["{ft}"].rotation_euler'
        fcs = [_find_fc(action, arm, base, a) for a in range(3)]
        if any(f is None or not len(f.keyframe_points) for f in fcs):
            continue
        frames = sorted({kp.co[0] for f in fcs for kp in f.keyframe_points})
        saved = _strip_low_center(props, arm, action)
        if not saved:
            continue
        try:
            want = {f: rot3(fk.poses(f)[ft]) for f in frames}      # orientazione senza la piegatura
        finally:
            _swap_back(arm, action, saved)
        mode = arm.pose.bones[ft].rotation_mode
        order = mode if mode in EULER_MODES else 'XYZ'
        prev = None
        before = [[kp.co[1] for kp in fc.keyframe_points] for fc in fcs]
        for f in frames:
            P = fk.poses(f)                                          # con la piegatura
            B = fk.to_basis(ft, rot3(P[kn]), want[f])
            cur = Euler([fc.evaluate(f) for fc in fcs], order)
            eul = B.to_euler(order, prev or cur)
            prev = eul
            for a, fc in enumerate(fcs):
                for kp in fc.keyframe_points:
                    if abs(kp.co[0] - f) < 1e-4:
                        d = eul[a] - kp.co[1]
                        kp.co[1] += d
                        kp.handle_left[1] += d
                        kp.handle_right[1] += d
        for a, fc in enumerate(fcs):
            fc.update()
            levels[f"{base}[{a}]"] = [kp.co[1] - b0 for kp, b0 in zip(fc.keyframe_points, before[a])]
    if levels:
        action[LEVEL_KEY] = json.dumps(levels)


def _swap_back(arm, action, saved):
    for key, vals in saved.items():
        path, a = _split_key(key)
        fc = _find_fc(action, arm, path, a)
        if fc is None:
            continue
        for i, kp in enumerate(fc.keyframe_points):
            if i < len(vals):
                kp.co[1], kp.handle_left[1], kp.handle_right[1] = vals[i]
        fc.update()


def _dump_keys(fc):
    return [[kp.co[0], kp.co[1], kp.handle_left[0], kp.handle_left[1],
             kp.handle_right[0], kp.handle_right[1],
             kp.interpolation, kp.handle_left_type, kp.handle_right_type]
            for kp in fc.keyframe_points]


def _clear_keys(fc):
    kps = fc.keyframe_points
    try:
        kps.clear()
    except Exception:
        while len(kps):
            kps.remove(kps[0], fast=True)


def _load_keys(fc, keys):
    _clear_keys(fc)
    kps = fc.keyframe_points
    if keys:
        kps.add(len(keys))
        for kp, k in zip(kps, keys):
            kp.handle_left_type = 'FREE'
            kp.handle_right_type = 'FREE'
            kp.co[0], kp.co[1] = k[0], k[1]
            kp.handle_left[0], kp.handle_left[1] = k[2], k[3]
            kp.handle_right[0], kp.handle_right[1] = k[4], k[5]
            kp.interpolation = k[6]
            kp.handle_left_type = k[7]
            kp.handle_right_type = k[8]
    fc.update()


def _write_dense(fc, frames, values):
    _clear_keys(fc)
    kps = fc.keyframe_points
    kps.add(len(frames))
    co = []
    for f, v in zip(frames, values):
        co += [float(f), float(v)]
    kps.foreach_set("co", co)
    for kp in kps:
        kp.interpolation = 'BEZIER'
        kp.handle_left_type = 'AUTO_CLAMPED'
        kp.handle_right_type = 'AUTO_CLAMPED'
    fc.update()


def _unlock_feet(arm, action):
    """Rimette le curve delle gambe com'erano prima del blocco piedi."""
    if FOOT_KEY not in action:
        return False
    snap = json.loads(action[FOOT_KEY])
    for key, keys in snap.items():
        try:
            path, a = _split_key(key)
        except ValueError:
            continue
        fc = _find_fc(action, arm, path, a)
        if fc is not None:
            _load_keys(fc, keys)
    del action[FOOT_KEY]
    return True


# ============================================================
# FLIP ORIZZONTALE (specchio sinistra / destra)
# ============================================================
# Coppie SX <-> DX dello scheletro Outbreak (le ossa non elencate sono centrali: Node1-3, 10, 11, 20-22, 27, 36, 37, 38)
FLIP_PAIRS = {}
for _a, _b in ([(4, 7), (5, 8), (6, 9)] + [(12, 16), (13, 17), (14, 18), (15, 19)] + [(23, 25), (24, 26)]
               + [(32, 28), (33, 29), (34, 30), (35, 31)] + [(39, 41), (40, 42)]):
    FLIP_PAIRS[f"Node{_a}"] = f"Node{_b}"
    FLIP_PAIRS[f"Node{_b}"] = f"Node{_a}"
FLIP_RE = re.compile(r'^pose\.bones\["([^"]+)"\]\.(location|rotation_euler|rotation_quaternion|scale)$')


def _flip_info(path, a):
    """(osso gemello, proprieta', segno) del canale 'path[a]' dopo lo specchio sul piano sinistra/destra (asse X).
    Le ossa di Outbreak hanno tutte il riposo senza rotazione: lo specchio e' quindi una semplice permutazione
    SX <-> DX con il segno cambiato per posizione X e per le rotazioni attorno a Y e Z (quella attorno a X resta)."""
    m = FLIP_RE.match(path)
    if not m:
        return None
    bone, prop = m.group(1), m.group(2)
    if prop == "location":
        sign = -1.0 if a == 0 else 1.0
    elif prop == "rotation_euler":
        sign = 1.0 if a == 0 else -1.0
    elif prop == "rotation_quaternion":
        sign = 1.0 if a in (0, 1) else -1.0        # (w, x, y, z)
    else:
        sign = 1.0
    return FLIP_PAIRS.get(bone, bone), prop, sign


def _remove_fc(action, arm, fc):
    try:
        if hasattr(action, "fcurves"):
            action.fcurves.remove(fc)
            return
    except Exception:
        pass
    slot = getattr(arm.animation_data, "action_slot", None) if arm and arm.animation_data else None
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            cb = strip.channelbag(slot) if (slot is not None and hasattr(strip, "channelbag")) else None
            if cb is not None and fc in list(cb.fcurves):
                cb.fcurves.remove(fc)
                return


def _scaled_keys(keys, sign):
    if sign == 1.0:
        return [list(k) for k in keys]
    return [[k[0], k[1] * sign, k[2], k[3] * sign, k[4], k[5] * sign, k[6], k[7], k[8]] for k in keys]


def _flip_curves(arm, action):
    """Specchia tutte le curve dell'action (e' un'involuzione: due volte = originale)."""
    curves = {}
    for fc in _action_fcurves(action, arm):
        info = _flip_info(fc.data_path, fc.array_index)
        if info:
            curves[(fc.data_path, fc.array_index)] = fc
    done = set()
    for (path, a), fc in list(curves.items()):
        if (path, a) in done:
            continue
        other, prop, sign = _flip_info(path, a)
        bone = _bone_of(path) or FLIP_RE.match(path).group(1)
        opath = f'pose.bones["{other}"].{prop}'
        done.add((path, a))
        if other == bone:
            if sign < 0:
                _load_keys(fc, _scaled_keys(_dump_keys(fc), sign))
            continue
        done.add((opath, a))
        fo = curves.get((opath, a))
        ka, kb = _dump_keys(fc), (_dump_keys(fo) if fo is not None else [])
        if fo is None:
            fo = _ensure_fc(arm, action, opath, a, other)
        _load_keys(fo, _scaled_keys(ka, sign))
        _load_keys(fc, _scaled_keys(kb, sign))
        if not kb:
            _remove_fc(action, arm, fc)        # il gemello non era animato: la curva vuota non serve


def _flip_backup(action):
    """Specchia anche il backup dei valori originali (stessa mappa delle curve)."""
    if BACKUP_KEY not in action:
        return
    old = json.loads(action[BACKUP_KEY])
    new = {}
    for key, data in old.items():
        try:
            path, a = _split_key(key)
        except ValueError:
            new[key] = data
            continue
        info = _flip_info(path, a)
        if not info:
            new[key] = data
            continue
        other, prop, sign = info
        new[f'pose.bones["{other}"].{prop}[{a}]'] = [(v * sign, hl * sign, hr * sign) for v, hl, hr in data]
    action[BACKUP_KEY] = json.dumps(new)


def _toggle_flip(arm, action):
    _flip_curves(arm, action)
    _flip_backup(action)
    if FLIP_KEY in action:
        del action[FLIP_KEY]
    else:
        action[FLIP_KEY] = 1


def _apply_flip_state(props, arm, action):
    """Porta l'action nello stato indicato dalla casella 'Flip orizzontale' (solo se serve)."""
    if bool(props.flip_h) != (FLIP_KEY in action):
        _toggle_flip(arm, action)


# ============================================================
# LOOP AUTOMATICO
# ============================================================
LOOP_KEY = "mot_tweaker_loop_backup"
FLOOR_KEY = "mot_tweaker_floor_backup"
SPEED_KEY = "mot_tweaker_speed"
FLIP_KEY = "mot_tweaker_flip"         # l'azione e' specchiata (flip orizzontale)
LEVEL_KEY = "mot_tweaker_level"       # correzione dei piedi dopo 'Altezza / Baricentro' {chiave: [delta per keyframe]}
SPEED_STEPS = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0)


def _current_speed(action):
    """Fattore di velocita' attuale rispetto all'animazione di partenza (1.0 = originale)."""
    try:
        return float(json.loads(action[SPEED_KEY])["factor"])
    except Exception:
        return 1.0


def _set_speed(scene, action, arm, factor):
    """Porta l'animazione alla velocita' 'factor' rispetto all'originale: sposta nel tempo i keyframe e le
    maniglie (partendo dal primo frame) e aggiorna il frame finale della scena. 0.5 = meta' velocita'
    (dura il doppio), 2 = doppia velocita' (dura la meta'). Il fattore e' sempre rispetto all'originale,
    non si accumula."""
    cur = _current_speed(action)
    if abs(cur - factor) < 1e-9:
        return False
    ratio = cur / factor                       # fattore sul tempo
    info = json.loads(action[SPEED_KEY]) if SPEED_KEY in action else {}
    f0 = float(info.get("f0", action.frame_range[0]))
    for fc in _action_fcurves(action, arm):
        for kp in fc.keyframe_points:
            kp.co[0] = f0 + (kp.co[0] - f0) * ratio
            kp.handle_left[0] = f0 + (kp.handle_left[0] - f0) * ratio
            kp.handle_right[0] = f0 + (kp.handle_right[0] - f0) * ratio
        fc.update()
    if scene.frame_end > f0:
        scene.frame_end = max(int(f0) + 1, int(round(f0 + (scene.frame_end - f0) * ratio)))
    if abs(factor - 1.0) < 1e-9:
        if SPEED_KEY in action:
            del action[SPEED_KEY]
    else:
        action[SPEED_KEY] = json.dumps({"f0": f0, "factor": factor})
    return True
FLOOR_SMOOTH = 1.5   # frame: morbidezza dello spostamento di Node2


def _scene():
    try:
        return bpy.context.scene
    except Exception:
        return None


def _undo_loop(arm, action):
    """Rimette curve, loop dell'action e fine scena com'erano prima di 'Crea loop'."""
    if LOOP_KEY not in action:
        return False
    data = json.loads(action[LOOP_KEY])
    for key, keys in data.get("snap", {}).items():
        try:
            path, a = _split_key(key)
        except ValueError:
            continue
        fc = _find_fc(action, arm, path, a)
        if fc is not None:
            _load_keys(fc, keys)
    prev = data.get("prev", {})
    for k in ("capcom_loop", "capcom_loop_frame"):
        if prev.get(k) is None:
            if k in action:
                del action[k]
        else:
            action[k] = prev[k]
    sc = _scene()
    if sc is not None and prev.get("frame_end") is not None:
        sc.frame_end = prev["frame_end"]
    del action[LOOP_KEY]
    return True


def _undo_floor(arm, action):
    """Rimette Node2 (altezza) com'era prima di 'Applica pavimento'."""
    if FLOOR_KEY not in action:
        return False
    snap = json.loads(action[FLOOR_KEY])
    for key, keys in snap.items():
        try:
            path, a = _split_key(key)
        except ValueError:
            continue
        fc = _find_fc(action, arm, path, a)
        if fc is not None:
            _load_keys(fc, keys)
    del action[FLOOR_KEY]
    return True


def _undo_post(arm, action):
    """Annulla i passaggi finali nell'ordine inverso: prima il loop, poi il blocco piedi, poi il pavimento."""
    a = _undo_loop(arm, action)
    b = _unlock_feet(arm, action)
    c = _undo_floor(arm, action)
    return a or b or c


def _loop_groups(props, arm, action):
    """{(osso, proprieta'): {asse: fc}} da raccordare, e come trattare la location:
    'skip' = avanzamento orizzontale (non si tocca), 'vert' = solo la componente verticale."""
    groups = {}
    for fc in _action_fcurves(action, arm):
        m = BONE_RE.match(fc.data_path)
        if m and len(fc.keyframe_points) and m.group(1) in arm.pose.bones:
            groups.setdefault((m.group(1), m.group(2)), {})[fc.array_index] = fc
    loc_mode = {}
    if _universal(props):
        hb = _role_bone(props, arm, "Node1")
        vb = _role_bone(props, arm, "Node2")
        if hb:
            loc_mode[hb] = 'skip'
        if vb and vb != hb:
            loc_mode[vb] = 'full' if hb else 'vert'
    else:
        loc_mode["Node1"] = 'skip'          # Node1 = avanzamento orizzontale: resta com'e'
    return groups, loc_mode


def _hermite_corr(d0, d1, n, u):
    """Correzione c(u) e derivata dc/dx: 0 (e pendenza 0) a inizio raccordo, d0 (pendenza d1) alla fine."""
    c = d0 * (3.0 * u * u - 2.0 * u ** 3) + d1 * n * (u ** 3 - u * u)
    dc = (d0 * (6.0 * u - 6.0 * u * u) + d1 * n * (3.0 * u * u - 2.0 * u)) / n
    return c, dc


def _wrap_pi(a):
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def make_loop(props, arm, action, A, B, N):
    """Raccorda la fine del loop (B) con l'inizio (A): negli ultimi N frame prima di B ogni curva riceve
    una correzione morbida perche' a B posa e velocita' siano quelle di A. L'intro (prima di A) non cambia.
    Ritorna (curve modificate, snapshot)."""
    groups, loc_mode = _loop_groups(props, arm, action)
    up_arm = _char_axes_arm(props, arm)[0]
    snap, changed = {}, 0
    x0 = float(B - N)
    for (bone, prop), chans in groups.items():
        mode = loc_mode.get(bone, 'full') if prop == "location" else 'full'
        if mode == 'skip':
            continue
        axes = sorted(chans)
        vA = {a: chans[a].evaluate(A) for a in axes}
        vB = {a: chans[a].evaluate(B) for a in axes}
        sA = {a: chans[a].evaluate(A + 1) - vA[a] for a in axes}       # dopo il salto si riparte da A
        sB = {a: vB[a] - chans[a].evaluate(B - 1) for a in axes}       # si arriva a B da B-1
        if prop == "rotation_quaternion" and len(axes) == 4:
            if sum(vA[a] * vB[a] for a in axes) < 0:
                for a in axes:
                    vA[a], sA[a] = -vA[a], -sA[a]
        d0 = {a: vA[a] - vB[a] for a in axes}
        d1 = {a: sA[a] - sB[a] for a in axes}
        if prop == "rotation_euler":
            d0 = {a: _wrap_pi(v) for a, v in d0.items()}
        if prop == "location" and mode == 'vert':
            if len(axes) != 3:
                continue
            R = rot3(arm.data.bones[bone].matrix_local)
            Ri = R.inverted()
            for dd in (d0, d1):
                v = R @ Vector((dd[0], dd[1], dd[2]))
                v = Ri @ (up_arm * v.dot(up_arm))
                dd[0], dd[1], dd[2] = v
        if all(abs(d0[a]) < 1e-7 and abs(d1[a]) < 1e-7 for a in axes):
            continue
        # la velocita' viene misurata frame per frame (B-1 -> B): scelgo la pendenza finale del raccordo
        # in modo che anche la differenza su quell'ultimo frame torni esatta
        if N >= 2:
            u1 = 1.0 - 1.0 / N
            h1 = 3.0 * u1 * u1 - 2.0 * u1 ** 3
            g1 = (u1 ** 3 - u1 * u1) * N
            if abs(g1) > 1e-9:
                d1 = {a: (d0[a] * (1.0 - h1) - d1[a]) / g1 for a in axes}
        for a in axes:
            fc = chans[a]
            snap[f"{fc.data_path}[{a}]"] = _dump_keys(fc)
            for f in range(int(math.ceil(x0)), int(B) + 1):
                _insert_exact(fc, float(f))
            for kp in fc.keyframe_points:
                x = kp.co[0]
                if x <= x0 + 1e-6 or x > B + 1e-6:
                    continue
                c, dc = _hermite_corr(d0[a], d1[a], float(N), (x - x0) / N)
                kp.handle_left_type = 'FREE'
                kp.handle_right_type = 'FREE'
                kp.handle_left[1] += c + dc * (kp.handle_left[0] - x)
                kp.handle_right[1] += c + dc * (kp.handle_right[0] - x)
                kp.co[1] += c
            fc.update()
            changed += 1
        if prop == "rotation_quaternion" and len(axes) == 4:
            frames = [kp.co[0] for kp in chans[0].keyframe_points if x0 < kp.co[0] <= B + 1e-6]
            for x in frames:
                ks = [chans[a].keyframe_points[_key_index(chans[a], x)] for a in axes
                      if _key_index(chans[a], x) >= 0]
                if len(ks) == 4:
                    nrm = math.sqrt(sum(k.co[1] ** 2 for k in ks)) or 1.0
                    for k in ks:
                        k.co[1] /= nrm
            for a in axes:
                chans[a].update()
    return changed, snap


def loop_score(props, arm, action, A, c):
    """Quanto la posa (e la velocita') al frame c somiglia a quella al frame A: 0 = identica."""
    groups, loc_mode = _loop_groups(props, arm, action)
    unit = _make_ctx(props, arm)["unit"] if _universal(props) else 1.0
    K = 25.0          # peso della velocita' (equivale a guardare ~5 frame)
    score = 0.0
    for (bone, prop), chans in groups.items():
        if prop == "location":
            # conta solo l'altezza del bacino (con 'vert' la location contiene anche l'avanzamento)
            if loc_mode.get(bone, 'full') != 'full' or not _is_pelvis_loc(props, arm, bone):
                continue
            norm = 10.0 * unit
        else:
            norm = 1.0
        flip = 1.0
        if prop == "rotation_quaternion" and len(chans) == 4:
            if sum(chans[a].evaluate(A) * chans[a].evaluate(c) for a in chans) < 0:
                flip = -1.0
        for a, fc in chans.items():
            va, vc = flip * fc.evaluate(A), fc.evaluate(c)
            sa, sc = flip * fc.evaluate(A + 1) - va, vc - fc.evaluate(c - 1)
            d = vc - va
            if prop == "rotation_euler":
                d = _wrap_pi(d)
            score += (d / norm) ** 2 + K * ((sc - sa) / norm) ** 2
    return score


def _is_pelvis_loc(props, arm, bone):
    vb = _role_bone(props, arm, "Node2")
    return bone == (vb or "Node2")


# ============================================================
# GAMBE, CATENE E PAVIMENTO
# ============================================================
def _key_extent(action, arm):
    """Primo e ultimo frame con keyframe (non action.frame_range, che puo' essere un intervallo manuale):
    cosi' le scritture dense non tagliano mai le chiavi dopo un certo frame."""
    lo, hi = None, None
    for fc in _action_fcurves(action, arm):
        if not BONE_RE.match(fc.data_path) or not len(fc.keyframe_points):
            continue
        xs = [kp.co[0] for kp in fc.keyframe_points]
        a, b = min(xs), max(xs)
        lo = a if lo is None else min(lo, a)
        hi = b if hi is None else max(hi, b)
    if lo is None:
        lo, hi = action.frame_range[0], action.frame_range[1]
    return int(math.floor(lo)), int(math.ceil(hi))


def _find_legs(props, arm):
    """([(coscia, ginocchio, piede)], {gamba: 'SX'/'DX'}, catena radice->piedi, ossa sopra le cosce)."""
    bones = arm.data.bones
    legs, labels = [], {}
    for nodes, lab in ((("Node4", "Node5", "Node6"), "SX"), (("Node7", "Node8", "Node9"), "DX")):
        names = [_role_bone(props, arm, n) for n in nodes]
        if not all(names):
            continue
        th, kn, ft = names
        if (bones[ft].parent is None or bones[ft].parent.name != kn
                or bones[kn].parent is None or bones[kn].parent.name != th
                or bones[th].parent is None):
            continue
        legs.append((th, kn, ft))
        labels[(th, kn, ft)] = lab
    chain, seen, pelvis = [], set(), set()
    for th, kn, ft in legs:
        c, b = [], bones[ft]
        while b:
            c.append(b.name)
            b = b.parent
        c.reverse()
        for n in c:
            if n not in seen:
                seen.add(n)
                chain.append(n)
        pelvis.update(c[:c.index(th)])
    return legs, labels, chain, pelvis


def _foot_chain(props, arm):
    """([piedi mappati], catena radice->piedi, osso per l'altezza). Per il pavimento bastano i piedi."""
    bones = arm.data.bones
    feet = [b for b in (_role_bone(props, arm, n) for n in ("Node6", "Node9")) if b]
    if not feet:
        return [], [], None
    chain, seen, common = [], set(), None
    for ft in feet:
        c, b = [], bones[ft]
        while b:
            c.append(b.name)
            b = b.parent
        c.reverse()
        for n in c:
            if n not in seen:
                seen.add(n)
                chain.append(n)
        anc = set(c[:-1])
        common = anc if common is None else common & anc
    if not common:
        return feet, chain, None
    vb = _role_bone(props, arm, "Node2")
    if vb not in common:
        vb = _role_bone(props, arm, "Node3")
    if vb not in common:
        vb = next(n for n in chain if n in common)
    return feet, chain, vb


def _gauss(xs, ys, sigma):
    """Media gaussiana lungo i frame (xs ordinati)."""
    n = len(ys)
    out, lo, rad = [], 0, 3.0 * sigma
    for i in range(n):
        x0 = xs[i]
        while xs[lo] < x0 - rad:
            lo += 1
        sw = sv = 0.0
        j = lo
        while j < n and xs[j] <= x0 + rad:
            w = math.exp(-0.5 * ((xs[j] - x0) / sigma) ** 2)
            sw += w
            sv += w * ys[j]
            j += 1
        out.append(sv / sw if sw > 0 else ys[i])
    return out


def _redraw_3d(self, context):
    try:
        if self.show_gizmos:
            # un gruppo non persistente viene scollegato quando il poll fallisce (interruttore spento,
            # nessuna action): va riattivato esplicitamente
            bpy.context.window_manager.gizmo_group_type_ensure("MOT_GGT_joints")
    except Exception as e:
        _STATE["gizmo_err"] = f"{type(e).__name__}: {e}"
    try:
        wm = bpy.context.window_manager
        for win in wm.windows:
            for area in win.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
    except Exception:
        pass


def _floor_height_update(self, context):
    self.floor_valid = True


def _float_limit(props, arm):
    """Distanza massima dal pavimento entro cui il piede viene appoggiato (0 = nessun limite)."""
    v = props.floor_float_max
    return float("inf") if v <= 1e-9 else v * _unit_of(props, arm)


def _unit_of(props, arm):
    return _make_ctx(props, arm)["unit"] if _universal(props) else 1.0


class MOTTweakerProps(PropertyGroup):
    show_scaling_panel: BoolProperty(name="Intensità Movimenti (Scaling)", default=False)
    show_face_panel:    BoolProperty(name="Espressioni Facciali", default=False)
    show_main_panel:    BoolProperty(name="Busto, Bacino e Posizione", default=False)
    show_global_arms:   BoolProperty(name="Controlli Braccia Globale & Testa", default=False)
    
    show_left_upper:    BoolProperty(name="SX - Upper Body (Braccio & Spalla)", default=False)
    show_left_lower:    BoolProperty(name="SX - Lower Body (Gamba & Piede)", default=False)
    show_right_upper:   BoolProperty(name="DX - Upper Body (Braccio & Spalla)", default=False)
    show_right_lower:   BoolProperty(name="DX - Lower Body (Gamba & Piede)", default=False)

    # Scaling Factor
    scale_arms:  FloatProperty(name="Movimento Braccia", default=1.0, min=0.0, max=3.0, step=1, update=_update_callback)
    scale_legs:  FloatProperty(name="Movimento Gambe",   default=1.0, min=0.0, max=3.0, step=1, update=_update_callback)
    scale_arm_l: FloatProperty(name="Movimento Braccio SX", default=1.0, min=0.0, max=3.0, step=1,
                               description="Si moltiplica con 'Movimento Braccia'", update=_update_callback)
    scale_arm_r: FloatProperty(name="Movimento Braccio DX", default=1.0, min=0.0, max=3.0, step=1,
                               description="Si moltiplica con 'Movimento Braccia'", update=_update_callback)
    scale_leg_l: FloatProperty(name="Movimento Gamba SX", default=1.0, min=0.0, max=3.0, step=1,
                               description="Si moltiplica con 'Movimento Gambe'", update=_update_callback)
    scale_leg_r: FloatProperty(name="Movimento Gamba DX", default=1.0, min=0.0, max=3.0, step=1,
                               description="Si moltiplica con 'Movimento Gambe'", update=_update_callback)
    scale_torso: FloatProperty(name="Movimento Torso",   default=1.0, min=0.0, max=3.0, step=1, update=_update_callback)
    scale_hip:   FloatProperty(name="Movimento Bacino",  default=1.0, min=0.0, max=3.0, step=1, update=_update_callback)
    scale_head:  FloatProperty(name="Movimento Testa",   default=1.0, min=0.0, max=3.0, step=1, update=_update_callback)
    scale_face:  FloatProperty(name="Movimento Faccia",  default=1.0, min=0.0, max=3.0, step=1, update=_update_callback)

    # Faccia
    eyebrows_rot_y: FloatProperty(name="Sopracciglia Inclinazione (Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    eyebrows_curve: FloatProperty(name="Sopracciglia Espressione",      default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    eyes_closed:    FloatProperty(name="Chiusura Occhi (X) [24/26]",     default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    jaw_open:       FloatProperty(name="Apertura Mascella (X) [27]",    default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    # Busto e Corpo
    low_center: FloatProperty(name="Altezza / Baricentro", default=0.0, min=-5.0, max=5.0, step=1, update=_update_callback)
    node2_height_only: FloatProperty(name="Altezza Node2 Isolato", default=0.0, min=-5.0, max=5.0, step=1, update=_update_callback)
    twist_hip: FloatProperty(name="Torsione Bacino Z (Node3)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    spine_flex: FloatProperty(name="Inclinazione Busto Sup. (Node11)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    hunch: FloatProperty(name="Gobbo", default=0.0, min=-1.0, max=1.0, step=1, update=_update_callback)
    lean: FloatProperty(name="Lean Laterale", default=0.0, min=-1.0, max=1.0, step=1, update=_update_callback)
    leg_stance: FloatProperty(name="Ampiezza Gambe (Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    legs_rot_z: FloatProperty(name="Rotazione Gambe (Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    thighs_pitch: FloatProperty(name="Inclinazione Gambe (X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    step_height: FloatProperty(name="Altezza Passi", default=0.0, min=-1.0, max=1.0, step=1, update=_update_callback)

    shoulder_l_x: FloatProperty(name="Spalla SX (Asse X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    shoulder_l_y: FloatProperty(name="Spalla SX (Asse Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    shoulder_l_z: FloatProperty(name="Spalla SX (Asse Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    arm_l_x: FloatProperty(name="Braccio SX (Asse X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    arm_l_y: FloatProperty(name="Braccio SX (Asse Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    arm_l_z: FloatProperty(name="Braccio SX (Asse Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    elbow_l_flex: FloatProperty(name="Gomito SX (Flessione Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    
    wrist_l_x: FloatProperty(name="Polso SX (Asse X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    wrist_l_y: FloatProperty(name="Polso SX (Asse Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    wrist_l_z: FloatProperty(name="Polso SX (Asse Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    thigh_l_x: FloatProperty(name="Gamba SX (Asse X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    thigh_l_y: FloatProperty(name="Gamba SX (Asse Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    thigh_l_z: FloatProperty(name="Gamba SX (Asse Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    knee_l_flex:  FloatProperty(name="Ginocchio SX (Flessione X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    foot_pitch_l: FloatProperty(name="Piede SX (Rotazione X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    foot_y_l: FloatProperty(name="Piede SX (Rotazione Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    foot_z_l: FloatProperty(name="Piede SX (Rotazione Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    shoulder_r_x: FloatProperty(name="Spalla DX (Asse X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    shoulder_r_y: FloatProperty(name="Spalla DX (Asse Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    shoulder_r_z: FloatProperty(name="Spalla DX (Asse Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    arm_r_x: FloatProperty(name="Braccio DX (Asse X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    arm_r_y: FloatProperty(name="Braccio DX (Asse Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    arm_r_z: FloatProperty(name="Braccio DX (Asse Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    elbow_r_flex: FloatProperty(name="Gomito DX (Flessione Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    wrist_r_x: FloatProperty(name="Polso DX (Asse X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    wrist_r_y: FloatProperty(name="Polso DX (Asse Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    wrist_r_z: FloatProperty(name="Polso DX (Asse Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    thigh_r_x: FloatProperty(name="Gamba DX (Asse X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    thigh_r_y: FloatProperty(name="Gamba DX (Asse Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    thigh_r_z: FloatProperty(name="Gamba DX (Asse Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    knee_r_flex:  FloatProperty(name="Ginocchio DX (Flessione X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    foot_pitch_r: FloatProperty(name="Piede DX (Rotazione X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    foot_y_r: FloatProperty(name="Piede DX (Rotazione Y)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    foot_z_r: FloatProperty(name="Piede DX (Rotazione Z)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    shoulder_width: FloatProperty(name="Larghezza Spalle entrambi", default=0.0, min=-1.0, max=1.0, step=1, update=_update_callback)
    arm_spread: FloatProperty(name="Apertura Braccia entrambi", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    arm_forward: FloatProperty(name="Braccia Avanti/Indietro", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    elbow_flex: FloatProperty(name="Flessione Gomiti entrambi", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)
    head_tilt: FloatProperty(name="Inclinazione Testa", default=0.0, min=-1.0, max=1.0, step=1, update=_update_callback)
    head_turn: FloatProperty(name="Rotazione Testa", default=0.0, min=-1.0, max=1.0, step=1, update=_update_callback)

    # Inclinazione del bacino avanti/indietro (Node3, asse X: busto e gambe seguono; usa "Blocca piedi" per i piedi)
    hip_pitch: FloatProperty(name="Bacino Inclinazione Avanti/Indietro (X)", default=0.0, min=-1.5, max=1.5, step=1, update=_update_callback)

    # Rig: Outbreak (originale) oppure universale
    rig_mode: EnumProperty(
        name="Rig",
        items=[('OB', "Outbreak", "Ossa Node1-27: comportamento originale"),
               ('UNIVERSAL', "Universale", "Qualsiasi scheletro: indichi tu le ossa, quelle non indicate vengono ignorate")],
        default='OB')
    arm_obj: PointerProperty(name="Armatura", type=bpy.types.Object, poll=_poll_armature,
                             description="Se vuota usa l'armatura Outbreak (o la prima della scena)")
    roles: CollectionProperty(type=MOTRoleItem)
    show_rig: BoolProperty(name="Rig e mappatura ossa", default=True)
    show_mapping: BoolProperty(name="Mappatura ossa", default=True)
    show_feet: BoolProperty(name="Blocco piedi", default=True)

    # Pulizia micro movimenti delle gambe (cosce, ginocchia, piedi)
    leg_smooth: FloatProperty(name="Pulisci micro movimenti", default=0.0, min=0.0, max=1.0, step=1,
                              description="0 = originale, 1 = toglie del tutto i micro movimenti entro la tolleranza",
                              update=_update_callback)
    leg_smooth_tol: FloatProperty(name="Tolleranza (gradi)", default=2.0, min=0.1, max=15.0, step=10,
                                  description="Solo gli scostamenti piu' piccoli di questo valore vengono levigati: "
                                              "i movimenti ampi (il passo) restano com'erano",
                                  update=_update_callback)
    plant_mode: EnumProperty(
        name="Modalita'",
        items=[('FOLLOW', "Segui percorso", "I piedi restano sul percorso che avevano prima delle tue modifiche al bacino"),
               ('PLANT', "Incolla a terra", "Ferma il piede (posizione e orientamento) in ogni fase di appoggio: "
                                            "corregge anche gli scivolamenti dell'animazione originale")],
        default='FOLLOW')
    plant_height: FloatProperty(name="Altezza appoggio", default=3.0, min=0.0, max=50.0,
                                description="Quanto il piede puo' stare sopra il punto piu' basso e contare come appoggio "
                                            "(unita' Outbreak; sugli altri rig e' scalato sulla gamba)")
    plant_speed: FloatProperty(name="Velocita' max", default=0.8, min=0.0, max=20.0,
                               description="Quanto il piede puo' muoversi (unita' per frame, in orizzontale) "
                                           "e contare come appoggio")
    plant_blend: IntProperty(name="Sfumatura (frame)", default=4, min=0, max=30,
                             description="Frame per entrare e uscire dall'appoggio in modo morbido")

    # Intervallo su cui agiscono gli slider (e il blocco piedi)
    show_range: BoolProperty(name="Intervallo", default=False)
    use_range: BoolProperty(name="Solo su un intervallo", default=False, update=_update_callback,
                            description="Le modifiche valgono solo tra 'Da frame' e 'A frame', con transizioni morbide")
    range_from: IntProperty(name="Da frame", default=0, update=_update_callback)
    range_in: IntProperty(name="Transizione in", default=10, min=0, max=1000, update=_update_callback,
                          description="Frame in cui le modifiche entrano gradualmente (da 'Da frame' in poi)")
    range_use_end: BoolProperty(name="Fino ad 'A frame'", default=False, update=_update_callback)
    range_to: IntProperty(name="A frame", default=100, update=_update_callback)
    range_out: IntProperty(name="Transizione out", default=10, min=0, max=1000, update=_update_callback,
                           description="Frame in cui le modifiche escono gradualmente (fino ad 'A frame')")

    # Velocita'
    show_speed: BoolProperty(name="Velocita'", default=False)

    # Flip orizzontale
    flip_h: BoolProperty(name="Flip orizzontale", default=False, update=_update_callback,
                         description="Specchia l'animazione sinistra / destra: chi si inchina a destra si inchina a sinistra, "
                                     "chi saluta con la destra saluta con la sinistra. Si combina con gli altri slider; "
                                     "togli la spunta per tornare all'originale")

    # Loop
    show_loop: BoolProperty(name="Loop", default=False)
    loop_start: IntProperty(name="Inizio loop", default=0, min=0,
                            description="Frame da cui il gioco ripete (l'intro prima di questo frame non cambia)")
    loop_end: IntProperty(name="Fine loop", default=100, min=1,
                          description="Ultimo frame: da qui il gioco torna a 'Inizio loop'")
    loop_blend: IntProperty(name="Raccordo (frame)", default=10, min=1, max=500,
                            description="Quanti frame prima della fine vengono corretti per arrivare alla posa d'inizio")

    # Gizmo
    show_gizmos: BoolProperty(name="Mostra gizmo", default=False, update=_redraw_3d,
                              description="Quadranti sulle giunture: trascinali per ruotare, muovono gli stessi slider")
    gizmo_size: FloatProperty(name="Dimensione", default=1.0, min=0.2, max=4.0, update=_redraw_3d,
                              description="Moltiplicatore della dimensione dei quadranti")
    gizmo_filter: EnumProperty(name="Mostra", default='ALL', update=_redraw_3d,
                               items=[('ALL', "Tutte", "Tutte le giunture"),
                                      ('ARMS', "Braccia", "Spalle, braccia, gomiti, polsi"),
                                      ('LEGS', "Gambe", "Cosce, ginocchia, piedi"),
                                      ('TORSO', "Busto", "Bacino e colonna")])
    show_gizmo_panel: BoolProperty(name="Gizmo", default=False)

    # Pavimento
    show_floor: BoolProperty(name="Pavimento", default=False)
    floor_frame: IntProperty(name="Frame a terra", default=0,
                             description="Frame in cui i piedi poggiano a terra: da qui si legge l'altezza del pavimento")
    floor_height: FloatProperty(name="Altezza pavimento", default=0.0, precision=3, update=_floor_height_update,
                                description="Altezza minima della caviglia lungo la verticale del personaggio "
                                            "(la caviglia piu' bassa del frame scelto)")
    floor_valid: BoolProperty(name="Pavimento impostato", default=False)
    floor_auto: BoolProperty(name="Aggiorna col tweak", default=True,
                             description="Quando muovi uno slider il pavimento viene riapplicato da solo. "
                                         "Spegni se rallenta: in quel caso il pavimento si annulla e va ripremuto")
    floor_clamp: BoolProperty(name="Non sotto il pavimento", default=True,
                              description="Se una caviglia scende sotto il pavimento, Node2 si alza di quanto serve")
    floor_stick: BoolProperty(name="Appoggia", default=True,
                              description="Il piede in appoggio tocca il pavimento: Node2 si abbassa anche quando "
                                          "la scarpa galleggia (solo entro 'Max galleggiamento')")
    floor_float_max: FloatProperty(name="Max galleggiamento", default=0.0, min=0.0, max=200.0,
                                   description="0 = nessun limite: in ogni frame il piede piu' basso va sul pavimento. "
                                               "Con un valore, oltre quella distanza dal pavimento il piede conta come "
                                               "sollevato (salto, corsa) e Node2 non viene abbassato")
    backup_stale: BoolProperty(name="Backup non piu' valido", default=False)

    foot_yield: BoolProperty(name="Priorita' ai piedi (il bacino cede)", default=True,
                             description="Se la gamba non arriva al piede, il bacino cede quanto serve: "
                                         "in verticale su Node2, in orizzontale su Node1")

    # Blocco piedi
    foot_strength: FloatProperty(name="Intensita' blocco", default=1.0, min=0.0, max=1.0,
                                 description="1 = i piedi restano sul loro percorso originale; 0 = nessuna correzione")
    foot_keep: BoolProperty(name="Mantieni bloccati", default=True,
                            description="Dopo 'Blocca piedi', ogni modifica agli slider rifa' il blocco da sola "
                                        "(circa mezzo secondo dopo l'ultimo movimento) con le stesse impostazioni. "
                                        "Spegni se rallenta: in quel caso il blocco si annulla e va rifatto a mano")
    foot_step: IntProperty(name="Passo (frame)", default=1, min=1, max=10,
                           description="Un keyframe ogni N frame sulle gambe (1 = piu' preciso)")


def _reset_sliders(props):
    props.scale_arms = 1.0
    props.scale_legs = 1.0
    props.scale_arm_l = 1.0
    props.scale_arm_r = 1.0
    props.scale_leg_l = 1.0
    props.scale_leg_r = 1.0
    props.scale_torso = 1.0
    props.scale_hip = 1.0
    props.scale_head = 1.0
    props.scale_face = 1.0
    props.leg_smooth = 0.0
    for key in TWEAK_GROUPS:
        if hasattr(props, key):
            setattr(props, key, 0.0)


class MOT_OT_SetSpeed(Operator):
    bl_idname      = "mot_tweaker.set_speed"
    bl_label       = "Velocita'"
    bl_description = ("Cambia la velocita' dell'animazione spostando i keyframe nel tempo: 0.5 = meta' velocita' "
                      "(dura il doppio), 2 = doppia velocita'. Il fattore e' rispetto all'originale. "
                      "Da fare prima di Pavimento, Blocca piedi e Loop")
    bl_options     = {'REGISTER', 'UNDO'}

    factor: FloatProperty(name="Fattore", default=1.0, min=0.05, max=10.0)

    def execute(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}
        action = arm.animation_data.action
        for key, nome in ((FOOT_KEY, "Blocca piedi"), (FLOOR_KEY, "Pavimento"), (LOOP_KEY, "Loop")):
            if key in action:
                self.report({'ERROR'}, f"{nome} e' attivo: annullalo prima (o premi 'Accept Changes'), "
                                       "poi cambia la velocita' e rifallo")
                return {'CANCELLED'}
        if not _set_speed(context.scene, action, arm, self.factor):
            self.report({'INFO'}, f"Velocita' gia' {self.factor:g}x")
            return {'CANCELLED'}
        context.scene.frame_set(context.scene.frame_current)
        self.report({'INFO'}, f"Velocita' {self.factor:g}x: fine animazione al frame {context.scene.frame_end}")
        return {'FINISHED'}


class MOT_OT_TweakerReset(Operator):
    bl_idname      = "mot_tweaker.reset"
    bl_label       = "Reset All"
    bl_description = "Restore original fcurve values and reset all sliders"

    def execute(self, context):
        global _suppress_update
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}

        action = arm.animation_data.action

        _STATE["foot_wanted"] = False
        _suppress_update = True
        try:
            _undo_post(arm, action)
            ok = _restore_action(action, arm)
            if not ok:
                self.report({'WARNING'}, "No backup found — load or modify an animation first")
                return {'CANCELLED'}
            _reset_sliders(props)
            if FLIP_KEY in action:
                _flip_curves(arm, action)
                del action[FLIP_KEY]
            props.flip_h = False
            if SPEED_KEY in action:
                _set_speed(context.scene, action, arm, 1.0)
        finally:
            _suppress_update = False

        if _STATE["skipped"]:
            self.report({'WARNING'}, f"Reset parziale: {_STATE['skipped']} curve hanno un numero di keyframe "
                                     "diverso dal backup e non sono state toccate")
        else:
            self.report({'INFO'}, "Reset to original animation")
        return {'FINISHED'}


class MOT_OT_TweakerClearBackup(Operator):
    bl_idname      = "mot_tweaker.clear_backup"
    bl_label       = "Accept Changes"
    bl_description = "Accept current state as new baseline (clears backup)"

    def execute(self, context):
        global _suppress_update
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}

        action = arm.animation_data.action
        if BACKUP_KEY in action:
            del action[BACKUP_KEY]
        if FOOT_KEY in action:
            del action[FOOT_KEY]
        _STATE["foot_wanted"] = False
        if LOOP_KEY in action:
            del action[LOOP_KEY]
        if FLOOR_KEY in action:
            del action[FLOOR_KEY]
        if SPEED_KEY in action:
            del action[SPEED_KEY]
        if LEVEL_KEY in action:
            del action[LEVEL_KEY]
        if FLIP_KEY in action:
            del action[FLIP_KEY]          # la versione specchiata diventa la nuova base

        _suppress_update = True
        try:
            props.flip_h = False
            _reset_sliders(props)
        finally:
            _suppress_update = False

        self.report({'INFO'}, "Changes accepted as new baseline")
        return {'FINISHED'}


class MOT_OT_BuildMap(Operator):
    bl_idname      = "mot_tweaker.build_map"
    bl_label       = "Rileva ossa"
    bl_description = "Riempie la mappatura riconoscendo i nomi delle ossa (Mixamo, BVH, UE, Rigify, Biped...)"

    def execute(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if arm is None:
            self.report({'ERROR'}, "Scegli prima un'armatura")
            return {'CANCELLED'}
        fill_roles(props, arm)
        n = sum(1 for it in props.roles if it.bone)
        self.report({'INFO'}, f"Riconosciute {n} ossa su {len(props.roles)}")
        return {'FINISHED'}


PRESET_FORMAT = "outbreak_retarget_mapping"   # stesso formato del Retarget: i file sono scambiabili


def resolve_bone(arm, name):
    """Nome esatto, altrimenti confronto normalizzato ('mixamorig1:Hips' trova 'mixamorig:Hips')."""
    if not name:
        return ""
    if arm is None or name in arm.data.bones:
        return name
    want = norm_name(name)
    for b in arm.data.bones:
        if norm_name(b.name) == want:
            return b.name
    return ""


class MOT_OT_SavePreset(Operator, ExportHelper):
    bl_idname      = "mot_tweaker.save_preset"
    bl_label       = "Salva mappatura"
    bl_description = "Salva la mappatura delle ossa in un file .json (stesso formato del Retarget)"
    filename_ext   = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        arm = _get_arm(context.scene.mot_tweaker)
        self.filepath = bpy.path.clean_name(arm.name if arm else "mappatura") + "_roles.json"
        return super().invoke(context, event)

    def execute(self, context):
        props = context.scene.mot_tweaker
        if not len(props.roles):
            self.report({'ERROR'}, "La mappatura e' vuota: premi prima 'Rileva ossa'")
            return {'CANCELLED'}
        arm = _get_arm(props)
        data = {
            "format": PRESET_FORMAT,
            "version": 2,
            "source_rig": arm.name if arm else "",
            "mapping": {it.node: it.bone for it in props.roles},
            "corrections": {},
        }
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except OSError as e:
            self.report({'ERROR'}, f"Impossibile salvare: {e}")
            return {'CANCELLED'}
        n = sum(1 for it in props.roles if it.bone)
        self.report({'INFO'}, f"Salvate {n} ossa in {os.path.basename(self.filepath)}")
        return {'FINISHED'}


class MOT_OT_LoadPreset(Operator, ImportHelper):
    bl_idname      = "mot_tweaker.load_preset"
    bl_label       = "Carica mappatura"
    bl_description = "Carica la mappatura delle ossa da un file .json (anche quelli salvati dal Retarget)"
    filename_ext   = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def execute(self, context):
        props = context.scene.mot_tweaker
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            self.report({'ERROR'}, f"File non leggibile: {e}")
            return {'CANCELLED'}
        mapping = data.get("mapping") if isinstance(data, dict) else None
        if not isinstance(data, dict) or data.get("format") != PRESET_FORMAT or not isinstance(mapping, dict):
            self.report({'ERROR'}, "Non e' un file di mappatura valido")
            return {'CANCELLED'}
        arm = _get_arm(props)
        props.roles.clear()
        found, lost = 0, []
        for node, label in ROLE_DEFS:
            it = props.roles.add()
            it.node, it.label = node, label
            want = mapping.get(node, "")
            if node == "Node2" and not want:
                want = mapping.get("Node3", "")      # i file del Retarget non hanno Node2: usa il bacino
            if not isinstance(want, str):
                want = ""
            got = resolve_bone(arm, want)
            it.bone = got
            if got:
                found += 1
            elif want:
                lost.append(f"{node}={want}")
        props.rig_mode = 'UNIVERSAL'
        msg = f"Caricate {found} ossa da {os.path.basename(self.filepath)}"
        if lost:
            msg += f". Non trovate nel rig: {', '.join(lost)}"
            self.report({'WARNING'}, msg)
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


def _segments(flags):
    """[(inizio, fine)] degli indici consecutivi a True."""
    out, s = [], None
    for i, f in enumerate(flags):
        if f and s is None:
            s = i
        elif not f and s is not None:
            out.append((s, i - 1))
            s = None
    if s is not None:
        out.append((s, len(flags) - 1))
    return out


def _plant_near(props, pos, i, up, floor, h_tol, h):
    """Il piede e' 'vicino al suolo' nel frame i se e' vicino al punto piu' basso dell'animazione, oppure
    al pavimento scelto, oppure al piede piu' basso dello stesso frame (con il bacino che ondeggia
    il piede d'appoggio non sta mai alla stessa quota assoluta)."""
    if h - floor <= h_tol:
        return True
    if props.floor_valid and h - props.floor_height <= h_tol:
        return True
    if len(pos) > 1:
        low = min(p[i].dot(up) for p in pos.values())
        return h - low <= h_tol
    return False


def plant_targets(props, legs, frames, sa, up, masks, fk):
    """Modalita' 'Incolla a terra': trova gli appoggi di ogni piede (vicino al suolo e quasi fermo,
    avanzamento di Node1 compreso) e in ognuno ancora posizione e orientamento del piede.
    Ritorna ({gamba: [(posizione, rotazione, intensita')]}, {gamba: numero appoggi})."""
    n = len(frames)
    L = sum((fk.rest[th].translation - fk.rest[kn].translation).length
            + (fk.rest[kn].translation - fk.rest[ft].translation).length for th, kn, ft in legs) / len(legs)
    unit = L / 81.0                                   # gamba Outbreak: coscia + stinco ~ 81
    h_tol = props.plant_height * unit
    v_tol = props.plant_speed * unit                  # unita' per frame
    blend = float(max(0, props.plant_blend))
    pos = {leg: [sa[i][leg[2]].translation.copy() for i in range(n)] for leg in legs}
    floor = min(p.dot(up) for leg in legs for p in pos[leg])
    targets, counts = {}, {}
    for leg in legs:
        ft = leg[2]
        P = pos[leg]
        speed = []
        for i in range(n):
            a, b = max(0, i - 1), min(n - 1, i + 1)
            if a == b or frames[b] == frames[a]:
                speed.append(0.0)
                continue
            dv = P[b] - P[a]
            dv = dv - up * dv.dot(up)
            speed.append(dv.length / (frames[b] - frames[a]))
        contact = [_plant_near(props, pos, i, up, floor, h_tol, P[i].dot(up)) and speed[i] <= v_tol
                   for i in range(n)]
        segs = _segments(contact)
        merged = []                                   # chiude i buchi di 1-2 frame dentro un appoggio
        for s, e in segs:
            if merged and frames[s] - frames[merged[-1][1]] <= 2:
                merged[-1] = (merged[-1][0], e)
            else:
                merged.append((s, e))
        segs = [(s, e) for s, e in merged if frames[e] - frames[s] >= 3]
        counts[leg] = len(segs)
        w = [0.0] * n
        anc = [None] * n
        for s, e in segs:
            k = min(range(s, e + 1), key=lambda i: speed[i])        # il momento piu' fermo dell'appoggio
            anchor = (P[k].copy(), rot3(sa[k][ft]))
            fs, fe = frames[s], frames[e]
            for i in range(n):
                f = frames[i]
                if fs <= f <= fe:
                    wi = 1.0
                elif blend > 0 and fs - blend < f < fs:
                    wi = _smoothstep((f - (fs - blend)) / blend)
                elif blend > 0 and fe < f < fe + blend:
                    wi = _smoothstep(((fe + blend) - f) / blend)
                else:
                    continue
                if wi > w[i]:
                    w[i], anc[i] = wi, anchor
        targets[leg] = [(anc[i][0], anc[i][1], props.foot_strength * masks[i] * w[i]) if anc[i] is not None
                        else (P[i], rot3(sa[i][ft]), 0.0) for i in range(n)]
    return targets, counts


class MOT_OT_LockFeet(Operator):
    bl_idname      = "mot_tweaker.lock_feet"
    bl_label       = "Blocca piedi"
    bl_description = ("Corregge le gambe (IK) perche' i piedi restino fermi: 'Segui percorso' compensa le tue "
                      "modifiche al bacino, 'Incolla a terra' ferma il piede in ogni appoggio. "
                      "Scrive keyframe su coscia, ginocchio e piede")
    bl_options     = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}
        action = arm.animation_data.action
        plant = props.plant_mode == 'PLANT'
        if not plant and BACKUP_KEY not in action:
            self.report({'INFO'}, "Nessuna modifica da compensare: muovi prima bacino o altezza "
                                  "(oppure usa 'Incolla a terra')")
            return {'CANCELLED'}
        bones = arm.data.bones

        legs, labels, chain, pelvis = _find_legs(props, arm)
        if not legs:
            self.report({'WARNING'}, "Servono coscia, ginocchio e piede (ossa consecutive) di almeno una gamba")
            return {'CANCELLED'}

        backup = json.loads(action[BACKUP_KEY]) if BACKUP_KEY in action else {}
        if not plant and not any(_bone_of(_split_key(k)[0]) in pelvis for k in backup):
            self.report({'INFO'}, "Il bacino non ha animazione da compensare")
            return {'CANCELLED'}

        loop_undone = _undo_loop(arm, action)    # il loop va rifatto dopo il blocco
        if FOOT_KEY in action:
            _unlock_feet(arm, action)             # si riparte dallo stato prima del blocco

        f0, f1 = _key_extent(action, arm)
        step = max(1, props.foot_step)
        frames = list(range(f0, f1 + 1, step))
        if frames[-1] != f1:
            frames.append(f1)
        masks = [_mask_w(props, f) for f in frames]

        fk = _FK(arm, action, chain)
        sa = [fk.poses(f) for f in frames]                 # animazione attuale
        sa_free = sa
        if plant and (getattr(props, "low_center", 0.0) != 0.0 or getattr(props, "node2_height_only", 0.0) != 0.0):
            # gli appoggi si cercano come nell'animazione senza l'abbassamento del baricentro: i piedi restano
            # a terra e il bacino scende verso di loro (le gambe si piegano con l'IK)
            saved_pl = _strip_low_center(props, arm, action, with_location=True)
            try:
                sa_free = [fk.poses(f) for f in frames]
            finally:
                _swap_back(arm, action, saved_pl)
        up, fwd = _char_axes_arm(props, arm)

        if plant:
            targets, counts = plant_targets(props, legs, frames, sa_free, up, masks, fk)
        else:
            saved = _swap_to_orig(arm, action, backup, pelvis)  # bacino originale, gambe modificate
            saved_lc = _strip_low_center(props, arm, action)   # senza la piegatura di "Altezza / Baricentro"
            try:
                sb = [fk.poses(f) for f in frames]
            finally:
                _swap_back(arm, action, saved_lc)
                _swap_back(arm, action, saved)
            targets = {leg: [(PB[leg[2]].translation.copy(), rot3(PB[leg[2]]), props.foot_strength * m)
                             for PB, m in zip(sb, masks)] for leg in legs}
            counts = None
        if props.floor_valid and (props.floor_clamp or props.floor_stick):
            # i piedi non finiscono sotto il pavimento; in "Incolla a terra" + "Appoggia" gli appoggi poggiano sul pavimento
            fl = props.floor_height
            fmax = _float_limit(props, arm)
            for leg in legs:
                fixed_t = []
                for T, R, s_ in targets[leg]:
                    if s_ > 1e-6:
                        h = T.dot(up)
                        if props.floor_stick and plant and (h - fl) <= fmax:
                            T = T + up * (fl - h)
                        elif h < fl:
                            T = T + up * (fl - h)
                    fixed_t.append((T, R, s_))
                targets[leg] = fixed_t
        if all(t[2] <= 1e-6 for leg in legs for t in targets[leg]):
            self.report({'WARNING'}, "Niente da bloccare: nessun appoggio trovato (prova ad alzare "
                                     "'Altezza appoggio' o 'Velocita' max') o intervallo vuoto")
            return {'CANCELLED'}

        # --- il bacino cede quanto serve perche' i piedi restino raggiungibili --------------------
        pelv_list = [n for n in chain if n in pelvis]
        vb = _role_bone(props, arm, "Node2")          # movimento verticale
        hb = _role_bone(props, arm, "Node1")          # movimento orizzontale
        if vb not in pelvis:
            vb = pelv_list[-1]
        if hb not in pelvis:
            hb = vb
        offsets = [Vector((0.0, 0.0, 0.0)) for _ in frames]
        if props.foot_yield:
            for idx, PA in enumerate(sa):
                items = []
                for th, kn, ft in legs:
                    T, _R, s_ = targets[(th, kn, ft)][idx]
                    if s_ <= 1e-6:
                        continue
                    H, K0, A0 = PA[th].translation, PA[kn].translation, PA[ft].translation
                    reach = ((K0 - H).length + (A0 - K0).length) * 0.999
                    items.append((H, A0.lerp(T, s_), reach))
                if items:
                    offsets[idx] = pelvis_yield(items)
        if props.floor_valid and props.floor_clamp:
            # il bacino non deve portare nessuna caviglia sotto il pavimento (piede in volo compreso)
            fl_ = props.floor_height
            for idx, (PA, d) in enumerate(zip(sa, offsets)):
                low = None
                for th, kn, ft in legs:
                    if targets[(th, kn, ft)][idx][2] > 1e-6:
                        continue                       # il piede ancorato e' gia' sul pavimento
                    h = (PA[ft].translation + d).dot(up)
                    low = h if low is None else min(low, h)
                if low is not None and low < fl_:
                    offsets[idx] = d + up * (fl_ - low)
        max_yield = max((d.length for d in offsets), default=0.0)
        n_yield = sum(1 for d in offsets if d.length > 1e-4)

        results = {}
        for leg in legs:
            th, kn, ft = leg
            par = bones[th].parent.name
            out = {th: [], kn: [], ft: []}
            for idx, (PA, d) in enumerate(zip(sa, offsets)):
                T, R, s_ = targets[leg][idx]
                sol = None
                if s_ > 1e-6:
                    sol = solve_leg(PA[th].translation + d, PA[kn].translation + d, PA[ft].translation + d,
                                    T, rot3(PA[th]), rot3(PA[kn]), rot3(PA[ft]), R, s_, fwd)
                if sol is None:
                    sol = (rot3(PA[th]), rot3(PA[kn]), rot3(PA[ft]))
                Rth, Rkn, Rft = sol
                out[th].append(fk.to_basis(th, rot3(PA[par]), Rth))
                out[kn].append(fk.to_basis(kn, Rth, Rkn))
                out[ft].append(fk.to_basis(ft, Rkn, Rft))
            results.update(out)

        snapshot = {}
        for bone, mats in results.items():
            mode = arm.pose.bones[bone].rotation_mode
            quat = mode == 'QUATERNION'
            prop = "rotation_quaternion" if quat else "rotation_euler"
            order = mode if mode in EULER_MODES else 'XYZ'
            n = 4 if quat else 3
            cols = [[] for _ in range(n)]
            prev = None
            for i, R in enumerate(mats):
                if quat:
                    q = R.to_quaternion()
                    if prev is not None and q.dot(prev) < 0:
                        q.negate()
                    prev = q
                    vals = [q.w, q.x, q.y, q.z]
                else:
                    comp = prev if prev is not None else fk.rotation(bone, frames[i]).to_euler(order)
                    e = R.to_euler(order, comp)
                    prev = e
                    vals = [e.x, e.y, e.z]
                for c in range(n):
                    cols[c].append(vals[c])
            for c in range(n):
                path = f'pose.bones["{bone}"].{prop}'
                fc = _ensure_fc(arm, action, path, c, bone)
                snapshot[f"{path}[{c}]"] = _dump_keys(fc)
                _write_dense(fc, frames, cols[c])

        # cedimento del bacino: verticale su vb (Node2), orizzontale su hb (Node1)
        if n_yield:
            vecs = {}
            if hb == vb:
                vecs[vb] = list(offsets)
            else:
                vecs[vb] = [up * d.dot(up) for d in offsets]
                vecs[hb] = [d - up * d.dot(up) for d in offsets]
            for bone, vl in vecs.items():
                pbn = arm.pose.bones[bone]
                base = f'pose.bones["{bone}"].location'
                par_n = fk.parent[bone]
                cols = [[], [], []]
                for idx, f in enumerate(frames):
                    if par_n:
                        C = sa[idx][par_n] @ fk.rest_inv[par_n] @ fk.rest[bone]
                    else:
                        C = fk.rest[bone]
                    dl = rot3(C).inverted() @ vl[idx]
                    for a in range(3):
                        cols[a].append(fk._v(base, a, f, pbn.location[a]) + dl[a])
                for a in range(3):
                    fc = _ensure_fc(arm, action, base, a, bone)
                    snapshot[f"{base}[{a}]"] = _dump_keys(fc)
                    _write_dense(fc, frames, cols[a])
        action[FOOT_KEY] = json.dumps(snapshot)
        _STATE["foot_wanted"] = True

        msg = f"Piedi bloccati: {len(legs)} gamba/e, {len(frames)} frame"
        if counts is not None:
            msg += " (appoggi: " + ", ".join(f"{labels[l]} {counts[l]}" for l in legs) + ")"
        if n_yield:
            msg += f". Il bacino ha ceduto in {n_yield} frame (max {max_yield:.1f}) su {vb}" + (
                f" e {hb}" if hb != vb else "")
        if loop_undone:
            msg += ". Il loop e' stato annullato: ricrealo"
        self.report({'WARNING'} if loop_undone else {'INFO'}, msg)
        return {'FINISHED'}


class MOT_OT_FloorFromFrame(Operator):
    bl_idname      = "mot_tweaker.floor_from_frame"
    bl_label       = "Leggi dal frame"
    bl_description = ("Imposta il pavimento sull'altezza della caviglia piu' bassa nel frame scelto "
                      "(scegli un frame in cui i piedi sono a terra)")
    use_current: BoolProperty(default=False, options={'SKIP_SAVE'})

    def execute(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}
        feet, chain, vb = _foot_chain(props, arm)
        if not feet:
            self.report({'WARNING'}, "Servono almeno uno dei due piedi (Node6 / Node9) nella mappatura")
            return {'CANCELLED'}
        f = context.scene.frame_current if getattr(self, "use_current", False) else props.floor_frame
        if getattr(self, "use_current", False):
            props.floor_frame = int(f)
        fk = _FK(arm, arm.animation_data.action, chain)
        P = fk.poses(f)
        up, _fwd = _char_axes_arm(props, arm)
        hs = {ft: P[ft].translation.dot(up) for ft in feet}
        props.floor_height = min(hs.values())
        props.floor_valid = True
        self.report({'INFO'}, f"Pavimento a {props.floor_height:.2f} (frame {int(f)}; " +
                    ", ".join(f"{ft} {h:.2f}" for ft, h in hs.items()) + ")")
        return {'FINISHED'}


def _apply_floor(props, arm, action):
    """Scrive il pavimento su Node2. Ritorna (esito, livello, messaggio)."""
    if not props.floor_valid:
        return False, 'WARNING', ("Imposta prima il pavimento: scegli un frame con i piedi a terra e premi "
                                  "'Leggi dal frame'")
    if not (props.floor_clamp or props.floor_stick):
        return False, 'INFO', "Attiva 'Non sotto il pavimento' e/o 'Appoggia'"
    feet, chain, vb = _foot_chain(props, arm)
    if not feet or vb is None:
        return False, 'WARNING', "Servono un piede mappato e un osso del bacino sopra le gambe"

    undone = []
    if _undo_loop(arm, action):
        undone.append("il loop")
    if _unlock_feet(arm, action):
        undone.append("il blocco piedi")
    _undo_floor(arm, action)             # si riparte sempre dall'animazione senza pavimento

    f0, f1 = _key_extent(action, arm)
    step = max(1, props.foot_step)
    frames = list(range(f0, f1 + 1, step))
    if frames[-1] != f1:
        frames.append(f1)
    fk = _FK(arm, action, chain)
    sa = [fk.poses(f) for f in frames]
    up, _fwd = _char_axes_arm(props, arm)
    fl = props.floor_height
    fmax = _float_limit(props, arm)

    raw, need = [], []
    for PA in sa:
        h = min(PA[ft].translation.dot(up) for ft in feet)
        nd = fl - h                                   # spostamento che porta la caviglia piu' bassa sul pavimento
        if props.floor_stick and (h - fl) <= fmax:
            c = nd                                    # appoggia: anche verso il basso
        else:
            c = max(0.0, nd)                          # solo verso l'alto
        raw.append(c)
        need.append(nd)
    smooth = _gauss(frames, raw, FLOOR_SMOOTH) if len(frames) > 2 else list(raw)
    # la levigatura non deve mai riportare la caviglia sotto il pavimento
    corr = [max(c, nd) * _mask_w(props, f) for f, c, nd in zip(frames, smooth, need)]
    n_fix = sum(1 for c in corr if abs(c) > 1e-4)
    if not n_fix:
        far = sum(1 for PA in sa if min(PA[ft].translation.dot(up) for ft in feet) - fl > fmax)
        if far:
            msg = (f"Niente da correggere: in {far} frame il piede piu' basso e' oltre 'Max galleggiamento' "
                   "dal pavimento (mettilo a 0 per nessun limite)")
        else:
            msg = "Niente da correggere: le caviglie sono gia' dove deve stare il pavimento"
        if undone:
            msg += f". Ho annullato {' e '.join(undone)}: ricrealo"
        return True, 'INFO', msg

    pbn = arm.pose.bones[vb]
    base = f'pose.bones["{vb}"].location'
    par_n = fk.parent[vb]
    cols = [[], [], []]
    for idx, f in enumerate(frames):
        C = (sa[idx][par_n] @ fk.rest_inv[par_n] @ fk.rest[vb]) if par_n else fk.rest[vb]
        dl = rot3(C).inverted() @ (up * corr[idx])
        for a in range(3):
            cols[a].append(fk._v(base, a, f, pbn.location[a]) + dl[a])
    snapshot = {}
    for a in range(3):
        fc = _ensure_fc(arm, action, base, a, vb)
        snapshot[f"{base}[{a}]"] = _dump_keys(fc)
        _write_dense(fc, frames, cols[a])
    action[FLOOR_KEY] = json.dumps(snapshot)

    msg = (f"Pavimento a {fl:.2f}: corretti {n_fix} frame su {len(frames)} su {vb} "
           f"(max su {max(corr):+.2f}, max giu' {min(corr):+.2f})")
    if undone:
        msg += f". Ho annullato {' e '.join(undone)}: ricrealo dopo il pavimento"
    return True, ('WARNING' if undone else 'INFO'), msg


class MOT_OT_ApplyFloor(Operator):
    bl_idname      = "mot_tweaker.apply_floor"
    bl_label       = "Applica pavimento"
    bl_description = ("Muove Node2 (altezza) frame per frame: la caviglia piu' bassa non scende sotto il pavimento "
                      "e, con 'Appoggia', il piede in appoggio lo tocca. Va fatto prima di 'Blocca piedi'")
    bl_options     = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}
        ok, level, msg = _apply_floor(props, arm, arm.animation_data.action)
        self.report({level}, msg)
        return {'FINISHED'} if ok else {'CANCELLED'}


class MOT_OT_UndoFloor(Operator):
    bl_idname      = "mot_tweaker.undo_floor"
    bl_label       = "Annulla pavimento"
    bl_description = "Rimette Node2 com'era prima di 'Applica pavimento' (annulla anche loop e blocco piedi fatti dopo)"
    bl_options     = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}
        action = arm.animation_data.action
        if FLOOR_KEY not in action:
            self.report({'INFO'}, "Nessun pavimento da annullare")
            return {'CANCELLED'}
        _undo_post(arm, action)
        self.report({'INFO'}, "Pavimento annullato (e con lui loop e blocco piedi, se c'erano)")
        return {'FINISHED'}


class MOT_OT_Diagnose(Operator):
    bl_idname      = "mot_tweaker.diagnose"
    bl_label       = "Diagnostica"
    bl_description = ("Spiega perche' 'Pulisci micro movimenti', 'Blocca piedi' o il pavimento potrebbero non "
                      "cambiare nulla: distanza tra i keyframe, appoggi trovati, soglie")

    def execute(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}
        action = arm.animation_data.action
        lines = []
        f0, f1 = _key_extent(action, arm)
        lines.append(f"Action '{getattr(action, 'name', '?')}': keyframe dal frame {f0} al {f1}")
        if action.frame_range[1] + 0.5 < f1 or action.frame_range[0] - 0.5 > f0:
            lines.append(f"ATTENZIONE: l'intervallo dell'action ({action.frame_range[0]:g}-{action.frame_range[1]:g}) "
                         "non copre tutti i keyframe")

        # --- levigatura
        gaps, nk = [], 0
        for node in ("Node4", "Node5", "Node6", "Node7", "Node8", "Node9"):
            b = _role_bone(props, arm, node)
            if not b:
                continue
            for fc in _action_fcurves(action, arm):
                if fc.data_path.startswith(f'pose.bones["{b}"].rotation') and len(fc.keyframe_points) > 1:
                    xs = [kp.co[0] for kp in fc.keyframe_points]
                    nk = max(nk, len(xs))
                    gaps += [xs[i + 1] - xs[i] for i in range(len(xs) - 1) if xs[i + 1] - xs[i] > 1e-6]
        if gaps:
            gaps.sort()
            med = gaps[len(gaps) // 2]
            sigma = max(SMOOTH_SIGMA, 1.2 * med)
            pts = int(2 * 2.5 * sigma / med) + 1
            lines.append(f"Gambe: {nk} keyframe per curva, uno ogni {med:.1f} frame; la levigatura usa "
                         f"+-{2.5 * sigma:.0f} frame (~{pts} punti)" +
                         ("" if props.leg_smooth > 0 else ". Lo slider 'Pulisci micro movimenti' e' a 0"))
        else:
            lines.append("Gambe: nessuna curva di rotazione trovata (controlla la mappatura delle ossa)")

        # --- backup
        if BACKUP_KEY in action:
            lines.append("Modifiche attive (backup presente)" +
                         (": ATTENZIONE, alcune curve hanno un numero di keyframe diverso dal backup e vengono "
                          "ignorate. Usa 'Accept Changes' per ripartire" if props.backup_stale else ""))
        else:
            lines.append("Nessuna modifica attiva: 'Segui percorso' non ha nulla da compensare")

        # --- appoggi e pavimento
        legs, labels, chain, pelvis = _find_legs(props, arm)
        if legs:
            step = max(1, props.foot_step)
            frames = list(range(f0, f1 + 1, step))
            if frames[-1] != f1:
                frames.append(f1)
            fk = _FK(arm, action, chain)
            sa = [fk.poses(f) for f in frames]
            up, _fwd = _char_axes_arm(props, arm)
            n = len(frames)
            L = sum((fk.rest[th].translation - fk.rest[kn].translation).length
                    + (fk.rest[kn].translation - fk.rest[ft].translation).length
                    for th, kn, ft in legs) / len(legs)
            unit = L / 81.0
            h_tol, v_tol = props.plant_height * unit, props.plant_speed * unit
            floor0 = min(sa[i][leg[2]].translation.dot(up) for leg in legs for i in range(n))
            _t, counts = plant_targets(props, legs, frames, sa, up, [1.0] * n, fk)
            for leg in legs:
                ft = leg[2]
                P = [sa[i][ft].translation for i in range(n)]
                spd = []
                for i in range(n):
                    a, b = max(0, i - 1), min(n - 1, i + 1)
                    d = P[b] - P[a]
                    d = d - up * d.dot(up)
                    spd.append(d.length / max(1e-9, frames[b] - frames[a]) if b != a else 0.0)
                pos_all = {l: [sa[i][l[2]].translation for i in range(n)] for l in legs}
                near = sum(1 for i in range(n) if _plant_near(props, pos_all, i, up, floor0, h_tol, P[i].dot(up)))
                slow = sum(1 for v in spd if v <= v_tol)
                both = sum(1 for i in range(n)
                           if _plant_near(props, pos_all, i, up, floor0, h_tol, P[i].dot(up)) and spd[i] <= v_tol)
                ms = sorted(spd)[n // 2]
                lines.append(f"Piede {labels[leg]}: vicino al suolo {near}/{n}, fermo {slow}/{n}, entrambi {both}/{n}; "
                             f"velocita' mediana {ms:.2f}/frame (soglie {v_tol:.2f} e {h_tol:.2f}); "
                             f"appoggi trovati: {counts[leg]}")
            if props.floor_valid:
                below = sum(1 for i in range(n) if min(sa[i][leg[2]].translation.dot(up) for leg in legs)
                            < props.floor_height - 1e-3)
                low = min(sa[i][leg[2]].translation.dot(up) for leg in legs for i in range(n))
                lines.append(f"Pavimento {props.floor_height:.2f}: caviglia piu' bassa {low:.2f}, "
                             f"sotto il pavimento in {below}/{n} frame")
            else:
                lines.append(f"Pavimento non impostato (caviglia piu' bassa dell'animazione: {floor0:.2f})")
        else:
            lines.append("Piedi: mancano coscia, ginocchio o piede nella mappatura")
        for ln in lines:
            print("[MOT Tweaker]", ln)
        self.report({'INFO'}, " | ".join(lines))
        return {'FINISHED'}


def _loop_check(props, action):
    A, B, N = props.loop_start, props.loop_end, props.loop_blend
    f_last = action.frame_range[1]
    if B <= A + 3:
        return "La fine del loop deve essere almeno 4 frame dopo l'inizio"
    if N > B - A:
        return f"Il raccordo ({N}) e' piu' lungo del loop ({B - A} frame)"
    if B > f_last + 1e-6:
        return f"La fine del loop ({B}) supera l'ultimo frame animato ({int(f_last)})"
    return None


class MOT_OT_SuggestLoopEnd(Operator):
    bl_idname      = "mot_tweaker.suggest_loop_end"
    bl_label       = "Suggerisci fine"
    bl_description = ("Cerca vicino alla fine indicata il frame con posa e velocita' piu' simili all'inizio "
                      "del loop e lo scrive in 'Fine loop' (l'inizio non cambia)")

    def execute(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}
        action = arm.animation_data.action
        A, B = props.loop_start, props.loop_end
        f_last = int(math.floor(action.frame_range[1]))
        W = max(5, int(round(0.15 * max(1, B - A))))
        lo, hi = max(A + 4, B - W), min(f_last, B + W)
        if hi < lo:
            self.report({'ERROR'}, "Intervallo non valido: controlla inizio e fine del loop")
            return {'CANCELLED'}
        scores = {c: loop_score(props, arm, action, A, c) for c in range(lo, hi + 1)}
        best = min(scores, key=scores.get)
        cur = scores.get(B)
        props.loop_end = best
        if cur is not None and best != B:
            self.report({'INFO'}, f"Fine suggerita: {best} (differenza di posa {scores[best]:.4f}, "
                                  f"al frame {B} era {cur:.4f})")
        else:
            self.report({'INFO'}, f"La fine {best} e' gia' la migliore tra {lo} e {hi}")
        return {'FINISHED'}


class MOT_OT_MakeLoop(Operator):
    bl_idname      = "mot_tweaker.make_loop"
    bl_label       = "Crea loop"
    bl_description = ("Raccorda la fine del loop con l'inizio (posa e velocita'), lascia intatta l'intro, "
                      "imposta loop e loop frame per l'exporter e la fine della scena")
    bl_options     = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}
        action = arm.animation_data.action
        err = _loop_check(props, action)
        if err:
            self.report({'ERROR'}, err)
            return {'CANCELLED'}
        _undo_loop(arm, action)             # se c'era gia' un loop lo rifaccio da capo
        A, B, N = props.loop_start, props.loop_end, props.loop_blend
        prev = {"capcom_loop": action.get("capcom_loop"), "capcom_loop_frame": action.get("capcom_loop_frame"),
                "frame_end": context.scene.frame_end}
        changed, snap = make_loop(props, arm, action, A, B, N)
        action["capcom_loop"] = 1
        action["capcom_loop_frame"] = int(A)
        context.scene.frame_end = int(B)
        action[LOOP_KEY] = json.dumps({"snap": snap, "prev": prev})
        self.report({'INFO'}, f"Loop {A} -> {B}: raccordate {changed} curve negli ultimi {N} frame. "
                              f"Loop frame {A} e fine scena {B} impostati per l'export")
        return {'FINISHED'}


class MOT_OT_UndoLoop(Operator):
    bl_idname      = "mot_tweaker.undo_loop"
    bl_label       = "Annulla loop"
    bl_description = "Rimette curve, loop frame e fine scena com'erano prima di 'Crea loop'"
    bl_options     = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}
        if not _undo_loop(arm, arm.animation_data.action):
            self.report({'INFO'}, "Nessun loop da annullare")
            return {'CANCELLED'}
        self.report({'INFO'}, "Loop annullato")
        return {'FINISHED'}


class MOT_OT_UnlockFeet(Operator):
    bl_idname      = "mot_tweaker.unlock_feet"
    bl_label       = "Sblocca piedi"
    bl_description = "Annulla il blocco piedi (le gambe tornano com'erano prima del blocco)"
    bl_options     = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        if not arm or not arm.animation_data or not arm.animation_data.action:
            self.report({'WARNING'}, "No action found")
            return {'CANCELLED'}
        action = arm.animation_data.action
        if FOOT_KEY not in action:
            self.report({'INFO'}, "Il blocco piedi non e' attivo")
            return {'CANCELLED'}
        _STATE["foot_wanted"] = False
        loop_undone = _undo_loop(arm, action)
        _unlock_feet(arm, action)
        self.report({'INFO'}, "Blocco piedi annullato" + (" (anche il loop: ricrealo)" if loop_undone else ""))
        return {'FINISHED'}


# ============================================================
# GIZMO: un quadrante per asse su ogni giuntura di sola rotazione
# ============================================================
_FACE_NODES = {"Node23", "Node24", "Node25", "Node26", "Node27"}
_ARM_NODES = {f"Node{i}" for i in range(12, 20)}
_LEG_NODES = {f"Node{i}" for i in range(4, 10)}
_AXIS_COL = ((0.95, 0.25, 0.25), (0.45, 0.85, 0.2), (0.3, 0.5, 0.95))


def _gizmo_keys():
    """[(slider, nodo, asse, peso)] degli slider che ruotano un solo osso: sono i quadranti."""
    out = []
    for key, ents in TWEAK_GROUPS.items():
        if len(ents) != 1:
            continue
        e = ents[0]
        if e["prop"] != "rotation_euler" or e["bone"] in _FACE_NODES:
            continue
        out.append((key, e["bone"], e["axis"], e["weight"]))
    return out


def _gizmo_group_of(node):
    if node in _ARM_NODES:
        return 'ARMS'
    if node in _LEG_NODES:
        return 'LEGS'
    return 'TORSO'


def _gizmo_specs(props, arm):
    """[(slider, centro mondo, asse mondo, raggio)] dei quadranti visibili ora.
    L'asse e' quello dello slider (assi dell'armatura in OB, assi del personaggio in universale),
    col segno del peso: aumentare lo slider ruota in senso antiorario attorno all'asse."""
    out = []
    uni = _universal(props)
    Mw = arm.matrix_world.to_3x3()
    if uni:
        ctx = _make_ctx(props, arm)
        axes = [Vector(ctx["F"].col[i]).normalized() for i in range(3)]
        unit = ctx["unit"]
    else:
        axes = [(Mw @ Vector(v)).normalized() for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
        unit = 1.0
    scale = sum(Mw.to_scale()) / 3.0
    for key, node, axis, weight in _gizmo_keys():
        if props.gizmo_filter != 'ALL' and _gizmo_group_of(node) != props.gizmo_filter:
            continue
        bone = _role_bone(props, arm, node)
        pb = arm.pose.bones.get(bone) if bone else None
        if pb is None or (uni and not _avail(props, key)):
            continue
        centre = arm.matrix_world @ pb.head
        base = (pb.length * scale if not uni else 6.0 * unit * scale)
        r = max(0.5 * scale, base * 0.5) * props.gizmo_size * (1.0 - 0.14 * axis)
        out.append((key, centre, axes[axis] * (1.0 if weight >= 0 else -1.0), r))
    return out


class MOT_GGT_Joints(GizmoGroup):
    bl_idname = "MOT_GGT_joints"
    bl_label = "MOT Tweaker - giunture"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'WINDOW'
    bl_options = {'3D'}

    @classmethod
    def poll(cls, context):
        props = context.scene.mot_tweaker
        if not props.show_gizmos:
            return False
        arm = _get_arm(props)
        return bool(arm and arm.animation_data and arm.animation_data.action)

    def setup(self, context):
        props = context.scene.mot_tweaker
        self.dials = {}
        for key, node, axis, weight in _gizmo_keys():
            g = self.gizmos.new("GIZMO_GT_dial_3d")
            g.target_set_prop("offset", props, key)
            g.color = _AXIS_COL[axis]
            g.alpha = 0.55
            g.color_highlight = (1.0, 1.0, 1.0)
            g.alpha_highlight = 0.9
            g.line_width = 2.0
            g.use_draw_modal = True
            self.dials[key] = g
        _STATE["gizmo_err"] = ""
        self._place(context)

    def _place(self, context):
        props = context.scene.mot_tweaker
        arm = _get_arm(props)
        for g in self.dials.values():
            g.hide = True
        _STATE["gizmos"] = 0
        if not arm:
            return
        try:
            specs = _gizmo_specs(props, arm)
        except Exception as e:                       # mai bloccare il disegno: l'errore va nel pannello
            _STATE["gizmo_err"] = f"{type(e).__name__}: {e}"
            print("[MOT Tweaker] gizmo:", _STATE["gizmo_err"])
            return
        for key, centre, axis, r in specs:
            g = self.dials.get(key)
            if g is None:
                continue
            z = axis.normalized()
            helper = Vector((1.0, 0.0, 0.0)) if abs(z.x) < 0.9 else Vector((0.0, 1.0, 0.0))
            x = helper.cross(z).normalized()
            y = z.cross(x)
            m = Matrix((x, y, z)).transposed().to_4x4()
            m.translation = centre
            g.matrix_basis = m
            g.scale_basis = r
            g.hide = False
            _STATE["gizmos"] += 1

    def refresh(self, context):
        self._place(context)

    def draw_prepare(self, context):
        self._place(context)


UI_SECTIONS = [
    ("show_scaling_panel", "Intensità Movimenti (Scaling)", [
        ("scale_arms", "Braccia"), ("scale_arm_l", "  Braccio SX"), ("scale_arm_r", "  Braccio DX"),
        ("scale_legs", "Gambe"), ("scale_leg_l", "  Gamba SX"), ("scale_leg_r", "  Gamba DX"),
        ("scale_torso", "Torso"),
        ("scale_hip", "Bacino"), ("scale_head", "Testa"), ("scale_face", "Faccia")]),
    ("show_face_panel", "Espressioni Facciali", [
        "eyebrows_rot_y", "eyebrows_curve", "eyes_closed", "jaw_open"]),
    ("show_main_panel", "Busto, Bacino e Posizione", [
        ("#", "Posizione & Baricentro:"), "low_center", "node2_height_only", "-",
        ("#", "Bacino & Busto:"), "hip_pitch", "twist_hip", "spine_flex", "hunch", "lean", "-",
        ("#", "Gambe Globale:"), "leg_stance", "legs_rot_z", "thighs_pitch", "step_height", "-",
        ("#", "Pulizia micro movimenti gambe:"), "leg_smooth", "leg_smooth_tol"]),
    ("show_left_upper", "SX - Upper Body (Braccio & Spalla)", [
        ("#", "Spalla SX (Node12):"), "shoulder_l_x", "shoulder_l_y", "shoulder_l_z", "-",
        ("#", "Braccio SX (Node13):"), "arm_l_x", "arm_l_y", "arm_l_z", "-",
        ("#", "Gomito SX (Node14):"), "elbow_l_flex", "-",
        ("#", "Polso SX (Node15):"), "wrist_l_x", "wrist_l_y", "wrist_l_z"]),
    ("show_left_lower", "SX - Lower Body (Gamba & Piede)", [
        ("#", "Coscia / Gamba SX (Node4):"), "thigh_l_x", "thigh_l_y", "thigh_l_z", "-",
        ("#", "Ginocchio SX (Node5):"), "knee_l_flex", "-",
        ("#", "Piede SX (Node6):"), "foot_pitch_l", "foot_y_l", "foot_z_l"]),
    ("show_right_upper", "DX - Upper Body (Braccio & Spalla)", [
        ("#", "Spalla DX (Node16):"), "shoulder_r_x", "shoulder_r_y", "shoulder_r_z", "-",
        ("#", "Braccio DX (Node17):"), "arm_r_x", "arm_r_y", "arm_r_z", "-",
        ("#", "Gomito DX (Node18):"), "elbow_r_flex", "-",
        ("#", "Polso DX (Node19):"), "wrist_r_x", "wrist_r_y", "wrist_r_z"]),
    ("show_right_lower", "DX - Lower Body (Gamba & Piede)", [
        ("#", "Coscia / Gamba DX (Node7):"), "thigh_r_x", "thigh_r_y", "thigh_r_z", "-",
        ("#", "Ginocchio DX (Node8):"), "knee_r_flex", "-",
        ("#", "Piede DX (Node9):"), "foot_pitch_r", "foot_y_r", "foot_z_r"]),
    ("show_global_arms", "Controlli Braccia Globale & Testa", [
        ("#", "Controlli Braccia Globale:"), "shoulder_width", "arm_spread", "arm_forward", "elbow_flex", "-",
        ("#", "Testa:"), "head_tilt", "head_turn"]),
]


def _avail(props, key):
    """In modalita' universale uno slider e' attivo solo se almeno un suo osso e' mappato."""
    if not _universal(props):
        return True
    have = {it.node for it in props.roles if it.bone}
    if key in SIDE_SCALE:
        nodes = SIDE_SCALE[key]
    elif key.startswith("scale_"):
        nodes = BODY_GROUPS.get(key[6:], [])
    elif key in ("leg_smooth", "leg_smooth_tol"):
        nodes = list(LEG_NODES)
    else:
        nodes = [e["bone"] for e in TWEAK_GROUPS.get(key, [])]
    return any(n in have for n in nodes)


def _prop(col, props, key, text=None):
    row = col.row(align=True)
    row.enabled = _avail(props, key)
    if text:
        row.prop(props, key, text=text, slider=True)
    else:
        row.prop(props, key, slider=True)


def _draw_items(col, props, items):
    for it in items:
        if it == "-":
            col.separator(factor=0.5)
        elif isinstance(it, tuple) and it[0] == "#":
            col.label(text=it[1])
        elif isinstance(it, tuple):
            _prop(col, props, it[0], it[1])
        else:
            _prop(col, props, it)


def _fold(layout, props, flag, title):
    box = layout.box()
    row = box.row()
    icon = 'TRIA_DOWN' if getattr(props, flag) else 'TRIA_RIGHT'
    row.prop(props, flag, text=title, icon=icon, icon_only=False, emboss=False)
    return box, getattr(props, flag)


class VIEW3D_PT_MOTTweaker(Panel):
    bl_label       = "MOT Tweaker"
    bl_idname      = "VIEW3D_PT_mot_tweaker"
    bl_space_type  = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category    = "MOT Tweaker"

    def draw(self, context):
        layout = self.layout
        props  = context.scene.mot_tweaker

        arm = _get_arm(props)
        has_action = arm and arm.animation_data and arm.animation_data.action
        action = arm.animation_data.action if has_action else None
        has_backup = bool(action) and BACKUP_KEY in action
        feet_locked = bool(action) and FOOT_KEY in action
        floored = bool(action) and FLOOR_KEY in action

        # 0. Rig
        box, opened = _fold(layout, props, "show_rig", "Rig e mappatura ossa")
        if opened:
            box.prop(props, "rig_mode", expand=True)
            box.prop(props, "arm_obj")
            if _universal(props):
                box.operator("mot_tweaker.build_map", icon='BONE_DATA')
                prow = box.row(align=True)
                prow.operator("mot_tweaker.load_preset", text="Carica .json", icon='FILEBROWSER')
                psub = prow.row(align=True)
                psub.enabled = len(props.roles) > 0
                psub.operator("mot_tweaker.save_preset", text="Salva .json", icon='FILE_TICK')
                if len(props.roles):
                    box.prop(props, "show_mapping", toggle=True)
                    if props.show_mapping:
                        col = box.column(align=True)
                        for it in props.roles:
                            row = col.row(align=True)
                            row.alert = not it.bone
                            row.label(text=f"{it.node}  {it.label}")
                            if arm:
                                row.prop_search(it, "bone", arm.data, "bones", text="")
                            else:
                                row.prop(it, "bone", text="")
                else:
                    box.label(text="Premi 'Rileva ossa' o assegnale a mano", icon='INFO')

        if not has_action:
            layout.label(text="Load a .mot animation first", icon='INFO')
            return

        if not _universal(props):
            layout.prop(props, "flip_h", toggle=True, icon='MOD_MIRROR')

        cur_speed = _current_speed(action)
        box, opened = _fold(layout, props, "show_speed",
                            "Velocita'" + (f" ({cur_speed:g}x)" if abs(cur_speed - 1.0) > 1e-9 else ""))
        if opened:
            col = box.column(align=True)
            for chunk in (SPEED_STEPS[:4], SPEED_STEPS[4:]):
                row = col.row(align=True)
                for f in chunk:
                    op = row.operator("mot_tweaker.set_speed", text=f"{f:g}x", depress=abs(cur_speed - f) < 1e-9)
                    op.factor = f
            box.label(text="0.5x = piu' lenta (dura il doppio), 2x = piu' veloce", icon='INFO')
            if FOOT_KEY in action or FLOOR_KEY in action or LOOP_KEY in action:
                box.label(text="Annulla Pavimento / Piedi / Loop per cambiare velocita'", icon='ERROR')

        box, opened = _fold(layout, props, "show_gizmo_panel",
                            "Gizmo" + (" (attivi)" if props.show_gizmos else ""))
        if opened:
            box.prop(props, "show_gizmos", toggle=True, icon='GIZMO')
            sub = box.column(align=True)
            sub.enabled = props.show_gizmos
            sub.prop(props, "gizmo_filter", text="")
            sub.prop(props, "gizmo_size", slider=True)
            if props.show_gizmos:
                if _STATE["gizmo_err"]:
                    box.label(text="Errore: " + _STATE["gizmo_err"][:60], icon='ERROR')
                else:
                    box.label(text=f"{_STATE['gizmos']} quadranti attivi (se 0: passa il mouse sulla viewport; "
                                   "controlla che 'Gizmo' sia acceso in alto)", icon='GIZMO')
            box.label(text="Rosso X, verde Y, blu Z: trascina l'anello", icon='INFO')

        # Intervallo
        box, opened = _fold(layout, props, "show_range",
                            "Intervallo" + (" (attivo)" if props.use_range else ""))
        if opened:
            box.prop(props, "use_range")
            col = box.column(align=True)
            col.enabled = props.use_range
            row = col.row(align=True)
            row.prop(props, "range_from")
            row.prop(props, "range_in")
            col.prop(props, "range_use_end")
            row = col.row(align=True)
            row.enabled = props.range_use_end
            row.alert = props.range_use_end and props.range_to <= props.range_from
            row.prop(props, "range_to")
            row.prop(props, "range_out")

        for flag, title, items in UI_SECTIONS:
            box, opened = _fold(layout, props, flag, title)
            if opened:
                _draw_items(box.column(align=True), props, items)

        # Pavimento
        box, opened = _fold(layout, props, "show_floor",
                            "Pavimento" + (" (applicato)" if floored else ""))
        if opened:
            col = box.column(align=True)
            row = col.row(align=True)
            row.prop(props, "floor_frame")
            op = row.operator("mot_tweaker.floor_from_frame", text="Leggi dal frame", icon='EYEDROPPER')
            op.use_current = False
            op = col.operator("mot_tweaker.floor_from_frame", text="Dal frame attuale", icon='TIME')
            op.use_current = True
            row = col.row(align=True)
            row.alert = not props.floor_valid
            row.prop(props, "floor_height")
            if not props.floor_valid:
                col.label(text="Pavimento non impostato", icon='ERROR')
            col.separator(factor=0.5)
            col.prop(props, "floor_auto")
            col.prop(props, "floor_clamp")
            col.prop(props, "floor_stick")
            sub = col.row()
            sub.enabled = props.floor_stick
            sub.prop(props, "floor_float_max")
            row = box.row(align=True)
            sub = row.row(align=True)
            sub.enabled = props.floor_valid
            sub.operator("mot_tweaker.apply_floor", icon='SORT_ASC')
            sub = row.row(align=True)
            sub.enabled = floored
            sub.operator("mot_tweaker.undo_floor", icon='LOOP_BACK')
            box.label(text="Ordine: slider -> Pavimento -> Blocca piedi (resta attivo) -> Loop", icon='INFO')

        # Blocco piedi
        box, opened = _fold(layout, props, "show_feet", "Blocco piedi (IK)")
        if opened:
            box.prop(props, "plant_mode", expand=True)
            col = box.column(align=True)
            if props.plant_mode == 'PLANT':
                col.prop(props, "plant_height")
                col.prop(props, "plant_speed")
                col.prop(props, "plant_blend")
                col.separator(factor=0.5)
            col.prop(props, "foot_strength", slider=True)
            col.prop(props, "foot_step")
            col.prop(props, "foot_yield")
            box.prop(props, "foot_keep")
            row = box.row(align=True)
            row.operator("mot_tweaker.lock_feet", icon='SNAP_ON')
            row2 = row.row(align=True)
            row2.enabled = feet_locked
            row2.operator("mot_tweaker.unlock_feet", icon='LOOP_BACK')
            if feet_locked:
                box.label(text="● Piedi bloccati" + (" (automatico: si rifa' muovendo gli slider)"
                                                      if props.foot_keep else " (muovendo uno slider si annulla)"),
                          icon='CHECKMARK')
            elif _STATE["foot_wanted"] and props.foot_keep:
                box.label(text="Piedi: ricalcolo del blocco in corso...", icon='TIME')

        # Loop
        looped = LOOP_KEY in action
        box, opened = _fold(layout, props, "show_loop", "Loop" + (" (creato)" if looped else ""))
        if opened:
            col = box.column(align=True)
            row = col.row(align=True)
            row.prop(props, "loop_start")
            row.prop(props, "loop_end")
            col.prop(props, "loop_blend")
            row = box.row(align=True)
            row.operator("mot_tweaker.suggest_loop_end", icon='VIEWZOOM')
            row.operator("mot_tweaker.make_loop", icon='FILE_REFRESH')
            row2 = box.row()
            row2.enabled = looped
            row2.operator("mot_tweaker.undo_loop", icon='LOOP_BACK')
            if "capcom_loop" in action:
                box.label(text=f"Export: loop={int(action['capcom_loop'])}, "
                               f"loop frame={action.get('capcom_loop_frame', 0)}, fine scena={context.scene.frame_end}")
            box.label(text="Crealo per ultimo: muovendo uno slider il loop si annulla", icon='INFO')

        layout.separator()

        if _STATE["error"]:
            layout.label(text="Errore negli slider: " + _STATE["error"][:70], icon='ERROR')
        elif _STATE["last"]:
            layout.label(text="Ultimo aggiornamento: " + _STATE["last"][:70], icon='INFO')
        if props.backup_stale:
            layout.label(text="Keyframe cambiati dopo il backup: curve ignorate", icon='ERROR')
        layout.operator("mot_tweaker.diagnose", icon='VIEWZOOM')

        row = layout.row(align=True)
        row.operator("mot_tweaker.reset",        text="Reset",          icon='LOOP_BACK')
        row.operator("mot_tweaker.clear_backup", text="Accept Changes", icon='CHECKMARK')

        if has_backup:
            layout.label(text="● Unsaved changes", icon='KEYTYPE_MOVING_HOLD_VEC')


classes = [
    MOT_OT_SetSpeed,
    MOTRoleItem,
    MOTTweakerProps,
    MOT_OT_TweakerReset,
    MOT_OT_TweakerClearBackup,
    MOT_OT_BuildMap,
    MOT_OT_SavePreset,
    MOT_OT_LoadPreset,
    MOT_OT_LockFeet,
    MOT_OT_UnlockFeet,
    MOT_GGT_Joints,
    MOT_OT_FloorFromFrame,
    MOT_OT_ApplyFloor,
    MOT_OT_UndoFloor,
    MOT_OT_Diagnose,
    MOT_OT_SuggestLoopEnd,
    MOT_OT_MakeLoop,
    MOT_OT_UndoLoop,
    VIEW3D_PT_MOTTweaker,
]

def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.mot_tweaker = PointerProperty(type=MOTTweakerProps)

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    del bpy.types.Scene.mot_tweaker

if __name__ == "__main__":
    try:
        unregister()
    except Exception:
        pass
    register()
