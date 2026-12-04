bl_info = {
    "name": "OB Face Expressions",
    "author": "CarlVercetti & Claude",
    "version": (1, 1, 0),
    "blender": (4, 1, 0),
    "location": "View3D > Sidebar > OB Face",
    "description": "Espressioni facciali per Resident Evil Outbreak: slider limitati ai valori del gioco, "
                   "preset con intensita', keyframe solo sui canali mossi, somma alle curve esistenti, "
                   "export del blocco face (.mot)",
    "category": "Animation",
}

import math
import struct

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import Operator, Panel, PropertyGroup
from bpy_extras.io_utils import ExportHelper

# ============================================================
# LOCATION FACCIALI (Node23-27) IN UNITA' DI GIOCO  - blocco condiviso v1
# Nel gioco la location di sopracciglia, palpebre e mandibola e' la posizione
# ASSOLUTA dell'osso rispetto al padre (Node22), in unita' di gioco: raw / 16,
# come tutte le altre location. In Blender si mostra come scarto dalla posa a
# riposo:  blender = raw/16 - riposo   ;   raw = round((blender + riposo) * 16)
# Le action con  action["face_units"] == "game"  usano questa regola. Le action
# senza etichetta sono quelle vecchie (raw / -256, palpebre raw / -512) e
# vengono ancora esportate con la regola vecchia: escono identiche a prima.
# ============================================================

FACE_LOC_NODES = (23, 24, 25, 26, 27)
FACE_LOC_DIV = 16.0
FACE_LEGACY_DIV = {23: -256.0, 24: -512.0, 25: -256.0, 26: -512.0, 27: -256.0}
FACE_REST_STD = {                 # offset dal padre (Node22) nello scheletro standard (t-pose.bvh)
    23: (3.0, 7.446762, 8.0),
    24: (3.054706, 6.600006, 7.983146),
    25: (-3.0, 7.446762, 8.0),
    26: (-3.0, 6.600006, 8.0),
    27: (0.0, 2.459518, 0.736459),
}
FACE_UNITS_KEY = "face_units"
FACE_UNITS_GAME = "game"


def is_face_loc(node_idx, prop):
    return node_idx in FACE_LOC_NODES and prop == "location"


def face_rest(arm, node_idx):
    """Posizione a riposo (X, Y, Z) di NodeN rispetto al padre, in unita' di gioco: letta dal rig,
    altrimenti (osso mancante o misure fuori scala) quella dello scheletro standard."""
    try:
        b = arm.data.bones.get(f"Node{node_idx}") if arm is not None and arm.type == 'ARMATURE' else None
        if b is not None and b.parent is not None:
            d = b.head_local - b.parent.head_local
            if 1.0 < d.length < 40.0:
                return (float(d.x), float(d.y), float(d.z))
    except Exception:
        pass
    return FACE_REST_STD[node_idx]


def action_face_game(action):
    """True se l'action usa le location facciali in unita' di gioco (formato nuovo)."""
    try:
        return action is not None and action.get(FACE_UNITS_KEY) == FACE_UNITS_GAME
    except Exception:
        return False


def mark_face_game(action):
    if action is not None:
        action[FACE_UNITS_KEY] = FACE_UNITS_GAME


# ============================================================
# LIMITI E MAPPATURA DEGLI SLIDER (dai blocchi face originali, vedi reob_espressioni_range.md)
# Tutto in unita' di gioco (location) e radianti (rotazioni).
# ============================================================

ROT_PRECISION = 2607.5945876

BROW_UP_RANGE = 0.80          # sopracciglia su/giu' (LY) attorno al neutro
BROW_LY_LIMITS = (6.25, 8.5)  # estremi visti nel gioco
BROW_TILT = 0.50              # RZ Node23 (Node25 speculare): + = interno giu' (arrabbiato)
BROW_TILT_LIMIT = 0.62
BROW_FROWN = 0.21             # RY Node23 (Node25 speculare)
BROW_FWD = 0.16               # RX Node23 e Node25
LID_WIDE = 8.0                # palpebre LY: sgranate / neutro (slider) / chiuse
LID_CLOSED = 5.25
LID_LIMITS = (5.2, 8.05)
JAW_OPEN = 0.40               # RX Node27 a slider 1 (il gioco arriva a 0.60 solo nelle urla)
JAW_SIDE = 0.06               # RY Node27
JAW_TWIST = 0.06              # RZ Node27

# slider -> (descrizione, minimo, canali toccati [(nodo, prop, indice)])
SLIDERS = {
    "jaw_open":   ("Apertura bocca",            0.0, [(27, "rotation_euler", 0)]),
    "jaw_side":   ("Bocca laterale",           -1.0, [(27, "rotation_euler", 1)]),
    "jaw_twist":  ("Bocca storta",             -1.0, [(27, "rotation_euler", 2)]),
    "brow_up":    ("Sopracciglia su / giu'",   -1.0, [(23, "location", 1), (25, "location", 1)]),
    "brow_tilt":  ("Arrabbiate / tristi",      -1.0, [(23, "rotation_euler", 2), (25, "rotation_euler", 2)]),
    "brow_frown": ("Aggrottate",                0.0, [(23, "rotation_euler", 1), (25, "rotation_euler", 1)]),
    "brow_fwd":   ("Corrugate (avanti)",        0.0, [(23, "rotation_euler", 0), (25, "rotation_euler", 0)]),
    "lid":        ("Palpebre (sgranate / chiuse)", -1.0, [(24, "location", 1), (26, "location", 1)]),
}
SLIDER_ORDER = ["jaw_open", "jaw_side", "jaw_twist", "brow_up", "brow_tilt", "brow_frown", "brow_fwd", "lid"]

# preset: valori degli slider a intensita' 1
PRESETS = {
    "angry":     ("Arrabbiato",  {"brow_tilt": 0.9, "brow_up": -0.5, "brow_frown": 0.6, "lid": 0.25, "jaw_open": 0.05}),
    "sad":       ("Triste",      {"brow_tilt": -0.8, "brow_up": 0.2, "lid": 0.35}),
    "surprised": ("Sorpreso",    {"brow_up": 1.0, "brow_tilt": -0.2, "lid": -0.8, "jaw_open": 0.6}),
    "scared":    ("Spaventato",  {"brow_up": 0.8, "brow_tilt": -0.6, "lid": -0.6, "jaw_open": 0.35}),
    "worried":   ("Preoccupato", {"brow_tilt": -0.5, "brow_up": 0.35, "lid": 0.1, "jaw_open": 0.05}),
    "pain":      ("Dolore",      {"brow_tilt": -0.7, "brow_up": -0.2, "brow_frown": 0.5, "lid": 0.7, "jaw_open": 0.35}),
    "scream":    ("Urlo",        {"brow_up": 0.5, "brow_tilt": 0.3, "lid": -0.3, "jaw_open": 1.0}),
    "suspicious": ("Sospettoso", {"brow_up": -0.3, "brow_tilt": 0.4, "lid": 0.45}),
    "happy":     ("Sereno",      {"brow_up": 0.3, "lid": 0.3, "jaw_open": 0.15}),
    "eyes_closed": ("Occhi chiusi", {"lid": 1.0}),
}
PRESET_ORDER = ["angry", "sad", "surprised", "scared", "worried", "pain", "scream", "suspicious", "happy",
                "eyes_closed"]

# estremi visti nel gioco per il controllo dei keyframe (unita' di gioco / radianti; Node25 e' speculare)
CHECK_LIMITS = {
    (23, "location", 1): BROW_LY_LIMITS, (25, "location", 1): BROW_LY_LIMITS,
    (24, "location", 1): LID_LIMITS, (26, "location", 1): LID_LIMITS,
    (23, "rotation_euler", 0): (-0.09, 0.18), (25, "rotation_euler", 0): (-0.09, 0.18),
    (23, "rotation_euler", 1): (-0.22, 0.11), (25, "rotation_euler", 1): (-0.11, 0.22),
    (23, "rotation_euler", 2): (-0.70, 0.70), (25, "rotation_euler", 2): (-0.70, 0.70),
    (27, "rotation_euler", 0): (-0.05, 0.62), (27, "rotation_euler", 1): (-0.29, 0.29),
    (27, "rotation_euler", 2): (-0.26, 0.26),
}

_SUPPRESS = [False]


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _get_armature(context):
    obj = context.active_object
    if obj and obj.type == 'ARMATURE':
        return obj
    for o in context.selected_objects:
        if o.type == 'ARMATURE':
            return o
    for name in ("Node0", "Node2"):
        o = bpy.data.objects.get(name)
        if o and o.type == 'ARMATURE':
            return o
    for o in bpy.data.objects:
        if o.type == 'ARMATURE':
            return o
    return None


def _action(arm):
    return arm.animation_data.action if (arm and arm.animation_data) else None


def _face_loc_fcurves(action):
    """fcurve delle location facciali (Node23-27) dell'action: [(fcurve, nodo, indice)]."""
    out = []
    if not action:
        return out
    for fc in action.fcurves:
        for n in FACE_LOC_NODES:
            if fc.data_path == f'pose.bones["Node{n}"].location':
                out.append((fc, n, fc.array_index))
    return out


def _needs_conversion(action):
    """L'action ha location facciali nel formato vecchio (senza etichetta)?"""
    return bool(action) and not action_face_game(action) and bool(_face_loc_fcurves(action))


# ============================================================
# SLIDER -> VALORI DEI CANALI
# ============================================================

def final_sliders(fx):
    """Valori finali degli slider: manuali + somma dei preset x intensita', limitati."""
    out = {}
    for key in SLIDER_ORDER:
        v = getattr(fx, key)
        for pk, (_n, vals) in PRESETS.items():
            w = getattr(fx, "p_" + pk)
            if w:
                v += vals.get(key, 0.0) * w
        out[key] = _clamp(v, SLIDERS[key][1], 1.0)
    return out


def lid_game_y(s, neutral):
    """Slider palpebre -1..1 -> LY in unita' di gioco (-1 sgranate, 0 neutro, 1 chiuse)."""
    if s >= 0:
        y = neutral + (LID_CLOSED - neutral) * s
    else:
        y = neutral + (LID_WIDE - neutral) * (-s)
    return _clamp(y, *LID_LIMITS)


def lid_slider(y, neutral):
    if y <= neutral:
        d = LID_CLOSED - neutral
        return _clamp((y - neutral) / d, 0.0, 1.0) if d else 0.0
    d = LID_WIDE - neutral
    return -_clamp((y - neutral) / d, 0.0, 1.0) if d else 0.0


def channel_values(fx, arm):
    """{(nodo, prop, indice): valore Blender} per tutti i canali gestiti, dai valori finali degli slider."""
    s = final_sliders(fx)
    r23, r24, r25, r26 = (face_rest(arm, n) for n in (23, 24, 25, 26))
    brow_y = _clamp(fx.brow_neutral + s["brow_up"] * BROW_UP_RANGE, *BROW_LY_LIMITS)
    lid_y = lid_game_y(s["lid"], fx.lid_neutral)
    tilt = _clamp(s["brow_tilt"] * BROW_TILT, -BROW_TILT_LIMIT, BROW_TILT_LIMIT)
    return {
        (27, "rotation_euler", 0): s["jaw_open"] * JAW_OPEN,
        (27, "rotation_euler", 1): s["jaw_side"] * JAW_SIDE,
        (27, "rotation_euler", 2): s["jaw_twist"] * JAW_TWIST,
        (23, "location", 1): brow_y - r23[1],
        (25, "location", 1): brow_y - r25[1],
        (23, "rotation_euler", 2): tilt,
        (25, "rotation_euler", 2): -tilt,
        (23, "rotation_euler", 1): -s["brow_frown"] * BROW_FROWN,
        (25, "rotation_euler", 1): s["brow_frown"] * BROW_FROWN,
        (23, "rotation_euler", 0): s["brow_fwd"] * BROW_FWD,
        (25, "rotation_euler", 0): s["brow_fwd"] * BROW_FWD,
        (24, "location", 1): lid_y - r24[1],
        (26, "location", 1): lid_y - r26[1],
    }


# ---------------------------------------------------------------- modalita' "Somma alle curve"

def channel_offsets(fx):
    """{canale: scarto da sommare alla curva} dai valori finali degli slider (slider 0 = nessuno scarto)."""
    s = final_sliders(fx)
    lid_d = lid_game_y(s["lid"], fx.lid_neutral) - lid_game_y(0.0, fx.lid_neutral)
    tilt = s["brow_tilt"] * BROW_TILT
    return {
        (27, "rotation_euler", 0): s["jaw_open"] * JAW_OPEN,
        (27, "rotation_euler", 1): s["jaw_side"] * JAW_SIDE,
        (27, "rotation_euler", 2): s["jaw_twist"] * JAW_TWIST,
        (23, "location", 1): s["brow_up"] * BROW_UP_RANGE,
        (25, "location", 1): s["brow_up"] * BROW_UP_RANGE,
        (23, "rotation_euler", 2): tilt,
        (25, "rotation_euler", 2): -tilt,
        (23, "rotation_euler", 1): -s["brow_frown"] * BROW_FROWN,
        (25, "rotation_euler", 1): s["brow_frown"] * BROW_FROWN,
        (23, "rotation_euler", 0): s["brow_fwd"] * BROW_FWD,
        (25, "rotation_euler", 0): s["brow_fwd"] * BROW_FWD,
        (24, "location", 1): lid_d,
        (26, "location", 1): lid_d,
    }


def clamp_channel(arm, chan, v):
    """Riporta il valore Blender di un canale nei valori usati dal gioco (CHECK_LIMITS).
    Le rotazioni sono confrontate in [-pi, pi] e poi rimesse nel loro 'giro' (2*pi) originale."""
    n, prop, idx = chan
    lo, hi = CHECK_LIMITS[chan]
    if prop == "location":
        r = face_rest(arm, n)[idx]
        return _clamp(v + r, lo, hi) - r
    w = math.atan2(math.sin(v), math.cos(v))
    return v - w + _clamp(w, lo, hi)


def base_value(fx, arm, chan, frame):
    """Valore della curva esistente al frame; senza curva: il viso neutro."""
    n, prop, idx = chan
    action = _action(arm)
    fc = action.fcurves.find(f'pose.bones["Node{n}"].{prop}', index=idx) if action else None
    if fc and len(fc.keyframe_points):
        return fc.evaluate(frame)
    if prop == "location":
        neutral = fx.brow_neutral if n in (23, 25) else fx.lid_neutral
        return neutral - face_rest(arm, n)[idx]
    return 0.0


def additive_values(fx, arm, frame):
    """{canale: curva al frame + scarto}, nei limiti del gioco."""
    return {ch: clamp_channel(arm, ch, base_value(fx, arm, ch, frame) + off)
            for ch, off in channel_offsets(fx).items()}


def has_offset(fx):
    return any(abs(v) > 1e-6 for v in channel_offsets(fx).values())


def _moved(fx):
    return set(x for x in fx.moved.split(",") if x)


def _add_moved(fx, keys):
    m = _moved(fx) | set(keys)
    fx.moved = ",".join(sorted(m))


def apply_pose(context):
    """Mostra subito sul rig il risultato degli slider (anteprima, senza keyframe)."""
    fx = context.scene.ob_face
    arm = _get_armature(context)
    if not arm:
        return
    pb = arm.pose.bones
    vals = additive_values(fx, arm, context.scene.frame_current) if fx.additive else channel_values(fx, arm)
    for (n, prop, idx), v in vals.items():
        b = pb.get(f"Node{n}")
        if b is None:
            continue
        if prop == "rotation_euler":
            b.rotation_mode = 'XYZ'
            b.rotation_euler[idx] = v
        else:
            b.location[idx] = v


def _on_slider(key):
    def upd(self, context):
        if _SUPPRESS[0]:
            return
        _add_moved(self, [key])
        apply_pose(context)
    return upd


def _on_preset(key):
    def upd(self, context):
        if _SUPPRESS[0]:
            return
        _add_moved(self, PRESETS[key][1].keys())
        apply_pose(context)
    return upd


def _on_additive(self, context):
    if not _SUPPRESS[0]:
        apply_pose(context)


@persistent
def _frame_preview(scene, depsgraph=None):
    """Modalita' somma: durante la riproduzione mostra curva + scarto anche negli altri frame."""
    fx = getattr(scene, "ob_face", None)
    if fx is None or not fx.additive or not fx.live_preview or not has_offset(fx):
        return
    arm = _get_armature(bpy.context)
    if not arm:
        return
    pb = arm.pose.bones
    for (n, prop, idx), v in additive_values(fx, arm, scene.frame_current).items():
        b = pb.get(f"Node{n}")
        if b is None:
            continue
        if prop == "rotation_euler":
            b.rotation_euler[idx] = v
        else:
            b.location[idx] = v


def _on_neutral(keys):
    def upd(self, context):
        if _SUPPRESS[0]:
            return
        _add_moved(self, keys)
        apply_pose(context)
    return upd


# ============================================================
# PROPRIETA'
# ============================================================

def _slider_prop(key):
    name, lo, _ch = SLIDERS[key]
    return FloatProperty(name=name, default=0.0, min=lo, max=1.0, soft_min=lo, soft_max=1.0, step=2,
                         precision=2, subtype='FACTOR', update=_on_slider(key))


def _preset_prop(key):
    return FloatProperty(name=PRESETS[key][0], default=0.0, min=0.0, max=1.0, step=2, precision=2,
                         subtype='FACTOR', update=_on_preset(key),
                         description="Intensita' del preset (si somma agli slider e agli altri preset)")


class OBFaceProps(PropertyGroup):
    moved: StringProperty(default="", options={'HIDDEN'})
    key_all: BoolProperty(
        name="Registra tutto il viso",
        description="Registra tutti i canali del viso, non solo quelli mossi",
        default=False)
    brow_neutral: FloatProperty(
        name="Neutro sopracciglia (Y)", default=7.5, min=BROW_LY_LIMITS[0], max=BROW_LY_LIMITS[1], precision=3,
        description="Altezza delle sopracciglia a slider 0, in unita' di gioco (tipico 7.5; alcuni personaggi 6.6-8.0)",
        update=_on_neutral(["brow_up"]))
    lid_neutral: FloatProperty(
        name="Neutro palpebre (Y)", default=7.0, min=6.0, max=7.6, precision=3,
        description="Altezza delle palpebre a slider 0 (occhi aperti normali), in unita' di gioco (tipico 7.0)",
        update=_on_neutral(["lid"]))
    additive: BoolProperty(
        name="Somma alle curve",
        description=("Slider e preset diventano uno scarto da sommare all'animazione esistente "
                     "(a slider 0 l'animazione resta com'e')"),
        default=False, update=_on_additive)
    live_preview: BoolProperty(
        name="Anteprima su tutti i frame",
        description="Mostra lo scarto anche mentre l'animazione scorre (solo anteprima, nessun keyframe)",
        default=True)
    add_use_range: BoolProperty(
        name="Solo un intervallo",
        description="Applica lo scarto solo tra i frame indicati, con entrata e uscita sfumate",
        default=False)
    add_start: IntProperty(name="Da", default=0)
    add_end: IntProperty(name="A", default=100)
    add_fade: IntProperty(name="Sfumatura", default=10, min=0,
                          description="Frame per entrare e uscire dall'espressione ai bordi dell'intervallo")
    blink_len: FloatProperty(name="Durata ammiccamento", default=10.0, min=4.0, max=30.0, precision=0,
                             description="Frame tra apertura e riapertura")

    jaw_open: _slider_prop("jaw_open")
    jaw_side: _slider_prop("jaw_side")
    jaw_twist: _slider_prop("jaw_twist")
    brow_up: _slider_prop("brow_up")
    brow_tilt: _slider_prop("brow_tilt")
    brow_frown: _slider_prop("brow_frown")
    brow_fwd: _slider_prop("brow_fwd")
    lid: _slider_prop("lid")

    p_angry: _preset_prop("angry")
    p_sad: _preset_prop("sad")
    p_surprised: _preset_prop("surprised")
    p_scared: _preset_prop("scared")
    p_worried: _preset_prop("worried")
    p_pain: _preset_prop("pain")
    p_scream: _preset_prop("scream")
    p_suspicious: _preset_prop("suspicious")
    p_happy: _preset_prop("happy")
    p_eyes_closed: _preset_prop("eyes_closed")


# ============================================================
# OPERATORI
# ============================================================

def _unwrap(v, ref):
    """Angolo v portato a +-pi dal valore di riferimento (per le rotazioni salvate 'avvolte' di 2*pi)."""
    if ref is None:
        return v
    return v + 2 * math.pi * round((ref - v) / (2 * math.pi))


def _insert_key(arm, n, prop, idx, value, frame):
    action = _action(arm)
    path = f'pose.bones["Node{n}"].{prop}'
    fc = action.fcurves.find(path, index=idx) if action else None
    if prop == "rotation_euler" and fc and len(fc.keyframe_points):
        value = _unwrap(value, fc.evaluate(frame))
    b = arm.pose.bones[f"Node{n}"]
    if prop == "rotation_euler":
        b.rotation_mode = 'XYZ'
        b.rotation_euler[idx] = value
    else:
        b.location[idx] = value
    b.keyframe_insert(data_path=prop, index=idx, frame=frame, group=b.name)


class OBFACE_OT_record(Operator):
    bl_idname = "obface.record"
    bl_label = "Registra keyframe"
    bl_description = ("Inserisce un keyframe al frame corrente sui canali del viso che hai mosso "
                      "(o su tutti, se 'Registra tutto il viso' e' attivo)")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        fx = context.scene.ob_face
        arm = _get_armature(context)
        if not arm:
            self.report({'ERROR'}, "Nessuna armatura in scena.")
            return {'CANCELLED'}
        action = _action(arm)
        if _needs_conversion(action):
            self.report({'ERROR'}, "L'animazione ha il viso nel formato vecchio: premi prima 'Converti'.")
            return {'CANCELLED'}
        keys = set(SLIDER_ORDER) if fx.key_all else _moved(fx)
        if not keys:
            self.report({'WARNING'}, "Non hai mosso nessuno slider: niente da registrare.")
            return {'CANCELLED'}
        chans = []
        for k in SLIDER_ORDER:
            if k in keys:
                chans += SLIDERS[k][2]
        frame = context.scene.frame_current
        vals = additive_values(fx, arm, frame) if fx.additive else channel_values(fx, arm)
        missing = set()
        if not arm.animation_data:
            arm.animation_data_create()
        n_keys = 0
        for n, prop, idx in chans:
            if f"Node{n}" not in arm.pose.bones:
                missing.add(f"Node{n}")
                continue
            _insert_key(arm, n, prop, idx, vals[(n, prop, idx)], frame)
            n_keys += 1
        mark_face_game(_action(arm))
        fx.moved = ""
        msg = f"Frame {frame}: {n_keys} keyframe ({', '.join(SLIDERS[k][0] for k in SLIDER_ORDER if k in keys)})"
        if missing:
            msg += " | ossa mancanti: " + ", ".join(sorted(missing))
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class OBFACE_OT_reset(Operator):
    bl_idname = "obface.reset"
    bl_label = "Azzera"
    bl_description = "Porta tutti gli slider e i preset a 0 (viso neutro) e lo mostra sul rig"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        fx = context.scene.ob_face
        _SUPPRESS[0] = True
        try:
            for k in SLIDER_ORDER:
                setattr(fx, k, 0.0)
            for k in PRESET_ORDER:
                setattr(fx, "p_" + k, 0.0)
        finally:
            _SUPPRESS[0] = False
        _add_moved(fx, SLIDER_ORDER)
        apply_pose(context)
        return {'FINISHED'}


def _pose_game(arm):
    """Valori attuali dei canali gestiti: location in unita' di gioco, rotazioni in radianti."""
    pb = arm.pose.bones
    out = {}
    for key, (_n, _lo, chans) in SLIDERS.items():
        for n, prop, idx in chans:
            b = pb.get(f"Node{n}")
            if b is None:
                continue
            if prop == "location":
                out[(n, prop, idx)] = b.location[idx] + face_rest(arm, n)[idx]
            else:
                a = b.rotation_euler[idx]
                out[(n, prop, idx)] = math.atan2(math.sin(a), math.cos(a))
    return out


class OBFACE_OT_read_pose(Operator):
    bl_idname = "obface.read_pose"
    bl_label = "Leggi dal frame"
    bl_description = ("Porta negli slider l'espressione del frame corrente (preset a 0). "
                      "I valori fuori dai limiti vengono riportati al massimo consentito")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        fx = context.scene.ob_face
        arm = _get_armature(context)
        if not arm:
            self.report({'ERROR'}, "Nessuna armatura in scena.")
            return {'CANCELLED'}
        if _needs_conversion(_action(arm)):
            self.report({'ERROR'}, "L'animazione ha il viso nel formato vecchio: premi prima 'Converti'.")
            return {'CANCELLED'}
        if fx.additive:
            self.report({'ERROR'}, "In modalita' 'Somma alle curve' gli slider sono uno scarto: disattivala per leggere il frame.")
            return {'CANCELLED'}
        g = _pose_game(arm)

        def avg(a, b, sign_b=1.0):
            vals = [x for x in (g.get(a), None if g.get(b) is None else sign_b * g[b]) if x is not None]
            return sum(vals) / len(vals) if vals else 0.0

        brow_y = avg((23, "location", 1), (25, "location", 1))
        lid_y = avg((24, "location", 1), (26, "location", 1))
        new = {
            "jaw_open": g.get((27, "rotation_euler", 0), 0.0) / JAW_OPEN,
            "jaw_side": g.get((27, "rotation_euler", 1), 0.0) / JAW_SIDE,
            "jaw_twist": g.get((27, "rotation_euler", 2), 0.0) / JAW_TWIST,
            "brow_up": (brow_y - fx.brow_neutral) / BROW_UP_RANGE if brow_y else 0.0,
            "brow_tilt": avg((23, "rotation_euler", 2), (25, "rotation_euler", 2), -1.0) / BROW_TILT,
            "brow_frown": -avg((23, "rotation_euler", 1), (25, "rotation_euler", 1), -1.0) / BROW_FROWN,
            "brow_fwd": avg((23, "rotation_euler", 0), (25, "rotation_euler", 0)) / BROW_FWD,
            "lid": lid_slider(lid_y, fx.lid_neutral) if lid_y else 0.0,
        }
        clipped = [SLIDERS[k][0] for k, v in new.items() if not (SLIDERS[k][1] - 1e-3 <= v <= 1.0 + 1e-3)]
        _SUPPRESS[0] = True
        try:
            for k, v in new.items():
                setattr(fx, k, _clamp(v, SLIDERS[k][1], 1.0))
            for k in PRESET_ORDER:
                setattr(fx, "p_" + k, 0.0)
        finally:
            _SUPPRESS[0] = False
        fx.moved = ""
        self.report({'INFO'}, "Espressione letta dal frame %d" % context.scene.frame_current)
        if clipped:
            self.report({'WARNING'}, "Fuori dai limiti degli slider (riportati al massimo): " + ", ".join(clipped))
        return {'FINISHED'}


class OBFACE_OT_neutral_from_pose(Operator):
    bl_idname = "obface.neutral_from_pose"
    bl_label = "Neutro dal frame"
    bl_description = ("Usa l'altezza attuale di sopracciglia e palpebre come neutro (slider a 0): "
                      "utile per i personaggi con il viso piu' alto o piu' basso del normale")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        fx = context.scene.ob_face
        arm = _get_armature(context)
        if not arm:
            self.report({'ERROR'}, "Nessuna armatura in scena.")
            return {'CANCELLED'}
        if _needs_conversion(_action(arm)):
            self.report({'ERROR'}, "L'animazione ha il viso nel formato vecchio: premi prima 'Converti'.")
            return {'CANCELLED'}
        g = _pose_game(arm)
        _SUPPRESS[0] = True
        try:
            if (23, "location", 1) in g:
                fx.brow_neutral = _clamp(g[(23, "location", 1)], BROW_LY_LIMITS[0], BROW_LY_LIMITS[1])
            if (24, "location", 1) in g:
                fx.lid_neutral = _clamp(g[(24, "location", 1)], 6.0, 7.6)
        finally:
            _SUPPRESS[0] = False
        self.report({'INFO'}, f"Neutro: sopracciglia {fx.brow_neutral:.3f}, palpebre {fx.lid_neutral:.3f}")
        return {'FINISHED'}


class OBFACE_OT_blink(Operator):
    bl_idname = "obface.blink"
    bl_label = "Ammiccamento"
    bl_description = ("Inserisce un ammiccamento che parte dal frame corrente: palpebre attuali -> "
                      "chiuse a meta' durata -> di nuovo come prima")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        fx = context.scene.ob_face
        arm = _get_armature(context)
        if not arm:
            self.report({'ERROR'}, "Nessuna armatura in scena.")
            return {'CANCELLED'}
        if _needs_conversion(_action(arm)):
            self.report({'ERROR'}, "L'animazione ha il viso nel formato vecchio: premi prima 'Converti'.")
            return {'CANCELLED'}
        if not arm.animation_data:
            arm.animation_data_create()
        f0 = context.scene.frame_current
        n = int(round(fx.blink_len))
        done = 0
        for node in (24, 26):
            b = arm.pose.bones.get(f"Node{node}")
            if b is None:
                continue
            rest = face_rest(arm, node)
            action = _action(arm)
            fc = action.fcurves.find(f'pose.bones["Node{node}"].location', index=1) if action else None
            start = fc.evaluate(f0) if (fc and len(fc.keyframe_points)) else b.location[1]
            end = fc.evaluate(f0 + n) if (fc and len(fc.keyframe_points)) else start
            for fr, v in ((f0, start), (f0 + n // 2, LID_CLOSED - rest[1]), (f0 + n, end)):
                _insert_key(arm, node, "location", 1, v, fr)
                done += 1
        mark_face_game(_action(arm))
        self.report({'INFO'}, f"Ammiccamento ai frame {f0}-{f0 + n} ({done} keyframe)")
        return {'FINISHED'}


def _range_weight(f, a, b, fade):
    """Peso dello scarto al frame f: 0 fuori da [a, b], 1 dentro, rampa morbida (smoothstep) sui bordi."""
    if f < a or f > b:
        return 0.0
    if fade <= 0:
        return 1.0
    t = min((f - a) / fade, (b - f) / fade, 1.0)
    return t * t * (3 - 2 * t)


class OBFACE_OT_apply_curves(Operator):
    bl_idname = "obface.apply_curves"
    bl_label = "Applica alle curve"
    bl_description = ("Somma lo scarto degli slider e dei preset a tutti i keyframe dei canali mossi "
                      "(o di tutto il viso), su tutta l'animazione o sull'intervallo scelto. "
                      "I movimenti originali restano; il risultato resta nei valori del gioco")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        fx = context.scene.ob_face
        arm = _get_armature(context)
        if not arm:
            self.report({'ERROR'}, "Nessuna armatura in scena.")
            return {'CANCELLED'}
        action = _action(arm)
        if not action:
            self.report({'ERROR'}, "Nessuna animazione sull'armatura.")
            return {'CANCELLED'}
        if _needs_conversion(action):
            self.report({'ERROR'}, "L'animazione ha il viso nel formato vecchio: premi prima 'Converti'.")
            return {'CANCELLED'}
        keys = set(SLIDER_ORDER) if fx.key_all else _moved(fx)
        offs = channel_offsets(fx)
        chans = [c for k in SLIDER_ORDER if k in keys for c in SLIDERS[k][2] if abs(offs[c]) > 1e-6]
        if not chans:
            self.report({'WARNING'}, "Nessuno scarto da applicare (slider e preset a 0 o non mossi).")
            return {'CANCELLED'}

        # intervallo: tutta l'animazione oppure [a, b] con sfumatura
        fr = action.frame_range
        if fx.add_use_range:
            a, b = min(fx.add_start, fx.add_end), max(fx.add_start, fx.add_end)
            fade = max(0, min(fx.add_fade, (b - a) // 2))
        else:
            a, b, fade = int(math.floor(fr[0])), int(math.ceil(fr[1])), 0

        n_keys = n_new = n_clip = 0
        missing = set()
        for ch in chans:
            n, prop, idx = ch
            if f"Node{n}" not in arm.pose.bones:
                missing.add(f"Node{n}")
                continue
            path = f'pose.bones["Node{n}"].{prop}'
            fc = action.fcurves.find(path, index=idx)
            if fc is None or not len(fc.keyframe_points):
                # canale senza curva: parte dal viso neutro, con chiavi agli estremi
                base = base_value(fx, arm, ch, a)
                fc = fc or action.fcurves.new(path, index=idx, action_group=f"Node{n}")
                for f in sorted({a, b}):
                    fc.keyframe_points.insert(f, base)
                    n_new += 1
            # chiavi ai bordi dell'intervallo e della sfumatura: l'espressione entra ed esce li'
            if fx.add_use_range:
                have = {int(round(kp.co[0])) for kp in fc.keyframe_points}
                for f in sorted({a, a + fade, b - fade, b}):
                    if f not in have:
                        fc.keyframe_points.insert(f, fc.evaluate(f), options={'FAST'})
                        n_new += 1
                if a - 1 not in have and a > fr[0]:
                    fc.keyframe_points.insert(a - 1, fc.evaluate(a - 1), options={'FAST'})
                    n_new += 1
                if b + 1 not in have and b < fr[1]:
                    fc.keyframe_points.insert(b + 1, fc.evaluate(b + 1), options={'FAST'})
                    n_new += 1
            for kp in fc.keyframe_points:
                w = _range_weight(kp.co[0], a, b, fade)
                if w <= 0.0:
                    continue
                old = kp.co[1]
                new = clamp_channel(arm, ch, old + offs[ch] * w)
                if abs(new - (old + offs[ch] * w)) > 1e-6:
                    n_clip += 1
                d = new - old
                kp.co[1] = new
                kp.handle_left[1] += d
                kp.handle_right[1] += d
                n_keys += 1
            fc.update()

        mark_face_game(action)
        _SUPPRESS[0] = True
        try:
            for k in SLIDER_ORDER:
                setattr(fx, k, 0.0)
            for k in PRESET_ORDER:
                setattr(fx, "p_" + k, 0.0)
        finally:
            _SUPPRESS[0] = False
        fx.moved = ""
        context.scene.frame_set(context.scene.frame_current)
        where = f"frame {a}-{b}" + (f", sfumatura {fade}" if fade else "") if fx.add_use_range else "tutta l'animazione"
        msg = f"Scarto applicato a {len(chans)} canali, {n_keys} keyframe ({where})"
        if n_new:
            msg += f", {n_new} chiavi aggiunte"
        if n_clip:
            msg += f", {n_clip} riportati nei limiti"
        if missing:
            msg += " | ossa mancanti: " + ", ".join(sorted(missing))
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class OBFACE_OT_convert(Operator):
    bl_idname = "obface.convert"
    bl_label = "Converti il viso in unita' di gioco"
    bl_description = ("Converte le location del viso (Node23-27) dell'animazione dal formato vecchio "
                      "(-256 / -512) alle unita' di gioco, cosi' in Blender si vede come in gioco. "
                      "L'export resta identico")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        arm = _get_armature(context)
        action = _action(arm)
        if not action:
            self.report({'ERROR'}, "Nessuna animazione sull'armatura.")
            return {'CANCELLED'}
        if action_face_game(action):
            self.report({'INFO'}, "L'animazione e' gia' in unita' di gioco.")
            return {'FINISHED'}
        n_fc = n_kp = 0
        for fc, n, idx in _face_loc_fcurves(action):
            rest = face_rest(arm, n)[idx]
            vals = [kp.co[1] for kp in fc.keyframe_points]
            # import vecchio dei blocchi float (tipo 01): valori gia' in unita' di gioco (es. 7.8)
            was_float = bool(vals) and max(abs(v) for v in vals) > 0.6
            k = 1.0 if was_float else FACE_LEGACY_DIV[n] / FACE_LOC_DIV
            for kp in fc.keyframe_points:
                old = kp.co[1]
                new = old * k - rest
                hl = (kp.handle_left[1] - old) * k + new
                hr = (kp.handle_right[1] - old) * k + new
                kp.co[1] = new
                kp.handle_left[1] = hl
                kp.handle_right[1] = hr
                n_kp += 1
            fc.update()
            n_fc += 1
        mark_face_game(action)
        context.view_layer.update()
        self.report({'INFO'}, f"Convertite {n_fc} curve ({n_kp} keyframe): ora il viso e' in unita' di gioco.")
        return {'FINISHED'}


class OBFACE_OT_check(Operator):
    bl_idname = "obface.check"
    bl_label = "Controlla limiti"
    bl_description = "Cerca nell'animazione i keyframe del viso fuori dai valori usati nel gioco"

    def execute(self, context):
        arm = _get_armature(context)
        action = _action(arm)
        if not action:
            self.report({'ERROR'}, "Nessuna animazione sull'armatura.")
            return {'CANCELLED'}
        if _needs_conversion(action):
            self.report({'ERROR'}, "L'animazione ha il viso nel formato vecchio: premi prima 'Converti'.")
            return {'CANCELLED'}
        bad = []
        for (n, prop, idx), (lo, hi) in CHECK_LIMITS.items():
            fc = action.fcurves.find(f'pose.bones["Node{n}"].{prop}', index=idx)
            if not fc:
                continue
            for kp in fc.keyframe_points:
                v = kp.co[1]
                if prop == "location":
                    v += face_rest(arm, n)[idx]
                else:
                    v = math.atan2(math.sin(v), math.cos(v))
                if not (lo - 1e-4 <= v <= hi + 1e-4):
                    bad.append(f"Node{n} {prop[:3]}{'XYZ'[idx]} f{int(kp.co[0])}={v:.3f}")
        if bad:
            self.report({'WARNING'}, f"{len(bad)} keyframe fuori limiti: " + "; ".join(bad[:8])
                        + (" ..." if len(bad) > 8 else ""))
        else:
            self.report({'INFO'}, "Tutti i keyframe del viso sono nei valori del gioco.")
        return {'FINISHED'}


# ---------------------------------------------------------------- export blocco face (.mot)

TRACK_DEFS = [(0x001, "scale", 0), (0x002, "scale", 1), (0x004, "scale", 2),
              (0x008, "rotation_euler", 0), (0x010, "rotation_euler", 1), (0x020, "rotation_euler", 2),
              (0x040, "location", 0), (0x080, "location", 1), (0x100, "location", 2)]


def _i16(v):
    return max(-32768, min(32767, int(round(v))))


def build_face_block(arm, action, frame_start, frame_end, loop, loop_frame):
    """Blocco face (0x06, Node22-27, chiavi int16 0x12) dalle fcurve. Ritorna (byte, n_tracce)."""
    game = action_face_game(action)
    body = bytearray()
    n_tracks = 0
    for n in range(22, 28):
        tracks = bytearray()
        flags = cnt = 0
        for tid, prop, idx in TRACK_DEFS:
            fc = action.fcurves.find(f'pose.bones["Node{n}"].{prop}', index=idx)
            if not fc:
                continue
            kps = [kp for kp in fc.keyframe_points if frame_start <= kp.co[0] <= frame_end]
            if not kps:
                continue
            if is_face_loc(n, prop):
                if game:
                    rest = face_rest(arm, n)[idx]
                    to_raw = lambda v, r=rest: (v + r) * FACE_LOC_DIV
                    div = FACE_LOC_DIV
                else:
                    div = FACE_LEGACY_DIV[n]
                    to_raw = lambda v, d=div: v * d
            elif prop == "rotation_euler":
                div = ROT_PRECISION
                to_raw = lambda v: v * ROT_PRECISION
            else:
                div = 16.0
                to_raw = lambda v: v * 16.0
            keys = bytearray()
            for kp in kps:
                dxl = kp.co[0] - kp.handle_left[0]
                dxr = kp.handle_right[0] - kp.co[0]
                c0 = (kp.co[1] - kp.handle_left[1]) * div / dxl if dxl else 0.0
                c1 = (kp.handle_right[1] - kp.co[1]) * div / dxr if dxr else 0.0
                keys += struct.pack("<hhhh", _i16(to_raw(kp.co[1])), _i16(kp.co[0]), _i16(c0), _i16(c1))
            tracks += struct.pack("<III", 0x80000000 | (0x12 << 16) | tid, len(kps), 12 + len(keys)) + keys
            flags |= tid
            cnt += 1
        if cnt:
            body += struct.pack("<III", 0x80000000 | flags, cnt, 12 + len(tracks)) + tracks
            n_tracks += cnt
        else:
            body += struct.pack("<III", 0x80000000, 0, 12)
    header = struct.pack("<IIIIf", 0x80000002, 0x06, 20 + len(body), 1 if loop else 0, float(loop_frame) if loop else 0.0)
    return header + bytes(body), n_tracks


class OBFACE_OT_export_face(Operator, ExportHelper):
    bl_idname = "obface.export_face"
    bl_label = "Esporta blocco face (.mot)"
    bl_description = ("Scrive un .mot con il solo blocco face (Node22-27) dell'animazione in scena. "
                      "In BIN Studio: 'Replace da .mot' sostituisce solo il face, il resto resta")
    filename_ext = ".mot"
    filter_glob: StringProperty(default="*.mot", options={'HIDDEN'})

    def execute(self, context):
        arm = _get_armature(context)
        action = _action(arm)
        if not action:
            self.report({'ERROR'}, "Nessuna animazione sull'armatura.")
            return {'CANCELLED'}
        sc = context.scene
        loop = bool(action.get("capcom_loop", False))
        loop_frame = int(action.get("capcom_loop_frame", 0))
        data, n_tracks = build_face_block(arm, action, sc.frame_start, sc.frame_end, loop, loop_frame)
        if not n_tracks:
            self.report({'ERROR'}, "Nessuna traccia del viso (Node22-27) nell'animazione.")
            return {'CANCELLED'}
        try:
            with open(self.filepath, "wb") as f:
                f.write(data)
        except OSError as e:
            self.report({'ERROR'}, f"Salvataggio fallito: {e}")
            return {'CANCELLED'}
        mode = "unita' di gioco" if action_face_game(action) else "formato vecchio"
        self.report({'INFO'}, f"Blocco face: {n_tracks} tracce, {len(data)} byte ({mode}) -> {self.filepath}")
        return {'FINISHED'}


# ============================================================
# PANNELLO
# ============================================================

class _OBFacePanel:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "OB Face"


class OBFACE_PT_main(_OBFacePanel, Panel):
    bl_label = "OB Face Expressions"
    bl_idname = "OBFACE_PT_main"

    def draw(self, context):
        fx = context.scene.ob_face
        layout = self.layout
        arm = _get_armature(context)
        if not arm:
            layout.label(text="Nessuna armatura in scena", icon='ERROR')
            return
        layout.label(text=f"Rig: {arm.name}", icon='ARMATURE_DATA')
        action = _action(arm)
        if _needs_conversion(action):
            box = layout.box()
            box.label(text="Viso nel formato vecchio (-256/-512)", icon='ERROR')
            box.label(text="In Blender non si vede come in gioco.")
            box.operator("obface.convert", icon='FILE_REFRESH')
        elif action:
            layout.label(text="Viso in unita' di gioco" if action_face_game(action) else "Nessun keyframe del viso",
                         icon='CHECKMARK' if action_face_game(action) else 'INFO')
        moved = _moved(fx)
        layout.prop(fx, "additive", toggle=True, icon='ADD')
        if fx.additive:
            box = layout.box()
            box.label(text="Slider e preset = scarto sulla curva", icon='INFO')
            box.prop(fx, "live_preview")
            box.prop(fx, "add_use_range")
            if fx.add_use_range:
                r = box.row(align=True)
                r.prop(fx, "add_start")
                r.prop(fx, "add_end")
                box.prop(fx, "add_fade")
            r = box.row()
            r.scale_y = 1.3
            r.operator("obface.apply_curves", icon='GRAPH')
        row = layout.row(align=True)
        row.scale_y = 1.4
        row.operator("obface.record", icon='KEY_HLT',
                     text="Registra keyframe" + (f" ({len(moved)})" if moved and not fx.key_all else ""))
        layout.prop(fx, "key_all")
        row = layout.row(align=True)
        row.operator("obface.read_pose", icon='EYEDROPPER')
        row.operator("obface.reset", icon='LOOP_BACK')


class OBFACE_PT_sliders(_OBFacePanel, Panel):
    bl_label = "Slider"
    bl_idname = "OBFACE_PT_sliders"
    bl_parent_id = "OBFACE_PT_main"

    def draw(self, context):
        fx = context.scene.ob_face
        moved = _moved(fx)
        for title, keys in (("Bocca", ["jaw_open", "jaw_side", "jaw_twist"]),
                            ("Sopracciglia", ["brow_up", "brow_tilt", "brow_frown", "brow_fwd"]),
                            ("Palpebre", ["lid"])):
            box = self.layout.box()
            box.label(text=title)
            col = box.column(align=True)
            for k in keys:
                row = col.row(align=True)
                row.prop(fx, k)
                row.label(text="", icon='KEYFRAME' if k in moved else 'BLANK1')
        row = self.layout.row(align=True)
        row.prop(fx, "blink_len", text="Frame")
        row.operator("obface.blink", icon='HIDE_ON')


class OBFACE_PT_presets(_OBFacePanel, Panel):
    bl_label = "Preset (intensita')"
    bl_idname = "OBFACE_PT_presets"
    bl_parent_id = "OBFACE_PT_main"

    def draw(self, context):
        fx = context.scene.ob_face
        col = self.layout.column(align=True)
        for k in PRESET_ORDER:
            col.prop(fx, "p_" + k)
        self.layout.label(text="I preset si sommano agli slider; il totale resta nei limiti.", icon='INFO')


class OBFACE_PT_values(_OBFacePanel, Panel):
    bl_label = "Valori finali"
    bl_idname = "OBFACE_PT_values"
    bl_parent_id = "OBFACE_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        fx = context.scene.ob_face
        arm = _get_armature(context)
        if not arm:
            return
        s = final_sliders(fx)
        v = channel_values(fx, arm)
        col = self.layout.column(align=True)
        col.label(text=f"Bocca RX {v[(27, 'rotation_euler', 0)]:+.3f}  RY {v[(27, 'rotation_euler', 1)]:+.3f}  "
                       f"RZ {v[(27, 'rotation_euler', 2)]:+.3f}")
        col.label(text=f"Sopracciglia Y {v[(23, 'location', 1)] + face_rest(arm, 23)[1]:.3f} (gioco)  "
                       f"RZ {v[(23, 'rotation_euler', 2)]:+.3f}")
        col.label(text=f"Palpebre Y {v[(24, 'location', 1)] + face_rest(arm, 24)[1]:.3f} (gioco)  "
                       f"slider {s['lid']:+.2f}")
        col.separator()
        col.prop(fx, "brow_neutral")
        col.prop(fx, "lid_neutral")
        col.operator("obface.neutral_from_pose", icon='EYEDROPPER')


class OBFACE_PT_tools(_OBFacePanel, Panel):
    bl_label = "Controllo ed export"
    bl_idname = "OBFACE_PT_tools"
    bl_parent_id = "OBFACE_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        col = self.layout.column(align=True)
        col.operator("obface.check", icon='VIEWZOOM')
        col.operator("obface.export_face", icon='EXPORT')
        col.operator("obface.convert", icon='FILE_REFRESH')


classes = [OBFaceProps, OBFACE_OT_record, OBFACE_OT_reset, OBFACE_OT_read_pose, OBFACE_OT_neutral_from_pose,
           OBFACE_OT_blink, OBFACE_OT_apply_curves, OBFACE_OT_convert, OBFACE_OT_check, OBFACE_OT_export_face,
           OBFACE_PT_main, OBFACE_PT_sliders, OBFACE_PT_presets, OBFACE_PT_values, OBFACE_PT_tools]


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.ob_face = PointerProperty(type=OBFaceProps)
    if _frame_preview not in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.append(_frame_preview)


def unregister():
    if _frame_preview in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(_frame_preview)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    del bpy.types.Scene.ob_face


if __name__ == "__main__":
    register()
