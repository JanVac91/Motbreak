bl_info = {
    "name": "Capcom Outbreak Animation Importer (V1.15)",
    "author": "Gemini & User",
    "version": (1, 15, 0),
    "blender": (3, 0, 0),
    "location": "File > Import > Capcom Outbreak Anim (.mot)",
    "description": "V1.15: face locations (Node23-27) in game units, as seen in game",
    "category": "Import-Export",
}

import bpy
import struct
from bpy_extras.io_utils import ImportHelper
from bpy.props import BoolProperty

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


def apply_capcom_logic_v15(filepath, append_mode=False, frame_offset=0, create_new_action=False, ignore_face=False):
    print("\n" + "="*60)
    print(f"IMPORTING: {filepath}")
    if append_mode:
        print(f"MODE: APPEND (starting at frame {frame_offset})")
    elif create_new_action:
        print(f"MODE: NEW ACTION")
    else:
        print(f"MODE: REPLACE (clear existing animation)")
    
    if ignore_face:
        print(f"FACE: IGNORED (skipping section 0x06)")
    
    print("="*60)
    
    arm = bpy.data.objects.get("Node2") or bpy.data.objects.get("Node0")
    
    # ====== NODE2 DISCONNECT (HD models) ======
    # Se Node1 e Node2 sono entrambi bones e Node2 è "connected" al parent,
    # la sua location risulta bloccata/grigia in Pose Mode. Lo disconnettiamo
    # automaticamente (non sposta nulla nel rest pose, sblocca solo location).
    # Node1 e Node2 scrivono ciascuno sulle proprie keyframe (nessun redirect),
    # ma Node2.LOC_Y viene corretto sottraendo l'head.y di Node2 in rest pose:
    # senza questa correzione il personaggio "vola" in Blender (Node2 con
    # use_connect=False mostra la location nello spazio del parent, quindi
    # un valore come 0.9 verrebbe interpretato come 0.9 unità SOPRA l'head
    # di Node2, che è già a ~110 unità di altezza).
    # Il valore originale (f_val, senza offset) resta quello che useremo
    # in export per scrivere nel file .mot.
    node2_y_offset = 0.0
    if arm and arm.type == 'ARMATURE':
        node1_is_bone = "Node1" in arm.pose.bones
        node2_is_bone = "Node2" in arm.pose.bones
        if node1_is_bone and node2_is_bone:
            print("STRUCTURE: HD model (Node1 and Node2 are BONES)")
            current_mode = arm.mode
            bpy.context.view_layer.objects.active = arm
            bpy.ops.object.mode_set(mode='EDIT')
            eb2 = arm.data.edit_bones.get("Node2")
            if eb2 and eb2.use_connect:
                eb2.use_connect = False
                print("  -> Disconnected Node2 from parent (was use_connect=True)")
            elif eb2:
                print("  -> Node2 already disconnected")
            if eb2:
                node2_y_offset = eb2.head.y
            bpy.ops.object.mode_set(mode=current_mode)
            print("  -> Node1 and Node2 will write their own keyframes normally")
            print(f"  -> Node2.LOC_Y visual offset: -{node2_y_offset:.4f} (Node2 rest-pose head.y)")
        else:
            print("STRUCTURE: STANDARD model (Node1/Node2 are separate objects)")
    # ===============================================
    
    ROT_PRECISION = 2607.5945876 
    LOC_PRECISION = 16.0 
    FACE_PRECISION = 256.0  # Node23, Node25
    FACE_PRECISION_ALT = 512.0  # Node24, Node26
    SCL_PRECISION = 16.0  

    bpy.context.scene.render.fps = 60
    bpy.context.scene.render.fps_base = 1.0

    # Pulisci animazione precedente e resetta la pose.
    # In Append Mode NON si pulisce niente: l'action attuale resta sul rig con tutte le sue chiavi
    # e i frame del nuovo file vengono aggiunti dal frame corrente (v1.14; prima venivano persi
    # i frame del vecchio .mot).
    if not append_mode:
        if arm.animation_data:
            arm.animation_data_clear()

        # Clear User Transforms su tutti i bone (equivalente di Alt+R, Alt+G, Alt+S)
        prev_active = bpy.context.view_layer.objects.active
        prev_mode   = arm.mode
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode='POSE')
        bpy.ops.pose.select_all(action='SELECT')
        bpy.ops.pose.transforms_clear()
        bpy.ops.object.mode_set(mode=prev_mode)
        bpy.context.view_layer.objects.active = prev_active
    
    if arm:
        # Se create_new_action, crea una nuova action
        if create_new_action:
            import os
            action_name = os.path.splitext(os.path.basename(filepath))[0]
            
            if not arm.animation_data:
                arm.animation_data_create()
            
            new_action = bpy.data.actions.new(name=action_name)
            arm.animation_data.action = new_action
            print(f"✅ Created new action: {action_name}")
            
            if arm.type == 'ARMATURE':
                for bone in arm.pose.bones:
                    bone.rotation_mode = 'XYZ'
        
        # Solo in modalità REPLACE, pulisci le animazioni
        elif not append_mode:
            if arm.animation_data:
                arm.animation_data_clear()
            if arm.type == 'ARMATURE':
                for bone in arm.pose.bones:
                    bone.rotation_mode = 'XYZ'
        else:
            # In modalità APPEND, assicurati che rotation_mode sia XYZ
            if arm.type == 'ARMATURE':
                for bone in arm.pose.bones:
                    bone.rotation_mode = 'XYZ'
    
    # Solo in modalità REPLACE (non append, non new action), pulisci animazioni Node0/Node1
    if not append_mode and not create_new_action:
        for i in range(30):
            node = bpy.data.objects.get(f"Node{i}")
            if node and node != arm:
                if node.animation_data:
                    node.animation_data_clear()
    
    # Location del viso: formato nuovo (unita' di gioco) salvo quando si aggiunge (Append) a
    # un'action vecchia che ha gia' location del viso nel formato -256/-512: in quel caso si
    # resta nel formato vecchio, per non mescolare le due scale nella stessa action.
    face_game_mode = True
    if append_mode and arm and arm.animation_data and arm.animation_data.action:
        _act = arm.animation_data.action
        if not action_face_game(_act) and any(
                fc.data_path in [f'pose.bones["Node{n}"].location' for n in FACE_LOC_NODES] for fc in _act.fcurves):
            face_game_mode = False
            print("FACE: existing action uses the OLD face scale (-256/-512): appending in the old scale")

    track_types = {
        0x001: ("SCL_X", "scale", 0),
        0x002: ("SCL_Y", "scale", 1),
        0x004: ("SCL_Z", "scale", 2),
        0x008: ("ROT_X", "rotation_euler", 0),
        0x010: ("ROT_Y", "rotation_euler", 1),
        0x020: ("ROT_Z", "rotation_euler", 2),
        0x040: ("LOC_X", "location", 0),
        0x080: ("LOC_Y", "location", 1),
        0x100: ("LOC_Z", "location", 2),
    }

    try:
        with open(filepath, "rb") as f:
            f.seek(0, 2)
            file_size = f.tell()
            current_section_offset = 0
            global_node_idx = 0
            section_num = 0
            hands_section_count = 0  # Contatore per sezioni HANDS
            global_max_frame = 0  # Traccia il frame più alto trovato in tutto il file
            file_has_loop = False  # Almeno una sezione con loop attivo
            file_loop_frame = 0    # Loop frame letto dal file (decimale)

            while current_section_offset + 20 <= file_size:
                f.seek(current_section_offset)
                h_data = f.read(20)
                h_type, h_count, h_size, h_loop, h_loopFrame = struct.unpack("<IIIIf", h_data)
                
                if h_size == 0 or h_size > file_size:
                    break
                
                if h_loop == 1:
                    file_has_loop = True
                    file_loop_frame = int(h_loopFrame)
                
                section_byte = h_count & 0xFF
                section_name = "UNKNOWN"
                if section_byte == 0x0A:
                    global_node_idx = 0
                    section_name = "LOWER (0x0A)"
                elif section_byte == 0x0C:
                    global_node_idx = 10
                    section_name = "UPPER (0x0C)"
                elif section_byte == 0x06:
                    global_node_idx = 22
                    section_name = "FACE (0x06)"
                    
                    # Se ignore_face è attivo, skippa questa sezione
                    if ignore_face:
                        print(f"\n{'='*60}")
                        print(f"SECTION {section_num + 1}: {section_name}")
                        print(f"  SKIPPED (ignore_face = True)")
                        print(f"{'='*60}")
                        current_section_offset += h_size
                        section_num += 1
                        continue
                elif section_byte == 0x04:
                    # HANDS section - prima 0x04 = Node28-31, seconda 0x04 = Node32-35
                    if hands_section_count == 0:
                        global_node_idx = 28
                        section_name = "HANDS_L (0x04)"
                    elif hands_section_count == 1:
                        global_node_idx = 32
                        section_name = "HANDS_R (0x04)"
                    else:
                        # Ulteriori sezioni 0x04 continuano da dove si è fermato
                        section_name = f"HANDS_{hands_section_count} (0x04)"
                    
                    hands_section_count += 1
                
                section_num += 1
                print(f"\n{'='*60}")
                print(f"SECTION {section_num}: {section_name}")
                print(f"  Offset: 0x{current_section_offset:08X}")
                print(f"  Node count: {h_count}")
                print(f"  Size: {h_size} bytes")
                print(f"  Loop: {h_loop}, Loop Frame: {h_loopFrame}")
                print(f"{'='*60}")
                
                current_node_offset = current_section_offset + 20
                section_end = current_section_offset + h_size

                for n in range(h_count):
                    if current_node_offset + 12 > section_end: 
                        break
                    f.seek(current_node_offset)
                    n_type, n_sub, n_size = struct.unpack("<III", f.read(12))
                    
                    node_name = f"Node{global_node_idx}"
                    
                    # Determina il tipo di target
                    target = None
                    target_type = "NOT FOUND"
                    if arm and arm.name == node_name:
                        target = arm
                        target_type = "ARMATURE OBJECT"
                    elif arm and arm.type == 'ARMATURE':
                        target = arm.pose.bones.get(node_name)
                        if target:
                            target_type = "BONE"
                    if not target:
                        target = bpy.data.objects.get(node_name)
                        if target:
                            target_type = "SEPARATE OBJECT"
                    
                    # REDIRECT: se Node1/Node2 sono entrambi bones, SOLO i canali
                    # location trovati su Node2 vengono scritti su Node1.
                    # Node1 NON viene mai redirected (scrive sempre su se stesso),
                    # altrimenti il suo vero LOC_X/Z (movimento orizzontale)
                    # verrebbe perso/sovrascritto.
                    print(f"\n  Node{global_node_idx} ({target_type}):")
                    print(f"    n_type: 0x{n_type:08X}")
                    print(f"    Tracks found: {n_sub}")
                    print(f"    Node size: {n_size} bytes")
                    
                    # Se il nodo ha n_type < 0x80000000, skippa ma logga
                    if n_type < 0x80000000:
                        print(f"    Operation: SKIPPED (invalid n_type)")
                        current_node_offset += 4
                        global_node_idx += 1
                        continue
                    
                    # Variabili per tracciare frame range
                    min_frame = float('inf')
                    max_frame = float('-inf')
                    track_list = []

                    if n_sub > 0:
                        if target:
                            target.rotation_mode = 'XYZ'
                        
                        track_ptr = current_node_offset + 12
                        for s in range(n_sub):
                            f.seek(track_ptr)
                            t_type, t_keys, t_size = struct.unpack("<III", f.read(12))
                            format_type = (t_type >> 16) & 0xFF
                            track_type = t_type & 0xFFF
                            
                            if track_type in track_types:
                                label, prop, idx = track_types[track_type]
                                track_list.append(f"{label}({t_keys}keys)")
                                
                                is_facial = 23 <= global_node_idx <= 27
                                face_game = face_game_mode and is_facial and prop == "location"
                                face_rest_v = 0.0
                                if face_game:
                                    # unita' di gioco: valore = raw/16 - posizione a riposo
                                    div = FACE_LOC_DIV
                                    mult = 1.0
                                    face_rest_v = face_rest(arm, global_node_idx)[idx]
                                elif is_facial and prop == "location":
                                    # Node23/25 usano FACE_PRECISION, Node24/26 usano FACE_PRECISION_ALT.
                                    # Segno invertito su TUTTI gli assi (X,Y,Z) tramite
                                    # precisione negativa, coerente con l'exporter.
                                    div = -(FACE_PRECISION_ALT if global_node_idx in (24, 26) else FACE_PRECISION)
                                    mult = 1.0
                                elif prop == "scale":
                                    div = SCL_PRECISION
                                    mult = 1.0
                                elif prop == "location":
                                    div = LOC_PRECISION
                                    mult = 1.0
                                else: 
                                    div = ROT_PRECISION
                                    mult = 1.0
                                
                                keyframe_size = 16 if format_type == 0x22 else (8 if format_type == 0x12 else 4)
                                
                                if target:
                                    for k in range(t_keys):
                                        f.seek(track_ptr + 12 + (k * keyframe_size))
                                        
                                        c0 = 0
                                        c1 = 0
                                        
                                        if format_type == 0x11:
                                            val, frame = struct.unpack("<hh", f.read(4))
                                            f_val = (val / div) * mult
                                        elif format_type == 0x12:
                                            val, frame, c0, c1 = struct.unpack("<hhhh", f.read(8))
                                            f_val = (val / div) * mult
                                        elif format_type == 0x22:
                                            val_f, frame_f, c0, c1 = struct.unpack("<ffff", f.read(16))
                                            frame = int(frame_f)
                                            f_val = val_f * mult
                                        else:
                                            val, frame = struct.unpack("<hh", f.read(4))
                                            f_val = (val / div) * mult
                                        
                                        # In modalità APPEND, aggiungi l'offset
                                        adjusted_frame = frame + frame_offset
                                        
                                        # Traccia frame range (con offset)
                                        if adjusted_frame < min_frame:
                                            min_frame = adjusted_frame
                                        if adjusted_frame > max_frame:
                                            max_frame = adjusted_frame
                                        if adjusted_frame > global_max_frame:
                                            global_max_frame = adjusted_frame
                                        
                                        # Ogni nodo scrive sulle proprie keyframe, senza
                                        # alcun redirect: Node1 prende le keyframe di
                                        # Node1, Node2 quelle di Node2 (con use_connect
                                        # disabilitato sopra, Node2 ora si muove
                                        # visivamente in modo corretto).
                                        write_target = target
                                        write_node_name = node_name
                                        write_val = f_val - face_rest_v
                                        
                                        # Correzione visiva: solo Node2.LOC_Y (idx==1),
                                        # solo nei modelli HD. f_val resta il valore
                                        # originale del file (usato per l'export);
                                        # write_val è solo per la visualizzazione corretta
                                        # in Blender.
                                        if prop == "location" and idx == 1 and node_name == "Node2" and node2_y_offset != 0.0:
                                            write_val = f_val - node2_y_offset
                                        
                                        if prop == "location": 
                                            write_target.location[idx] = write_val
                                        elif prop == "scale": 
                                            write_target.scale[idx] = write_val
                                        else: 
                                            write_target.rotation_euler[idx] = write_val
                                        write_target.keyframe_insert(data_path=prop, index=idx, frame=adjusted_frame)
                                        
                                        # CRITICAL: Applica le tangenti alle handle
                                        # Trova l'fcurve appena creata/modificata
                                        if isinstance(write_target, bpy.types.Object):
                                            # Oggetto separato o armatura
                                            if not write_target.animation_data:
                                                write_target.animation_data_create()
                                            if not write_target.animation_data.action:
                                                write_target.animation_data.action = bpy.data.actions.new(name=f"{write_target.name}Action")
                                            action = write_target.animation_data.action
                                            fcurve = action.fcurves.find(prop, index=idx)
                                        else:
                                            # PoseBone
                                            if not arm.animation_data:
                                                arm.animation_data_create()
                                            if not arm.animation_data.action:
                                                arm.animation_data.action = bpy.data.actions.new(name=f"{arm.name}Action")
                                            action = arm.animation_data.action
                                            data_path = f'pose.bones["{write_node_name}"].{prop}'
                                            fcurve = action.fcurves.find(data_path, index=idx)
                                        
                                        if fcurve:
                                            # Trova il keyframe appena inserito
                                            kf = None
                                            for keyframe in fcurve.keyframe_points:
                                                if abs(keyframe.co[0] - adjusted_frame) < 0.01:
                                                    kf = keyframe
                                                    break
                                            
                                            if kf:
                                                # Converti le tangenti da int16 scalate a slope Blender
                                                # Le tangenti nel file sono: c = (delta_y_scaled) / delta_x
                                                # dove delta_y_scaled = (delta_y_blender * precision)
                                                # quindi: delta_y_blender = (c * delta_x) / precision
                                                
                                                # Imposta handle type a FREE per poterle modificare
                                                kf.handle_left_type = 'FREE'
                                                kf.handle_right_type = 'FREE'
                                                
                                                # Calcola le posizioni delle handle
                                                # Usiamo delta_x = 1 frame (come nell'exporter)
                                                delta_x = 1.0
                                                tdiv = 1.0 if format_type == 0x22 else div   # float: tangenti in unita' reali
                                                
                                                # Handle sinistra (in tangent = c0)
                                                # c0 = (delta_y * precision) / delta_x
                                                # delta_y = (c0 * delta_x) / precision
                                                delta_y_left = (c0 * delta_x) / tdiv
                                                kf.handle_left[0] = kf.co[0] - delta_x
                                                kf.handle_left[1] = kf.co[1] - delta_y_left
                                                
                                                # Handle destra (out tangent = c1)
                                                delta_y_right = (c1 * delta_x) / tdiv
                                                kf.handle_right[0] = kf.co[0] + delta_x
                                                kf.handle_right[1] = kf.co[1] + delta_y_right
                            
                            track_ptr += t_size
                        
                        # Stampa i dettagli delle tracce trovate
                        if track_list:
                            print(f"    Tracks: {', '.join(track_list)}")
                        if min_frame != float('inf'):
                            print(f"    Frame range: {int(min_frame)} → {int(max_frame)}")
                            if append_mode:
                                print(f"    Operation: KEYFRAMES APPENDED (offset: +{frame_offset})")
                            else:
                                print(f"    Operation: KEYFRAMES INSERTED")
                        else:
                            print(f"    Operation: NO KEYFRAMES (empty tracks)")
                    else:
                        print(f"    Operation: EMPTY NODE (no tracks)")
                    
                    current_node_offset += n_size
                    global_node_idx += 1
                    
                current_section_offset += h_size
        
        # Imposta il render range della scena: inizio sempre da 0,
        # fine sull'ultimo frame trovato in tutta l'animazione importata
        # (su qualsiasi nodo/sezione, incluso eventuale frame_offset di append).
        bpy.context.scene.frame_start = 0
        bpy.context.scene.frame_end = max(int(global_max_frame), 1)
        bpy.context.scene.frame_current = 0
        print(f"\nScene frame range set: 0 -> {int(global_max_frame)}")
        
        # Salva loop/loopFrame come custom property sull'action, così
        # l'exporter può recuperarli automaticamente senza doverli
        # reinserire manualmente ogni volta.
        if arm and arm.animation_data and arm.animation_data.action:
            action = arm.animation_data.action
            action["capcom_loop"] = file_has_loop
            action["capcom_loop_frame"] = file_loop_frame
            if face_game_mode:
                mark_face_game(action)          # location del viso in unita' di gioco
            print(f"Saved loop info on action '{action.name}': loop={file_has_loop}, loop_frame={file_loop_frame}")
        
        print(f"\n{'='*60}")
        print("IMPORT COMPLETED")
        print(f"{'='*60}\n")
        return True
        
    except Exception as e:
        print(f"ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        return False

class IMPORT_OT_capcom_outbreak_v15(bpy.types.Operator, ImportHelper):
    bl_idname = "import_anim.capcom_outbreak_v15"
    bl_label = "Import Outbreak v1.15"
    filename_ext = ".mot"
    
    create_new_action: BoolProperty(
        name="New Action",
        description="Create a new action (keeps existing animations)",
        default=False,
    )
    
    append_mode: BoolProperty(
        name="Append Mode",
        description="Add animation to current action starting at timeline cursor",
        default=False,
    )
    
    ignore_face: BoolProperty(
        name="Ignore Face (0x06)",
        description="Skip facial animation section (Node22-27)",
        default=False,
    )

    def execute(self, context):
        # Ottieni la posizione corrente del cursore nella timeline
        current_frame = context.scene.frame_current
        
        # Se append_mode è attivo, usa il frame corrente come offset
        frame_offset = current_frame if self.append_mode else 0
        
        apply_capcom_logic_v15(self.filepath, append_mode=self.append_mode, frame_offset=frame_offset, create_new_action=self.create_new_action, ignore_face=self.ignore_face)
        return {'FINISHED'}

def menu_func_import(self, context):
    self.layout.operator(IMPORT_OT_capcom_outbreak_v15.bl_idname, text="Outbreak Import (.mot)")

def register():
    bpy.utils.register_class(IMPORT_OT_capcom_outbreak_v15)
    bpy.types.TOPBAR_MT_file_import.append(menu_func_import)

def unregister():
    bpy.utils.unregister_class(IMPORT_OT_capcom_outbreak_v15)
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import)

if __name__ == "__main__":
    register()