bl_info = {
    "name": "Outbreak Retarget HD",
    "author": "CarlVercetti & Claude",
    "version": (1, 8, 1),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar (N) > OB Retarget",
    "description": "Converte animazioni FBX/BVH (Mixamo, mocap, UE, Rigify...) sul rig HD di RE Outbreak (Node1-21)",
    "category": "Animation",
}

"""
Outbreak Retarget HD
====================
Trasferisce l'animazione di un'armatura qualsiasi (FBX o BVH importato) sul rig
HD di Resident Evil Outbreak (Node1 e Node2 ossa).

Come lavora
-----------
* Rotazioni: per ogni osso mappato calcola quanto l'osso sorgente si e' ruotato
  rispetto alla sua posa di riferimento (rest o un frame scelto) e applica la
  stessa rotazione all'osso Outbreak rispetto alla sua rest pose (T-pose).
  Il calcolo avviene nello spazio del personaggio (alto / sinistra / avanti
  ricavati dalle ossa), quindi orientamento dell'oggetto, roll delle ossa e
  scala dell'import (Mixamo 0.01, Z-su, Y-su...) non contano.
* Spostamento: la posizione del bacino sorgente viene scalata sulle proporzioni
  Outbreak e divisa in due:
      orizzontale -> Node1.location   (come i .mot originali, parte da 0)
      verticale   -> Node2.location   (scostamento dai 110 di riposo, come
                                       l'importer: l'exporter risomma l'head.y)
* Uscita: una nuova action sul rig, rotazioni Euler XYZ, 60 fps, dal frame 0,
  pronta per Mot_Exporter_Standalone.
* Node22-27 (faccia) e dita/punte dei piedi non vengono mai toccati.
* Correzione assi (manuale, spenta di default): se un'animazione ha gli assi
  diversi dal rig Outbreak, per braccia, busto e gambe si sceglie quale asse
  della sorgente finisce su X, Y e Z di Outbreak (con segno). 'Prova' mostra
  l'effetto sul frame corrente senza creare nessuna action.
* Allinea rest (opzionale, spento di default): se la rest della sorgente non e'
  una T-pose (es. braccia lungo il corpo) porta, osso per osso, la direzione
  della rest Outbreak su quella della sorgente. Cosi' un braccio fermo lungo il
  corpo nella sorgente resta lungo il corpo su Outbreak.
* Posa di riferimento da un'action: se le animazioni rimettono in piedi un
  personaggio la cui rest e' girata (rotazione di 90 gradi dentro le animazioni),
  si indica un'action e un frame in cui il personaggio e' in posizione neutra.
* Prima di convertire le action _OB gia' create vengono eliminate (opzionale).
* Rotazione globale (opzionale): con la rest come riferimento la posa e' giusta ma
  l'intero personaggio e' ruotato (le animazioni rimettono in piedi un rig la cui
  rest e' girata). Tre angoli X/Y/Z ruotano tutto il personaggio, spostamento
  compreso. 'Rileva' li ricava da un frame in cui il personaggio e' in piedi.
"""

import json
import math
import os
import re

OB_ACTION_RE = re.compile(r"_OB(\.\d+)?$")      # action create dal tool: nome_OB, nome_OB.001 ...

import bpy
from bpy_extras.io_utils import ExportHelper, ImportHelper
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty,
                       FloatProperty, FloatVectorProperty, IntProperty, PointerProperty,
                       StringProperty)
from bpy.types import Operator, Panel, PropertyGroup
from mathutils import Euler, Matrix, Vector

OUT_FPS = 60

# ----------------------------------------------------------------------------
# Mappatura: nodo Outbreak -> nomi possibili dell'osso sorgente
# side: "L" / "R" genera le varianti LeftX, X_L, X.L, L_X ...; None = osso centrale
# I nomi vengono confrontati "normalizzati": minuscolo, solo lettere e numeri,
# senza prefissi tipo "mixamorig:", "mixamorig1_", "Bip01 ", "DEF-".
# ----------------------------------------------------------------------------
NODE_MAP = [
    ("Node3",  "Bacino",            None, ["hips", "pelvis", "hip"]),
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
ROT_NODES = [n[0] for n in NODE_MAP]
PREFIXES = ("mixamorig", "bip001", "bip01", "ccbase", "def")

# Gruppi per la correzione manuale degli assi
AXIS_GROUPS = [
    ("arms",  "Braccia", ["Node12", "Node13", "Node14", "Node15", "Node16", "Node17", "Node18", "Node19"]),
    ("torso", "Busto",   ["Node3", "Node10", "Node11", "Node20", "Node21"]),
    ("legs",  "Gambe",   ["Node4", "Node5", "Node6", "Node7", "Node8", "Node9"]),
]
AXIS_ITEMS = [('X', "X", ""), ('Y', "Y", ""), ('Z', "Z", ""),
              ('-X', "-X", ""), ('-Y', "-Y", ""), ('-Z', "-Z", "")]
AXIS_ID = ("X", "Y", "Z")

# Allinea rest: figlio usato per misurare la direzione di ogni osso e osso da cui ereditare se non ne ha
REST_CHILD = {
    "Node3": ["Node10", "Node11", "Node20", "Node21"], "Node10": ["Node11", "Node20", "Node21"],
    "Node11": ["Node20", "Node21"], "Node20": ["Node21"],
    "Node12": ["Node13"], "Node13": ["Node14"], "Node14": ["Node15"],
    "Node16": ["Node17"], "Node17": ["Node18"], "Node18": ["Node19"],
    "Node4": ["Node5"], "Node5": ["Node6"], "Node7": ["Node8"], "Node8": ["Node9"],
}
REST_INHERIT = {"Node15": "Node14", "Node19": "Node18", "Node6": "Node5", "Node9": "Node8",
                "Node21": "Node20"}
REST_ARM_NODES = {n for _k, _l, ns in AXIS_GROUPS if _k == "arms" for n in ns}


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


def auto_map(src_arm):
    """Ritorna {nodo: nome osso sorgente} usando i nomi noti."""
    lookup = {}
    for b in src_arm.data.bones:
        lookup.setdefault(norm_name(b.name), b.name)
    used, result = set(), {}
    # sorgente gia' con ossa Outbreak (Node3, Node4...): ogni osso va sul nodo con lo stesso nome.
    # Vince il nome esatto, poi con prefisso/suffisso (Node3.001, Armatura|Node3, mixamorig_Node3)
    exact, loose = {}, {}
    for b in src_arm.data.bones:
        m = re.fullmatch(r"(?:.*[:|_\-\s])?node(\d+)(\.\d+)?", b.name, re.IGNORECASE)
        if m:
            nid = "Node" + m.group(1)
            if b.name.lower() == nid.lower():
                exact[nid] = b.name
            else:
                loose.setdefault(nid, b.name)
    direct = {**loose, **exact}
    for node, _label, side, bases in NODE_MAP:
        if node in direct:
            used.add(direct[node])
    for node, _label, side, bases in NODE_MAP:
        found = direct.get(node, "")
        for base in ([] if found else bases):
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
    return result


# ----------------------------------------------------------------------------
# Proprieta'
# ----------------------------------------------------------------------------
def poll_armature(_self, obj):
    return obj.type == 'ARMATURE'


def poll_outbreak(_self, obj):
    return obj.type == 'ARMATURE' and "Node1" in obj.data.bones and "Node2" in obj.data.bones


class OBR_MapItem(PropertyGroup):
    node: StringProperty()
    label: StringProperty()
    source: StringProperty(name="Osso sorgente")


class OBR_Settings(PropertyGroup):
    source: PointerProperty(name="Sorgente", type=bpy.types.Object, poll=poll_armature,
                            description="Armatura animata importata da FBX o BVH")
    target: PointerProperty(name="Outbreak HD", type=bpy.types.Object, poll=poll_outbreak,
                            description="Rig Outbreak HD (Node1 e Node2 ossa)")
    mapping: CollectionProperty(type=OBR_MapItem)
    ref_pose: EnumProperty(
        name="Posa di riferimento",
        items=[('REST', "Rest", "La rest pose della sorgente e' una T-pose"),
               ('FRAME', "Frame", "Un frame della sorgente in cui il personaggio e' in T-pose")],
        default='REST')
    ref_frame: IntProperty(name="Frame T-pose", default=0)
    ref_action: PointerProperty(name="Action di riferimento", type=bpy.types.Action,
                                description="Se indicata, il frame di riferimento si prende da questa action "
                                            "(es. un'action in cui il personaggio sta in piedi). Vuoto: l'action "
                                            "che si sta convertendo")
    clean_old: BoolProperty(name="Elimina le action _OB precedenti", default=True,
                            description="Prima di convertire elimina le action create in precedenza dal tool "
                                        "(nome che finisce per _OB). Con 'tutte le action' le toglie tutte, con una "
                                        "sola toglie quella con lo stesso nome. Le altre action non vengono toccate")
    src_fps: FloatProperty(name="FPS sorgente", default=30.0, min=1.0, max=1000.0,
                           description="Mixamo FBX: 30. Mocap BVH: spesso 120 (CMU) o 60")
    use_range: BoolProperty(name="Intervallo personalizzato", default=False)
    frame_from: IntProperty(name="Da", default=1)
    frame_to: IntProperty(name="A", default=100)
    auto_scale: BoolProperty(name="Scala automatica", default=True,
                             description="Scala lo spostamento con il rapporto tra le lunghezze delle gambe")
    scale: FloatProperty(name="Scala", default=1.0, min=0.0001, soft_max=1000.0)
    in_place: BoolProperty(name="Sul posto", default=False,
                           description="Nessuno spostamento orizzontale su Node1")
    ground_lock: BoolProperty(name="Blocca a terra", default=False,
                              description="Alza Node2 se una caviglia scende sotto la sua altezza di riposo")
    key_step: IntProperty(name="Key ogni N frame", default=1, min=1, max=30,
                          description="1 = un keyframe per frame (60 fps). 2 = meta' dei keyframe")
    use_axis_fix: BoolProperty(name="Applica correzione assi", default=False,
                               description="Usa le scelte degli assi qui sotto nella conversione. Spento: nessuna correzione "
                                           "('Prova' le usa sempre)")
    show_axes: BoolProperty(name="Correzione assi (manuale)", default=False)
    use_global_fix: BoolProperty(name="Applica rotazione globale", default=False,
                                 description="Ruota tutto il personaggio (rotazioni e spostamento) degli angoli "
                                             "indicati. Spento: nessuna rotazione ('Prova' la usa sempre)")
    show_global: BoolProperty(name="Rotazione globale (rest)", default=False)
    glob_x: FloatProperty(name="X", subtype='ANGLE', unit='ROTATION', default=0.0,
                          description="Rotazione attorno a X di Outbreak (sinistra)")
    glob_y: FloatProperty(name="Y", subtype='ANGLE', unit='ROTATION', default=0.0,
                          description="Rotazione attorno a Y di Outbreak (su)")
    glob_z: FloatProperty(name="Z", subtype='ANGLE', unit='ROTATION', default=0.0,
                          description="Rotazione attorno a Z di Outbreak (avanti)")
    glob_action: PointerProperty(name="Action in piedi", type=bpy.types.Action,
                                 description="Action in cui il personaggio e' in piedi, per 'Rileva'")
    glob_frame: IntProperty(name="Frame", default=0, description="Frame di quell'action per 'Rileva'")
    glob_hip: FloatVectorProperty(name="Bacino in piedi", size=3, default=(0.0, 0.0, 0.0),
                                  description="Posizione (mondo) del bacino nel frame in piedi: e' l'altezza di "
                                              "riferimento di Node2. Impostata da 'Rileva'")
    glob_hip_valid: BoolProperty(default=False)
    align_rest: BoolProperty(name="Allinea rest (A-pose \u2192 T-pose)", default=False,
                             description="Usa se la rest della sorgente non e' una T-pose (es. braccia lungo il corpo): "
                                         "la rest di Outbreak viene portata, osso per osso, sulla direzione di quella "
                                         "della sorgente")
    align_scope: EnumProperty(name="Dove", default='ARMS',
                              items=[('ARMS', "Solo braccia", "Spalle, braccia, avambracci, polsi"),
                                     ('ALL', "Tutto il corpo", "Anche busto, testa e gambe")])
    all_actions: BoolProperty(name="Converti tutte le action", default=False,
                              description="Converte tutte le action della sorgente (es. clip multiple di un FBX), "
                                          "una action _OB per ciascuna. Ogni action usa il proprio intervallo di frame")


for _key, _label, _nodes in AXIS_GROUPS:
    for _ax in ("x", "y", "z"):
        OBR_Settings.__annotations__[f"remap_{_key}_{_ax}"] = EnumProperty(
            name=f"{_label}: {_ax.upper()} di Outbreak prende", items=AXIS_ITEMS, default=_ax.upper(),
            description=f"Quale asse della sorgente (nello spazio del personaggio) viene usato come {_ax.upper()} "
                        f"di Outbreak per: {_label.lower()}")


# ----------------------------------------------------------------------------
# Funzioni di calcolo
# ----------------------------------------------------------------------------
def axis_matrix(sel):
    """sel = (scelta per X, per Y, per Z) di Outbreak, es. ('Y','X','Z'). Matrice 3x3 A con
    v_nuovo = A @ v_vecchio. Solleva RuntimeError se due scelte usano lo stesso asse."""
    rows, used = [], set()
    for ch in sel:
        sign = -1.0 if ch.startswith('-') else 1.0
        ax = AXIS_ID.index(ch.lstrip('-'))
        if ax in used:
            raise RuntimeError("Correzione assi: X, Y e Z devono prendere tre assi diversi")
        used.add(ax)
        r = [0.0, 0.0, 0.0]
        r[ax] = sign
        rows.append(r)
    return Matrix(rows)


def axis_selection(s, key):
    return tuple(getattr(s, f"remap_{key}_{a}") for a in ("x", "y", "z"))


def axis_remaps(s):
    """{nodo: matrice A} dei soli gruppi con una correzione diversa dall'identita'."""
    out = {}
    for key, _label, nodes in AXIS_GROUPS:
        sel = axis_selection(s, key)
        if sel == AXIS_ID:
            continue
        A = axis_matrix(sel)
        for n in nodes:
            out[n] = A
    return out


def rest_alignment(s, mp, rot_map, ref, rest, M):
    """{nodo: matrice 3x3 Q}: rotazione minima (spazio Outbreak) che porta la direzione dell'osso Outbreak in
    rest su quella dell'osso sorgente in rest. Gli ossi senza figlio mappato (mani, piedi, testa) ereditano
    la correzione dell'osso a cui sono attaccati."""
    nodes = [n for n, _b in rot_map]
    scope = set(nodes) if s.align_scope == 'ALL' else (set(nodes) & REST_ARM_NODES)
    Q = {}
    for n in nodes:
        if n not in scope:
            continue
        for c in REST_CHILD.get(n, []):
            if c not in mp or c not in rest:
                continue
            v_ob = rest[c].translation - rest[n].translation
            v_sr = M @ (ref[mp[c]].translation - ref[mp[n]].translation)
            if v_ob.length < 1e-6 or v_sr.length < 1e-9:
                continue
            q = v_ob.rotation_difference(v_sr)
            if q.angle > math.radians(1.0):
                Q[n] = q.to_matrix()
            break
    for child, parent in REST_INHERIT.items():
        if child in scope and child not in Q and parent in Q:
            Q[child] = Q[parent]
    return Q


def rot3(m):
    return m.to_3x3().normalized()


WORLD_UP = Vector((0.0, 0.0, 1.0))
# Convenzione Outbreak nello spazio armatura: +X sinistra, +Y alto, +Z avanti
OUTBREAK_FRAME = Matrix.Identity(3)


def char_frame(hip, head, lthigh, rthigh, up=None):
    """Matrice 3x3 con colonne (sinistra, alto, avanti) del personaggio.
    up: verticale vera; se manca o non e' plausibile si usa bacino -> testa."""
    body_up = (head - hip).normalized()
    if up is None or up.dot(body_up) < 0.7:
        up = body_up
    up = up.normalized()
    left = lthigh - rthigh
    left = (left - left.dot(up) * up).normalized()
    fwd = left.cross(up).normalized()
    return Matrix((left, up, fwd)).transposed()


def bone_depth(b):
    d = 0
    while b.parent:
        d += 1
        b = b.parent
    return d


def ensure_fcurve(action, obj, path, index, group):
    if hasattr(action, "fcurve_ensure_for_datablock"):  # Blender 4.4+
        return action.fcurve_ensure_for_datablock(obj, path, index=index, group_name=group)
    fc = action.fcurves.find(path, index=index)
    if fc is None:
        fc = action.fcurves.new(path, index=index, action_group=group)
    return fc


def write_curve(action, obj, path, index, group, frames, values):
    fc = ensure_fcurve(action, obj, path, index, group)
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


def get_mapping(settings):
    src = settings.source
    return {it.node: it.source for it in settings.mapping
            if it.source and it.source in src.data.bones}


def action_fcurves(action):
    """Tutte le fcurve di una action (compatibile con Blender 3.6 - 5.x)."""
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


def action_bone_names(action):
    names = set()
    for fc in action_fcurves(action):
        m = re.match(r'pose\.bones\["([^"]+)"\]', fc.data_path)
        if m:
            names.add(m.group(1))
    return names


def find_source_actions(s):
    """Action che animano le ossa della sorgente (escluse quelle _OB e quelle Outbreak)."""
    src_bones = {b.name for b in s.source.data.bones}
    res = []
    for a in bpy.data.actions:
        if OB_ACTION_RE.search(a.name):
            continue
        if action_bone_names(a) & src_bones:
            res.append(a)
    return sorted(res, key=lambda a: a.name)


def global_fix_matrix(s):
    """Rotazione globale 3x3 (spazio Outbreak) scelta in pannello."""
    return Euler((s.glob_x, s.glob_y, s.glob_z), 'XYZ').to_matrix()


def snap_rotation(R):
    """Porta una rotazione al multiplo di 90 gradi piu' vicino (permutazione con segni)."""
    rows, used = [], set()
    for i in range(3):
        row = [R[i][0], R[i][1], R[i][2]]
        j = max(range(3), key=lambda k: abs(row[k]))
        if j in used:
            return R.copy()
        used.add(j)
        r = [0.0, 0.0, 0.0]
        r[j] = 1.0 if row[j] >= 0 else -1.0
        rows.append(r)
    A = Matrix(rows)
    return A if A.determinant() > 0 else R.copy()


def detect_global_fix(context, s, snap=True):
    """Ricava la rotazione globale dal bacino in un frame in cui il personaggio e' in piedi.
    Ritorna (matrice 3x3, angolo residuo dopo lo snap in gradi)."""
    src, tgt = s.source, s.target
    if src is None or tgt is None:
        raise RuntimeError("Scegli sorgente e rig Outbreak HD")
    if len(s.mapping) == 0:
        fill_mapping(s)
    mp = get_mapping(s)
    for n in ("Node3", "Node4", "Node7"):
        if n not in mp:
            raise RuntimeError(f"Manca l'osso sorgente per {n}: assegnalo nella lista")
    head_node = next((n for n in ("Node21", "Node20", "Node11", "Node10") if n in mp), None)
    if head_node is None:
        raise RuntimeError("Serve almeno un osso del busto, collo o testa nella mappatura")
    act = s.glob_action or (src.animation_data.action if src.animation_data else None)
    if act is None:
        raise RuntimeError("Scegli l'action in piedi")
    W = src.matrix_world
    ref = {b.name: W @ b.matrix_local for b in src.data.bones}
    Fs = char_frame(ref[mp["Node3"]].translation.copy(), ref[mp[head_node]].translation.copy(),
                    ref[mp["Node4"]].translation.copy(), ref[mp["Node7"]].translation.copy(), up=WORLD_UP)
    M = OUTBREAK_FRAME @ Fs.transposed()
    src.animation_data_create()
    keep = src.animation_data.action
    src.animation_data.action = act
    try:
        context.scene.frame_set(s.glob_frame)
        se = src.evaluated_get(context.evaluated_depsgraph_get())
        Ws = se.matrix_world
        sp = se.pose.bones
        hs = lambda n: (Ws @ sp[mp[n]].matrix).translation.copy()
        hip_stand = hs("Node3")
        # frame del corpo intero (sinistra / su / avanti) nel frame in piedi
        Fst = char_frame(hip_stand, hs(head_node), hs("Node4"), hs("Node7"), up=WORLD_UP)
    finally:
        src.animation_data.action = keep
    # rotazione del corpo rispetto alla rest, riportata nello spazio Outbreak: H = M G^T M^T
    H = OUTBREAK_FRAME @ Fst.transposed() @ Fs @ OUTBREAK_FRAME.transposed()
    Hs = snap_rotation(H) if snap else H
    resid = math.degrees((Hs.transposed() @ H).to_quaternion().angle)
    return Hs, resid, hip_stand


def purge_old_actions(s, only_name=None):
    """Elimina le action _OB create in precedenza. only_name: solo quelle con quel nome base
    (es. 'walk_OB' elimina anche 'walk_OB.001'). Ritorna quante ne ha tolte."""
    n = 0
    if s.target is not None and s.target.animation_data and s.target.animation_data.action:
        cur = s.target.animation_data.action
        if OB_ACTION_RE.search(cur.name) and (only_name is None or cur.name.split(".")[0] == only_name
                                              or re.sub(r"\.\d+$", "", cur.name) == only_name):
            s.target.animation_data.action = None
    for a in list(bpy.data.actions):
        if not OB_ACTION_RE.search(a.name):
            continue
        if only_name is not None and re.sub(r"\.\d+$", "", a.name) != only_name:
            continue
        bpy.data.actions.remove(a)
        n += 1
    return n


LR_WARN = []          # nomi delle action in cui sinistra e destra sembrano scambiate (riempita da retarget)
SWAP_PAIRS = (("Node4", "Node7"), ("Node5", "Node8"), ("Node6", "Node9"), ("Node12", "Node16"),
              ("Node13", "Node17"), ("Node14", "Node18"), ("Node15", "Node19"))


def knee_bend_score(context, s, mp, head_node, f0, f1, nsamp=12):
    """Media della flessione dei ginocchia lungo l'avanti del personaggio (0 = gambe tese, > 0 = ginocchia
    avanti come in un corpo umano, < 0 = all'indietro). L'avanti e' ricavato da quale gamba e' SX e quale DX:
    se la mappatura e' scambiata viene girato di 180 gradi e le ginocchia risultano piegate all'indietro.
    None se mancano le ossa o le gambe non si piegano mai."""
    src = s.source
    pb = src.pose.bones
    need = ("Node3", "Node4", "Node5", "Node6", "Node7", "Node8", "Node9")
    if any(n not in mp or mp[n] not in pb for n in need) or mp.get(head_node) not in pb:
        return None
    scene = context.scene
    keep = scene.frame_current
    vals = []
    W = src.matrix_world
    try:
        for i in range(nsamp):
            f = f0 + (f1 - f0) * i / max(1, nsamp - 1)
            scene.frame_set(int(math.floor(f)), subframe=f - math.floor(f))
            P = {n: W @ pb[mp[n]].head for n in need + (head_node,)}
            fr = char_frame(P["Node3"], P[head_node], P["Node4"], P["Node7"], WORLD_UP)
            fwd = fr.col[2]
            for t, k, a in (("Node4", "Node5", "Node6"), ("Node7", "Node8", "Node9")):
                leg = (P[t] - P[k]).length
                if leg > 1e-6:
                    vals.append(((P[k] - (P[t] + P[a]) / 2).dot(fwd)) / leg)
    finally:
        scene.frame_set(keep)
    big = [v for v in vals if abs(v) > 0.08]
    if len(big) < 3:
        return None
    return sum(big) / len(big)


def retarget(context, s, act=None, use_range=None, preview=False, purge=True):
    """act: action sorgente da convertire (gia' assegnata alla sorgente);
    se None usa quella attiva. use_range: se None usa s.use_range.
    preview=True: calcola solo il frame corrente, lo mette sulla posa del rig e non crea nessuna action
    (con le correzioni degli assi scelte, anche se 'Applica correzione assi' e' spento)."""
    scene = context.scene
    src, tgt = s.source, s.target
    if src is None or tgt is None:
        raise RuntimeError("Scegli sorgente e rig Outbreak HD")
    if src == tgt:
        raise RuntimeError("Sorgente e destinazione sono la stessa armatura")
    for n in ("Node1", "Node2", "Node3", "Node4", "Node6", "Node7", "Node9"):
        if n not in tgt.data.bones:
            raise RuntimeError(f"Il rig di destinazione non ha {n}: serve il modello HD")
    if tgt.data.bones["Node2"].use_connect:
        raise RuntimeError("Node2 e' connesso a Node1, quindi non puo' muoversi in verticale. "
                           "Scollegalo (disconnect_node2.py) e riprova")
    if act is None:
        act = src.animation_data.action if src.animation_data else None
    if use_range is None:
        use_range = s.use_range
    if act is None:
        raise RuntimeError("La sorgente non ha un'animazione (action)")

    if len(s.mapping) == 0:
        fill_mapping(s)
    mp = get_mapping(s)
    for n, what in (("Node3", "bacino"), ("Node4", "coscia SX"), ("Node7", "coscia DX"),
                    ("Node6", "piede SX"), ("Node9", "piede DX")):
        if n not in mp:
            raise RuntimeError(f"Manca l'osso sorgente per {n} ({what}): assegnalo nella lista")
    head_node = next((n for n in ("Node21", "Node20", "Node11", "Node10") if n in mp), None)
    if head_node is None:
        raise RuntimeError("Serve almeno un osso del busto, collo o testa nella mappatura")

    remap = axis_remaps(s) if (preview or s.use_axis_fix) else {}
    H = global_fix_matrix(s) if (preview or s.use_global_fix) else None
    if H is not None and (abs(s.glob_x) + abs(s.glob_y) + abs(s.glob_z)) < 1e-9:
        H = None
    if not preview and purge and s.clean_old:
        purge_old_actions(s, only_name=f"{act.name}_OB")

    # --- intervallo e campionamento ------------------------------------------
    if preview:
        f0 = float(scene.frame_current)
        f1 = f0 + 1.0
    elif use_range:
        f0, f1 = float(s.frame_from), float(s.frame_to)
    else:
        f0, f1 = act.frame_range[0], act.frame_range[1]
    if f1 <= f0:
        raise RuntimeError("Intervallo di frame non valido")
    if not preview:
        try:
            sc_ = knee_bend_score(context, s, mp, head_node, f0, f1)
        except Exception:      # noqa: il controllo non deve mai bloccare la conversione
            sc_ = None
        if sc_ is not None and sc_ < -0.05 and act.name not in LR_WARN:
            LR_WARN.append(act.name)
    step_src = s.src_fps / OUT_FPS
    n_out = 1 if preview else int(math.floor((f1 - f0) / step_src + 1e-6)) + 1

    # --- posa di riferimento della sorgente (spazio mondo) -----------------
    depsgraph = context.evaluated_depsgraph_get()
    if s.ref_pose == 'REST':
        W = src.matrix_world
        ref = {b.name: W @ b.matrix_local for b in src.data.bones}
    else:
        keep_act = src.animation_data.action if src.animation_data else None
        if s.ref_action is not None:
            src.animation_data_create()
            src.animation_data.action = s.ref_action
        try:
            scene.frame_set(s.ref_frame)
            depsgraph = context.evaluated_depsgraph_get()
            se = src.evaluated_get(depsgraph)
            W = se.matrix_world
            ref = {pb.name: W @ pb.matrix for pb in se.pose.bones}
        finally:
            if s.ref_action is not None:
                src.animation_data.action = keep_act

    def src_head(m):
        return m.translation.copy()

    # Sorgente: verticale = Z del mondo (FBX e BVH in Blender sono Z-su)
    Fs = char_frame(src_head(ref[mp["Node3"]]), src_head(ref[mp[head_node]]),
                    src_head(ref[mp["Node4"]]), src_head(ref[mp["Node7"]]), up=WORLD_UP)

    # --- rest della destinazione (spazio armatura) ---------------------------
    tb = tgt.data.bones
    rest = {b.name: b.matrix_local.copy() for b in tb}
    rest_inv = {k: v.inverted() for k, v in rest.items()}
    order = sorted(tb, key=bone_depth)
    if rest["Node4"].translation.x < rest["Node7"].translation.x:
        raise RuntimeError("Node4 non e' sul lato +X: il rig non segue la convenzione Outbreak")
    Ft = OUTBREAK_FRAME
    up_t = Ft.col[1].copy()

    # M porta vettori/rotazioni dallo spazio mondo sorgente allo spazio armatura Outbreak
    M = Ft @ Fs.transposed()
    MT = M.transposed()

    # --- scala: lunghezza gamba (bacino -> media caviglie) lungo "alto" ---------
    s_up = Fs.col[1]
    s_ank = (src_head(ref[mp["Node6"]]) + src_head(ref[mp["Node9"]])) * 0.5
    s_leg = (src_head(ref[mp["Node3"]]) - s_ank).dot(s_up)
    t_ank = (rest["Node6"].translation + rest["Node9"].translation) * 0.5
    t_leg = (rest["Node3"].translation - t_ank).dot(up_t)
    if s.auto_scale:
        if s_leg <= 1e-6:
            raise RuntimeError("Non riesco a misurare la gamba della sorgente: controlla la posa di riferimento")
        scale = t_leg / s_leg
        s.scale = scale
    else:
        scale = s.scale
    rest_ankle_h = min(rest["Node6"].translation.dot(up_t), rest["Node9"].translation.dot(up_t))
    floor_h = rest["Node1"].translation.dot(up_t)

    rot_map = [(n, mp[n]) for n in ROT_NODES if n in mp and n in rest]
    ref_rot_T = {n: rot3(ref[b]).transposed() for n, b in rot_map}
    rest_rot = {n: rot3(rest[n]) for n, _b in rot_map}
    if s.align_rest:
        rq = rest_alignment(s, mp, rot_map, ref, rest, M)
        for n in rest_rot:
            if n in rq:
                rest_rot[n] = rq[n] @ rest_rot[n]
    hip_ref = src_head(ref[mp["Node3"]])
    if H is not None and s.glob_hip_valid:
        hip_ref = Vector(s.glob_hip)             # altezza del bacino nel frame in piedi: Node2 = 0 li

    # --- campionamento ------------------------------------------------------
    eul = {n: [] for n, _b in rot_map}
    prev = {}
    loc1, loc2 = [], []
    hip0 = None
    for i in range(n_out):
        t = f0 + i * step_src
        fi = int(math.floor(t + 1e-9))
        scene.frame_set(fi, subframe=max(0.0, t - fi))
        depsgraph = context.evaluated_depsgraph_get()
        se = src.evaluated_get(depsgraph)
        W = se.matrix_world
        spb = se.pose.bones

        hip_w = (W @ spb[mp["Node3"]].matrix).translation
        if hip0 is None:
            hip0 = hip_w.copy()
        d_h = M @ (hip_w - hip0) * scale
        if H is not None:
            d_h = H @ d_h
        horiz = d_h - d_h.dot(up_t) * up_t
        if s.in_place:
            horiz = Vector((0.0, 0.0, 0.0))
        v_v = M @ (hip_w - hip_ref) * scale
        if H is not None:
            v_v = H @ v_v
        vert = v_v.dot(up_t)

        des = {}
        for n, b in rot_map:
            delta = rot3(W @ spb[b].matrix) @ ref_rot_T[n]
            d_ob = M @ delta @ MT
            if H is not None:
                d_ob = H @ d_ob                        # rotazione globale del personaggio
            A = remap.get(n)
            if A is not None:
                d_ob = A @ d_ob @ A.transposed()       # correzione manuale degli assi
            des[n] = d_ob @ rest_rot[n]

        pose, basis = {}, {}
        for b in order:
            nm = b.name
            if b.parent:
                cand = pose[b.parent.name] @ rest_inv[b.parent.name] @ rest[nm]
            else:
                cand = rest[nm].copy()
            if nm == "Node1":
                want = Matrix.Translation(horiz) @ cand
            elif nm == "Node2":
                want = Matrix.Translation(vert * up_t) @ cand
            elif nm in des:
                want = Matrix.Translation(cand.translation) @ des[nm].to_4x4()
            else:
                want = cand
            pose[nm] = want
            basis[nm] = cand.inverted() @ want

        if s.ground_lock:
            ank = min(pose["Node6"].translation.dot(up_t), pose["Node9"].translation.dot(up_t))
            deficit = (rest_ankle_h - floor_h) - (ank - floor_h)
            if deficit > 0:
                vert += deficit
                cand2 = pose["Node2"] @ basis["Node2"].inverted()
                basis["Node2"] = cand2.inverted() @ (Matrix.Translation(vert * up_t) @ cand2)

        loc1.append(basis["Node1"].translation.copy())
        loc2.append(basis["Node2"].translation.copy())
        for n, _b in rot_map:
            q = basis[n].to_quaternion()
            e = q.to_euler('XYZ', prev[n]) if n in prev else q.to_euler('XYZ')
            prev[n] = e
            eul[n].append(e.copy())

    if preview:
        # la posa del frame corrente, senza action e senza keyframe
        for pb in tgt.pose.bones:
            if pb.name in ROT_NODES or pb.name in ("Node1", "Node2"):
                pb.rotation_mode = 'XYZ'
        tgt.pose.bones["Node1"].location = loc1[0]
        tgt.pose.bones["Node2"].location = loc2[0]
        for n, _b in rot_map:
            tgt.pose.bones[n].rotation_euler = eul[n][0]
        return "prova", 1, scale, [n for n in ROT_NODES if n not in mp]

    # --- scrittura dell'action -----------------------------------------------
    keep = list(range(0, n_out, s.key_step))
    if keep[-1] != n_out - 1:
        keep.append(n_out - 1)

    for pb in tgt.pose.bones:
        if pb.name in ROT_NODES or pb.name in ("Node1", "Node2"):
            pb.rotation_mode = 'XYZ'
            pb.location = (0, 0, 0)
            pb.rotation_euler = (0, 0, 0)

    name = f"{act.name}_OB"
    new_act = bpy.data.actions.new(name)
    new_act.use_fake_user = True
    tgt.animation_data_create()
    tgt.animation_data.action = new_act

    def put_loc(bone, vals):
        for ax in range(3):
            col = [vals[k][ax] for k in keep]
            if max(abs(v) for v in col) > 1e-4:
                write_curve(new_act, tgt, f'pose.bones["{bone}"].location', ax, bone, keep, col)

    put_loc("Node1", loc1)
    put_loc("Node2", loc2)
    for n, _b in rot_map:
        for ax in range(3):
            write_curve(new_act, tgt, f'pose.bones["{n}"].rotation_euler', ax, n, keep,
                        [eul[n][k][ax] for k in keep])

    scene.render.fps = OUT_FPS
    scene.render.fps_base = 1.0
    scene.frame_start = 0
    scene.frame_end = n_out - 1
    scene.frame_set(0)
    missing = [n for n in ROT_NODES if n not in mp]
    return name, n_out, scale, missing


def fill_mapping(s):
    s.mapping.clear()
    found = auto_map(s.source) if s.source else {}
    for node, label, _side, _bases in NODE_MAP:
        it = s.mapping.add()
        it.node = node
        it.label = label
        it.source = found.get(node, "")


def retarget_all(context, s):
    """Converte tutte le action della sorgente. Ritorna (convertite, saltate, scala)."""
    src = s.source
    if src is None or s.target is None:
        raise RuntimeError("Scegli sorgente e rig Outbreak HD")
    actions = find_source_actions(s)
    if not actions:
        raise RuntimeError("Non ho trovato action che animano le ossa della sorgente")

    src.animation_data_create()
    original = src.animation_data.action
    removed = purge_old_actions(s) if s.clean_old else 0
    converted, skipped, first_error, scale = [], [], None, 1.0
    try:
        for a in actions:
            src.animation_data.action = a
            try:
                name, n, scale, _missing = retarget(context, s, act=a, use_range=False, purge=False)
                converted.append((name, n))
            except RuntimeError as e:
                skipped.append(f"{a.name} ({e})")
                if first_error is None:
                    first_error = str(e)
    finally:
        src.animation_data.action = original
    if not converted:
        raise RuntimeError(first_error or "Nessuna action convertita")
    return converted, skipped, scale, removed


# ----------------------------------------------------------------------------
# Operatori
# ----------------------------------------------------------------------------
class OBR_OT_build_map(Operator):
    bl_idname = "obr.build_map"
    bl_label = "Rileva ossa"
    bl_description = "Riempie la mappatura riconoscendo i nomi delle ossa (Mixamo, BVH, UE, Rigify, Biped)"

    def execute(self, context):
        s = context.scene.obr
        if s.source is None:
            self.report({'ERROR'}, "Scegli prima l'armatura sorgente")
            return {'CANCELLED'}
        fill_mapping(s)
        n = sum(1 for it in s.mapping if it.source)
        self.report({'INFO'}, f"Riconosciute {n} ossa su {len(s.mapping)}")
        return {'FINISHED'}


PRESET_FORMAT = "outbreak_retarget_mapping"   # stesso formato del Tweaker: i file sono scambiabili
# i file salvati dalla v1.2 possono contenere "corrections": vengono ignorate


def resolve_bone(src_arm, name):
    """Trova l'osso nella sorgente: nome esatto, poi nome normalizzato
    (cosi' 'mixamorig1:Hips' trova 'mixamorig:Hips', 'Bip01 Pelvis' trova 'Bip001 Pelvis'...)."""
    if not name:
        return ""
    if src_arm is None or name in src_arm.data.bones:
        return name
    want = norm_name(name)
    for b in src_arm.data.bones:
        if norm_name(b.name) == want:
            return b.name
    return ""


class OBR_OT_save_preset(Operator, ExportHelper):
    bl_idname = "obr.save_preset"
    bl_label = "Salva mappatura"
    bl_description = "Salva la mappatura delle ossa in un file .json da riusare"
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        s = context.scene.obr
        base = s.source.name if s.source else "mappatura"
        self.filepath = bpy.path.clean_name(base) + "_to_Outbreak.json"
        return super().invoke(context, event)

    def execute(self, context):
        s = context.scene.obr
        if not len(s.mapping):
            self.report({'ERROR'}, "La mappatura e' vuota: premi prima 'Rileva ossa'")
            return {'CANCELLED'}
        data = {
            "format": PRESET_FORMAT,
            "version": 2,
            "source_rig": s.source.name if s.source else "",
            "mapping": {it.node: it.source for it in s.mapping},
            "axes": {key: list(axis_selection(s, key)) for key, _l, _n in AXIS_GROUPS},
            "align_rest": {"on": bool(s.align_rest), "scope": s.align_scope},
            "global_fix": {"on": bool(s.use_global_fix),
                           "euler_deg": [round(math.degrees(v), 3) for v in (s.glob_x, s.glob_y, s.glob_z)],
                           "hip": list(s.glob_hip) if s.glob_hip_valid else None},
            "reference": {"pose": s.ref_pose, "frame": s.ref_frame,
                          "action": s.ref_action.name if s.ref_action else ""},
        }
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except OSError as e:
            self.report({'ERROR'}, f"Impossibile salvare: {e}")
            return {'CANCELLED'}
        n = sum(1 for it in s.mapping if it.source)
        self.report({'INFO'}, f"Salvate {n} ossa in {os.path.basename(self.filepath)}")
        return {'FINISHED'}


class OBR_OT_load_preset(Operator, ImportHelper):
    bl_idname = "obr.load_preset"
    bl_label = "Carica mappatura"
    bl_description = "Carica la mappatura delle ossa da un file .json"
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def execute(self, context):
        s = context.scene.obr
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            self.report({'ERROR'}, f"File non leggibile: {e}")
            return {'CANCELLED'}
        mapping = data.get("mapping") if isinstance(data, dict) else None
        if not isinstance(data, dict) or data.get("format") != PRESET_FORMAT or not isinstance(mapping, dict):
            self.report({'ERROR'}, "Non e' un preset di Outbreak Retarget")
            return {'CANCELLED'}

        # lista completa Node3-21, poi applica il preset (le altre voci, es. Node2 e faccia, sono ignorate)
        s.mapping.clear()
        for node, label, _side, _bases in NODE_MAP:
            it = s.mapping.add()
            it.node, it.label = node, label
        found, lost = 0, []
        for it in s.mapping:
            want = mapping.get(it.node, "")
            if not isinstance(want, str):
                want = ""
            got = resolve_bone(s.source, want)
            it.source = got
            if got:
                found += 1
            elif want:
                lost.append(f"{it.node}={want}")
        axes = data.get("axes")
        axes_note = ""
        if isinstance(axes, dict):
            changed = False
            for key, _l, _n in AXIS_GROUPS:
                sel = axes.get(key)
                if (isinstance(sel, list) and len(sel) == 3 and all(c in ('X', 'Y', 'Z', '-X', '-Y', '-Z') for c in sel)
                        and len({c.lstrip('-') for c in sel}) == 3):
                    for a, c in zip(("x", "y", "z"), sel):
                        setattr(s, f"remap_{key}_{a}", c)
                    changed = changed or tuple(sel) != AXIS_ID
            if changed:
                s.use_axis_fix = True
                axes_note = ". Correzione assi del preset attivata"
        ref = data.get("reference")
        if isinstance(ref, dict) and ref.get("pose") in ('REST', 'FRAME'):
            s.ref_pose = ref["pose"]
            if isinstance(ref.get("frame"), int):
                s.ref_frame = ref["frame"]
            act_name = ref.get("action")
            s.ref_action = bpy.data.actions.get(act_name) if isinstance(act_name, str) and act_name else None
            if ref["pose"] == 'FRAME':
                axes_note += (f". Riferimento: frame {s.ref_frame}" +
                              (f" di {s.ref_action.name}" if s.ref_action else
                               (f" (action '{act_name}' non trovata)" if act_name else "")))
        gf = data.get("global_fix")
        if isinstance(gf, dict) and isinstance(gf.get("euler_deg"), list) and len(gf["euler_deg"]) == 3 \
                and all(isinstance(v, (int, float)) for v in gf["euler_deg"]):
            s.glob_x, s.glob_y, s.glob_z = (math.radians(v) for v in gf["euler_deg"])
            hp = gf.get("hip")
            if isinstance(hp, list) and len(hp) == 3 and all(isinstance(v, (int, float)) for v in hp):
                s.glob_hip, s.glob_hip_valid = hp, True
            if gf.get("on") is True:
                s.use_global_fix = True
                axes_note += ". Rotazione globale attivata"
        al = data.get("align_rest")
        if isinstance(al, dict) and al.get("on") is True and al.get("scope") in ('ARMS', 'ALL'):
            s.align_rest, s.align_scope = True, al["scope"]
            axes_note += ". 'Allinea rest' attivato"
        msg = f"Caricate {found} ossa da {os.path.basename(self.filepath)}{axes_note}"
        if lost:
            msg += f". Non trovate nella sorgente: {', '.join(lost)}"
            self.report({'WARNING'}, msg)
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


def lr_note():
    nm = ", ".join(LR_WARN[:3]) + ("..." if len(LR_WARN) > 3 else "")
    return (f". ATTENZIONE: le ginocchia si piegano all'indietro ({nm}): sinistra e destra sembrano scambiate "
            f"nella mappatura. Prova il pulsante 'Scambia SX \u2194 DX' e riconverti")


class OBR_OT_swap_lr(Operator):
    bl_idname = "obr.swap_lr"
    bl_label = "Scambia SX \u2194 DX"
    bl_description = ("Scambia le ossa sorgente di sinistra e destra (cosce, ginocchia, piedi, spalle, braccia, "
                      "avambracci, polsi). Usalo se le ginocchia o le braccia si piegano al contrario")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.obr
        it = {m.node: m for m in s.mapping}
        n = 0
        for a, b in SWAP_PAIRS:
            if a in it and b in it:
                it[a].source, it[b].source = it[b].source, it[a].source
                n += 1
        self.report({'INFO'}, f"Scambiate {n} coppie SX/DX")
        return {'FINISHED'}


class OBR_OT_retarget(Operator):
    bl_idname = "obr.retarget"
    bl_label = "Converti animazione"
    bl_description = "Crea una nuova action sul rig Outbreak HD"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.obr
        if context.object and context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        LR_WARN.clear()
        if s.all_actions:
            try:
                converted, skipped, scale, removed = retarget_all(context, s)
            except RuntimeError as e:
                self.report({'ERROR'}, str(e))
                return {'CANCELLED'}
            msg = (f"Convertite {len(converted)} action a {OUT_FPS} fps, scala {scale:.4f}: "
                   f"{', '.join(f'{nm} ({n}f)' for nm, n in converted)}")
            if removed:
                msg += f". Eliminate {removed} action _OB precedenti"
            if skipped:
                msg += f". Saltate: {'; '.join(skipped)}"
            if LR_WARN:
                msg += lr_note()
            self.report({'WARNING'} if (skipped or LR_WARN) else {'INFO'}, msg)
            return {'FINISHED'}
        try:
            name, n, scale, missing = retarget(context, s)
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        msg = f"Creata '{name}': {n} frame a {OUT_FPS} fps, scala {scale:.4f}"
        if missing:
            msg += f". Senza sorgente (restano fermi): {', '.join(missing)}"
        if LR_WARN:
            msg += lr_note()
        self.report({'WARNING'} if LR_WARN else {'INFO'}, msg)
        return {'FINISHED'}


class OBR_OT_preview(Operator):
    bl_idname = "obr.preview"
    bl_label = "Prova"
    bl_description = ("Mostra sul rig Outbreak la posa del frame corrente con le correzioni degli assi scelte, "
                      "senza creare action. Cambiando frame la posa torna a quella dell'action del rig")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.obr
        if context.object and context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        try:
            retarget(context, s, preview=True)
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Prova sul frame {context.scene.frame_current}")
        return {'FINISHED'}


class OBR_OT_preview_clear(Operator):
    bl_idname = "obr.preview_clear"
    bl_label = "Azzera posa"
    bl_description = "Rimette a zero la posa di Node1-Node21 sul rig Outbreak (dopo una prova)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.obr
        if s.target is None:
            self.report({'WARNING'}, "Scegli il rig Outbreak HD")
            return {'CANCELLED'}
        for pb in s.target.pose.bones:
            if pb.name in ROT_NODES or pb.name in ("Node1", "Node2"):
                pb.location = (0.0, 0.0, 0.0)
                pb.rotation_euler = (0.0, 0.0, 0.0)
                pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        return {'FINISHED'}


class OBR_OT_detect_global(Operator):
    bl_idname = "obr.detect_global"
    bl_label = "Rileva"
    bl_description = ("Ricava la rotazione globale dal corpo (bacino, testa, cosce) nel frame scelto: "
                      "il personaggio deve essere in piedi. Imposta anche l'altezza di riferimento di Node2")

    def execute(self, context):
        s = context.scene.obr
        if context.object and context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        try:
            Hs, resid, hip_stand = detect_global_fix(context, s, snap=False)
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        e = Hs.to_euler('XYZ')
        s.glob_x, s.glob_y, s.glob_z = e.x, e.y, e.z
        s.glob_hip, s.glob_hip_valid = hip_stand, True
        s.use_global_fix = True
        msg = (f"Rotazione globale: X {math.degrees(e.x):.0f}, Y {math.degrees(e.y):.0f}, Z {math.degrees(e.z):.0f}")
        self.report({'INFO'}, msg + ". Provala con 'Prova'")
        return {'FINISHED'}


class OBR_OT_global_reset(Operator):
    bl_idname = "obr.global_reset"
    bl_label = "Azzera rotazione"
    bl_description = "Rimette a zero la rotazione globale"

    def execute(self, context):
        s = context.scene.obr
        s.glob_x = s.glob_y = s.glob_z = 0.0
        s.glob_hip_valid = False
        s.use_global_fix = False
        return {'FINISHED'}


class OBR_OT_axes_reset(Operator):
    bl_idname = "obr.axes_reset"
    bl_label = "Azzera assi"
    bl_description = "Rimette X, Y, Z su X, Y, Z per braccia, busto e gambe (nessuna correzione)"

    def execute(self, context):
        s = context.scene.obr
        for key, _l, _n in AXIS_GROUPS:
            for a in ("x", "y", "z"):
                setattr(s, f"remap_{key}_{a}", a.upper())
        s.use_axis_fix = False
        return {'FINISHED'}


# ----------------------------------------------------------------------------
# Pannello
# ----------------------------------------------------------------------------
class OBR_PT_panel(Panel):
    bl_label = "Outbreak Retarget HD"
    bl_idname = "OBR_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "OB Retarget"

    def draw(self, context):
        s = context.scene.obr
        lay = self.layout
        col = lay.column(align=True)
        col.prop(s, "source")
        col.prop(s, "target")
        lay.operator("obr.build_map", icon='BONE_DATA')
        row = lay.row(align=True)
        row.operator("obr.load_preset", text="Carica .json", icon='FILEBROWSER')
        sub = row.row(align=True)
        sub.enabled = len(s.mapping) > 0
        sub.operator("obr.save_preset", text="Salva .json", icon='FILE_TICK')

        if len(s.mapping):
            box = lay.box()
            box.label(text="Mappatura (Node22-27 esclusi)")
            box.operator("obr.swap_lr", icon='ARROW_LEFTRIGHT')
            for it in s.mapping:
                row = box.row(align=True)
                row.alert = not it.source
                row.label(text=f"{it.node}  {it.label}")
                if s.source:
                    row.prop_search(it, "source", s.source.data, "bones", text="")
                else:
                    row.prop(it, "source", text="")

        box = lay.box()
        box.label(text="Opzioni")
        box.prop(s, "ref_pose")
        if s.ref_pose == 'FRAME':
            box.prop(s, "ref_action")
            box.prop(s, "ref_frame")
        box.prop(s, "src_fps")
        box.prop(s, "align_rest")
        if s.align_rest:
            box.prop(s, "align_scope", text="")
        box.prop(s, "clean_old")
        box.prop(s, "all_actions")
        if s.all_actions:
            box.label(text="Ogni action usa il proprio intervallo", icon='INFO')
        else:
            box.prop(s, "use_range")
            if s.use_range:
                row = box.row(align=True)
                row.prop(s, "frame_from")
                row.prop(s, "frame_to")
        box.prop(s, "auto_scale")
        row = box.row()
        row.enabled = not s.auto_scale
        row.prop(s, "scale")
        box.prop(s, "in_place")
        box.prop(s, "ground_lock")
        box.prop(s, "key_step")

        box = lay.box()
        row = box.row()
        row.prop(s, "show_axes", text="Correzione assi (manuale)",
                 icon='TRIA_DOWN' if s.show_axes else 'TRIA_RIGHT', emboss=False)
        if s.show_axes:
            box.prop(s, "use_axis_fix")
            box.label(text="Asse della sorgente usato come X / Y / Z di Outbreak:")
            for key, label, _nodes in AXIS_GROUPS:
                row = box.row(align=True)
                row.label(text=label)
                for a in ("x", "y", "z"):
                    row.prop(s, f"remap_{key}_{a}", text=a.upper())
            row = box.row(align=True)
            row.operator("obr.preview", icon='PLAY')
            row.operator("obr.preview_clear", icon='X')
            box.operator("obr.axes_reset", icon='LOOP_BACK')
            box.label(text="Prova: posa del frame corrente, nessuna action", icon='INFO')

        box = lay.box()
        row = box.row()
        row.prop(s, "show_global", text="Rotazione globale (rest)",
                 icon='TRIA_DOWN' if s.show_global else 'TRIA_RIGHT', emboss=False)
        if s.show_global:
            box.prop(s, "use_global_fix")
            row = box.row(align=True)
            row.prop(s, "glob_x")
            row.prop(s, "glob_y")
            row.prop(s, "glob_z")
            box.label(text="Per rilevarla: scegli un'action in piedi e il frame")
            box.prop(s, "glob_action")
            box.prop(s, "glob_frame")
            row = box.row(align=True)
            row.operator("obr.detect_global", icon='EYEDROPPER')
            row.operator("obr.preview", icon='PLAY')
            row.operator("obr.global_reset", icon='LOOP_BACK')
            box.label(text="Con riferimento 'Rest': ruota tutto il personaggio", icon='INFO')

        lay.separator()
        lay.operator("obr.retarget", icon='ARMATURE_DATA')
        lay.label(text="Il rig Outbreak deve essere in T-pose in rest", icon='INFO')


classes = (OBR_MapItem, OBR_Settings, OBR_OT_build_map, OBR_OT_swap_lr, OBR_OT_save_preset, OBR_OT_load_preset,
           OBR_OT_retarget, OBR_OT_preview, OBR_OT_preview_clear, OBR_OT_axes_reset,
           OBR_OT_detect_global, OBR_OT_global_reset, OBR_PT_panel)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.obr = PointerProperty(type=OBR_Settings)


def unregister():
    del bpy.types.Scene.obr
    for c in reversed(classes):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
