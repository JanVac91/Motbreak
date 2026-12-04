bl_info = {
    "name": "Walk Root Motion",
    "author": "CarlVercetti & Claude",
    "version": (1, 1, 0),
    "blender": (3, 0, 0),
    "location": "View3D > Sidebar > Walk Root",
    "description": "Anima Node1 (avanzamento) e Node2 (alzarsi/abbassarsi del bacino) dalle gambe di una "
                   "camminata RE Outbreak che non ha keyframe di movimento",
    "category": "Animation",
}

"""
Walk Root Motion
================
Per le camminate che muovono le gambe ma non hanno avanzamento (Node1.LOC_Z) ne' l'alzarsi e
abbassarsi del bacino (Node2.LOC_Y).

Lavora sull'action del rig in scena (importata con il Capcom Mot importer):
  1. "Leggi animazione" campiona gambe e bacino (Node2..Node8) e salva le curve originali di
     Node1.LOC_Z e Node2.LOC_Y (per "Ripristina").
  2. Node1.LOC_Z:
       - Auto: velocita' ricavata dal piede d'appoggio (il piede piu' basso arretra rispetto al
         bacino: Node1 avanza della stessa quantita', cosi' il piede resta fermo a terra),
         moltiplicata per "Moltiplicatore".
       - Manuale: velocita' scelta a mano (unita'/frame).
       "Aderenza al passo": 0 = velocita' costante (lineare, come walkFemale.bin),
       1 = segue l'appoggio frame per frame (leggera pulsazione sul ritmo dei passi).
  3. Node2.LOC_Y: il bacino si alza e si abbassa in modo che il piede piu' basso tocchi sempre
     terra (caviglia a quota 13.028, come in mot_generator). Intensita', ampiezza, offset e
     ammorbidimento regolabili.
Le chiavi vengono scritte come le scrive l'importer (Bezier, maniglie a +-1 frame), quindi si
esporta con l'exporter .mot di sempre.

Convenzioni (da outbreak_walk_gen.py / mot_generator.py): Y verso l'alto, il personaggio guarda +Z,
rotazioni Euler XYZ, posizioni in unita' del file (nei modelli HD Node2.LOC_Y in Blender e'
spostato di head.y di Node2, come fa l'importer: qui viene gestito in automatico).
"""

import math

import numpy as np

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import Operator, Panel, PropertyGroup


# ============================================================================
# CINEMATICA DELLE GAMBE (identica a mot_generator.py)
# ============================================================================

ANKLE_GROUND_Y = 13.028                                 # quota della caviglia da terra, piede piatto
LEGS = {"L": (4, 5, np.array([7.814, -16.0, 0.0])),     # (anca, ginocchio, offset anca da Node3)
        "R": (7, 8, np.array([-7.814, -16.0, 0.0]))}
THIGH_OFF = np.array([0.0, -41.087, 1.0])               # ginocchio rispetto all'anca
SHANK_OFF = np.array([0.0, -39.885, -2.0])              # caviglia rispetto al ginocchio
LEG_CHANNELS = [(4, "ROT_X"), (5, "ROT_X"), (7, "ROT_X"), (8, "ROT_X")]
NODE2_Y_FALLBACK = 106.45166                            # altezza media del bacino in walkFemale.bin

CHANNELS = {"ROT_X": ("rotation_euler", 0), "ROT_Y": ("rotation_euler", 1), "ROT_Z": ("rotation_euler", 2),
            "LOC_X": ("location", 0), "LOC_Y": ("location", 1), "LOC_Z": ("location", 2)}
READ_CHANNELS = ([(n, c) for n in (3, 4, 5, 7, 8) for c in ("ROT_X", "ROT_Y", "ROT_Z")]
                 + [(2, "LOC_Y"), (2, "LOC_Z"), (1, "LOC_Z")])
STANCE_TOL = 2.5                                        # unita': piede considerato appoggiato


def _rot_xyz(ax, ay, az):
    """Matrici Euler XYZ (Rz*Ry*Rx), una per frame: (N, 3, 3)."""
    ca, sa, cb, sb, cc, sc = np.cos(ax), np.sin(ax), np.cos(ay), np.sin(ay), np.cos(az), np.sin(az)
    R = np.empty((len(ax), 3, 3))
    R[:, 0, 0] = cc * cb
    R[:, 0, 1] = cc * sb * sa - sc * ca
    R[:, 0, 2] = cc * sb * ca + sc * sa
    R[:, 1, 0] = sc * cb
    R[:, 1, 1] = sc * sb * sa + cc * ca
    R[:, 1, 2] = sc * sb * ca - cc * sa
    R[:, 2, 0] = -sb
    R[:, 2, 1] = cb * sa
    R[:, 2, 2] = cb * ca
    return R


def leg_points(V, n):
    """Caviglia sinistra e destra rispetto all'origine di Node2, per ogni frame: {"L": (n,3), "R": (n,3)}."""
    zero = np.zeros(n)

    def rot(node):
        return _rot_xyz(V.get((node, "ROT_X"), zero), V.get((node, "ROT_Y"), zero), V.get((node, "ROT_Z"), zero))

    R3 = rot(3)
    out = {}
    for side, (hip, knee, off) in LEGS.items():
        p = np.einsum("nij,j->ni", rot(knee), SHANK_OFF)
        p = THIGH_OFF[None, :] + p
        p = np.einsum("nij,nj->ni", rot(hip), p)
        p = off[None, :] + p
        out[side] = np.einsum("nij,nj->ni", R3, p)
    return out


# ============================================================================
# CALCOLO (puro numpy, senza Blender)
# ============================================================================

def smooth(v, sigma, periodic):
    """Media gaussiana di sigma frame. periodic: il segnale si ripete (bordo a giro), altrimenti bordo fermo."""
    if sigma <= 0.05 or len(v) < 3:
        return v.copy()
    r = int(math.ceil(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    pad = np.pad(v, r, mode="wrap" if periodic else "edge")
    return np.convolve(pad, k, mode="valid")


def smooth_closed(v, sigma, cyclic):
    """Come smooth, per una curva su frame 0..T: se ciclica l'ultimo frame coincide con il primo."""
    if cyclic and len(v) > 3:
        s = smooth(v[:-1], sigma, True)
        return np.append(s, s[0])
    return smooth(v, sigma, False)


def slopes_from_steps(dz, cyclic):
    """Pendenza per frame (n = len(dz)+1) da incrementi per intervallo."""
    n = len(dz) + 1
    s = np.empty(n)
    s[1:-1] = 0.5 * (dz[:-1] + dz[1:])
    if cyclic:
        s[0] = s[-1] = 0.5 * (dz[0] + dz[-1])
    else:
        s[0], s[-1] = dz[0], dz[-1]
    return s


def slopes_of_curve(v, cyclic):
    n = len(v)
    g = np.gradient(v)
    if cyclic and n > 3:
        g[0] = g[-1] = 0.5 * (v[1] - v[-2])
    return g


class Params:
    def __init__(self, **kw):
        self.do_node1 = kw.get("do_node1", True)
        self.mode = kw.get("mode", "AUTO")                # AUTO / MANUAL
        self.direction = kw.get("direction", "AUTO")      # AUTO / FORWARD / BACKWARD
        self.mult = kw.get("mult", 1.0)
        self.manual_speed = kw.get("manual_speed", 1.0)
        self.adherence = kw.get("adherence", 0.0)         # 0 costante .. 1 segue l'appoggio
        self.speed_smooth = kw.get("speed_smooth", 2.0)
        self.do_node2 = kw.get("do_node2", True)
        self.ground_amt = kw.get("ground_amt", 1.0)
        self.bob_amp = kw.get("bob_amp", 1.0)
        self.height_offset = kw.get("height_offset", 0.0)
        self.keep_mean = kw.get("keep_mean", False)
        self.y_smooth = kw.get("y_smooth", 1.5)
        self.cyclic = kw.get("cyclic", True)


def analyze_legs(base, direction="AUTO"):
    """Dati delle gambe: caviglie, piede d'appoggio, velocita' d'appoggio.
    direction: AUTO (verso ricavato dalle gambe), FORWARD (+Z), BACKWARD (-Z, camminata all'indietro)."""
    V, n = base["V"], base["n"]
    pts = leg_points(V, n)
    y = np.stack([pts["L"][:, 1], pts["R"][:, 1]], axis=1)
    pz = np.stack([pts["L"][:, 2], pts["R"][:, 2]], axis=1)
    # piede d'appoggio di ogni intervallo t -> t+1. Nella camminata in avanti il piede d'appoggio
    # arretra sempre rispetto al bacino, quello in oscillazione va avanti: tra i piedi che arretrano
    # si prende il piu' basso. Serve perche' a fine passo il piede che sta per atterrare e' spesso
    # gia' piu' basso di quello d'appoggio (che si solleva sul tallone).
    ymid = 0.5 * (y[:-1] + y[1:])
    back = -(pz[1:] - pz[:-1])                                     # arretramento di ciascun piede
    t = np.arange(n - 1)
    lowest = np.argmin(ymid, axis=1)
    if direction == "FORWARD":
        sign = 1.0
    elif direction == "BACKWARD":
        sign = -1.0                                                # il piede d'appoggio va in avanti
    else:
        sign = 1.0 if float(np.mean(back[t, lowest])) >= 0 else -1.0
    moving = sign * back > 1e-6
    leg = np.where(moving.any(axis=1), np.argmin(np.where(moving, ymid, np.inf), axis=1), lowest)
    z2 = base["z2"]
    exact = back[t, leg] - (z2[1:] - z2[:-1])                      # avanzamento che tiene fermo il piede
    # Node1 non torna mai indietro: i frame in cui il piede piu' basso va nel verso opposto
    # (ginocchio che si piega tardi) diventano fermi invece di far tremare il personaggio
    exact = sign * np.maximum(sign * exact, 0.0)
    return {"y": y, "pz": pz, "leg": leg, "exact": exact, "auto_speed": float(np.mean(exact)),
            "sign": sign, "direction": direction}


def compute(base, legs, p):
    """Ritorna (z1 su n frame o None, y2 file-space su n frame o None, info)."""
    n = base["n"]
    T = n - 1
    info = {"auto_speed": legs["auto_speed"]}
    z1 = y2 = None
    dz = None

    # --- Node1.LOC_Z
    if p.do_node1:
        auto = legs["auto_speed"]
        # manuale: velocita' sempre positiva, il segno lo da' la direzione (Auto = avanti)
        if p.mode == "AUTO":
            target, sign = auto * p.mult, legs["sign"]
        else:
            sign = -1.0 if p.direction == "BACKWARD" else 1.0
            target = abs(p.manual_speed) * sign
        ex = smooth(legs["exact"], p.speed_smooth, p.cyclic)
        if abs(auto) > 1e-6:
            shape = ex / auto
        else:
            shape = np.ones(T)
        a = max(0.0, min(1.0, p.adherence))
        dz = target * ((1.0 - a) + a * shape)
        z1 = base["z1_start"] + np.concatenate([[0.0], np.cumsum(dz)])
        info["speed"] = float(np.mean(dz))
        info["distance"] = float(z1[-1] - z1[0])
        info["backtrack"] = bool(np.any(sign * dz < -1e-6))

    # --- Node2.LOC_Y
    yb = base["y2"]
    if p.do_node2:
        h = ANKLE_GROUND_Y - np.min(legs["y"], axis=1)
        h = smooth_closed(h, p.y_smooth, p.cyclic)
        m = float(np.mean(h))
        h = m + p.bob_amp * (h - m)
        if p.keep_mean:
            h = h + (float(np.mean(yb)) - m)
        y2 = yb + p.ground_amt * (h - yb) + p.height_offset
        info["bob"] = float(np.ptp(y2))
        info["y_mean"] = float(np.mean(y2))

    # --- indicatori: scivolamento del piede d'appoggio e piede da terra
    z1u = z1 if z1 is not None else base["z1"]
    y2u = y2 if y2 is not None else yb
    leg = legs["leg"]
    t = np.arange(T)
    footy = y2u[:, None] + legs["y"]                       # quota caviglie da terra
    low = footy[t, leg]
    planted = (low - ANKLE_GROUND_Y) < STANCE_TOL
    foot_world = z1u[:, None] + base["z2"][:, None] + legs["pz"]
    slip = foot_world[t + 1, leg] - foot_world[t, leg]
    if planted.sum() >= 3:
        info["slide"] = float(np.mean(np.abs(slip[planted])))
    info["ground_dev"] = float(np.mean(np.abs(np.min(footy, axis=1) - ANKLE_GROUND_Y)))
    info["dz"] = dz
    return z1, y2, info


# ============================================================================
# BLENDER: FCURVE (compatibile con Blender 3.x/4.x e con le action a slot di 4.4+)
# ============================================================================

def _layered_actions():
    return bpy.app.version >= (4, 4, 0)


def _channelbag(owner, action):
    try:
        from bpy_extras.anim_utils import action_get_channelbag_for_slot
        slot = owner.animation_data.action_slot if owner.animation_data else None
        return action_get_channelbag_for_slot(action, slot) if slot else None
    except Exception:
        return None


def _fcurve_find(owner, action, data_path, index):
    if action is None:
        return None
    if _layered_actions():
        bag = _channelbag(owner, action)
        if bag is not None:
            return bag.fcurves.find(data_path, index=index)
    try:
        return action.fcurves.find(data_path, index=index)
    except Exception:
        return None


def _fcurve_new(owner, action, data_path, index, group):
    if hasattr(action, "fcurve_ensure_for_datablock"):
        return action.fcurve_ensure_for_datablock(owner, data_path, index=index, group_name=group)
    fc = action.fcurves.find(data_path, index=index)
    if fc is None:
        fc = action.fcurves.new(data_path, index=index, action_group=group)
    return fc


def _fcurve_remove(owner, action, fc):
    if _layered_actions():
        bag = _channelbag(owner, action)
        if bag is not None:
            bag.fcurves.remove(fc)
            return
    action.fcurves.remove(fc)


def get_arm():
    """Stessa ricerca di MOT Viewer / MOT Generator: Node2, poi Node0, poi la prima armatura."""
    arm = bpy.data.objects.get("Node2") or bpy.data.objects.get("Node0")
    if arm and arm.type == 'ARMATURE':
        return arm
    for obj in bpy.data.objects:
        if obj.type == 'ARMATURE':
            return obj
    return None


def node2_y_offset(arm):
    """Nei modelli HD (Node1 e Node2 ossa) Node2.LOC_Y in Blender = valore del file - head.y di Node2."""
    if "Node1" not in arm.pose.bones or "Node2" not in arm.pose.bones:
        return 0.0
    bone = arm.data.bones.get("Node2")
    return float(bone.head_local.y) if bone else 0.0


def node_target(arm, node):
    """(oggetto proprietario, prefisso data_path, nome gruppo), con la precedenza dell'importer."""
    name = f"Node{node}"
    if arm.name == name:
        return arm, "", ""
    if name in arm.pose.bones:
        return arm, f'pose.bones["{name}"].', name
    obj = bpy.data.objects.get(name)
    if obj:
        return obj, "", ""
    return None, None, None


def owner_action(owner, create=False, name="WRM"):
    ad = owner.animation_data
    act = ad.action if ad else None
    if act is None and create:
        if not ad:
            ad = owner.animation_data_create()
        act = bpy.data.actions.new(name=f"{name}_{owner.name}")
        ad.action = act
    return act


def fcurve_for(arm, node, chan, create=False):
    owner, prefix, group = node_target(arm, node)
    if owner is None:
        return None, None, None
    prop, idx = CHANNELS[chan]
    act = owner_action(owner, create)
    if act is None:
        return owner, None, None
    fc = _fcurve_find(owner, act, prefix + prop, idx)
    if fc is None and create:
        fc = _fcurve_new(owner, act, prefix + prop, idx, group)
    return owner, act, fc


def snapshot(fc):
    if fc is None:
        return None
    return [(tuple(k.co), tuple(k.handle_left), tuple(k.handle_right), k.interpolation,
             k.handle_left_type, k.handle_right_type) for k in fc.keyframe_points]


def restore(arm, node, chan, snap):
    owner, act, fc = fcurve_for(arm, node, chan, create=snap is not None)
    if snap is None:
        if fc is not None:
            _fcurve_remove(owner, act, fc)
        return
    fc.keyframe_points.clear()
    fc.keyframe_points.add(len(snap))
    for kp, (co, hl, hr, it, hlt, hrt) in zip(fc.keyframe_points, snap):
        kp.co = co
        kp.interpolation = it
        kp.handle_left_type = hlt
        kp.handle_right_type = hrt
        kp.handle_left = hl
        kp.handle_right = hr
    fc.update()


def write_curve(arm, node, chan, frames, values, slopes, step, linear=False):
    """Chiavi Bezier con maniglie a +-1 frame (come l'importer). linear: solo primo e ultimo frame."""
    owner, act, fc = fcurve_for(arm, node, chan, create=True)
    if fc is None:
        raise RuntimeError(f"Node{node} non trovato nel modello")
    n = len(values)
    if linear:
        idx = [0, n - 1]
    else:
        idx = list(range(0, n, max(1, step)))
        if idx[-1] != n - 1:
            idx.append(n - 1)
    fc.keyframe_points.clear()
    fc.keyframe_points.add(len(idx))
    for kp, i in zip(fc.keyframe_points, idx):
        f, v, s = float(frames[i]), float(values[i]), float(slopes[i])
        kp.interpolation = 'BEZIER'
        kp.co = (f, v)
        kp.handle_left_type = 'FREE'
        kp.handle_right_type = 'FREE'
        kp.handle_left = (f - 1.0, v - s)
        kp.handle_right = (f + 1.0, v + s)
    fc.update()
    return len(idx)


# ============================================================================
# STATO
# ============================================================================

_STATE = {"base": None, "legs": None, "info": {}, "suspend": False}


def capture(context):
    """Campiona l'animazione in scena e salva le curve originali."""
    arm = get_arm()
    if arm is None:
        raise RuntimeError("nessuna armatura in scena (cerco Node2, Node0 o una qualsiasi)")
    act = arm.animation_data.action if arm.animation_data else None
    if act is None:
        raise RuntimeError("l'armatura non ha un'action: importa prima il .mot")
    f0, f1 = (int(round(x)) for x in act.frame_range)
    if f1 - f0 < 4:
        raise RuntimeError(f"animazione troppo corta ({f0}-{f1})")
    frames = np.arange(f0, f1 + 1, dtype=float)
    n = len(frames)
    off = node2_y_offset(arm)

    V = {}
    missing = []
    snaps = {}
    for node, chan in READ_CHANNELS:
        _, _, fc = fcurve_for(arm, node, chan)
        if (node, chan) in ((1, "LOC_Z"), (2, "LOC_Y")):
            snaps[(node, chan)] = snapshot(fc)
        if fc is None or len(fc.keyframe_points) == 0:
            if (node, chan) in LEG_CHANNELS:
                missing.append(f"Node{node} {chan}")
            continue
        V[(node, chan)] = np.array([fc.evaluate(f) for f in frames])
    if missing:
        raise RuntimeError("mancano i canali delle gambe: " + ", ".join(missing))

    if (2, "LOC_Y") in V:
        y2 = V[(2, "LOC_Y")] + off
        y2_note = ""
    else:
        y2 = np.full(n, NODE2_Y_FALLBACK)
        y2_note = "Node2 LOC_Y non animato: base = altezza media di walkFemale"
    z1 = V.get((1, "LOC_Z"), np.zeros(n))
    base = {"arm": arm.name, "action": act.name, "frames": frames, "n": n, "V": V, "offset": off,
            "z1": z1, "z1_start": float(z1[0]), "z2": V.get((2, "LOC_Z"), np.zeros(n)), "y2": y2,
            "snaps": snaps, "cyclic": bool(act.get("capcom_loop", True)), "y2_note": y2_note,
            "had_node1": (1, "LOC_Z") in V and float(np.ptp(z1)) > 1e-3}
    legs = analyze_legs(base, context.scene.walk_root_motion.direction)
    _STATE["base"], _STATE["legs"] = base, legs
    return base, legs


def params_from_props(pr):
    return Params(do_node1=pr.do_node1, mode=pr.mode, mult=pr.mult, manual_speed=pr.manual_speed,
                  direction=pr.direction,
                  adherence=pr.adherence, speed_smooth=pr.speed_smooth,
                  do_node2=pr.do_node2, ground_amt=pr.ground_amt / 100.0, bob_amp=pr.bob_amp / 100.0,
                  height_offset=pr.height_offset, keep_mean=pr.keep_mean, y_smooth=pr.y_smooth,
                  cyclic=pr.cyclic)


def apply(context):
    pr = context.scene.walk_root_motion
    base, legs = _STATE["base"], _STATE["legs"]
    if base is None:
        raise RuntimeError("prima premi 'Leggi animazione'")
    if legs is None or legs["direction"] != pr.direction:
        legs = _STATE["legs"] = analyze_legs(base, pr.direction)
    arm = bpy.data.objects.get(base["arm"])
    if arm is None:
        raise RuntimeError("l'armatura letta non esiste piu': premi di nuovo 'Leggi animazione'")
    p = params_from_props(pr)
    z1, y2, info = compute(base, legs, p)
    frames = base["frames"]
    msg = []
    if z1 is not None:
        lin = p.adherence <= 1e-4
        nk = write_curve(arm, 1, "LOC_Z", frames, z1, slopes_from_steps(info["dz"], p.cyclic), pr.key_step, lin)
        msg.append(f"Node1 {nk} chiavi")
    else:
        restore(arm, 1, "LOC_Z", base["snaps"].get((1, "LOC_Z")))
    if y2 is not None:
        yb = y2 - base["offset"]
        nk = write_curve(arm, 2, "LOC_Y", frames, yb, slopes_of_curve(yb, p.cyclic), pr.key_step)
        msg.append(f"Node2 {nk} chiavi")
    else:
        restore(arm, 2, "LOC_Y", base["snaps"].get((2, "LOC_Y")))
    _STATE["info"] = info
    context.scene.frame_set(context.scene.frame_current)
    pr.status = "Applicato: " + (", ".join(msg) if msg else "niente da scrivere")
    return info


def _live_update(self, context):
    if _STATE["suspend"] or _STATE["base"] is None or not self.live:
        return
    try:
        apply(context)
    except Exception as e:
        self.status = f"Errore: {e}"


def _mode_update(self, context):
    """Passando a Manuale parte dalla velocita' attuale, cosi' non c'e' nessun salto."""
    if self.mode == "MANUAL" and "speed" in _STATE["info"]:
        _STATE["suspend"] = True
        try:
            self.manual_speed = abs(_STATE["info"]["speed"])
        finally:
            _STATE["suspend"] = False
    _live_update(self, context)


# ============================================================================
# PROPRIETA'
# ============================================================================

class WRM_Props(PropertyGroup):
    live: BoolProperty(name="Anteprima dal vivo", default=True,
                       description="Riscrive le curve a ogni modifica degli slider")
    cyclic: BoolProperty(name="Ciclica", default=True, update=_live_update,
                         description="L'animazione e' in loop: ammorbidimenti e tangenti girano attraverso il punto di loop")
    key_step: IntProperty(name="Keyframe ogni", default=2, min=1, max=10, update=_live_update,
                          description="Una chiave ogni N frame (Node1 con aderenza 0 usa solo 2 chiavi lineari)")
    # Node1
    do_node1: BoolProperty(name="Avanzamento (Node1 LOC_Z)", default=True, update=_live_update)
    mode: EnumProperty(name="Velocita'", update=_mode_update, items=[
        ("AUTO", "Dalle gambe", "Velocita' ricavata dal piede d'appoggio (il piede non scivola), per il moltiplicatore"),
        ("MANUAL", "Manuale", "Velocita' scelta a mano in unita'/frame")])
    mult: FloatProperty(name="Moltiplicatore", default=1.0, min=-3.0, max=3.0, soft_min=0.0, soft_max=2.0,
                        step=5, precision=2, update=_live_update,
                        description="1 = velocita' esatta delle gambe; valori diversi fanno scivolare i piedi")
    manual_speed: FloatProperty(name="Velocita' (u/frame)", default=1.0, min=0.0, max=20.0, step=5,
                                precision=3, update=_live_update,
                                description="Sempre positiva: il verso lo decide 'Direzione' (Auto = avanti)")
    direction: EnumProperty(name="Direzione", update=_live_update, items=[
        ("AUTO", "Auto", "Verso ricavato dalle gambe"),
        ("FORWARD", "Avanti", "Il personaggio va verso +Z: il piede d'appoggio arretra rispetto al bacino"),
        ("BACKWARD", "Indietro", "Camminata all'indietro, verso -Z: il piede d'appoggio va in avanti rispetto al bacino")])
    adherence: FloatProperty(name="Aderenza al passo", default=0.0, min=0.0, max=1.0, precision=2,
                             update=_live_update,
                             description="0 = velocita' costante (lineare, come walkFemale.bin); "
                                         "1 = segue il piede d'appoggio frame per frame")
    speed_smooth: FloatProperty(name="Ammorbidisci velocita'", default=2.0, min=0.0, max=15.0, precision=1,
                                update=_live_update,
                                description="Ammorbidimento (frame) della velocita' d'appoggio, conta solo con aderenza > 0")
    # Node2
    do_node2: BoolProperty(name="Su e giu' del bacino (Node2 LOC_Y)", default=True, update=_live_update)
    ground_amt: FloatProperty(name="Intensita'", subtype='PERCENTAGE', default=100.0, min=0.0, max=100.0,
                              precision=0, update=_live_update,
                              description="Quanto l'altezza calcolata dalle gambe sostituisce quella originale")
    bob_amp: FloatProperty(name="Ampiezza oscillazione", subtype='PERCENTAGE', default=100.0, min=0.0,
                           max=300.0, precision=0, update=_live_update,
                           description="100% = il piede piu' basso tocca sempre terra; meno = bacino piu' fermo")
    height_offset: FloatProperty(name="Offset altezza", default=0.0, min=-50.0, max=50.0, step=10, precision=2,
                                 update=_live_update, description="Sposta in alto o in basso tutto il bacino (unita')")
    keep_mean: BoolProperty(name="Mantieni altezza media originale", default=False, update=_live_update,
                            description="Usa solo l'oscillazione calcolata, attorno all'altezza media che aveva il "
                                        "file (utile se le gambe del modello sono diverse da quelle di riferimento)")
    y_smooth: FloatProperty(name="Ammorbidisci", default=1.5, min=0.0, max=10.0, precision=1, update=_live_update,
                            description="Ammorbidimento (frame) del cambio di piede d'appoggio")
    status: StringProperty(default="")


# ============================================================================
# OPERATORI
# ============================================================================

class WRM_OT_Capture(Operator):
    bl_idname = "walk_root_motion.capture"
    bl_label = "Leggi animazione"
    bl_description = "Campiona gambe e bacino dell'action in scena e salva Node1/Node2 originali"

    def execute(self, context):
        pr = context.scene.walk_root_motion
        try:
            base, legs = capture(context)
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        _STATE["suspend"] = True
        try:
            pr.cyclic = base["cyclic"]
            pr.mode = "AUTO"
            pr.manual_speed = abs(legs["auto_speed"])
        finally:
            _STATE["suspend"] = False
        f = base["frames"]
        txt = (f"Letta '{base['action']}': frame {int(f[0])}-{int(f[-1])}, "
               f"velocita' dalle gambe {legs['auto_speed']:.3f} u/frame")
        if base["had_node1"]:
            txt += ". Node1 LOC_Z era gia' animato: verra' sostituito (Ripristina per tornare indietro)"
        if base["y2_note"]:
            txt += ". " + base["y2_note"]
        if pr.direction == "AUTO" and legs["sign"] < 0:
            txt += ". Rilevata camminata all'indietro"
        elif abs(legs["auto_speed"]) < 1e-3:
            txt += ". Nessun appoggio nel verso scelto: controlla 'Direzione'"
        pr.status = txt
        try:
            apply(context)
            pr.status = txt
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        self.report({'INFO'}, txt)
        return {'FINISHED'}


class WRM_OT_Apply(Operator):
    bl_idname = "walk_root_motion.apply"
    bl_label = "Applica"
    bl_description = "Scrive Node1 e Node2 con i valori correnti"

    def execute(self, context):
        try:
            apply(context)
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        return {'FINISHED'}


class WRM_OT_Restore(Operator):
    bl_idname = "walk_root_motion.restore"
    bl_label = "Ripristina originale"
    bl_description = "Rimette le curve di Node1 LOC_Z e Node2 LOC_Y com'erano alla lettura"

    def execute(self, context):
        base = _STATE["base"]
        pr = context.scene.walk_root_motion
        if base is None:
            self.report({'ERROR'}, "Niente da ripristinare")
            return {'CANCELLED'}
        arm = bpy.data.objects.get(base["arm"])
        if arm is None:
            self.report({'ERROR'}, "L'armatura letta non esiste piu'")
            return {'CANCELLED'}
        pr.live = False
        restore(arm, 1, "LOC_Z", base["snaps"].get((1, "LOC_Z")))
        restore(arm, 2, "LOC_Y", base["snaps"].get((2, "LOC_Y")))
        context.scene.frame_set(context.scene.frame_current)
        _STATE["info"] = {}
        pr.status = "Curve originali ripristinate (anteprima dal vivo spenta)"
        return {'FINISHED'}


class WRM_OT_Play(Operator):
    bl_idname = "walk_root_motion.play"
    bl_label = "Play / Stop"

    def execute(self, context):
        if context.screen and context.screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
        else:
            base = _STATE["base"]
            if base is not None:
                context.scene.frame_start = int(base["frames"][0])
                context.scene.frame_end = int(base["frames"][-1])
                context.scene.frame_current = int(base["frames"][0])
            bpy.ops.screen.animation_play()
        return {'FINISHED'}


# ============================================================================
# INTERFACCIA
# ============================================================================

def _wrap(text, width=46):
    out, cur = [], ""
    for w in text.split():
        if len(cur) + len(w) + 1 > width and cur:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        out.append(cur)
    return out


class VIEW3D_PT_WalkRootMotion(Panel):
    bl_label = "Walk Root Motion"
    bl_idname = "VIEW3D_PT_walk_root_motion"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Walk Root"

    def draw(self, context):
        layout = self.layout
        pr = context.scene.walk_root_motion
        base = _STATE["base"]
        info = _STATE["info"] or {}

        if get_arm() is None:
            layout.label(text="Nessuna armatura in scena", icon='ERROR')
        layout.operator("walk_root_motion.capture", icon='IMPORT')
        if base is None:
            layout.label(text="Importa la camminata e premi 'Leggi animazione'")
        else:
            f = base["frames"]
            layout.label(text=f"{base['action']}  ({int(f[0])}-{int(f[-1])})", icon='ACTION')
            row = layout.row(align=True)
            row.prop(pr, "cyclic")
            row.prop(pr, "key_step")

            box = layout.box()
            box.prop(pr, "do_node1")
            col = box.column(align=True)
            col.enabled = pr.do_node1
            col.prop(pr, "direction", expand=True)
            col.prop(pr, "mode", expand=True)
            if pr.mode == "AUTO":
                col.prop(pr, "mult", slider=True)
                lg = _STATE["legs"]
                verso = "avanti" if lg["sign"] > 0 else "indietro"
                col.label(text=f"Dalle gambe: {lg['auto_speed']:.3f} u/frame ({verso})")
            else:
                col.prop(pr, "manual_speed")
            col.separator()
            col.prop(pr, "adherence", slider=True)
            sub = col.column(align=True)
            sub.enabled = pr.adherence > 0
            sub.prop(pr, "speed_smooth")

            box = layout.box()
            box.prop(pr, "do_node2")
            col = box.column(align=True)
            col.enabled = pr.do_node2
            col.prop(pr, "ground_amt", slider=True)
            col.prop(pr, "bob_amp", slider=True)
            col.prop(pr, "height_offset")
            col.prop(pr, "y_smooth")
            col.prop(pr, "keep_mean")

            lines = []
            if "speed" in info:
                lines.append(f"Velocita': {info['speed']:.3f} u/frame, distanza {info['distance']:.1f} u")
                if info.get("backtrack"):
                    lines.append("Attenzione: in alcuni frame Node1 va nel verso opposto, "
                                 "abbassa l'aderenza o alza l'ammorbidimento")
            if "slide" in info:
                lines.append(f"Scivolamento piede d'appoggio: {info['slide']:.3f} u/frame")
            if "ground_dev" in info:
                lines.append(f"Piede da terra: scarto medio {info['ground_dev']:.2f} u")
            if "bob" in info:
                lines.append(f"Bacino: media {info['y_mean']:.1f}, escursione {info['bob']:.2f} u")
            if lines:
                ib = layout.box()
                for t in lines:
                    for ln in _wrap(t):
                        ib.label(text=ln)

            layout.prop(pr, "live")
            row = layout.row(align=True)
            row.operator("walk_root_motion.apply", icon='CHECKMARK')
            playing = context.screen.is_animation_playing if context.screen else False
            row.operator("walk_root_motion.play", text="Stop" if playing else "Play",
                         icon='PAUSE' if playing else 'PLAY')
            layout.operator("walk_root_motion.restore", icon='LOOP_BACK')

        if pr.status:
            col = layout.column()
            for ln in _wrap(pr.status):
                col.label(text=ln)


# ============================================================================
# REGISTRAZIONE
# ============================================================================

classes = (WRM_Props, WRM_OT_Capture, WRM_OT_Apply, WRM_OT_Restore, WRM_OT_Play, VIEW3D_PT_WalkRootMotion)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.walk_root_motion = PointerProperty(type=WRM_Props)


def unregister():
    del bpy.types.Scene.walk_root_motion
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    _STATE["base"] = _STATE["legs"] = None


if __name__ == "__main__":
    register()
