bl_info = {
    "name": "PS2 BIN Animation Studio",
    "author": "CarlVercetti & Claude",
    "version": (3, 6, 0),
    "blender": (3, 0, 0),
    "location": "View3D > Sidebar > BIN Studio",
    "description": "Parse .bin (header + offset table + .mot blocks), preview animations on armature (players and monsters) and save edited keyframe values back into the .bin",
    "category": "Animation",
}

import bpy
import os
import shutil
import struct
from bpy.props import StringProperty, IntProperty, BoolProperty, CollectionProperty, PointerProperty, EnumProperty
from bpy.types import Panel, Operator, PropertyGroup, UIList
from bpy_extras.io_utils import ExportHelper, ImportHelper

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


def face_decode(node_idx, idx, raw_or_float, is_float, rest):
    """Valore del file -> valore Blender (formato nuovo). rest = face_rest(...)."""
    game = float(raw_or_float) if is_float else raw_or_float / FACE_LOC_DIV
    return game - rest[idx]


def face_tangent_decode(c, is_float):
    """Tangente del file (per frame) -> pendenza Blender (unita' per frame)."""
    return float(c) if is_float else c / FACE_LOC_DIV


def face_encode(idx, value, is_float, rest):
    """Valore Blender (formato nuovo) -> valore del file (float o int16 non ancora arrotondato)."""
    game = value + rest[idx]
    return game if is_float else game * FACE_LOC_DIV

# ============================================================
# LETTURA .BIN (formato semplice: header + tabella offset + .mot)
# Stessa logica di Mots_Extractor_Motbreak.py, adattata per restare
# in memoria invece di scrivere file separati su disco.
# ============================================================

BLOCK_TYPES = (0x80000001, 0x80000002)   # 02 = chiavi int16 (0x11/0x12), 01 = chiavi float (0x22)


def _block_type(b):
    return struct.unpack_from("<I", b, 0)[0]


def _section_ids(data, desc_start):
    """
    File sp (40 sezioni) / plNN (20 sezioni): tabella delle sezioni (dimensione in parole, offset)
    a partire da 0x8; ogni sezione = record da 20 byte. ID = 100 * (sezione mod 20) + indice record.
    Ritorna {riga_tabella: (id, banco, sezione, indice)} oppure {} se il file non e' di questo tipo.
    La riga e' il numero progressivo del record dall'inizio della tabella (desc_start).
    """
    if len(data) < 16:
        return {}
    first = struct.unpack_from("<I", data, 12)[0]
    if first != desc_start or first < 16 or first > len(data) or (first - 8) % 8:
        return {}
    n = (first - 8) // 8
    if n not in (20, 40):
        return {}
    secs = [struct.unpack_from("<2I", data, 8 + 8 * k) for k in range(n)]
    pos = first
    for size_w, off in secs:                      # sezioni contigue a partire dalla tabella
        if off != pos or size_w * 4 % 20 or off + size_w * 4 > len(data):
            return {}
        pos += size_w * 4
    out, row = {}, 0
    for k, (size_w, _off) in enumerate(secs):
        bank = ("A" if k < 20 else "B") if n == 40 else "P"
        for j in range(size_w * 4 // 20):
            out[row] = (100 * (k % 20) + j, bank, k, j)
            row += 1
    return out


def _monster_sections(data, desc_start):
    """
    Bin dei mostri (emNN): tabella delle sezioni (dimensione in parole, offset) da 0x8 con un
    numero di sezioni diverso da 20/40 (es. 8), sezioni contigue da desc_start. Ogni sezione e'
    una lista piatta di puntatori (non righe da 5). Ritorna [(size_w, off), ...] o None.
    """
    if len(data) < 16 or desc_start < 16 or (desc_start - 8) % 8:
        return None
    n = (desc_start - 8) // 8
    if n in (20, 40) or n < 1:
        return None
    secs = [struct.unpack_from("<2I", data, 8 + 8 * k) for k in range(n)]
    pos = desc_start
    for size_w, off in secs:
        if off != pos or off + size_w * 4 > len(data):
            return None
        pos += size_w * 4
    return secs


def _looks_monster(data, secs):
    """
    Il formato a liste piatte si usa solo se serve davvero: i blocchi iniziano subito dopo la
    tabella e (una sezione non e' fatta di righe da 5 puntatori, oppure un blocco ha un byte di
    sezione che non e' dei personaggi). Altrimenti resta la lettura classica a righe da 5.
    """
    table_end = secs[-1][1] + secs[-1][0] * 4
    ptrs = []
    for size_w, off in secs:
        ptrs += [p for p in struct.unpack_from(f"<{size_w}I", data, off)
                 if p not in (0, 0xFFFFFFFF) and p + 20 <= len(data)
                 and struct.unpack_from("<I", data, p)[0] in BLOCK_TYPES]
    if not ptrs or min(ptrs) != table_end:
        return False
    if any(size_w % 5 for size_w, _off in secs):
        return True
    return any(data[p + 4] not in KNOWN_SECTION_BYTES for p in ptrs)


def _monster_group_size(data, secs):
    """
    Quanti puntatori consecutivi formano un'animazione (1, 2, ... 5): il gruppo piu' grande per cui
    ogni gruppo e' tutto pieno o tutto vuoto e le posizioni hanno conteggi di nodi diversi
    (es. 10+12 per e01, 12/7/4/14/16 per e43). Se nessuno va bene: 1 (un blocco = tutto il corpo).
    """
    def count_at(p):
        if p in (0, 0xFFFFFFFF) or p + 20 > len(data) or struct.unpack_from("<I", data, p)[0] not in BLOCK_TYPES:
            return None
        return struct.unpack_from("<I", data, p + 4)[0]

    lists = []
    for size_w, off in secs:
        ptrs = [count_at(p) for p in struct.unpack_from(f"<{size_w}I", data, off)]
        if any(c is not None for c in ptrs):
            lists.append(ptrs)
    for g in (5, 4, 3, 2):
        ok, full, per_pos = True, 0, [set() for _ in range(g)]
        for ptrs in lists:
            if len(ptrs) % g:
                ok = False
                break
            for i in range(0, len(ptrs), g):
                grp = ptrs[i:i + g]
                filled = [c is not None for c in grp]
                if all(filled):
                    full += 1
                    for j, c in enumerate(grp):
                        per_pos[j].add(c)
                elif any(filled):
                    ok = False
                    break
            if not ok:
                break
        if ok and full and any(per_pos[j] != per_pos[0] for j in range(1, g)):
            return g
    return 1


def _read_monster_entries(data, desc_start, secs):
    """Entry dei bin mostro: un gruppo di puntatori = un'animazione. Ogni blocco ha il nodo di
    partenza (somma dei nodi massimi delle parti precedenti, misurati su tutto il file)."""
    g = _monster_group_size(data, secs)
    groups = []                                   # (sezione, record, [(pos, ptr), ...])
    for k, (size_w, off) in enumerate(secs):
        ptrs = struct.unpack_from(f"<{size_w}I", data, off)
        for rec, i in enumerate(range(0, size_w - size_w % g, g)):
            groups.append((k, rec, list(enumerate(ptrs[i:i + g]))))

    def block_at(p):
        if p in (0, 0xFFFFFFFF) or p + 20 > len(data):
            return None
        if struct.unpack_from("<I", data, p)[0] not in BLOCK_TYPES:
            return None
        size = struct.unpack_from("<I", data, p + 8)[0]
        return size if size > 0 and p + size <= len(data) else None

    max_nodes = [0] * g
    for _k, _rec, cells in groups:
        for j, p in cells:
            if block_at(p):
                max_nodes[j] = max(max_nodes[j], struct.unpack_from("<I", data, p + 4)[0])
    starts = [sum(max_nodes[:j]) for j in range(g)]

    entries = []
    for k, rec, cells in groups:
        blocks, slots = [], []
        for j, p in cells:
            size = block_at(p)
            if size:
                blocks.append((p, size))
                slots.append(j)
        if not blocks:
            continue
        entries.append({
            "label":         f"anim_{len(entries):03d} ({len(blocks)} section)",
            "bytes":         b"".join(bytes(data[p:p + s]) for p, s in blocks),
            "section_count": len(blocks),
            "table_row":     None,               # nessuna riga da 5 puntatori: solo lettura
            "blocks":        blocks,
            "block_slots":   slots,              # posizione del blocco nel gruppo (parte 0..g-1)
            "anim_no":       len(entries),
            "anim_id":       100 * k + rec,
            "bank":          "E",
            "section":       k,
            "record":        rec,
            "monster":       True,
            "group_size":    g,
            "node_starts":   [starts[j] for j in slots],
            "part_nodes":    max_nodes,
            "table_off":     secs[k][1] + 4 * g * rec,
        })
    return entries


def read_bin_entries(path):
    """
    Legge un .bin e ritorna (entries, data) oppure None.

    entries = lista di dict:
      {"label": str, "bytes": bytes, "section_count": int,
       "table_row": int, "blocks": [(ptr, size), ...]}

    "blocks" contiene offset e dimensione, nel .bin originale, di ogni
    blocco concatenato in "bytes": serve per riscrivere le modifiche
    esattamente nella stessa posizione.

    data = bytes dell'intero .bin (copia di lavoro in memoria).
    """
    try:
        with open(path, "rb") as f:
            data = f.read()
    except Exception:
        return None

    if len(data) < 16:
        return None

    try:
        desc_start = struct.unpack_from("<I", data, 12)[0]
    except struct.error:
        return None

    if desc_start <= 0 or desc_start >= len(data):
        return None

    # --- Bin dei mostri (emNN): sezioni come liste piatte di puntatori ---
    msecs = _monster_sections(data, desc_start)
    if msecs and _looks_monster(data, msecs):
        mentries = _read_monster_entries(data, desc_start, msecs)
        if mentries:
            return mentries, data, desc_start, 0

    # --- Trova il confine della tabella (stesso algoritmo dell'extractor) ---
    animation_table = []
    min_data_offset = len(data)
    pos = desc_start

    while pos < min_data_offset:
        if pos + 20 > len(data):
            break
        record = struct.unpack_from("<IIIII", data, pos)

        for ptr in record:
            if ptr != 0xFFFFFFFF and ptr != 0:
                if ptr < min_data_offset:
                    min_data_offset = ptr

        if pos >= min_data_offset:
            break

        animation_table.append(record)
        pos += 20

    if not animation_table:
        return None

    ids_by_row = _section_ids(data, desc_start)

    # --- Estrazione: per ogni riga, concatena i blocchi validi ---
    entries = []
    for i, entry in enumerate(animation_table):
        combined = bytearray()
        blocks = []
        block_slots = []

        for slot, ptr in enumerate(entry):
            if ptr == 0xFFFFFFFF or ptr == 0 or ptr >= len(data):
                continue
            try:
                if ptr + 12 <= len(data) and struct.unpack_from("<I", data, ptr)[0] in BLOCK_TYPES:
                    size = struct.unpack_from("<I", data, ptr + 8)[0]
                    if size > 0 and (ptr + size) <= len(data):
                        combined.extend(data[ptr: ptr + size])
                        blocks.append((ptr, size))
                        block_slots.append(slot)
            except Exception:
                continue

        if combined:
            sections_in_anim = len(blocks)
            entries.append({
                "label":         f"anim_{len(entries):03d} ({sections_in_anim} section)",
                "bytes":         bytes(combined),
                "section_count": sections_in_anim,
                "table_row":     i,
                "blocks":        blocks,
                "block_slots":   block_slots,   # slot della tabella: 0 lower, 1 upper, 2 face, 3-4 hand
                "anim_no":       len(entries),
            })
            info = ids_by_row.get(i)
            if info:
                entries[-1].update(anim_id=info[0], bank=info[1], section=info[2], record=info[3])
            else:
                entries[-1].update(anim_id=None, bank=None, section=None, record=None)
            entries[-1]["monster"] = False

    if not entries:
        return None
    return entries, data, desc_start, len(animation_table)


# ============================================================
# MOT PARSER (identico a mot_viewer.py, ma prende bytes in
# memoria invece di un filepath)
# ============================================================

ROT_PRECISION      = 2607.5945876
LOC_PRECISION      = 16.0
SCL_PRECISION      = 16.0
FACE_PRECISION     = 256.0
FACE_PRECISION_ALT = 512.0

TRACK_TYPES = {
    0x001: ("scale",          0),
    0x002: ("scale",          1),
    0x004: ("scale",          2),
    0x008: ("rotation_euler", 0),
    0x010: ("rotation_euler", 1),
    0x020: ("rotation_euler", 2),
    0x040: ("location",       0),
    0x080: ("location",       1),
    0x100: ("location",       2),
}

SECTION_NODE_START = {
    0x0A: 0,
    0x0B: 10,   # UPPER con 11 nodi: Node10 -> Node20
    0x0C: 10,
    0x0D: 10,   # UPPER + 1 nodo extra: 13 nodi consecutivi, Node10 -> Node22
    0x06: 22,
}


def _disconnect_node2(arm):
    node2_y_offset = 0.0
    if "Node1" not in arm.pose.bones or "Node2" not in arm.pose.bones:
        return False, node2_y_offset
    prev_mode = arm.mode
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    eb2 = arm.data.edit_bones.get("Node2")
    if eb2:
        if eb2.use_connect:
            eb2.use_connect = False
        node2_y_offset = eb2.head.y
    bpy.ops.object.mode_set(mode=prev_mode)
    return True, node2_y_offset


def apply_mot_bytes(data, arm, node_starts=None):
    """
    Applica i bytes di un .mot (già in memoria, letto dal .bin) sull'armatura.
    Logica IDENTICA a _load_mot di mot_viewer.py: unica differenza è che
    prende 'data' direttamente invece di aprire un file.
    node_starts (mostri): nodo di partenza di ogni blocco, nell'ordine dei blocchi; in questo caso
    niente regole dei personaggi (scala facciale dei nodi 23-27, stacco di Node2).
    """
    monster = node_starts is not None
    if not arm or arm.type != 'ARMATURE':
        return False, 0

    bpy.context.scene.render.fps = 60
    bpy.context.scene.render.fps_base = 1.0

    if arm.animation_data:
        arm.animation_data_clear()

    prev_active = bpy.context.view_layer.objects.active
    prev_mode   = arm.mode
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='POSE')
    bpy.ops.pose.select_all(action='SELECT')
    bpy.ops.pose.transforms_clear()
    bpy.ops.object.mode_set(mode=prev_mode)
    bpy.context.view_layer.objects.active = prev_active

    for bone in arm.pose.bones:
        bone.rotation_mode = 'XYZ'

    if monster:
        is_hd, node2_y_offset = False, 0.0
    else:
        is_hd, node2_y_offset = _disconnect_node2(arm)
    block_no = 0

    file_size = len(data)
    pos = 0
    global_max_frame = 0
    hands_count = 0
    file_has_loop = False
    file_loop_frame = 0

    while pos + 20 <= file_size:
        h_type, h_count, h_size, h_loop, h_loopFrame = struct.unpack_from("<IIIIf", data, pos)
        if h_type not in BLOCK_TYPES or h_size == 0 or pos + h_size > file_size:
            break

        if h_loop == 1:
            file_has_loop = True
            file_loop_frame = int(h_loopFrame)

        section_byte = h_count & 0xFF

        if monster:
            node_idx = node_starts[block_no] if block_no < len(node_starts) else 0
        elif section_byte in SECTION_NODE_START:
            node_idx = SECTION_NODE_START[section_byte]
        elif section_byte == 0x04:
            node_idx = 28 if hands_count == 0 else 32
            hands_count += 1
        else:
            node_idx = 0

        node_pos = pos + 20
        section_end = pos + h_size

        for _ in range(h_count):
            if node_pos + 12 > section_end:
                break
            n_type, n_sub, n_size = struct.unpack_from("<III", data, node_pos)
            node_name = f"Node{node_idx}"

            if n_type >= 0x80000000 and n_sub > 0:
                target = None
                if arm.name == node_name:
                    target = arm
                elif node_name in arm.pose.bones:
                    target = arm.pose.bones[node_name]

                if target:
                    if hasattr(target, 'rotation_mode'):
                        target.rotation_mode = 'XYZ'

                    track_ptr = node_pos + 12
                    for _ in range(n_sub):
                        if track_ptr + 12 > section_end:
                            break
                        t_type, t_keys, t_size = struct.unpack_from("<III", data, track_ptr)
                        fmt   = (t_type >> 16) & 0xFF
                        t_id  = t_type & 0xFFF

                        if t_id in TRACK_TYPES:
                            prop, idx = TRACK_TYPES[t_id]

                            face_game = (not monster) and is_face_loc(node_idx, prop)
                            if face_game:
                                div = FACE_LOC_DIV            # unita' di gioco (scarto dalla posa a riposo)
                                face_rest_v = face_rest(arm, node_idx)[idx]
                            elif prop == "scale":
                                div = SCL_PRECISION
                            elif prop == "location":
                                div = LOC_PRECISION
                            else:
                                div = ROT_PRECISION

                            kf_size = 16 if fmt == 0x22 else (8 if fmt == 0x12 else 4)

                            for k in range(t_keys):
                                kp = track_ptr + 12 + k * kf_size
                                if kp + kf_size > len(data):
                                    break

                                c0 = c1 = 0
                                if fmt == 0x11:
                                    val, frame = struct.unpack_from("<hh", data, kp)
                                    f_val = val / div
                                elif fmt == 0x12:
                                    val, frame, c0, c1 = struct.unpack_from("<hhhh", data, kp)
                                    f_val = val / div
                                elif fmt == 0x22:
                                    vf, ff, c0, c1 = struct.unpack_from("<ffff", data, kp)
                                    frame = int(ff)
                                    f_val = vf
                                else:
                                    val, frame = struct.unpack_from("<hh", data, kp)
                                    f_val = val / div

                                write_val = f_val
                                if face_game:
                                    write_val = f_val - face_rest_v
                                if is_hd and prop == "location" and idx == 1 and node_name == "Node2":
                                    write_val = f_val - node2_y_offset

                                if prop == "location":
                                    target.location[idx] = write_val
                                elif prop == "scale":
                                    target.scale[idx] = write_val
                                else:
                                    target.rotation_euler[idx] = write_val

                                target.keyframe_insert(data_path=prop, index=idx, frame=frame)

                                if frame > global_max_frame:
                                    global_max_frame = frame

                                if not arm.animation_data or not arm.animation_data.action:
                                    pass
                                else:
                                    action = arm.animation_data.action
                                    if isinstance(target, bpy.types.Object):
                                        fc = action.fcurves.find(prop, index=idx)
                                    else:
                                        dp = f'pose.bones["{node_name}"].{prop}'
                                        fc = action.fcurves.find(dp, index=idx)
                                    if fc:
                                        for kfp in fc.keyframe_points:
                                            if abs(kfp.co[0] - frame) < 0.01:
                                                kfp.handle_left_type  = 'FREE'
                                                kfp.handle_right_type = 'FREE'
                                                tdiv = 1.0 if fmt == 0x22 else div   # float: tangenti in unita' reali
                                                dy_l = (c0 * 1.0) / tdiv
                                                dy_r = (c1 * 1.0) / tdiv
                                                kfp.handle_left[0]  = kfp.co[0] - 1.0
                                                kfp.handle_left[1]  = kfp.co[1] - dy_l
                                                kfp.handle_right[0] = kfp.co[0] + 1.0
                                                kfp.handle_right[1] = kfp.co[1] + dy_r
                                                break

                        track_ptr += t_size

            node_pos += n_size if n_size > 0 else 4
            node_idx += 1

        pos += h_size
        block_no += 1

    bpy.context.scene.frame_start   = 0
    bpy.context.scene.frame_end     = max(global_max_frame, 1)
    bpy.context.scene.frame_current = 0

    if arm.animation_data and arm.animation_data.action:
        arm.animation_data.action["capcom_loop"]       = file_has_loop
        arm.animation_data.action["capcom_loop_frame"] = file_loop_frame
        if not monster:
            mark_face_game(arm.animation_data.action)     # location del viso in unita' di gioco

    return True, global_max_frame


# ============================================================
# MOT REBUILDER (operazione inversa di apply_mot_bytes)
# Rigenera i blocchi (sezioni) di un .mot a partire dalle fcurve:
#  - tracce esistenti: vengono riscritte con TUTTI i keyframe attuali
#    (valore, frame, tangenti), quindi key aggiunte/tolte cambiano la
#    dimensione di traccia, nodo e sezione;
#  - tracce nuove (canale con keyframe ma assente nel blocco): create
#    in formato 0x12, nell'ordine standard delle tracce;
#  - tutto cio' che non viene toccato (nodi senza bone, mani, padding)
#    e' copiato byte per byte.
# ============================================================

TRACK_ORDER   = [0x001, 0x002, 0x004, 0x008, 0x010, 0x020, 0x040, 0x080, 0x100]
NEW_TRACK_FMT = 0x12
DEFAULT_VALUE = {"scale": 1.0, "rotation_euler": 0.0, "location": 0.0}
EPS           = 1e-6

# Slot della tabella (5 puntatori per riga): lower, upper, face, hand, hand
SLOT_SPECS = {
    0: ("lower", 0x0A, range(0, 10)),
    1: ("upper", 0x0C, range(10, 22)),
    2: ("face",  0x06, range(22, 28)),
}
KNOWN_SECTION_BYTES = (0x0A, 0x0B, 0x0C, 0x0D, 0x06, 0x04)
EMPTY_NODE = struct.pack("<III", 0x80000000, 0, 12)


def _clamp_i16(v):
    return max(-32768, min(32767, int(round(v))))


def _div_for(node_idx, prop, face_game=False):
    if face_game and is_face_loc(node_idx, prop):
        return FACE_LOC_DIV
    if 23 <= node_idx <= 27 and prop == "location":
        return -(FACE_PRECISION_ALT if node_idx in (24, 26) else FACE_PRECISION)
    if prop == "scale":
        return SCL_PRECISION
    if prop == "location":
        return LOC_PRECISION
    return ROT_PRECISION


def _kf_size(fmt):
    return 16 if fmt == 0x22 else (8 if fmt == 0x12 else 4)


class _RebuildCtx:
    """Stato condiviso durante la rigenerazione di un'animazione."""

    def __init__(self, arm):
        self.arm = arm
        self.block_type = 0x80000002            # tipo dei blocchi dell'animazione (01 = float)
        self.new_fmt = NEW_TRACK_FMT            # formato delle tracce create da zero
        self.action = arm.animation_data.action if (arm and arm.animation_data) else None
        self.is_hd = "Node1" in arm.pose.bones and "Node2" in arm.pose.bones
        self.node2_y_offset = 0.0
        if self.is_hd:
            b2 = arm.data.bones.get("Node2")
            if b2:
                self.node2_y_offset = b2.head_local.y
        self.face_game = action_face_game(self.action)   # location del viso in unita' di gioco
        self._cache = {}
        self.warnings = []
        self.keys_before = 0
        self.keys_after = 0
        self.tracks_new = 0
        self.tracks_const_skipped = 0

    def target(self, node_name):
        if self.arm.name == node_name:
            return self.arm
        if node_name in self.arm.pose.bones:
            return self.arm.pose.bones[node_name]
        return None

    def keys(self, target, node_name, prop, idx):
        """Lista [(frame_int, keyframe_point)] ordinata per frame, o None."""
        if isinstance(target, bpy.types.Object):
            dp = prop
        else:
            dp = f'pose.bones["{node_name}"].{prop}'
        key = (dp, idx)
        if key not in self._cache:
            fc = self.action.fcurves.find(dp, index=idx) if self.action else None
            if fc and len(fc.keyframe_points) > 0:
                by_frame = {}
                for kp in fc.keyframe_points:
                    by_frame[int(round(kp.co[0]))] = kp
                self._cache[key] = [(f, by_frame[f]) for f in sorted(by_frame)]
            else:
                self._cache[key] = None
        return self._cache[key]

    def file_value(self, node_name, prop, idx, kp):
        v = kp.co[1]
        # Ripristina l'offset visivo di Node2.LOC_Y (modelli HD)
        if self.is_hd and prop == "location" and idx == 1 and node_name == "Node2":
            v += self.node2_y_offset
        # formato nuovo: torna alla posizione assoluta del viso (scarto + riposo)
        if self.face_game and prop == "location" and node_name.startswith("Node"):
            n = int(node_name[4:])
            if n in FACE_LOC_NODES:
                v += face_rest(self.arm, n)[idx]
        return v

    def div(self, node_idx, prop):
        return _div_for(node_idx, prop, self.face_game)


def _is_default_constant(prop, keys):
    d = DEFAULT_VALUE[prop]
    return all(abs(kp.co[1] - d) < EPS for _, kp in keys)


def _encode_keys(ctx, fmt, keys, node_name, prop, idx, div):
    out = bytearray()
    tdiv = 1.0 if fmt == 0x22 else div           # float: tangenti in unita' reali per frame
    for frame, kp in keys:
        value = ctx.file_value(node_name, prop, idx, kp)

        dxl = kp.co[0] - kp.handle_left[0]
        c0 = ((kp.co[1] - kp.handle_left[1]) * tdiv / dxl) if dxl != 0 else 0.0
        dxr = kp.handle_right[0] - kp.co[0]
        c1 = ((kp.handle_right[1] - kp.co[1]) * tdiv / dxr) if dxr != 0 else 0.0

        if fmt == 0x22:
            out += struct.pack("<ffff", value, float(frame), c0, c1)
        elif fmt == 0x12:
            out += struct.pack("<hhhh", _clamp_i16(value * div), _clamp_i16(frame),
                               _clamp_i16(c0), _clamp_i16(c1))
        else:
            # 0x11 e formati sconosciuti da 4 byte: solo valore e frame
            out += struct.pack("<hh", _clamp_i16(value * div), _clamp_i16(frame))
    return bytes(out)


def _make_track(t_type, nkeys, key_bytes, tail=b""):
    return struct.pack("<III", t_type, nkeys, 12 + len(key_bytes) + len(tail)) + key_bytes + tail


def _rebuild_node(ctx, data, node_pos, node_end, n_type, n_sub, node_idx):
    """Ritorna i byte aggiornati di un nodo (stessa posizione logica)."""
    node_name = f"Node{node_idx}"
    raw = bytes(data[node_pos:node_end])

    if n_type < 0x80000000 or node_end - node_pos < 12:
        return raw
    target = ctx.target(node_name)
    if target is None:
        return raw

    # --- tracce esistenti ---
    parsed = []   # (t_id, t_type, t_keys, pos, size)
    track_ptr = node_pos + 12
    for _ in range(n_sub):
        if track_ptr + 12 > node_end:
            break
        t_type, t_keys, t_size = struct.unpack_from("<III", data, track_ptr)
        if t_size < 12 or track_ptr + t_size > node_end:
            break
        parsed.append((t_type & 0xFFF, t_type, t_keys, track_ptr, t_size))
        track_ptr += t_size
    node_tail = bytes(data[track_ptr:node_end])
    unparsed = n_sub - len(parsed)

    final = []        # [(t_id, bytes)] nell'ordine in cui verranno scritte
    existing = set()
    for t_id, t_type, t_keys, tpos, tsize in parsed:
        existing.add(t_id)
        ctx.keys_before += t_keys
        if t_id in TRACK_TYPES:
            prop, idx = TRACK_TYPES[t_id]
            keys = ctx.keys(target, node_name, prop, idx)
            if keys:
                fmt = (t_type >> 16) & 0xFF
                used = 12 + t_keys * _kf_size(fmt)
                tail = bytes(data[tpos + used: tpos + tsize]) if tsize > used else b""
                kb = _encode_keys(ctx, fmt, keys, node_name, prop, idx, ctx.div(node_idx, prop))
                final.append((t_id, _make_track(t_type, len(keys), kb, tail)))
                ctx.keys_after += len(keys)
                continue
            ctx.warnings.append(f"{node_name} {prop}[{idx}]: nessun keyframe, traccia lasciata com'era")
        final.append((t_id, bytes(data[tpos:tpos + tsize])))
        ctx.keys_after += t_keys

    # --- tracce nuove (canali con keyframe ma senza traccia nel blocco) ---
    new_flags = 0
    for t_id in TRACK_ORDER:
        if t_id in existing:
            continue
        prop, idx = TRACK_TYPES[t_id]
        keys = ctx.keys(target, node_name, prop, idx)
        if not keys:
            continue
        if _is_default_constant(prop, keys):
            ctx.tracks_const_skipped += 1
            continue
        kb = _encode_keys(ctx, ctx.new_fmt, keys, node_name, prop, idx, ctx.div(node_idx, prop))
        t_type = 0x80000000 | (ctx.new_fmt << 16) | t_id
        pos = len(final)
        for i, (eid, _b) in enumerate(final):
            if eid > t_id:
                pos = i
                break
        final.insert(pos, (t_id, _make_track(t_type, len(keys), kb)))
        new_flags |= t_id
        ctx.tracks_new += 1
        ctx.keys_after += len(keys)

    body = b"".join(b for _, b in final)
    header = struct.pack("<III", n_type | new_flags, len(final) + unparsed,
                         12 + len(body) + len(node_tail))
    return header + body + node_tail


def rebuild_mot_sections(data, ctx):
    """
    Ripercorre i blocchi di 'data' (bytes concatenati di una entry) e ne
    rigenera ognuno dalle fcurve.
    Ritorna (lista_byte_per_sezione, True se ha consumato tutti i byte).
    """
    sections = []
    size = len(data)
    pos = 0
    hands_count = 0

    while pos + 20 <= size:
        h_type, h_count, h_size, _l, _lf = struct.unpack_from("<IIIIf", data, pos)
        if h_type not in BLOCK_TYPES or h_size == 0 or pos + h_size > size:
            break

        section_byte = h_count & 0xFF
        if section_byte in SECTION_NODE_START:
            node_idx = SECTION_NODE_START[section_byte]
        elif section_byte == 0x04:
            node_idx = 28 if hands_count == 0 else 32
            hands_count += 1
        else:
            node_idx = 0

        # tracce nuove: float (0x22) nei blocchi di tipo 01, int16 (0x12) in quelli di tipo 02
        ctx.new_fmt = 0x22 if h_type == 0x80000001 else NEW_TRACK_FMT

        section_end = pos + h_size
        node_pos = pos + 20
        body = bytearray()
        for _ in range(h_count):
            if node_pos + 12 > section_end:
                break
            n_type, n_sub, n_size = struct.unpack_from("<III", data, node_pos)
            span = n_size if n_size > 0 else 4
            node_end = min(node_pos + span, section_end)
            body += _rebuild_node(ctx, data, node_pos, node_end, n_type, n_sub, node_idx)
            node_pos += span
            node_idx += 1

        trailing = bytes(data[min(node_pos, section_end):section_end])
        header = bytearray(data[pos:pos + 20])
        struct.pack_into("<I", header, 8, 20 + len(body) + len(trailing))
        sections.append(bytes(header) + bytes(body) + trailing)
        pos += h_size

    return sections, pos == size


def _build_new_section(ctx, slot, loop_bytes, frame_start, frame_end):
    """
    Crea da zero un blocco mancante (lower/upper/face) dalle fcurve.
    Ritorna None se non c'e' nessun keyframe significativo da scrivere.
    loop_bytes = 8 byte (loop + loopFrame) copiati dagli altri blocchi dell'animazione.
    Per l'upper le rotazioni dei bone Node3-21 vengono sempre scritte
    (come fa l'exporter), con 2 key di default se il canale e' vuoto.
    """
    _name, _sec_byte, nodes = SLOT_SPECS[slot]
    sec_byte = SLOT_SPECS[slot][1]
    body = bytearray()
    real = False

    for node_idx in nodes:
        node_name = f"Node{node_idx}"
        target = ctx.target(node_name)
        tracks = bytearray()
        flags = 0
        count = 0

        if target is not None:
            for t_id in TRACK_ORDER:
                prop, idx = TRACK_TYPES[t_id]
                keys = ctx.keys(target, node_name, prop, idx)
                const = (not keys) or _is_default_constant(prop, keys)
                force = (slot == 1 and 3 <= node_idx <= 21 and prop == "rotation_euler")
                if const and not force:
                    if keys:
                        ctx.tracks_const_skipped += 1
                    continue

                t_type = 0x80000000 | (ctx.new_fmt << 16) | t_id
                if const:
                    if ctx.new_fmt == 0x22:
                        kb = (struct.pack("<ffff", 0.0, float(frame_start), 0.0, 0.0) +
                              struct.pack("<ffff", 0.0, float(frame_end), 0.0, 0.0))
                    else:
                        kb = (struct.pack("<hhhh", 0, _clamp_i16(frame_start), 0, 0) +
                              struct.pack("<hhhh", 0, _clamp_i16(frame_end), 0, 0))
                    nkeys = 2
                else:
                    kb = _encode_keys(ctx, ctx.new_fmt, keys, node_name, prop, idx,
                                      ctx.div(node_idx, prop))
                    nkeys = len(keys)
                    real = True
                    ctx.tracks_new += 1
                    ctx.keys_after += nkeys
                tracks += _make_track(t_type, nkeys, kb)
                flags |= t_id
                count += 1

        if count:
            body += struct.pack("<III", 0x80000000 | flags, count, 12 + len(tracks)) + bytes(tracks)
        else:
            body += EMPTY_NODE

    if not real:
        return None
    header = struct.pack("<III", ctx.block_type, len(nodes), 20 + len(body)) + loop_bytes
    # h_count: per il blocco usiamo il numero di nodi (0x0A, 0x0C, 0x06)
    assert len(nodes) == sec_byte
    return header + bytes(body)


def _get_active_armature():
    obj = bpy.context.active_object
    if obj and obj.type == 'ARMATURE':
        return obj
    for o in bpy.context.selected_objects:
        if o.type == 'ARMATURE':
            return o
    arm = bpy.data.objects.get("Node2") or bpy.data.objects.get("Node0")
    if arm and arm.type == 'ARMATURE':
        return arm
    for o in bpy.data.objects:
        if o.type == 'ARMATURE':
            return o
    return None


# ============================================================
# PROPRIETÀ E STATO
# ============================================================

class BINRowItem(PropertyGroup):
    label: StringProperty(name="Animazione")
    tip: StringProperty(name="Dettagli")
    row_index: IntProperty()
    modified: BoolProperty(
        name="Modificata",
        description="Modificata in memoria e non ancora salvata su disco",
        default=False,
    )


def _on_row_selection(self, context):
    sc = context.scene
    if getattr(sc, "bin_studio_loading", False):
        return
    try:
        bpy.ops.binstudio.load_motion_row()
    except Exception as e:
        print("[BIN Studio] Errore caricamento animazione:", e)


def _on_row_selection2(self, context):
    sc = context.scene
    if getattr(sc, "bin_studio_loading", False):
        return
    try:
        bpy.ops.binstudio.load_motion_row2()
    except Exception as e:
        print("[BIN Studio] Errore anteprima bin secondario:", e)


class BINSTUDIO_UL_rows(UIList):
    def draw_item(self, ctx, layout, data, item, icon, active_data, active_prop, index):
        prefix = "* " if item.modified else ""
        layout.label(text=prefix + item.label, icon="ANIM")


def _draw_details(layout, rows, index):
    """Dettagli (offset e dimensione di ogni blocco) dell'animazione selezionata."""
    if not rows or not (0 <= index < len(rows)):
        return
    col = layout.column(align=True)
    for line in rows[index].tip.split("\n"):
        col.label(text=line)


class BINStudioMultiItem(PropertyGroup):
    label: StringProperty()
    path: StringProperty()
    kind: StringProperty()                    # "FULL" o "PARTIAL"
    include: BoolProperty(name="Includi", default=True)


class BINStudioProps(PropertyGroup):
    bin_path: StringProperty(
        name="File .bin",
        description="File .bin da analizzare",
        subtype='FILE_PATH'
    )
    rows: CollectionProperty(type=BINRowItem)
    row_index: IntProperty(default=0, update=_on_row_selection)
    autoplay: BoolProperty(name="Autoplay", default=True)

    # --- bin secondario (sorgente) ---
    bin2_path: StringProperty(
        name="Bin secondario",
        description="Secondo .bin (opzionale) da cui prendere animazioni per il principale",
        subtype='FILE_PATH'
    )
    rows2: CollectionProperty(type=BINRowItem)
    row_index2: IntProperty(default=0, update=_on_row_selection2)
    multi_dir: StringProperty(
        name="Cartella bin",
        description="Cartella con i .bin in cui cercare l'animazione (senza sottocartelle)",
        subtype='DIR_PATH'
    )
    multi_out_dir: StringProperty(
        name="Cartella output",
        description="Cartella in cui salvare i bin modificati (se e' quella dei bin originali, li sovrascrive)",
        subtype='DIR_PATH'
    )
    multi_rows: CollectionProperty(type=BINStudioMultiItem)
    multi_index: IntProperty(default=0)

    loop_on: BoolProperty(
        name="Loop",
        description="Animazione in loop (campo loop nell'header dei blocchi)",
        default=False,
    )
    loop_frame: IntProperty(
        name="Frame di loop",
        description="Frame a cui l'animazione torna quando arriva alla fine (loopFrame nell'header dei blocchi)",
        default=0, min=0,
    )
    delete_slot: EnumProperty(
        name="Blocco",
        description="Blocco dell'animazione in anteprima da eliminare",
        items=lambda self, context: _delete_block_items(self, context),
    )
    face_src: EnumProperty(
        name="Face da",
        description="Animazione dello stesso bin da cui prendere il face",
        items=lambda self, context: _face_src_items(self, context),
    )
    face_mode: EnumProperty(
        name="Modo",
        items=[
            ('LINK', "Collega", "Lo slot face punta allo stesso blocco dell'altra animazione (condiviso, il file "
                                "non cresce; modificandolo cambia in entrambe)"),
            ('COPY', "Copia", "Duplica il blocco in coda al file, con il loop dell'animazione in anteprima "
                              "(indipendente)"),
        ],
        default='LINK',
    )
    replace_scope: EnumProperty(
        name="Sostituisci",
        description="Quali blocchi dell'animazione del principale vengono sostituiti",
        items=[
            ('ALL',   "Tutto",       "Tutti i blocchi dell'animazione sorgente (lower, upper, face, hand)"),
            ('LOWER', "Solo lower",  "Solo il blocco lower"),
            ('UPPER', "Solo upper",  "Solo il blocco upper"),
            ('FACE',  "Solo face",   "Solo il blocco face"),
        ],
        default='ALL',
    )


CACHED_ENTRIES = None  # lista di dict {"label","bytes","section_count","table_row","blocks"}
CACHED_BIN     = None  # bytearray: copia di lavoro in memoria dell'intero .bin


CACHED_DESC_START = 0  # offset della tabella dei puntatori nel .bin
CACHED_TABLE_ROWS = 0  # numero di righe della tabella (5 puntatori da 4 byte ciascuna)

CACHED2_ENTRIES = None  # bin secondario (sola lettura): stesse entry del principale
CACHED2_BIN     = None
SHOWING_SRC     = False  # True se l'armatura mostra un'animazione del bin secondario

MONSTER_MSG = "bin di mostri: per ora solo lettura e anteprima"


def _is_monster(entries):
    return bool(entries) and bool(entries[0].get("monster"))


def _monster_guard(op, secondary=False):
    """True (ed errore riportato) se il bin principale (o il secondario) e' un bin di mostri."""
    if _is_monster(CACHED_ENTRIES) or (secondary and _is_monster(CACHED2_ENTRIES)):
        op.report({'ERROR'}, MONSTER_MSG[0].upper() + MONSTER_MSG[1:] + ".")
        return True
    return False


def _rebuild_entry_bytes(entry):
    """Ricostruisce entry['bytes'] dalla copia in memoria del .bin."""
    entry["bytes"] = b"".join(bytes(CACHED_BIN[p:p + s]) for p, s in entry["blocks"])


PART_OF_SB = {0x0A: "lower", 0x0B: "upper", 0x0C: "upper", 0x0D: "upper", 0x06: "face", 0x04: "hand"}


def _entry_parts(e):
    """Per ogni blocco dell'animazione: la parte (lower/upper/face/hand) secondo il byte della sezione,
    NON secondo lo slot della tabella (es. in sp_029 ID 0x193 un lower sta nello slot hand1)."""
    out, off = [], 0
    for _p, size in e["blocks"]:
        out.append(PART_OF_SB.get(e["bytes"][off + 4], "?"))
        off += size
    return out


def _row_label(e):
    idp = f"0x{e['anim_id']:03X} [{e['bank']}] " if e.get("anim_id") is not None else ""
    tys = {struct.unpack_from("<I", e["bytes"], sum(sz for _p, sz in e["blocks"][:i]))[0]
           for i in range(len(e["blocks"]))}
    t1 = (" [tipo 01]" if tys == {0x80000001} else " [tipo 01+02]" if len(tys) > 1 else "")
    e["label"] = f"{idp}anim_{e['anim_no']:03d} ({e['section_count']} section){t1}"
    return f"{e['label']}  [{len(e['bytes'])}B]  @0x{e['blocks'][0][0]:X}"


def _row_tip(e):
    """Tooltip: offset (esadecimale) e dimensione di ogni blocco dell'animazione."""
    if e.get("monster"):
        g = e["group_size"]
        lines = [f"{e['label']}  (mostro, sola lettura)",
                 f"ID 0x{e['anim_id']:X} ({e['anim_id']}) - banco E, sezione {e['section']}, record {e['record']}",
                 f"{g} puntatori per animazione @0x{e['table_off']:X}; nodi per parte: "
                 + ", ".join(str(n) for n in e["part_nodes"])]
        off = 0
        for slot, start, (ptr, size) in zip(e["block_slots"], e["node_starts"], e["blocks"]):
            cnt = struct.unpack_from("<I", e["bytes"], off + 4)[0]
            typ = " [tipo 01]" if struct.unpack_from("<I", e["bytes"], off)[0] == 0x80000001 else ""
            lines.append(f"parte {slot + 1}: Node{start}-Node{start + cnt - 1} ({cnt} nodi){typ}"
                         f"  @0x{ptr:X}  ({size} byte, fine 0x{ptr + size:X})")
            off += size
        return "\n".join(lines)
    lines = [f"{e['label']}  (riga tabella {e['table_row']})"]
    if e.get("anim_id") is not None:
        lines.append(f"ID 0x{e['anim_id']:X} ({e['anim_id']}) - banco {e['bank']}, sezione {e['section']}, record {e['record']}")
    for slot, part, (ptr, size) in zip(e["block_slots"], _entry_parts(e), e["blocks"]):
        name = part if part != "?" else f"slot{slot}"
        if SLOT_NAMES[slot] != part and part != "?":
            name += f" (slot {SLOT_NAMES[slot]})"
        lines.append(f"{name}: @0x{ptr:X}  ({size} byte, fine 0x{ptr + size:X})")
    return "\n".join(lines)


def _set_row(item, e):
    item.label = _row_label(e)
    item.tip = _row_tip(e)


def _read_slot(row, slot):
    """Puntatore grezzo (0xFFFFFFFF = vuoto) dello slot 'slot' della riga 'row'."""
    off = CACHED_DESC_START + 20 * row + 4 * slot
    return struct.unpack_from("<I", CACHED_BIN, off)[0]


def _entry_loop(entry):
    """(loop attivo, frame di loop) letti dall'header dei blocchi dell'animazione (come apply_mot_bytes)."""
    on, fr = False, 0
    for ptr, _s in entry["blocks"]:
        if ptr + 20 > len(CACHED_BIN):
            continue
        lp, lf = struct.unpack_from("<If", CACHED_BIN, ptr + 12)
        if lp == 1:
            on, fr = True, int(lf)
    return on, fr


def _sync_loop_props(props, entry):
    on, fr = _entry_loop(entry)
    props.loop_on = on
    props.loop_frame = max(0, fr)


def _apply_edits(edits, creates, row, cur_entry):
    """
    Applica al .bin in memoria:
      edits   = {ptr_originale: (vecchia_size, nuovi_byte)}  blocchi riscritti
      creates = {slot: byte}  blocchi nuovi per la riga 'row' (aggiunti in coda al file)
    Come lo swapper: il primo blocco resta dov'e', i blocchi dopo un blocco
    che cambia lunghezza scorrono, nessun allineamento. I 5 puntatori di ogni
    riga della tabella vengono riscritti una volta sola per campo.
    Aggiorna offset/size dei blocchi di TUTTE le entry in cache.
    """
    global CACHED_BIN
    old = CACHED_BIN
    table_end = CACHED_DESC_START + 20 * CACHED_TABLE_ROWS

    items = sorted(edits.items())
    if items and items[0][0] < table_end:
        raise ValueError("un blocco da riscrivere si trova prima della fine della tabella")

    out = bytearray()
    cur = 0
    deltas = []
    for ptr, (old_size, new) in items:
        if ptr < cur:
            raise ValueError("blocchi sovrapposti")
        out += old[cur:ptr]
        out += new
        cur = ptr + old_size
        deltas.append((ptr, len(new) - old_size))
    out += old[cur:]

    def remap(p):
        return p + sum(d for q, d in deltas if q < p)

    # --- tabella: ogni puntatore valido viene rimappato una sola volta ---
    old_len = len(old)
    for r in range(CACHED_TABLE_ROWS):
        for j in range(5):
            off = CACHED_DESC_START + 20 * r + 4 * j
            v = struct.unpack_from("<I", out, off)[0]
            if v in (0, 0xFFFFFFFF) or v >= old_len:
                continue
            struct.pack_into("<I", out, off, remap(v))

    # --- cache: nuovi offset/size per tutte le entry ---
    for e in CACHED_ENTRIES:
        e["blocks"] = [(remap(p), len(edits[p][1]) if p in edits else s) for p, s in e["blocks"]]

    # --- blocchi mancanti: in coda al file + puntatore nello slot ---
    created = {}
    for slot in sorted(creates):
        new_ptr = len(out)
        out += creates[slot]
        struct.pack_into("<I", out, CACHED_DESC_START + 20 * row + 4 * slot, new_ptr)
        created[slot] = (new_ptr, len(creates[slot]))
    if created:
        pairs = [(s, b) for s, b in zip(cur_entry["block_slots"], cur_entry["blocks"]) if s not in created]
        pairs += list(created.items())
        pairs.sort(key=lambda t: t[0])
        cur_entry["block_slots"] = [s for s, _b in pairs]
        cur_entry["blocks"] = [b for _s, b in pairs]
        cur_entry["section_count"] = len(pairs)

    CACHED_BIN = out
    for e in CACHED_ENTRIES:
        _rebuild_entry_bytes(e)


SLOT_NAMES = ["lower", "upper", "face", "hand", "hand"]


def _parse_mot_sections(mot):
    """
    Divide un .mot nelle sue sezioni e le assegna agli slot della tabella:
    0x0A -> lower, 0x0B/0x0C/0x0D -> upper, 0x06 -> face, 0x04 -> prima hand (slot 3)
    e seconda hand (slot 4). Ritorna {slot: byte_sezione} (byte invariati).
    Solleva ValueError se il file non e' valido o contiene tipi non gestiti (mostri).
    """
    size = len(mot)
    if size < 20:
        raise ValueError("file .mot troppo corto")
    slots = {}
    pos = 0
    hands = 0
    while pos < size:
        if pos + 20 > size:
            raise ValueError("dati finali non validi nel .mot")
        h_type, h_count, h_size, _l, _lf = struct.unpack_from("<IIIIf", mot, pos)
        if h_type not in BLOCK_TYPES or h_size < 20 or pos + h_size > size:
            raise ValueError(f"sezione non valida all'offset {pos}")
        sb = h_count & 0xFF
        if sb == 0x0A:
            slot = 0
        elif sb in (0x0B, 0x0C, 0x0D):
            slot = 1
        elif sb == 0x06:
            slot = 2
        elif sb == 0x04:
            slot = 3 + hands
            hands += 1
            if slot > 4:
                raise ValueError("il .mot contiene piu' di 2 blocchi hand")
        else:
            raise ValueError(f"tipo di sezione 0x{sb:02X} non gestito (animazione mostro?)")
        if slot in slots:
            raise ValueError(f"il .mot contiene due sezioni per lo slot {SLOT_NAMES[slot]}")
        slots[slot] = bytes(mot[pos:pos + h_size])
        pos += h_size
    return slots


def _table_cell_counts():
    """{puntatore: quante celle della tabella lo usano} (per riconoscere i blocchi condivisi)."""
    counts = {}
    for r in range(CACHED_TABLE_ROWS):
        for j in range(5):
            v = struct.unpack_from("<I", CACHED_BIN, CACHED_DESC_START + 20 * r + 4 * j)[0]
            if v not in (0, 0xFFFFFFFF):
                counts[v] = counts.get(v, 0) + 1
    return counts


_DELETE_ITEMS = [("-1", "(nessun blocco)", "")]    # l'elenco deve restare referenziato (limite di Blender)


def _delete_block_items(self, context):
    """Voci del menu 'Elimina blocco': i blocchi dell'animazione selezionata nel bin principale."""
    global _DELETE_ITEMS
    items = []
    try:
        props = context.scene.bin_studio
        if CACHED_ENTRIES and CACHED_BIN is not None and props.rows:
            e = CACHED_ENTRIES[max(0, min(props.row_index, len(CACHED_ENTRIES) - 1))]
            if e.get("monster"):
                raise ValueError(MONSTER_MSG)
            counts = _table_cell_counts()
            for slot, part, (ptr, size) in zip(e["block_slots"], _entry_parts(e), e["blocks"]):
                shared = "  [condiviso]" if counts.get(ptr, 0) > 1 else ""
                items.append((str(slot), f"{part} (slot {SLOT_NAMES[slot]}) @0x{ptr:X} - {size} B{shared}",
                              "Elimina questo blocco dall'animazione"))
    except Exception:
        items = []
    _DELETE_ITEMS = items or [("-1", "(nessun blocco)", "")]
    return _DELETE_ITEMS


def delete_block(idx, slot):
    """
    Elimina dal bin in memoria il blocco 'slot' dell'animazione CACHED_ENTRIES[idx]:
    scrive FFFFFFFF nello slot della tabella e, se nessun'altra riga usa il blocco, toglie i suoi
    byte dal file riscrivendo gli offset successivi. Un blocco condiviso resta nel file.
    Se era l'ultimo blocco l'animazione viene tolta da CACHED_ENTRIES.
    Ritorna un dict {part, size, shared, removed_entry}. Lancia ValueError se non si puo'.
    """
    entry = CACHED_ENTRIES[idx]
    if entry.get("monster"):
        raise ValueError(MONSTER_MSG)
    row = entry["table_row"]
    if slot not in entry["block_slots"]:
        raise ValueError("il blocco scelto non fa piu' parte dell'animazione")
    if not all(CACHED_BIN[p + 4] in KNOWN_SECTION_BYTES for p, _s in entry["blocks"]):
        raise ValueError("animazione di tipo mostro: non gestita")
    k = entry["block_slots"].index(slot)
    ptr, size = entry["blocks"][k]
    if _read_slot(row, slot) != ptr:
        raise ValueError("la tabella non corrisponde al blocco: operazione annullata")
    part = _entry_parts(entry)[k]
    shared = _table_cell_counts().get(ptr, 0) > 1
    last = len(entry["blocks"]) == 1

    struct.pack_into("<I", CACHED_BIN, CACHED_DESC_START + 20 * row + 4 * slot, 0xFFFFFFFF)
    keep = [(sl, b) for sl, b in zip(entry["block_slots"], entry["blocks"]) if sl != slot]
    entry["block_slots"] = [sl for sl, _b in keep]
    entry["blocks"] = [b for _sl, b in keep]
    entry["section_count"] = len(keep)
    if shared:
        _rebuild_entry_bytes(entry)                         # i byte restano nel file: li usano altre righe
    else:
        _apply_edits({ptr: (size, b"")}, {}, row, entry)    # toglie il blocco, riscrive gli offset
    if last:
        CACHED_ENTRIES.remove(entry)
    return {"part": part, "size": size, "shared": shared, "removed_entry": last}


def plan_replace(mot, entry, row, only_slots=None):
    """
    Prepara la sostituzione dell'animazione 'entry' (riga 'row') con le sezioni di 'mot'
    (un .mot oppure i byte di un'animazione di un altro .bin).
    - le sezioni sostituiscono i blocchi degli slot corrispondenti (byte invariati);
    - only_slots=None: sostituzione totale; gli slot che 'mot' non ha restano com'erano ma
      con loop/loopFrame di 'mot';
    - only_slots={slot,...}: sostituzione parziale; si usano solo quegli slot e il blocco
      nuovo prende il loop/loopFrame dell'animazione di destinazione;
    - slot di destinazione vuoto (FFFFFFFF): blocco nuovo in coda al file + puntatore;
    - blocco da cambiare condiviso con altre righe, o non riconosciuto: NON lo tocco, il blocco
      nuovo va in coda al file e cambia solo il puntatore di questa riga.
    Ritorna (edits, creates, warnings, info) da passare a _apply_edits.
    """
    if entry.get("monster"):
        raise ValueError(MONSTER_MSG)
    new_slots = _parse_mot_sections(mot)
    if not all(CACHED_BIN[p + 4] in KNOWN_SECTION_BYTES for p, _s in entry["blocks"]):
        raise ValueError("animazione di tipo mostro: non gestita")

    first_ptr = entry["blocks"][0][0]
    if only_slots is None:
        loop_bytes = next(iter(new_slots.values()))[12:20]
        fix_kept = True
    else:
        missing = [s for s in sorted(only_slots) if s not in new_slots]
        new_slots = {s: b for s, b in new_slots.items() if s in only_slots}
        if not new_slots:
            raise ValueError("l'animazione sorgente non ha il blocco " +
                             ", ".join(SLOT_NAMES[s] for s in missing))
        loop_bytes = bytes(CACHED_BIN[first_ptr + 12:first_ptr + 20])
        new_slots = {s: b[:12] + loop_bytes + b[20:] for s, b in new_slots.items()}
        fix_kept = False

    # Slot reali della destinazione: un blocco puo' stare in uno slot "non suo" (es. un lower nello
    # slot hand1): si sostituisce quello, senza creare un duplicato nello slot canonico.
    present = {}
    for sl, part in zip(entry["block_slots"], _entry_parts(entry)):
        present.setdefault(part, []).append(sl)
    taken, remap_slot = set(), {}
    for c in sorted(new_slots):
        part = PART_OF_SB[new_slots[c][4]]
        existing = present.get(part, [])
        k = (c - 3) if part == "hand" else 0
        if len(existing) > k and existing[k] not in taken:
            t = existing[k]
        else:
            order = [3, 4, 0, 1, 2] if part == "hand" else [c] + [x for x in (0, 1, 2, 3, 4) if x != c]
            free = [x for x in order if x not in taken and _read_slot(row, x) in (0, 0xFFFFFFFF)]
            if not free:
                raise ValueError(f"nessuno slot libero per il blocco {part}")
            t = free[0]
        taken.add(t)
        remap_slot[c] = t
    new_slots = {remap_slot[c]: b for c, b in new_slots.items()}
    names = {}
    for t, b in new_slots.items():
        names[t] = PART_OF_SB[b[4]]
    for sl, part in zip(entry["block_slots"], _entry_parts(entry)):
        names.setdefault(sl, part)

    desired = dict(new_slots)         # slot -> byte del blocco da scrivere
    loop_fixed = []
    if fix_kept:
        for slot, (ptr, size) in zip(entry["block_slots"], entry["blocks"]):
            if slot in new_slots:
                continue
            blk = bytes(CACHED_BIN[ptr:ptr + size])
            if blk[12:20] != loop_bytes:
                desired[slot] = blk[:12] + loop_bytes + blk[20:]
                loop_fixed.append(slot)

    counts = _table_cell_counts()
    known = dict(zip(entry["block_slots"], entry["blocks"]))
    edits, creates, warnings = {}, {}, []
    isolated, added = [], []
    for slot, newb in desired.items():
        cur = _read_slot(row, slot)
        if cur in (0, 0xFFFFFFFF):
            creates[slot] = newb                         # slot vuoto: blocco nuovo in coda
            added.append(slot)
            continue
        pair = known.get(slot)
        if pair is None or pair[0] != cur:
            creates[slot] = newb                         # blocco non riconosciuto: non lo modifico
            warnings.append(f"{names.get(slot, SLOT_NAMES[slot])}: blocco non riconosciuto, sostituito con uno nuovo in coda")
            continue
        if counts.get(cur, 0) > 1:
            creates[slot] = newb                         # condiviso: isolo
            isolated.append(slot)
            continue
        ptr, size = pair
        if bytes(CACHED_BIN[ptr:ptr + size]) != newb:
            edits[ptr] = (size, newb)

    info = {"replaced": sorted(new_slots), "kept": sorted(set(entry["block_slots"]) - set(new_slots)),
            "isolated": isolated, "loop_fixed": loop_fixed, "added": added, "names": names}
    return edits, creates, warnings, info


# ============================================================
# OPERATORI
# ============================================================

class BINSTUDIO_OT_load_bin(Operator):
    bl_idname = "binstudio.load_bin"
    bl_label  = "Analizza .bin"

    def execute(self, context):
        global CACHED_ENTRIES, CACHED_BIN, CACHED_DESC_START, CACHED_TABLE_ROWS
        sc = context.scene
        props = sc.bin_studio
        path = bpy.path.abspath(props.bin_path)

        if not os.path.isfile(path):
            self.report({'ERROR'}, "Seleziona un file .bin valido.")
            return {'CANCELLED'}

        result = read_bin_entries(path)
        if not result:
            self.report({'ERROR'}, "Nessuna animazione trovata in questo .bin.")
            return {'CANCELLED'}

        CACHED_ENTRIES, data, CACHED_DESC_START, CACHED_TABLE_ROWS = result
        CACHED_BIN = bytearray(data)

        props.rows.clear()
        for e in CACHED_ENTRIES:
            item = props.rows.add()
            _set_row(item, e)
            item.row_index = e["table_row"] if e["table_row"] is not None else -1   # mostri: nessuna riga da 5
            item.modified = False

        props.row_index = 0
        self.report({'INFO'}, f"Trovate {len(CACHED_ENTRIES)} animazioni nel .bin")
        return {'FINISHED'}


class BINSTUDIO_OT_load_motion_row(Operator):
    bl_idname = "binstudio.load_motion_row"
    bl_label  = "Carica Animazione"

    def execute(self, context):
        global CACHED_ENTRIES, SHOWING_SRC
        sc = context.scene
        props = sc.bin_studio
        arm = _get_active_armature()

        if not arm:
            self.report({'ERROR'}, "Nessuna armatura trovata in scena!")
            return {'CANCELLED'}

        if not CACHED_ENTRIES or not props.rows:
            return {'CANCELLED'}

        idx = max(0, min(props.row_index, len(CACHED_ENTRIES) - 1))
        entry = CACHED_ENTRIES[idx]

        sc.bin_studio_loading = True
        try:
            ok, max_frame = apply_mot_bytes(entry["bytes"], arm, entry.get("node_starts"))
            if ok and props.autoplay and not context.screen.is_animation_playing:
                bpy.ops.screen.animation_cancel(restore_frame=False)
                context.scene.frame_current = 0
                bpy.ops.screen.animation_play()
        finally:
            sc.bin_studio_loading = False

        if not ok:
            self.report({'ERROR'}, "Caricamento fallito")
            return {'CANCELLED'}

        SHOWING_SRC = False
        _sync_loop_props(props, entry)
        self.report({'INFO'}, f"{entry['label']}: {max_frame} frames")
        return {'FINISHED'}


class BINSTUDIO_OT_step_row(Operator):
    bl_idname = "binstudio.step_row"
    bl_label  = "Step"
    delta: IntProperty(default=1)

    def execute(self, context):
        props = context.scene.bin_studio
        n = len(props.rows)
        if not n:
            return {'CANCELLED'}
        props.row_index = (props.row_index + self.delta) % n
        return {'FINISHED'}


class BINSTUDIO_OT_save_anim(Operator):
    bl_idname = "binstudio.save_anim"
    bl_label  = "Salva animazione"
    bl_description = (
        "Riscrive nel .bin in memoria l'animazione selezionata partendo dai keyframe attuali "
        "(valori, key aggiunte/tolte, tracce nuove, blocchi mancanti) e aggiorna gli offset. "
        "Temporaneo: il file su disco non viene toccato"
    )

    def execute(self, context):
        global CACHED_ENTRIES, CACHED_BIN
        props = context.scene.bin_studio

        if not CACHED_ENTRIES or CACHED_BIN is None or not props.rows:
            self.report({'ERROR'}, "Nessun .bin caricato.")
            return {'CANCELLED'}
        if _show_src_guard(self) or _monster_guard(self):
            return {'CANCELLED'}

        arm = _get_active_armature()
        if not arm:
            self.report({'ERROR'}, "Nessuna armatura trovata in scena!")
            return {'CANCELLED'}

        idx = max(0, min(props.row_index, len(CACHED_ENTRIES) - 1))
        entry = CACHED_ENTRIES[idx]

        ctx = _RebuildCtx(arm)
        if not ctx.action:
            self.report({'ERROR'}, "L'armatura non ha nessuna animazione da salvare.")
            return {'CANCELLED'}

        # --- 1) rigenera i blocchi esistenti ---
        sections, complete = rebuild_mot_sections(entry["bytes"], ctx)
        ctx.block_type = _block_type(entry["bytes"])      # blocchi nuovi: stesso tipo del primo blocco
        ctx.new_fmt = 0x22 if ctx.block_type == 0x80000001 else NEW_TRACK_FMT
        if not complete or len(sections) != len(entry["blocks"]):
            self.report({'ERROR'}, "Struttura del blocco non riconosciuta: salvataggio annullato.")
            return {'CANCELLED'}

        edits = {}
        for (ptr, size), new in zip(entry["blocks"], sections):
            if bytes(CACHED_BIN[ptr:ptr + size]) != new:
                edits[ptr] = (size, new)

        # --- 2) blocchi mancanti (slot 0 lower, 1 upper, 2 face con puntatore FFFFFFFF) ---
        creates = {}
        row = entry["table_row"]
        scene = context.scene
        first_ptr = entry["blocks"][0][0]
        loop_bytes = bytes(CACHED_BIN[first_ptr + 12:first_ptr + 20])
        is_known = all(CACHED_BIN[p + 4] in KNOWN_SECTION_BYTES for p, _s in entry["blocks"])
        parts_here = set(_entry_parts(entry))
        for slot in (0, 1, 2):
            if _read_slot(row, slot) not in (0, 0xFFFFFFFF):
                continue   # slot occupato (anche se il blocco non e' tra quelli riconosciuti)
            if SLOT_SPECS[slot][0] in parts_here:
                continue   # la parte esiste gia' in un altro slot (es. lower nello slot hand1)
            sec = _build_new_section(ctx, slot, loop_bytes, scene.frame_start, scene.frame_end)
            if not sec:
                continue
            if not is_known:
                ctx.warnings.append(f"blocco {SLOT_SPECS[slot][0]} non creato: animazione di tipo non gestito")
                continue
            creates[slot] = sec

        warnings = list(ctx.warnings)
        if ctx.tracks_const_skipped:
            warnings.append(f"{ctx.tracks_const_skipped} canali con keyframe tutti al valore di default ignorati")

        if not edits and not creates:
            self.report({'INFO'}, f"{entry['label']}: nessuna differenza da salvare.")
            if warnings:
                self.report({'WARNING'}, " | ".join(warnings[:6]))
            return {'FINISHED'}

        # --- 3) applica al .bin in memoria: scorrimento blocchi + puntatori ---
        changed_ptrs = set(edits)
        shared = [i for i, e in enumerate(CACHED_ENTRIES)
                  if i != idx and any(p in changed_ptrs for p, _s in e["blocks"])]
        try:
            _apply_edits(edits, creates, row, entry)
        except ValueError as ex:
            self.report({'ERROR'}, f"Salvataggio annullato: {ex}")
            return {'CANCELLED'}

        for i in [idx] + shared:
            if i < len(props.rows):
                props.rows[i].modified = True
        for i, e in enumerate(CACHED_ENTRIES):
            if i < len(props.rows):
                _set_row(props.rows[i], e)

        parts = [f"{entry['label']}: {len(edits)} blocchi riscritti",
                 f"keyframe {ctx.keys_before} -> {ctx.keys_after}"]
        if ctx.tracks_new:
            parts.append(f"{ctx.tracks_new} tracce nuove")
        if creates:
            parts.append("blocchi creati: " + ", ".join(SLOT_SPECS[s][0] for s in sorted(creates)))
        if shared:
            parts.append("blocchi condivisi, cambiate anche le anim: " + ", ".join(str(i) for i in shared))
        self.report({'INFO'}, " | ".join(parts))
        if warnings:
            self.report({'WARNING'}, " | ".join(warnings[:6]))
        return {'FINISHED'}


# ============================================================
# NEW FACE: blocco face per un'animazione che non ce l'ha
# ============================================================

# viso neutro (unita' di gioco, valori tipici dei blocchi originali): (nodo, track_id, valore)
NEUTRAL_FACE = {
    23: [(0x040, 3.0), (0x080, 7.5), (0x100, 8.0)],
    24: [(0x040, 3.0), (0x080, 7.0), (0x100, 8.0)],
    25: [(0x040, -3.0), (0x080, 7.5), (0x100, 8.0)],
    26: [(0x040, -3.0), (0x080, 7.0), (0x100, 8.0)],
    27: [(0x008, 0.0)],
}


def _entry_max_frame(data):
    """Ultimo frame usato dalle chiavi di un'animazione (byte concatenati dei blocchi)."""
    mx, pos = 0, 0
    while pos + 20 <= len(data):
        h_type, h_count, h_size = struct.unpack_from("<III", data, pos)
        if h_type not in BLOCK_TYPES or h_size < 20 or pos + h_size > len(data):
            break
        node_pos, end = pos + 20, pos + h_size
        for _ in range(h_count & 0xFF):
            if node_pos + 12 > end:
                break
            n_type, n_sub, n_size = struct.unpack_from("<III", data, node_pos)
            tp = node_pos + 12
            if n_type >= 0x80000000:
                for _ in range(n_sub):
                    if tp + 12 > end:
                        break
                    t_type, t_keys, t_size = struct.unpack_from("<III", data, tp)
                    fmt = (t_type >> 16) & 0xFF
                    ks = _kf_size(fmt)
                    for k in range(t_keys):
                        kp = tp + 12 + k * ks
                        if kp + ks > end:
                            break
                        if fmt == 0x22:
                            mx = max(mx, int(struct.unpack_from("<f", data, kp + 4)[0]))
                        else:
                            mx = max(mx, struct.unpack_from("<h", data, kp + 2)[0])
                    tp += t_size if t_size >= 12 else 12
            node_pos += n_size if n_size > 0 else 4
        pos += h_size
    return mx


def build_neutral_face(block_type, last_frame, loop_bytes):
    """Blocco face (0x06, Node22-27) con il viso neutro: 2 chiavi per canale (frame 0 e ultimo)."""
    use_float = block_type == 0x80000001
    fmt = 0x22 if use_float else 0x12
    last = max(1, int(last_frame))
    body = bytearray(EMPTY_NODE)                       # Node22 (occhi): mai animato nel gioco
    for n in range(23, 28):
        tracks, flags = bytearray(), 0
        for tid, val in NEUTRAL_FACE[n]:
            prop = TRACK_TYPES[tid][0]
            if use_float:
                kb = struct.pack("<ffff", val, 0.0, 0.0, 0.0) + struct.pack("<ffff", val, float(last), 0.0, 0.0)
            else:
                raw = _clamp_i16(val * (FACE_LOC_DIV if prop == "location" else ROT_PRECISION))
                kb = struct.pack("<hhhh", raw, 0, 0, 0) + struct.pack("<hhhh", raw, _clamp_i16(last), 0, 0)
            tracks += _make_track(0x80000000 | (fmt << 16) | tid, 2, kb)
            flags |= tid
        body += struct.pack("<III", 0x80000000 | flags, len(NEUTRAL_FACE[n]), 12 + len(tracks)) + tracks
    return struct.pack("<III", block_type, 0x06, 20 + len(body)) + loop_bytes + bytes(body)


def _has_face_curves(arm):
    action = arm.animation_data.action if (arm and arm.animation_data) else None
    if not action:
        return False
    heads = tuple(f'pose.bones["Node{n}"].' for n in range(22, 28))
    return any(fc.data_path.startswith(heads) and len(fc.keyframe_points) for fc in action.fcurves)


class BINSTUDIO_OT_new_face(Operator):
    bl_idname = "binstudio.new_face"
    bl_label = "New face"
    bl_description = (
        "Crea il blocco face per l'animazione in anteprima, se non ce l'ha: usa i keyframe del viso "
        "presenti sul rig (es. fatti con OB Face), altrimenti un viso neutro (sopracciglia 7.5, "
        "palpebre 7.0, bocca chiusa). Il blocco va in coda al file. Temporaneo: il file su disco non viene toccato"
    )

    def execute(self, context):
        props = context.scene.bin_studio
        if not CACHED_ENTRIES or CACHED_BIN is None or not props.rows:
            self.report({'ERROR'}, "Nessun .bin caricato.")
            return {'CANCELLED'}
        if _show_src_guard(self) or _monster_guard(self):
            return {'CANCELLED'}
        idx = max(0, min(props.row_index, len(CACHED_ENTRIES) - 1))
        entry = CACHED_ENTRIES[idx]
        row = entry["table_row"]
        if "face" in _entry_parts(entry):
            self.report({'WARNING'}, f"{entry['label']}: ha gia' un blocco face.")
            return {'CANCELLED'}
        if not all(CACHED_BIN[p + 4] in KNOWN_SECTION_BYTES for p, _s in entry["blocks"]):
            self.report({'ERROR'}, "Animazione di tipo non gestito.")
            return {'CANCELLED'}
        if _read_slot(row, 2) not in (0, 0xFFFFFFFF):
            self.report({'ERROR'}, "Lo slot face della riga e' occupato da un altro blocco.")
            return {'CANCELLED'}

        first_ptr = entry["blocks"][0][0]
        loop_bytes = bytes(CACHED_BIN[first_ptr + 12:first_ptr + 20])
        block_type = _block_type(entry["bytes"])
        last = _entry_max_frame(entry["bytes"])
        arm = _get_active_armature()

        block, source = None, "viso neutro"
        if arm and _has_face_curves(arm):
            ctx = _RebuildCtx(arm)
            ctx.block_type = block_type
            ctx.new_fmt = 0x22 if block_type == 0x80000001 else NEW_TRACK_FMT
            block = _build_new_section(ctx, 2, loop_bytes, 0, last)
            source = "keyframe del rig" + ("" if ctx.face_game else " (scala vecchia)")
        if block is None:
            block, source = build_neutral_face(block_type, last, loop_bytes), "viso neutro"

        label = entry["label"]
        try:
            _apply_edits({}, {2: block}, row, entry)
        except ValueError as ex:
            self.report({'ERROR'}, f"New face annullato: {ex}")
            return {'CANCELLED'}
        props.rows[idx].modified = True
        for i, e in enumerate(CACHED_ENTRIES):
            if i < len(props.rows):
                _set_row(props.rows[i], e)
        self.report({'INFO'}, f"{label}: blocco face creato ({source}, {len(block)} byte, frame 0-{last}) "
                              f"@0x{entry['blocks'][entry['block_slots'].index(2)][0]:X}")
        if source == "viso neutro":
            try:
                bpy.ops.binstudio.load_motion_row()
            except Exception as ex:
                self.report({'WARNING'}, f"Blocco creato ma anteprima non ricaricata: {ex}")
        return {'FINISHED'}


# ============================================================
# ASSEGNA FACE: il face di un'animazione a un'altra dello stesso bin
# ============================================================

_FACE_SRC_ITEMS = [("-1", "(nessuna animazione con face)", "")]


def _face_of(e):
    """(slot, ptr, size) del blocco face dell'animazione, o None."""
    for slot, part, (ptr, size) in zip(e["block_slots"], _entry_parts(e), e["blocks"]):
        if part == "face":
            return slot, ptr, size
    return None


def _face_src_items(self, context):
    global _FACE_SRC_ITEMS
    items = []
    try:
        props = context.scene.bin_studio
        if CACHED_ENTRIES and CACHED_BIN is not None and not _is_monster(CACHED_ENTRIES):
            cur = max(0, min(props.row_index, len(CACHED_ENTRIES) - 1))
            cur_face = _face_of(CACHED_ENTRIES[cur])
            for i, e in enumerate(CACHED_ENTRIES):
                f = _face_of(e)
                if i == cur or f is None:
                    continue
                same = "  [gia' collegato]" if cur_face and cur_face[1] == f[1] else ""
                items.append((str(i), f"{e['label']} - face @0x{f[1]:X}{same}",
                              f"Face di {e['label']}: {f[2]} byte, ultimo frame {_entry_max_frame(bytes(CACHED_BIN[f[1]:f[1] + f[2]]))}"))
    except Exception:
        items = []
    _FACE_SRC_ITEMS = items or [("-1", "(nessuna animazione con face)", "")]
    return _FACE_SRC_ITEMS


def assign_face(dst_idx, src_idx, mode):
    """
    Il face di CACHED_ENTRIES[src_idx] va a CACHED_ENTRIES[dst_idx].
    LINK: lo slot face di dst punta allo stesso blocco (condiviso). COPY: copia in coda al file con il
    loop di dst. Il face vecchio di dst viene tolto dal file se nessun'altra animazione lo usa,
    altrimenti si scollega solo il puntatore. Ritorna un dict con l'esito. ValueError se non si puo'.
    """
    dst, src = CACHED_ENTRIES[dst_idx], CACHED_ENTRIES[src_idx]
    if dst.get("monster") or src.get("monster"):
        raise ValueError(MONSTER_MSG)
    if dst_idx == src_idx:
        raise ValueError("scegli un'altra animazione")
    sf = _face_of(src)
    if sf is None:
        raise ValueError("l'animazione scelta non ha un blocco face")
    if not all(CACHED_BIN[p + 4] in KNOWN_SECTION_BYTES for p, _s in dst["blocks"]):
        raise ValueError("animazione di tipo non gestito")
    _s_slot, s_ptr, s_size = sf
    row = dst["table_row"]
    old = _face_of(dst)
    if old is not None:
        slot, o_ptr, o_size = old
        if _read_slot(row, slot) != o_ptr:
            raise ValueError("la tabella non corrisponde al blocco: operazione annullata")
        if mode == 'LINK' and o_ptr == s_ptr:
            return {"already": True}
    else:
        slot, o_ptr, o_size = 2, None, 0
        if _read_slot(row, 2) not in (0, 0xFFFFFFFF):
            raise ValueError("lo slot face della riga e' occupato da un altro blocco")

    src_block = bytes(CACHED_BIN[s_ptr:s_ptr + s_size])
    others = [(p, sz) for (p, sz), part in zip(dst["blocks"], _entry_parts(dst)) if part != "face"]
    old_shared = o_ptr is not None and _table_cell_counts().get(o_ptr, 0) > 1
    remove_old = {o_ptr: (o_size, b"")} if (o_ptr is not None and not old_shared) else {}
    dst_last = max((_entry_max_frame(bytes(CACHED_BIN[p:p + sz])) for p, sz in others), default=None)
    src_last = _entry_max_frame(src_block)

    if mode == 'LINK':
        struct.pack_into("<I", CACHED_BIN, CACHED_DESC_START + 20 * row + 4 * slot, s_ptr)
        pairs = [(sl, b) for sl, b in zip(dst["block_slots"], dst["blocks"]) if sl != slot]
        pairs.append((slot, (s_ptr, s_size)))
        pairs.sort(key=lambda t: t[0])
        dst["block_slots"] = [sl for sl, _b in pairs]
        dst["blocks"] = [b for _sl, b in pairs]
        dst["section_count"] = len(pairs)
        if remove_old:
            _apply_edits(remove_old, {}, row, dst)       # face vecchio non piu' usato: via dal file
        else:
            _rebuild_entry_bytes(dst)
    else:
        newb = src_block
        if others:
            lp = bytes(CACHED_BIN[others[0][0] + 12:others[0][0] + 20])
            newb = src_block[:12] + lp + src_block[20:]
        _apply_edits(remove_old, {slot: newb}, row, dst)
    return {"already": False, "slot": slot, "old": o_ptr is not None, "old_shared": old_shared,
            "removed": o_size if remove_old else 0, "src_last": src_last, "dst_last": dst_last,
            "size": s_size}


class BINSTUDIO_OT_assign_face(Operator):
    bl_idname = "binstudio.assign_face"
    bl_label = "Assegna face"
    bl_description = (
        "Da' all'animazione in anteprima il face dell'animazione scelta nel menu (stesso bin). "
        "Collega: stesso blocco, condiviso. Copia: blocco duplicato e indipendente. Il face vecchio "
        "viene tolto dal file se non lo usa nessun'altra animazione. Temporaneo: il file su disco non viene toccato"
    )

    def execute(self, context):
        props = context.scene.bin_studio
        if not CACHED_ENTRIES or CACHED_BIN is None or not props.rows:
            self.report({'ERROR'}, "Nessun .bin caricato.")
            return {'CANCELLED'}
        if _show_src_guard(self) or _monster_guard(self):
            return {'CANCELLED'}
        try:
            src_idx = int(props.face_src)
        except (TypeError, ValueError):
            src_idx = -1
        if not (0 <= src_idx < len(CACHED_ENTRIES)):
            self.report({'ERROR'}, "Scegli l'animazione da cui prendere il face.")
            return {'CANCELLED'}
        dst_idx = max(0, min(props.row_index, len(CACHED_ENTRIES) - 1))
        dst_label, src_label = CACHED_ENTRIES[dst_idx]["label"], CACHED_ENTRIES[src_idx]["label"]
        try:
            info = assign_face(dst_idx, src_idx, props.face_mode)
        except ValueError as ex:
            self.report({'ERROR'}, f"Assegna face annullato: {ex}")
            return {'CANCELLED'}
        if info["already"]:
            self.report({'INFO'}, f"{dst_label}: usa gia' il face di {src_label}.")
            return {'FINISHED'}

        props.rows[dst_idx].modified = True
        for i, e in enumerate(CACHED_ENTRIES):
            if i < len(props.rows):
                _set_row(props.rows[i], e)
        how = "collegato (condiviso)" if props.face_mode == 'LINK' else f"copiato ({info['size']} byte in coda)"
        msg = f"{dst_label} <- face di {src_label}: {how}"
        if info["old"]:
            msg += (" | face vecchio scollegato (usato da altre animazioni)" if info["old_shared"]
                    else f" | face vecchio tolto dal file ({info['removed']} byte)")
        self.report({'INFO'}, msg)
        if info["dst_last"] is not None and info["src_last"] != info["dst_last"]:
            self.report({'WARNING'}, f"Durate diverse: il face arriva al frame {info['src_last']}, "
                                     f"l'animazione al frame {info['dst_last']}.")
        try:
            bpy.ops.binstudio.load_motion_row()
        except Exception as ex:
            self.report({'WARNING'}, f"Face assegnato ma anteprima non ricaricata: {ex}")
        return {'FINISHED'}


class BINSTUDIO_OT_use_current_frame(Operator):
    bl_idname = "binstudio.use_current_frame"
    bl_label  = "Frame attuale"
    bl_description = "Copia il frame attuale della timeline nel campo 'Frame di loop'"

    def execute(self, context):
        context.scene.bin_studio.loop_frame = max(0, int(context.scene.frame_current))
        return {'FINISHED'}


class BINSTUDIO_OT_set_loop(Operator):
    bl_idname = "binstudio.set_loop"
    bl_label  = "Imposta loop"
    bl_description = (
        "Scrive loop e frame di loop nell'header di tutti i blocchi dell'animazione in anteprima "
        "(lower, upper, face, hand). La dimensione dei blocchi non cambia. "
        "Temporaneo: il file su disco non viene toccato"
    )

    def execute(self, context):
        props = context.scene.bin_studio
        if not CACHED_ENTRIES or CACHED_BIN is None or not props.rows:
            self.report({'ERROR'}, "Nessun .bin caricato.")
            return {'CANCELLED'}
        if _show_src_guard(self) or _monster_guard(self):
            return {'CANCELLED'}
        idx = max(0, min(props.row_index, len(CACHED_ENTRIES) - 1))
        entry = CACHED_ENTRIES[idx]

        on = bool(props.loop_on)
        frame = int(props.loop_frame) if on else 0
        loop_val = 1 if on else 0
        new = struct.pack("<If", loop_val, float(frame))

        ptrs = [p for p, _s in entry["blocks"]]
        changed = [p for p in ptrs if bytes(CACHED_BIN[p + 12:p + 20]) != new]
        if not changed:
            self.report({'INFO'}, f"{entry['label']}: il loop e' gia' cosi'.")
            return {'FINISHED'}
        for p in changed:
            CACHED_BIN[p + 12:p + 20] = new

        shared = []
        for i, e in enumerate(CACHED_ENTRIES):
            if any(p in changed for p, _s in e["blocks"]):
                _rebuild_entry_bytes(e)
                if i != idx:
                    shared.append(i)
                if i < len(props.rows):
                    props.rows[i].modified = True

        # anteprima: aggiorna i dati letti dall'exporter/Mot Tweaker
        arm = _get_active_armature()
        if arm and arm.animation_data and arm.animation_data.action:
            arm.animation_data.action["capcom_loop"] = on
            arm.animation_data.action["capcom_loop_frame"] = frame

        msg = (f"{entry['label']}: loop attivo, frame {frame}" if on else f"{entry['label']}: loop disattivato")
        msg += f" ({len(changed)} blocchi)"
        if shared:
            msg += " | blocchi condivisi, cambiate anche le anim: " + ", ".join(str(i) for i in shared)
        self.report({'INFO'}, msg)
        last = context.scene.frame_end
        if on and frame >= last:
            self.report({'WARNING'}, f"Il frame di loop ({frame}) e' oltre l'ultimo frame dell'animazione ({last}).")
        return {'FINISHED'}


class BINSTUDIO_OT_replace_mot(Operator, ImportHelper):
    bl_idname = "binstudio.replace_mot"
    bl_label  = "Replace (.mot)"
    bl_description = (
        "Sostituisce l'animazione selezionata con un file .mot. Le sezioni presenti nel .mot "
        "(lower, upper, face, hand) sostituiscono quelle originali; le altre restano. "
        "Gli offset del .bin vengono ricalcolati. Temporaneo: il file su disco non viene toccato"
    )

    filename_ext = ".mot"
    filter_glob: StringProperty(default="*.mot", options={'HIDDEN'})

    def invoke(self, context, event):
        props = context.scene.bin_studio
        if CACHED_BIN is None or not props.rows:
            self.report({'ERROR'}, "Nessun .bin caricato.")
            return {'CANCELLED'}
        if _show_src_guard(self) or _monster_guard(self):
            return {'CANCELLED'}
        folder = os.path.dirname(bpy.path.abspath(props.bin_path))
        if folder:
            self.filepath = folder + os.sep
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        global CACHED_ENTRIES, CACHED_BIN
        props = context.scene.bin_studio

        if not CACHED_ENTRIES or CACHED_BIN is None or not props.rows:
            self.report({'ERROR'}, "Nessun .bin caricato.")
            return {'CANCELLED'}

        if _show_src_guard(self) or _monster_guard(self):
            return {'CANCELLED'}

        idx = max(0, min(props.row_index, len(CACHED_ENTRIES) - 1))
        entry = CACHED_ENTRIES[idx]
        row = entry["table_row"]

        try:
            with open(self.filepath, "rb") as f:
                mot = f.read()
        except Exception as ex:
            self.report({'ERROR'}, f"Impossibile leggere il .mot: {ex}")
            return {'CANCELLED'}

        try:
            edits, creates, warnings, info = plan_replace(mot, entry, row)
        except ValueError as ex:
            self.report({'ERROR'}, f"Replace annullato: {ex}")
            return {'CANCELLED'}

        if not edits and not creates:
            self.report({'INFO'}, f"{entry['label']}: il .mot e' identico all'animazione attuale.")
            return {'FINISHED'}

        label = entry["label"]
        try:
            _apply_edits(edits, creates, row, entry)
        except ValueError as ex:
            self.report({'ERROR'}, f"Replace annullato: {ex}")
            return {'CANCELLED'}

        props.rows[idx].modified = True
        for i, e in enumerate(CACHED_ENTRIES):
            if i < len(props.rows):
                _set_row(props.rows[i], e)

        names = lambda slots: ", ".join(info["names"].get(s, SLOT_NAMES[s]) for s in slots) or "-"
        parts = [f"{label}: sostituiti [{names(info['replaced'])}]", f"mantenuti [{names(info['kept'])}]"]
        if info["isolated"]:
            parts.append(f"blocchi condivisi isolati [{names(info['isolated'])}] (le altre anim non cambiano)")
        if info["loop_fixed"]:
            parts.append(f"loop aggiornato su [{names(info['loop_fixed'])}]")
        self.report({'INFO'}, " | ".join(parts))
        if warnings:
            self.report({'WARNING'}, " | ".join(warnings[:6]))

        # Mostra subito la nuova animazione
        try:
            bpy.ops.binstudio.load_motion_row()
        except Exception as ex:
            self.report({'WARNING'}, f"Animazione sostituita ma non ricaricata: {ex}")
        return {'FINISHED'}


SCOPE_SLOTS = {'ALL': None, 'LOWER': {0}, 'UPPER': {1}, 'FACE': {2}}
SCOPE_NAMES = {'ALL': "tutto", 'LOWER': "solo lower", 'UPPER': "solo upper", 'FACE': "solo face"}


def _show_src_guard(op):
    """True (e errore riportato) se l'armatura sta mostrando un'animazione del bin secondario."""
    if SHOWING_SRC:
        op.report({'ERROR'}, "Stai visualizzando un'animazione del bin secondario: "
                             "seleziona (o ricarica) un'animazione del bin principale.")
        return True
    return False


class BINSTUDIO_OT_load_bin2(Operator):
    bl_idname = "binstudio.load_bin2"
    bl_label  = "Analizza bin secondario"
    bl_description = "Legge il bin secondario (sola lettura, usato come sorgente di animazioni)"

    def execute(self, context):
        global CACHED2_ENTRIES, CACHED2_BIN
        sc = context.scene
        props = sc.bin_studio
        path = bpy.path.abspath(props.bin2_path)

        if not os.path.isfile(path):
            self.report({'ERROR'}, "Seleziona un file .bin secondario valido.")
            return {'CANCELLED'}

        result = read_bin_entries(path)
        if not result:
            self.report({'ERROR'}, "Nessuna animazione trovata nel bin secondario.")
            return {'CANCELLED'}

        CACHED2_ENTRIES, data, _ds, _nr = result
        CACHED2_BIN = bytes(data)

        props.rows2.clear()
        for e in CACHED2_ENTRIES:
            item = props.rows2.add()
            _set_row(item, e)
            item.row_index = e["table_row"] if e["table_row"] is not None else -1   # mostri: nessuna riga da 5
            item.modified = False

        sc.bin_studio_loading = True      # non far partire l'anteprima da sola
        try:
            props.row_index2 = 0
        finally:
            sc.bin_studio_loading = False
        self.report({'INFO'}, f"Bin secondario: {len(CACHED2_ENTRIES)} animazioni")
        return {'FINISHED'}


class BINSTUDIO_OT_load_motion_row2(Operator):
    bl_idname = "binstudio.load_motion_row2"
    bl_label  = "Anteprima (bin secondario)"
    bl_description = "Carica sull'armatura l'animazione selezionata nel bin secondario"

    def execute(self, context):
        global SHOWING_SRC
        sc = context.scene
        props = sc.bin_studio
        arm = _get_active_armature()

        if not arm:
            self.report({'ERROR'}, "Nessuna armatura trovata in scena!")
            return {'CANCELLED'}
        if not CACHED2_ENTRIES or not props.rows2:
            return {'CANCELLED'}

        idx = max(0, min(props.row_index2, len(CACHED2_ENTRIES) - 1))
        entry = CACHED2_ENTRIES[idx]

        sc.bin_studio_loading = True
        try:
            ok, max_frame = apply_mot_bytes(entry["bytes"], arm, entry.get("node_starts"))
            if ok and props.autoplay and not context.screen.is_animation_playing:
                bpy.ops.screen.animation_cancel(restore_frame=False)
                context.scene.frame_current = 0
                bpy.ops.screen.animation_play()
        finally:
            sc.bin_studio_loading = False

        if not ok:
            self.report({'ERROR'}, "Caricamento fallito")
            return {'CANCELLED'}

        SHOWING_SRC = True
        self.report({'INFO'}, f"[secondario] {entry['label']}: {max_frame} frames")
        return {'FINISHED'}


class BINSTUDIO_OT_step_row2(Operator):
    bl_idname = "binstudio.step_row2"
    bl_label  = "Step (secondario)"
    delta: IntProperty(default=1)

    def execute(self, context):
        props = context.scene.bin_studio
        n = len(props.rows2)
        if not n:
            return {'CANCELLED'}
        props.row_index2 = (props.row_index2 + self.delta) % n
        return {'FINISHED'}


class BINSTUDIO_OT_replace_from_src(Operator):
    bl_idname = "binstudio.replace_from_src"
    bl_label  = "Replace dal bin secondario"
    bl_description = (
        "Sostituisce l'animazione selezionata del bin principale con quella selezionata del "
        "bin secondario (tutto, solo lower, solo upper o solo face). Gli slot vuoti vengono "
        "riempiti in fondo al file. Temporaneo: il file su disco non viene toccato"
    )

    def execute(self, context):
        global CACHED_ENTRIES, CACHED_BIN
        props = context.scene.bin_studio

        if not CACHED_ENTRIES or CACHED_BIN is None or not props.rows:
            self.report({'ERROR'}, "Nessun .bin principale caricato.")
            return {'CANCELLED'}
        if not CACHED2_ENTRIES or not props.rows2:
            self.report({'ERROR'}, "Analizza prima il bin secondario.")
            return {'CANCELLED'}
        if _monster_guard(self, secondary=True):
            return {'CANCELLED'}

        idx = max(0, min(props.row_index, len(CACHED_ENTRIES) - 1))
        idx2 = max(0, min(props.row_index2, len(CACHED2_ENTRIES) - 1))
        entry = CACHED_ENTRIES[idx]
        src = CACHED2_ENTRIES[idx2]
        row = entry["table_row"]
        scope = props.replace_scope

        try:
            edits, creates, warnings, info = plan_replace(src["bytes"], entry, row, SCOPE_SLOTS[scope])
        except ValueError as ex:
            self.report({'ERROR'}, f"Replace annullato: {ex}")
            return {'CANCELLED'}

        if not edits and not creates:
            self.report({'INFO'}, f"{entry['label']}: nessuna differenza, l'animazione e' gia' uguale.")
            return {'FINISHED'}

        label = entry["label"]
        try:
            _apply_edits(edits, creates, row, entry)
        except ValueError as ex:
            self.report({'ERROR'}, f"Replace annullato: {ex}")
            return {'CANCELLED'}

        props.rows[idx].modified = True
        for i, e in enumerate(CACHED_ENTRIES):
            if i < len(props.rows):
                _set_row(props.rows[i], e)

        names = lambda slots: ", ".join(info["names"].get(s, SLOT_NAMES[s]) for s in slots) or "-"
        parts = [f"{label} <- [sec] {src['label']} ({SCOPE_NAMES[scope]})",
                 f"sostituiti [{names(info['replaced'])}]"]
        if info["added"]:
            parts.append(f"aggiunti in coda al file [{names(info['added'])}]")
        if info["kept"] and scope == 'ALL':
            parts.append(f"mantenuti [{names(info['kept'])}]")
        if info["isolated"]:
            parts.append(f"blocchi condivisi isolati [{names(info['isolated'])}] (le altre anim non cambiano)")
        if info["loop_fixed"]:
            parts.append(f"loop aggiornato su [{names(info['loop_fixed'])}]")
        self.report({'INFO'}, " | ".join(parts))
        if warnings:
            self.report({'WARNING'}, " | ".join(warnings[:6]))

        # Mostra subito il risultato (anteprima del principale)
        try:
            bpy.ops.binstudio.load_motion_row()
        except Exception as ex:
            self.report({'WARNING'}, f"Animazione sostituita ma non ricaricata: {ex}")
        return {'FINISHED'}


# ============================================================
# SOSTITUZIONE MULTI-BIN (cerca la stessa animazione in altri .bin)
# ============================================================

MULTI_SRC = None   # {"label": str, "slots": {slot: byte}} dell'animazione cercata


def _entry_slots(e):
    """{parte: byte del blocco} di un'animazione; le parti sono lower, upper, face, hand1, hand2
    (secondo il byte della sezione, non lo slot della tabella)."""
    out, pos, hands = {}, 0, 0
    for part, (_p, size) in zip(_entry_parts(e), e["blocks"]):
        if part == "hand":
            hands += 1
            part = f"hand{hands}"
        out[part] = bytes(e["bytes"][pos:pos + size])
        pos += size
    return out


def _match_entry(e, src_slots):
    """
    Confronta l'animazione 'e' con quella cercata (src_slots = {slot: byte}).
    - 'FULL': tutti i blocchi cercati sono presenti e identici (blocchi in piu' in 'e' ammessi);
    - 'PARTIAL': combaciano solo alcuni dei blocchi cercati, almeno lower o upper;
    - None: nessuna corrispondenza.
    Ritorna (tipo, [slot uguali]).
    """
    mine = _entry_slots(e)
    same = [k for k, b in sorted(src_slots.items()) if mine.get(k) == b]
    if len(same) == len(src_slots):
        return "FULL", same
    if any(k in ("lower", "upper") for k in same):
        return "PARTIAL", same
    return None, same


def _list_bins(folder):
    """Tutti i .bin direttamente dentro 'folder' (senza ricorsione)."""
    try:
        names = sorted(os.listdir(folder), key=str.lower)
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names
            if n.lower().endswith(".bin") and os.path.isfile(os.path.join(folder, n))]


class BINSTUDIO_UL_multi(UIList):
    def draw_item(self, ctx, layout, data, item, icon, active_data, active_prop, index):
        layout.prop(item, "include", text=item.label)


class BINSTUDIO_OT_multi_search(Operator):
    bl_idname = "binstudio.multi_search"
    bl_label = "Cerca animazione in bin(s)"
    bl_description = (
        "Cerca l'animazione in anteprima in tutti i .bin della cartella scelta, senza entrare nelle "
        "sottocartelle. Corrisponde se i suoi blocchi sono identici (blocchi in piu' nel bin sono "
        "ammessi); se combacia solo lower o solo upper la corrispondenza e' parziale. "
        "Non modifica nessun file"
    )

    def execute(self, context):
        global MULTI_SRC
        props = context.scene.bin_studio
        folder = bpy.path.abspath(props.multi_dir)
        if not folder or not os.path.isdir(folder):
            self.report({'ERROR'}, "Scegli una cartella valida in cui cercare i .bin.")
            return {'CANCELLED'}

        # animazione in anteprima: principale o secondario
        if SHOWING_SRC and CACHED2_ENTRIES and props.rows2:
            entries, idx, where = CACHED2_ENTRIES, props.row_index2, "secondario"
        elif CACHED_ENTRIES and props.rows:
            entries, idx, where = CACHED_ENTRIES, props.row_index, "principale"
        else:
            self.report({'ERROR'}, "Carica un .bin e seleziona un'animazione.")
            return {'CANCELLED'}
        src = entries[max(0, min(idx, len(entries) - 1))]
        if src.get("monster"):
            self.report({'ERROR'}, f"Animazione non gestita: {MONSTER_MSG}")
            return {'CANCELLED'}

        try:
            _parse_mot_sections(src["bytes"])
        except ValueError as ex:
            self.report({'ERROR'}, f"Animazione non gestita: {ex}")
            return {'CANCELLED'}

        src_slots = _entry_slots(src)
        paths = _list_bins(folder)
        if not paths:
            self.report({'ERROR'}, "Nessun file .bin nella cartella.")
            return {'CANCELLED'}

        props.multi_rows.clear()
        unreadable, total, n_partial = [], 0, 0
        for path in paths:
            result = read_bin_entries(path)
            if not result or _is_monster(result[0]):
                unreadable.append(os.path.basename(path) + (" (mostri)" if result else ""))
                continue
            full, part = [], []
            for e in result[0]:
                kind, same = _match_entry(e, src_slots)
                if kind == "FULL":
                    full.append((e, same))
                elif kind == "PARTIAL":
                    part.append((e, same))
            name = os.path.basename(path)
            for kind, hits in (("FULL", full), ("PARTIAL", part)):
                if not hits:
                    continue
                rows = ", ".join(
                    f"r{e['table_row']}" + (f" 0x{e['anim_id']:X}" if e.get("anim_id") is not None else "")
                    + f" @0x{e['blocks'][0][0]:X}"
                    + ("" if kind == "FULL" else " [" + "+".join(same) + "]")
                    for e, same in hits[:3])
                if len(hits) > 3:
                    rows += ", ..."
                item = props.multi_rows.add()
                item.path = path
                item.kind = kind
                if kind == "FULL":
                    total += len(hits)
                    item.label = f"{name}  ({len(hits)}): {rows}"
                    item.include = True
                else:
                    n_partial += len(hits)
                    item.label = f"PARZIALE  {name}  ({len(hits)}): {rows}"
                    item.include = False

        MULTI_SRC = {"label": f"[{where}] {src['label']}", "slots": src_slots}
        n_full = sum(1 for it in props.multi_rows if it.kind == "FULL")
        msg = f"{MULTI_SRC['label']}: trovata in {n_full} bin su {len(paths)} ({total} corrispondenze)"
        self.report({'INFO'}, msg)
        if n_partial:
            self.report({'WARNING'}, f"{n_partial} corrispondenze PARZIALI (combacia solo lower o solo upper): "
                                     "controllale prima di includerle (sono deselezionate)")
        if unreadable:
            self.report({'WARNING'}, "Non leggibili/ignorati: " + ", ".join(unreadable[:8]))
        return {'FINISHED'}


class BINSTUDIO_OT_multi_replace(Operator, ImportHelper):
    bl_idname = "binstudio.multi_replace"
    bl_label = "Rimpiazza animazione con .mot"
    bl_description = (
        "Sostituisce con un .mot l'animazione trovata in tutti i bin selezionati e salva i bin "
        "modificati nella cartella di output. Se e' la stessa cartella dei bin, i file vengono "
        "sovrascritti (utile per sostituire piu' animazioni di seguito); al primo "
        "salvataggio sopra un file esistente ne crea una copia .bak. "
        "Gli offset di ogni bin vengono riscritti"
    )

    filename_ext = ".mot"
    filter_glob: StringProperty(default="*.mot", options={'HIDDEN'})

    def invoke(self, context, event):
        props = context.scene.bin_studio
        err = self._check(props)
        if err:
            self.report({'ERROR'}, err)
            return {'CANCELLED'}
        folder = bpy.path.abspath(props.multi_dir)
        if folder:
            self.filepath = folder + os.sep
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    @staticmethod
    def _check(props):
        if MULTI_SRC is None or not props.multi_rows:
            return "Esegui prima \"Cerca animazione in bin(s)\" (nessun risultato)."
        if not any(it.include for it in props.multi_rows):
            return "Seleziona almeno un bin tra i risultati."
        if not bpy.path.abspath(props.multi_out_dir):
            return "Scegli la cartella di output."
        return None

    def execute(self, context):
        global CACHED_ENTRIES, CACHED_BIN, CACHED_DESC_START, CACHED_TABLE_ROWS
        props = context.scene.bin_studio
        err = BINSTUDIO_OT_multi_replace._check(props)
        if err:
            self.report({'ERROR'}, err)
            return {'CANCELLED'}

        try:
            with open(self.filepath, "rb") as f:
                mot = f.read()
            _parse_mot_sections(mot)          # validazione prima di toccare qualsiasi file
        except (OSError, ValueError) as ex:
            self.report({'ERROR'}, f"Replace annullato: {ex}")
            return {'CANCELLED'}

        out_dir = bpy.path.abspath(props.multi_out_dir)
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as ex:
            self.report({'ERROR'}, f"Impossibile creare la cartella di output: {ex}")
            return {'CANCELLED'}

        src_slots = MULTI_SRC["slots"]
        saved = (CACHED_ENTRIES, CACHED_BIN, CACHED_DESC_START, CACHED_TABLE_ROWS)
        written, unchanged, failed, backups = [], [], [], []
        n_rows = 0
        kinds_by_path = {}
        for it in props.multi_rows:
            if it.include:
                kinds_by_path.setdefault(it.path, set()).add(it.kind)
        try:
            for path, kinds in kinds_by_path.items():
                name = os.path.basename(path)
                result = read_bin_entries(path)
                if not result:
                    failed.append(f"{name} (illeggibile)")
                    continue
                if _is_monster(result[0]):
                    failed.append(f"{name} (mostri, solo lettura)")
                    continue
                entries, data, ds, nr = result
                CACHED_ENTRIES, CACHED_BIN = entries, bytearray(data)
                CACHED_DESC_START, CACHED_TABLE_ROWS = ds, nr
                targets = [e for e in entries if _match_entry(e, src_slots)[0] in kinds]
                if not targets:
                    failed.append(f"{name} (animazione non piu' presente)")
                    continue
                done = 0
                try:
                    for e in targets:
                        edits, creates, _w, _i = plan_replace(mot, e, e["table_row"])
                        if edits or creates:
                            _apply_edits(edits, creates, e["table_row"], e)
                            done += 1
                    if not done:
                        unchanged.append(name)
                        continue
                    dest = os.path.join(out_dir, name)
                    if os.path.isfile(dest) and not os.path.exists(dest + ".bak"):
                        shutil.copy2(dest, dest + ".bak")      # backup solo la prima volta
                        backups.append(name + ".bak")
                    with open(dest, "wb") as f:
                        f.write(CACHED_BIN)
                except (ValueError, OSError) as ex:
                    failed.append(f"{name} ({ex})")
                    continue
                written.append(name)
                n_rows += done
        finally:
            CACHED_ENTRIES, CACHED_BIN, CACHED_DESC_START, CACHED_TABLE_ROWS = saved

        self.report({'INFO'}, f"{MULTI_SRC['label']}: {len(written)} bin scritti in \"{out_dir}\" "
                              f"({n_rows} animazioni sostituite)")
        if backups:
            self.report({'INFO'}, f"Backup creati (prima sovrascrittura): {', '.join(backups[:8])}")
        if unchanged:
            self.report({'INFO'}, "Gia' uguali al .mot, non scritti: " + ", ".join(unchanged[:8]))
        if failed:
            self.report({'WARNING'}, "Non scritti: " + " | ".join(failed[:8]))
        return {'FINISHED'} if written or unchanged else {'CANCELLED'}


class BINSTUDIO_OT_delete_block(Operator):
    bl_idname = "binstudio.delete_block"
    bl_label = "Elimina blocco"
    bl_description = (
        "Elimina dall'animazione in anteprima il blocco scelto (lower, upper, face, hand): scrive "
        "FFFFFFFF nello slot della tabella e toglie i byte del blocco dal file, riscrivendo gli offset. "
        "Un blocco condiviso con altre animazioni resta nel file. Temporaneo: il file su disco non viene toccato"
    )

    @staticmethod
    def _context(context):
        props = context.scene.bin_studio
        if not CACHED_ENTRIES or CACHED_BIN is None or not props.rows:
            return props, None, None, "Nessun .bin caricato."
        if _is_monster(CACHED_ENTRIES):
            return props, None, None, MONSTER_MSG[0].upper() + MONSTER_MSG[1:] + "."
        if SHOWING_SRC:
            return props, None, None, ("Stai visualizzando un'animazione del bin secondario: "
                                       "seleziona (o ricarica) un'animazione del bin principale.")
        idx = max(0, min(props.row_index, len(CACHED_ENTRIES) - 1))
        try:
            slot = int(props.delete_slot)
        except (TypeError, ValueError):
            slot = -1
        if slot not in CACHED_ENTRIES[idx]["block_slots"]:
            return props, idx, None, "Scegli il blocco da eliminare."
        return props, idx, slot, None

    def invoke(self, context, event):
        _props, _idx, _slot, err = BINSTUDIO_OT_delete_block._context(context)
        if err:
            self.report({'ERROR'}, err)
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=480)

    def draw(self, context):
        props, idx, slot, err = BINSTUDIO_OT_delete_block._context(context)
        col = self.layout.column(align=True)
        if err:
            col.label(text=err, icon='ERROR')
            return
        e = CACHED_ENTRIES[idx]
        k = e["block_slots"].index(slot)
        ptr, size = e["blocks"][k]
        part = _entry_parts(e)[k]
        shared = _table_cell_counts().get(ptr, 0) > 1
        col.label(text=f"Eliminare il blocco {part} (slot {SLOT_NAMES[slot]}) di {e['label']}?")
        col.label(text="Nella tabella lo slot diventa FFFFFFFF.")
        if shared:
            col.label(text="Il blocco e' condiviso con altre animazioni: i suoi byte restano nel file.", icon='INFO')
        else:
            col.label(text=f"I {size} byte del blocco vengono tolti dal file e gli offset riscritti.")
        if len(e["blocks"]) == 1:
            col.label(text="ATTENZIONE: e' l'ultimo blocco, l'animazione resta vuota e sparisce dalla lista.", icon='ERROR')

    def execute(self, context):
        props, idx, slot, err = BINSTUDIO_OT_delete_block._context(context)
        if err:
            self.report({'ERROR'}, err)
            return {'CANCELLED'}
        label = CACHED_ENTRIES[idx]["label"]
        try:
            info = delete_block(idx, slot)
        except ValueError as ex:
            self.report({'ERROR'}, f"Eliminazione annullata: {ex}")
            return {'CANCELLED'}

        sc = context.scene
        sc.bin_studio_loading = True              # niente anteprima automatica durante gli aggiornamenti
        try:
            if info["removed_entry"]:
                props.rows.remove(idx)
            for i, e in enumerate(CACHED_ENTRIES):
                if i < len(props.rows):
                    _set_row(props.rows[i], e)
            if not info["removed_entry"]:
                props.rows[idx].modified = True
            if CACHED_ENTRIES:
                props.row_index = max(0, min(idx, len(CACHED_ENTRIES) - 1))
        finally:
            sc.bin_studio_loading = False

        msg = f"{label}: eliminato il blocco {info['part']}"
        msg += " (resta nel file: usato da altre animazioni)" if info["shared"] else f" ({info['size']} byte tolti dal file)"
        if info["removed_entry"]:
            msg += " - animazione ora vuota, tolta dalla lista"
        self.report({'INFO'}, msg)
        if CACHED_ENTRIES:
            try:
                bpy.ops.binstudio.load_motion_row()
            except Exception as ex:
                self.report({'WARNING'}, f"Blocco eliminato ma anteprima non ricaricata: {ex}")
        return {'FINISHED'}


class BINSTUDIO_OT_save_bin_file(Operator, ExportHelper):
    bl_idname = "binstudio.save_bin_file"
    bl_label  = "Salva .bin su disco"
    bl_description = (
        "Scrive su disco il .bin con tutte le modifiche fatte in memoria. "
        "Il file browser parte dal .bin aperto: puoi sovrascriverlo o scegliere un altro nome"
    )

    filename_ext = ".bin"
    filter_glob: StringProperty(default="*.*", options={'HIDDEN'})
    check_extension = None  # non forzare l'estensione scelta dall'utente

    def invoke(self, context, event):
        if CACHED_BIN is None:
            self.report({'ERROR'}, "Nessun .bin caricato.")
            return {'CANCELLED'}
        props = context.scene.bin_studio
        path = bpy.path.abspath(props.bin_path)
        if path:
            self.filepath = path
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        global CACHED_ENTRIES, CACHED_BIN
        if CACHED_BIN is None:
            self.report({'ERROR'}, "Nessun .bin caricato.")
            return {'CANCELLED'}

        try:
            with open(self.filepath, "wb") as f:
                f.write(bytes(CACHED_BIN))
        except Exception as e:
            self.report({'ERROR'}, f"Salvataggio fallito: {e}")
            return {'CANCELLED'}

        props = context.scene.bin_studio
        for item in props.rows:
            item.modified = False

        self.report({'INFO'}, f"Salvato: {self.filepath} ({len(CACHED_BIN)} byte)")
        return {'FINISHED'}


def build_face_bin(data, desc_start, table_rows):
    """
    Nuovo .bin con solo i blocchi face (byte di sezione 0x06) del .bin 'data'.
    Stesso header e stessa tabella (righe e ID invariati): ogni blocco face resta nella cella
    di partenza, tutte le altre celle diventano FFFFFFFF. I blocchi condivisi sono scritti una volta.
    Ritorna (bytes, n_blocchi, n_animazioni, n_celle).
    """
    table_end = desc_start + 20 * table_rows
    out = bytearray(data[:table_end])
    blocks = []                       # byte dei blocchi in ordine di comparsa
    placed = {}                       # puntatore originale -> nuovo puntatore
    cells = rows_with = 0
    for r in range(table_rows):
        row_has = False
        for j in range(5):
            off = desc_start + 20 * r + 4 * j
            ptr = struct.unpack_from("<I", data, off)[0]
            new_val = 0xFFFFFFFF
            if ptr not in (0, 0xFFFFFFFF) and ptr + 20 <= len(data):
                t, cnt, size = struct.unpack_from("<III", data, ptr)
                if t in BLOCK_TYPES and size > 0 and ptr + size <= len(data) and (cnt & 0xFF) == 0x06:
                    if ptr not in placed:
                        placed[ptr] = table_end + sum(len(b) for b in blocks)
                        blocks.append(bytes(data[ptr:ptr + size]))
                    new_val = placed[ptr]
                    cells += 1
                    row_has = True
            struct.pack_into("<I", out, off, new_val)
        rows_with += row_has
    for b in blocks:
        out += b
    return bytes(out), len(blocks), rows_with, cells


class BINSTUDIO_OT_extract_face(Operator, ExportHelper):
    bl_idname = "binstudio.extract_face"
    bl_label  = "Estrai blocchi face"
    bl_description = (
        "Salva un nuovo .bin con solo i blocchi face (byte di sezione 0x06) del .bin aperto: stesso header e "
        "stessa tabella, ogni blocco nella riga dell'animazione di origine, gli altri slot vuoti (FFFFFFFF). "
        "Legge la copia in memoria (comprese le modifiche non salvate) e non cambia il bin aperto"
    )

    filename_ext = ".bin"
    filter_glob: StringProperty(default="*.*", options={'HIDDEN'})
    check_extension = None

    def invoke(self, context, event):
        if CACHED_BIN is None or not CACHED_ENTRIES:
            self.report({'ERROR'}, "Nessun .bin caricato.")
            return {'CANCELLED'}
        if _is_monster(CACHED_ENTRIES):
            self.report({'ERROR'}, "I bin dei mostri non hanno blocchi face.")
            return {'CANCELLED'}
        path = bpy.path.abspath(context.scene.bin_studio.bin_path)
        if path:
            stem, _ext = os.path.splitext(path)
            self.filepath = stem + "_face.bin"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if CACHED_BIN is None or not CACHED_ENTRIES:
            self.report({'ERROR'}, "Nessun .bin caricato.")
            return {'CANCELLED'}
        if _is_monster(CACHED_ENTRIES):
            self.report({'ERROR'}, "I bin dei mostri non hanno blocchi face.")
            return {'CANCELLED'}
        out, n_blocks, n_rows, n_cells = build_face_bin(CACHED_BIN, CACHED_DESC_START, CACHED_TABLE_ROWS)
        if not n_blocks:
            self.report({'WARNING'}, "Nessun blocco face in questo .bin: file non creato.")
            return {'CANCELLED'}
        try:
            with open(self.filepath, "wb") as f:
                f.write(out)
        except Exception as e:
            self.report({'ERROR'}, f"Salvataggio fallito: {e}")
            return {'CANCELLED'}
        msg = f"{n_blocks} blocchi face in {n_rows} animazioni"
        if n_cells > n_blocks:
            msg += f" ({n_cells - n_blocks} celle condividono un blocco)"
        self.report({'INFO'}, f"{msg}: {self.filepath} ({len(out)} byte)")
        return {'FINISHED'}


# ============================================================
# PANNELLO UI
# ============================================================

class _BinStudioPanelBase:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "BIN Studio"


class BINSTUDIO_PT_panel(_BinStudioPanelBase, Panel):
    """Pannello principale: stato generale. Le sezioni sono sotto-pannelli nativi di Blender
    (clic sull'intestazione = apri/chiudi, Ctrl+clic = apri solo quella e chiudi le altre)."""
    bl_label = "BIN Animation Studio"
    bl_idname = "BINSTUD_PT_panel"

    def draw(self, context):
        props = context.scene.bin_studio
        layout = self.layout
        arm = _get_active_armature()
        if arm:
            layout.label(text=f"Rig attivo: {arm.name}", icon="ARMATURE_DATA")
        else:
            layout.label(text="Nessun rig selezionato!", icon="ERROR")
        col = layout.column(align=True)
        if props.rows:
            n_mod = sum(1 for r in props.rows if r.modified)
            col.label(text=f"Principale: {len(props.rows)} animazioni" + (f"  (* {n_mod} modificate)" if n_mod else ""),
                      icon='FILE_BLEND')
        if props.rows2:
            col.label(text=f"Secondario: {len(props.rows2)} animazioni", icon='LINKED')
        if props.rows and props.rows2:
            col.label(text="In anteprima: " + ("bin secondario" if SHOWING_SRC else "bin principale"), icon='INFO')


class BINSTUDIO_PT_main(_BinStudioPanelBase, Panel):
    bl_label = "Bin principale"
    bl_idname = "BINSTUD_PT_main"
    bl_parent_id = "BINSTUD_PT_panel"

    def draw(self, context):
        props = context.scene.bin_studio
        layout = self.layout
        layout.prop(props, "bin_path", text="")
        layout.operator("binstudio.load_bin", icon='FILE_REFRESH', text="Analizza .bin")
        if props.rows:
            layout.template_list("BINSTUDIO_UL_rows", "", props, "rows", props, "row_index", rows=8)
            row = layout.row(align=True)
            row.operator("binstudio.step_row", text="Prev", icon='TRIA_LEFT').delta = -1
            row.operator("binstudio.step_row", text="Next", icon='TRIA_RIGHT').delta = 1
            layout.prop(props, "autoplay")
            layout.operator("binstudio.load_motion_row", text="Ricarica Animazione", icon='PLAY')


class BINSTUDIO_PT_details(_BinStudioPanelBase, Panel):
    bl_label = "Dettagli animazione"
    bl_idname = "BINSTUD_PT_details"
    bl_parent_id = "BINSTUD_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return bool(context.scene.bin_studio.rows)

    def draw(self, context):
        props = context.scene.bin_studio
        _draw_details(self.layout, props.rows, props.row_index)


class BINSTUDIO_PT_edit(_BinStudioPanelBase, Panel):
    bl_label = "Modifica e salvataggio"
    bl_idname = "BINSTUD_PT_edit"
    bl_parent_id = "BINSTUD_PT_panel"

    @classmethod
    def poll(cls, context):
        return bool(context.scene.bin_studio.rows)

    def draw(self, context):
        props = context.scene.bin_studio
        layout = self.layout
        monster = _is_monster(CACHED_ENTRIES)
        if monster:
            layout.label(text="Bin di mostri: solo lettura e anteprima", icon='INFO')
        edit = layout.column()
        edit.enabled = not monster
        edit.operator("binstudio.replace_mot", text="Replace da .mot...", icon='IMPORT')

        lb = edit.box()
        lb.label(text="Loop", icon='FILE_REFRESH')
        lb.prop(props, "loop_on")
        r = lb.row(align=True)
        r.enabled = props.loop_on
        r.prop(props, "loop_frame", text="Frame")
        r.operator("binstudio.use_current_frame", text="", icon='TIME')
        lb.operator("binstudio.set_loop", text="Imposta loop", icon='CHECKMARK')

        fb = edit.box()
        fb.label(text="Viso", icon='USER')
        fb.operator("binstudio.new_face", text="New face", icon='ADD')
        fb.separator()
        fb.prop(props, "face_src", text="")
        fb.row(align=True).prop(props, "face_mode", expand=True)
        fb.operator("binstudio.assign_face", text="Assegna face", icon='LINKED')

        box = edit.box()
        box.label(text="Elimina blocco", icon='TRASH')
        box.prop(props, "delete_slot", text="")
        box.operator("binstudio.delete_block", text="Elimina blocco", icon='X')

        edit.operator("binstudio.save_anim", text="Salva animazione (temporaneo)", icon='FILE_TICK')
        col = layout.column(align=True)
        col.operator("binstudio.save_bin_file", text="Salva .bin su disco...", icon='EXPORT')
        ex = col.column(align=True)
        ex.enabled = not monster
        ex.operator("binstudio.extract_face", text="Estrai blocchi face...", icon='EXPORT')
        n_mod = sum(1 for r in props.rows if r.modified)
        if n_mod:
            layout.label(text=f"* {n_mod} modificate, non salvate su disco", icon='ERROR')


class BINSTUDIO_PT_sec(_BinStudioPanelBase, Panel):
    bl_label = "Bin secondario (sorgente)"
    bl_idname = "BINSTUD_PT_sec"
    bl_parent_id = "BINSTUD_PT_panel"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        props = context.scene.bin_studio
        layout = self.layout
        layout.prop(props, "bin2_path", text="")
        layout.operator("binstudio.load_bin2", icon='FILE_REFRESH', text="Analizza bin secondario")
        if props.rows2:
            layout.template_list("BINSTUDIO_UL_rows", "src", props, "rows2", props, "row_index2", rows=6)
            r2 = layout.row(align=True)
            r2.operator("binstudio.step_row2", text="Prev", icon='TRIA_LEFT').delta = -1
            r2.operator("binstudio.step_row2", text="Next", icon='TRIA_RIGHT').delta = 1
            layout.operator("binstudio.load_motion_row2", text="Anteprima", icon='PLAY')
            if props.rows:
                col2 = layout.column(align=True)
                col2.enabled = not (_is_monster(CACHED_ENTRIES) or _is_monster(CACHED2_ENTRIES))
                col2.prop(props, "replace_scope", text="")
                col2.operator("binstudio.replace_from_src", text="Replace nel bin principale", icon='IMPORT')


class BINSTUDIO_PT_sec_details(_BinStudioPanelBase, Panel):
    bl_label = "Dettagli animazione"
    bl_idname = "BINSTUD_PT_sec_details"
    bl_parent_id = "BINSTUD_PT_sec"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return bool(context.scene.bin_studio.rows2)

    def draw(self, context):
        props = context.scene.bin_studio
        _draw_details(self.layout, props.rows2, props.row_index2)


class BINSTUDIO_PT_multi(_BinStudioPanelBase, Panel):
    bl_label = "Sostituisci in piu' bin"
    bl_idname = "BINSTUD_PT_multi"
    bl_parent_id = "BINSTUD_PT_panel"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        props = context.scene.bin_studio
        return bool(props.rows or props.rows2)

    def draw(self, context):
        props = context.scene.bin_studio
        layout = self.layout
        layout.label(text="Cerca l'animazione in anteprima:")
        layout.prop(props, "multi_dir", text="")
        layout.operator("binstudio.multi_search", text="Cerca animazione in bin(s)", icon='VIEWZOOM')
        if props.multi_rows:
            layout.label(text=(MULTI_SRC or {}).get("label", ""), icon='ANIM')
            layout.template_list("BINSTUDIO_UL_multi", "", props, "multi_rows", props, "multi_index", rows=5)
            layout.prop(props, "multi_out_dir", text="Output")
            layout.operator("binstudio.multi_replace", text="Rimpiazza animazione con .mot", icon='IMPORT')
        elif MULTI_SRC is not None:
            layout.label(text="Nessuna corrispondenza trovata", icon='INFO')


# ============================================================
# REGISTRAZIONE
# ============================================================

classes = [
    BINRowItem,
    BINStudioMultiItem,
    BINSTUDIO_UL_rows,
    BINStudioProps,
    BINSTUDIO_OT_load_bin,
    BINSTUDIO_OT_load_motion_row,
    BINSTUDIO_OT_step_row,
    BINSTUDIO_OT_save_anim,
    BINSTUDIO_OT_new_face,
    BINSTUDIO_OT_assign_face,
    BINSTUDIO_OT_use_current_frame,
    BINSTUDIO_OT_set_loop,
    BINSTUDIO_OT_replace_mot,
    BINSTUDIO_OT_load_bin2,
    BINSTUDIO_OT_load_motion_row2,
    BINSTUDIO_OT_step_row2,
    BINSTUDIO_OT_replace_from_src,
    BINSTUDIO_OT_delete_block,
    BINSTUDIO_UL_multi,
    BINSTUDIO_OT_multi_search,
    BINSTUDIO_OT_multi_replace,
    BINSTUDIO_OT_save_bin_file,
    BINSTUDIO_OT_extract_face,
    BINSTUDIO_PT_panel,
    BINSTUDIO_PT_main,
    BINSTUDIO_PT_details,
    BINSTUDIO_PT_edit,
    BINSTUDIO_PT_sec,
    BINSTUDIO_PT_sec_details,
    BINSTUDIO_PT_multi,
]


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.bin_studio = PointerProperty(type=BINStudioProps)
    bpy.types.Scene.bin_studio_loading = BoolProperty(default=False)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    del bpy.types.Scene.bin_studio
    if hasattr(bpy.types.Scene, "bin_studio_loading"):
        del bpy.types.Scene.bin_studio_loading


if __name__ == "__main__":
    register()
