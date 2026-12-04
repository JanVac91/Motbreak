bl_info = {
    "name": "Capcom Outbreak Animation Exporter (V2.12)",
    "author": "CarlVercetti & Claude",
    "version": (2, 12, 0),
    "blender": (3, 0, 0),
    "location": "File > Export > Capcom Outbreak Exporter (.mot)",
    "description": "V2.12: face locations (Node23-27) in game units for actions marked face_units=game",
    "category": "Import-Export",
}

import bpy
import struct
from bpy_extras.io_utils import ExportHelper
from bpy.props import IntProperty, BoolProperty
import os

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


class EXPORT_OT_capcom_mot_v2(bpy.types.Operator, ExportHelper):
    bl_idname = "export_anim.capcom_mot_v2"
    bl_label = "Export Capcom (.mot)"
    filename_ext = ".mot"
    
    use_loop: BoolProperty(
        name="Enable Loop",
        description="Enable animation loop (ignored if 'Auto Loop from Import' is checked)",
        default=False,
    )
    
    loop_frame: IntProperty(
        name="Loop Frame",
        description="Frame where loop starts (ignored if 'Auto Loop from Import' is checked)",
        default=0,
        min=0,
    )
    
    auto_loop: BoolProperty(
        name="Auto Loop (from Import)",
        description="Read loop/loop_frame automatically from the action's saved import data, ignoring the fields above",
        default=True,
    )
    
    export_face: BoolProperty(
        name="Export Face (Node23-27)",
        description="Include facial animation section (0x06) in the export",
        default=False,
    )

    def execute(self, context):
        print("\n" + "="*60)
        print("EXPORTING ANIMATION")
        print("="*60)
        
        # Cerca l'armatura - può essere Node2 o Node0
        arm = bpy.data.objects.get("Node2")
        arm_is_node0 = False
        
        if not arm or arm.type != 'ARMATURE':
            arm = bpy.data.objects.get("Node0")
            if arm and arm.type == 'ARMATURE':
                arm_is_node0 = True
                print("STRUCTURE: Node0 is ARMATURE (alternative structure)")
            else:
                self.report({'ERROR'}, "No armature found (searched Node2 and Node0)")
                return {'CANCELLED'}
        else:
            print("STRUCTURE: Node2 is ARMATURE (standard structure)")
        
        print(f"Armature: {arm.name}")
        
        # ====== AUTO LOOP (read from action custom properties) ======
        # Se auto_loop è attivo, prova a leggere "capcom_loop" e
        # "capcom_loop_frame" dalla custom property dell'action corrente
        # (salvate dall'importer v1.13+). Se non trovate, usa i valori
        # manuali use_loop/loop_frame come fallback.
        effective_use_loop = self.use_loop
        effective_loop_frame = self.loop_frame
        
        if self.auto_loop:
            action = arm.animation_data.action if arm.animation_data else None
            if action and "capcom_loop" in action and "capcom_loop_frame" in action:
                effective_use_loop = bool(action["capcom_loop"])
                effective_loop_frame = int(action["capcom_loop_frame"])
                print(f"AUTO LOOP: read from action '{action.name}' -> loop={effective_use_loop}, loop_frame={effective_loop_frame}")
            else:
                print(f"AUTO LOOP: no saved loop data on action, falling back to manual fields (loop={effective_use_loop}, loop_frame={effective_loop_frame})")
        # ===============================================
        
        # ====== NODE1/NODE2 BONE STRUCTURE DETECTION (HD models) ======
        # Se Node1 e Node2 sono entrambi bones (HD model), l'importer NON
        # fa più alcun redirect: ogni bone scrive sulle proprie keyframe.
        # L'unica correzione rimasta è su Node2.LOC_Y, che in Blender viene
        # mostrato con un offset visivo di -node2_y_offset (per evitare che
        # il modello "voli", dato che Node2 ha use_connect=False e la sua
        # location è relativa all'head in rest pose). In export sommiamo
        # +node2_y_offset SOLO a Node2.LOC_Y per ripristinare il valore
        # originale che il gioco si aspetta. Tutti gli altri canali
        # (Node1.LOC_X/Z, Node2.LOC_X/Z, rotazioni, scale) sono invariati.
        node1_node2_are_bones = False
        node2_y_offset = 0.0
        
        if arm.type == 'ARMATURE' and "Node1" in arm.pose.bones and "Node2" in arm.pose.bones:
            node1_node2_are_bones = True
            print("STRUCTURE: HD model (Node1 and Node2 are BONES)")
            
            current_mode = arm.mode
            bpy.context.view_layer.objects.active = arm
            bpy.ops.object.mode_set(mode='EDIT')
            eb2 = arm.data.edit_bones.get("Node2")
            if eb2:
                node2_y_offset = eb2.head.y
            bpy.ops.object.mode_set(mode=current_mode)
            
            print(f"  -> No redirect: Node1 and Node2 export their own keyframes")
            print(f"  -> Node2.LOC_Y offset restore: +{node2_y_offset:.4f}")
        else:
            print("STRUCTURE: STANDARD model (Node1/Node2 are separate objects)")
        
        # Trova il frame range
        frame_start = int(context.scene.frame_start)
        frame_end = int(context.scene.frame_end)
        
        print(f"Frame range: {frame_start} → {frame_end}")
        print(f"Loop: {effective_use_loop}, Loop Frame: {effective_loop_frame}")
        
        ROT_PRECISION = 2607.5945876
        LOC_PRECISION = 16.0
        SCL_PRECISION = 16.0
        FACE_PRECISION = 256.0  # Node23, Node25, Node27
        FACE_PRECISION_ALT = 512.0  # Node24, Node26
        
        # Definizione track types (formato 0x12 = Hermite 16-bit)
        FORMAT_HERMITE_16 = 0x0012
        
        track_defs = [
            (0x001, "scale", 0, SCL_PRECISION),
            (0x002, "scale", 1, SCL_PRECISION),
            (0x004, "scale", 2, SCL_PRECISION),
            (0x008, "rotation_euler", 0, ROT_PRECISION),
            (0x010, "rotation_euler", 1, ROT_PRECISION),
            (0x020, "rotation_euler", 2, ROT_PRECISION),
            (0x040, "location", 0, LOC_PRECISION),
            (0x080, "location", 1, LOC_PRECISION),
            (0x100, "location", 2, LOC_PRECISION),
        ]
        
        file_data = bytearray()
        
        # LOWER SECTION (Node0-9)
        print("\n" + "="*60)
        print("BUILDING LOWER SECTION (Node0-9)")
        print("="*60)
        lower_section = self.build_section(arm, range(0, 10), track_defs, FORMAT_HERMITE_16, frame_start, frame_end, force_rotation=False, arm_is_node0=arm_is_node0, node1_node2_are_bones=node1_node2_are_bones, node2_y_offset=node2_y_offset, face_precision=FACE_PRECISION, face_precision_alt=FACE_PRECISION_ALT)
        
        # Header LOWER
        h_type_lower = 0x80000002
        h_count_lower = 0x0A
        h_size_lower = 20 + len(lower_section)
        h_loop = 1 if effective_use_loop else 0
        h_loopFrame = float(effective_loop_frame) if effective_use_loop else 0.0
        
        print(f"\nLOWER header: type=0x{h_type_lower:08X}, count={h_count_lower}, size={h_size_lower}")
        print(f"LOWER section: {len(lower_section)} bytes")
        
        file_data.extend(struct.pack("<IIIIf", h_type_lower, h_count_lower, h_size_lower, h_loop, h_loopFrame))
        file_data.extend(lower_section)
        
        # UPPER SECTION (Node10-21)
        print("\n" + "="*60)
        print("BUILDING UPPER SECTION (Node10-21)")
        print("="*60)
        upper_section = self.build_section(arm, range(10, 22), track_defs, FORMAT_HERMITE_16, frame_start, frame_end, force_rotation=True, arm_is_node0=arm_is_node0, node1_node2_are_bones=node1_node2_are_bones, node2_y_offset=node2_y_offset, face_precision=FACE_PRECISION, face_precision_alt=FACE_PRECISION_ALT)
        
        # Header UPPER
        h_type_upper = 0x80000002
        h_count_upper = 0x0C
        h_size_upper = 20 + len(upper_section)
        
        print(f"\nUPPER header: type=0x{h_type_upper:08X}, count={h_count_upper}, size={h_size_upper}")
        print(f"UPPER section: {len(upper_section)} bytes")
        
        file_data.extend(struct.pack("<IIIIf", h_type_upper, h_count_upper, h_size_upper, h_loop, h_loopFrame))
        file_data.extend(upper_section)
        
        # FACE SECTION (Node22-27) - opzionale
        face_section = bytearray()
        if self.export_face:
            print("\n" + "="*60)
            print("BUILDING FACE SECTION (Node22-27)")
            print("="*60)
            face_section = self.build_section(arm, range(22, 28), track_defs, FORMAT_HERMITE_16, frame_start, frame_end, force_rotation=False, arm_is_node0=arm_is_node0, node1_node2_are_bones=node1_node2_are_bones, node2_y_offset=node2_y_offset, face_precision=FACE_PRECISION, face_precision_alt=FACE_PRECISION_ALT)
            
            h_type_face = 0x80000002
            h_count_face = 0x06
            h_size_face = 20 + len(face_section)
            
            print(f"\nFACE header: type=0x{h_type_face:08X}, count={h_count_face}, size={h_size_face}")
            print(f"FACE section: {len(face_section)} bytes")
            
            file_data.extend(struct.pack("<IIIIf", h_type_face, h_count_face, h_size_face, h_loop, h_loopFrame))
            file_data.extend(face_section)
        
        # Salva file
        try:
            with open(self.filepath, "wb") as f:
                f.write(file_data)
            
            print("\n" + "="*60)
            print(f"EXPORT COMPLETE")
            print(f"File: {self.filepath}")
            print(f"Total: {len(file_data)} bytes")
            print(f"LOWER: {len(lower_section)} bytes")
            print(f"UPPER: {len(upper_section)} bytes")
            if self.export_face:
                print(f"FACE: {len(face_section)} bytes")
            print("="*60 + "\n")
            
            self.report({'INFO'}, f"Export successful: {len(file_data)} bytes")
            return {'FINISHED'}
            
        except Exception as e:
            print(f"ERROR: {e}")
            import traceback
            traceback.print_exc()
            self.report({'ERROR'}, f"Export failed: {e}")
            return {'CANCELLED'}
    
    def build_section(self, arm, node_range, track_defs, format_type, frame_start, frame_end, force_rotation=False, arm_is_node0=False, node1_node2_are_bones=False, node2_y_offset=0.0, face_precision=256.0, face_precision_alt=512.0):
        """Costruisce una sezione (LOWER o UPPER)"""
        section_data = bytearray()
        
        # Pre-check: se Node0=armatura, controlla se Node2 ha già animazioni
        node2_has_animations = False
        node0_has_animations = False
        
        if arm_is_node0:
            # Controlla Node2 (bone)
            if arm.type == 'ARMATURE' and "Node2" in arm.pose.bones and arm.animation_data and arm.animation_data.action:
                action = arm.animation_data.action
                for fc in action.fcurves:
                    if fc.data_path.startswith('pose.bones["Node2"].'):
                        node2_has_animations = True
                        break
            
            # Controlla Node0 (bone, non l'oggetto armatura)
            if arm.type == 'ARMATURE' and "Node0" in arm.pose.bones and arm.animation_data and arm.animation_data.action:
                action = arm.animation_data.action
                for fc in action.fcurves:
                    if fc.data_path.startswith('pose.bones["Node0"].'):
                        node0_has_animations = True
                        break
            
            if node0_has_animations and node2_has_animations:
                print("\nWARNING: Both Node0 and Node2 have animations!")
                print("  Node2 animations will be kept, Node0 animations will be ignored")
            elif node0_has_animations and not node2_has_animations:
                print("\nNOTE: Node0 has animations, Node2 is empty")
                print("  Node0 animations will be moved to Node2 in the export")
        
        for node_idx in node_range:
            node_name = f"Node{node_idx}"
            
            # Trova il target e la sua action
            target = None
            action = None
            data_path_prefix = ""
            target_type = "NOT FOUND"
            write_empty_node0 = False
            use_node0_for_node2 = False
            
            # ====== NODE2.LOC_Y OFFSET RESTORE (HD models only) ======
            # Nessun redirect: Node1 e Node2 leggono dalle proprie fcurve
            # normalmente (gestito più sotto dal flusso standard). L'unica
            # eccezione è l'offset da sommare a Node2.LOC_Y (axis=1) per
            # ripristinare il valore originale del file.
            value_offset_per_axis = {0: 0.0, 1: 0.0, 2: 0.0}
            if node1_node2_are_bones and node_idx == 2:
                value_offset_per_axis[1] = node2_y_offset
            # ===========================================================
            
            if arm_is_node0:
                # STRUTTURA ALTERNATIVA: Node0 = Armatura, Node1-27 = Bones
                if node_idx == 0:
                    # Node0 viene scritto vuoto se le sue animazioni vanno in Node2
                    if node0_has_animations and not node2_has_animations:
                        print(f"\n{node_name} (ARMATURE OBJECT - WILL BE FORCED EMPTY):")
                        print(f"  Note: Animations will be moved to Node2")
                        write_empty_node0 = True
                    else:
                        # Node0 normale (o Node2 ha già animazioni)
                        print(f"\n{node_name} (ARMATURE OBJECT):")
                    
                    target = arm
                    target_type = "ARMATURE OBJECT"
                    if arm.animation_data and arm.animation_data.action:
                        action = arm.animation_data.action
                    data_path_prefix = ""
                
                elif node_idx == 2:
                    # Node2: usa animazioni Node0 solo se Node2 vuoto e Node0 pieno
                    if node0_has_animations and not node2_has_animations:
                        print(f"\n{node_name} (BONE - receives Node0 bone animations):")
                        # Usa le animazioni di Node0 bone
                        if arm.type == 'ARMATURE' and "Node0" in arm.pose.bones:
                            target = arm.pose.bones["Node0"]
                            target_type = "BONE Node0 (writing as Node2)"
                            if arm.animation_data and arm.animation_data.action:
                                action = arm.animation_data.action
                            data_path_prefix = 'pose.bones["Node0"].'
                            use_node0_for_node2 = True
                        else:
                            target = None
                    else:
                        # Node2 normale (usa le sue animazioni o è vuoto)
                        print(f"\n{node_name} (BONE):")
                        if arm.type == 'ARMATURE' and node_name in arm.pose.bones:
                            target = arm.pose.bones[node_name]
                            target_type = "BONE"
                            if arm.animation_data and arm.animation_data.action:
                                action = arm.animation_data.action
                            data_path_prefix = f'pose.bones["{node_name}"].'
                
                else:
                    # Node1, Node3-27 sono ossa dentro l'armatura Node0
                    print(f"\n{node_name} (BONE):")
                    if arm.type == 'ARMATURE' and node_name in arm.pose.bones:
                        target = arm.pose.bones[node_name]
                        target_type = "BONE"
                        if arm.animation_data and arm.animation_data.action:
                            action = arm.animation_data.action
                        data_path_prefix = f'pose.bones["{node_name}"].'
            else:
                # STRUTTURA STANDARD: Node0/1 = Empty, Node2 = Armatura, Node3-27 = Bones
                print(f"\n{node_name}:")
                if node_idx in [0, 1]:
                    target = bpy.data.objects.get(node_name)
                    if target:
                        target_type = "SEPARATE OBJECT"
                        if target.animation_data and target.animation_data.action:
                            action = target.animation_data.action
                    data_path_prefix = ""
                elif node_idx == 2:
                    if arm.name == node_name:
                        target = arm
                        target_type = "ARMATURE OBJECT"
                        if arm.animation_data and arm.animation_data.action:
                            action = arm.animation_data.action
                        data_path_prefix = ""
                    elif arm.type == 'ARMATURE' and node_name in arm.pose.bones:
                        # HD model: Node2 è un bone, non l'armatura stessa
                        target = arm.pose.bones[node_name]
                        target_type = "BONE"
                        if arm.animation_data and arm.animation_data.action:
                            action = arm.animation_data.action
                        data_path_prefix = f'pose.bones["{node_name}"].'
                else:
                    # Node3-21 sono ossa dentro l'armatura
                    if arm.type == 'ARMATURE' and node_name in arm.pose.bones:
                        target = arm.pose.bones[node_name]
                        target_type = "BONE"
                        if arm.animation_data and arm.animation_data.action:
                            action = arm.animation_data.action
                        data_path_prefix = f'pose.bones["{node_name}"].'
            
            if target:
                print(f"  Target: {target.name if hasattr(target, 'name') else 'PoseBone'} ({target_type})")
                print(f"  Action: {action.name if action else 'NONE'}")
                if use_node0_for_node2:
                    print(f"  Using Node0 bone animations")
            else:
                print(f"  Target: NOT FOUND")
            
            # Raccogli i track per questo nodo
            node_tracks = bytearray()
            n_type_flags = 0
            track_count = 0
            
            track_names = {
                0x001: "SCL_X", 0x002: "SCL_Y", 0x004: "SCL_Z",
                0x008: "ROT_X", 0x010: "ROT_Y", 0x020: "ROT_Z",
                0x040: "LOC_X", 0x080: "LOC_Y", 0x100: "LOC_Z"
            }
            
            for track_id, prop, axis, precision in track_defs:
                # Le location facciali (Node23-27) usano FACE_PRECISION,
                # ma Node24/26 usano face_precision_alt (512.0) invece di
                # face_precision (256.0) usato da Node23/25/27.
                face_game = is_face_loc(node_idx, prop) and action_face_game(action)
                if face_game:
                    precision = FACE_LOC_DIV          # formato nuovo: raw = (valore + riposo) * 16
                elif prop == "location" and 23 <= node_idx <= 27:
                    precision = face_precision_alt if node_idx in (24, 26) else face_precision
                
                # Costruisci il data path
                if target and hasattr(target, prop):
                    data_path = f"{data_path_prefix}{prop}" if data_path_prefix else prop
                    
                    # Cerca fcurve nell'action
                    fcurve = None
                    if action:
                        fcurve = action.fcurves.find(data_path, index=axis)
                    
                    # Node3-21: forza sempre ROT_X, Y, Z
                    is_rotation = prop == "rotation_euler"
                    is_bone = node_idx >= 3 and node_idx <= 21
                    
                    has_keyframes = fcurve and len(fcurve.keyframe_points) > 0
                    should_export = has_keyframes or (force_rotation and is_bone and is_rotation)
                    
                    track_name = track_names.get(track_id, f"UNKNOWN_{track_id:03X}")
                    
                    if should_export:
                        # Crea il track
                        keyframes_to_export = None
                        
                        if has_keyframes:
                            # Filtra keyframe nel range
                            valid_kf = [kp for kp in fcurve.keyframe_points if frame_start <= kp.co[0] <= frame_end]
                            
                            if len(valid_kf) > 0:
                                print(f"  {track_name}: {len(valid_kf)} keys")
                                keyframes_to_export = valid_kf
                            else:
                                continue
                        else:
                            # Crea keyframes di default
                            print(f"  {track_name}: DEFAULT")
                            keyframes_to_export = None
                        
                        # Tutte le location facciali (Node23-27, tutti gli assi)
                        # usano segno invertito, coerente con l'importer che
                        # legge con div=-precision (es. -256, -512).
                        is_facial_location = (23 <= node_idx <= 27) and prop == "location"
                        export_mult = -1.0 if (is_facial_location and not face_game) else 1.0
                        
                        # Offset HD: solo Node2.LOC_Y (axis==1) nei modelli HD
                        export_offset = value_offset_per_axis.get(axis, 0.0) if prop == "location" else 0.0
                        if face_game:
                            export_offset = face_rest(arm, node_idx)[axis]   # torna alla posizione assoluta
                        
                        track_data = self.create_track(track_id, format_type, keyframes_to_export, precision, frame_start, frame_end, value_offset=export_offset, value_mult=export_mult)
                        if track_data:
                            node_tracks.extend(track_data)
                            track_count += 1
                            n_type_flags |= track_id
            
            # Scrivi il nodo
            if write_empty_node0:
                # Node0 sempre vuoto anche se ha track
                print(f"  Node header: FORCED EMPTY")
                section_data.extend(struct.pack("<III", 0x80000000, 0, 12))
            elif track_count > 0:
                n_type = 0x80000000 | n_type_flags
                n_sub = track_count
                n_size = 12 + len(node_tracks)
                
                print(f"  Node header: tracks={n_sub}, size={n_size}")
                
                section_data.extend(struct.pack("<III", n_type, n_sub, n_size))
                section_data.extend(node_tracks)
            else:
                print(f"  Node header: EMPTY")
                section_data.extend(struct.pack("<III", 0x80000000, 0, 12))
        
        return section_data
    
    def calculate_tangents(self, kp, precision, value_mult=1.0):
        """Calcola tangenti c0 (in) e c1 (out) dalle handle di Blender.
        value_mult applica lo stesso segno usato per il valore principale
        (es. -1.0 per le location facciali Node23-27)."""
        delta_x_left = kp.co[0] - kp.handle_left[0]
        if delta_x_left != 0:
            delta_y_left = (kp.co[1] - kp.handle_left[1]) * value_mult * precision
            c0 = delta_y_left / delta_x_left
        else:
            c0 = 0.0
        
        delta_x_right = kp.handle_right[0] - kp.co[0]
        if delta_x_right != 0:
            delta_y_right = (kp.handle_right[1] - kp.co[1]) * value_mult * precision
            c1 = delta_y_right / delta_x_right
        else:
            c1 = 0.0
        
        c0_scaled = int(round(c0))
        c1_scaled = int(round(c1))
        
        c0_scaled = max(-32768, min(32767, c0_scaled))
        c1_scaled = max(-32768, min(32767, c1_scaled))
        
        return c0_scaled, c1_scaled
    
    def create_track(self, track_id, format_type, keyframes, precision, frame_start, frame_end, value_offset=0.0, value_mult=1.0):
        """Crea un track con formato Hermite 16-bit.
        value_offset viene aggiunto al valore (in unità Blender) PRIMA del
        value_mult - usato per ripristinare l'offset visivo di Node2.LOC_Y
        nei modelli HD.
        value_mult moltiplica il valore (offset incluso) prima della
        conversione - usato per invertire il segno delle location facciali
        (Node23-27), coerente con mult=-1.0/div negativo nell'importer."""
        if keyframes is None:
            num_keys = 2
            t_type = 0x80000000 | (format_type << 16) | track_id
            t_keys = num_keys
            t_size = 12 + (num_keys * 8)
            
            track_data = bytearray()
            track_data.extend(struct.pack("<III", t_type, t_keys, t_size))
            offset_scaled = int(round(value_offset * value_mult * precision))
            offset_scaled = max(-32768, min(32767, offset_scaled))
            track_data.extend(struct.pack("<hhhh", offset_scaled, frame_start, 0, 0))
            track_data.extend(struct.pack("<hhhh", offset_scaled, frame_end, 0, 0))
            return track_data
        
        num_keys = len(keyframes)
        
        if num_keys == 0:
            return None
        
        t_type = 0x80000000 | (format_type << 16) | track_id
        t_keys = num_keys
        t_size = 12 + (num_keys * 8)
        
        track_data = bytearray()
        track_data.extend(struct.pack("<III", t_type, t_keys, t_size))
        
        for kp in keyframes:
            frame = int(kp.co[0])
            value_float = (kp.co[1] + value_offset) * value_mult
            
            value_scaled = int(round(value_float * precision))
            value_scaled = max(-32768, min(32767, value_scaled))
            
            c0, c1 = self.calculate_tangents(kp, precision, value_mult)
            
            track_data.extend(struct.pack("<hhhh", value_scaled, frame, c0, c1))
        
        return track_data

def menu_func_export(self, context):
    self.layout.operator(EXPORT_OT_capcom_mot_v2.bl_idname, text="Capcom Outbreak (.mot)")

def register():
    bpy.utils.register_class(EXPORT_OT_capcom_mot_v2)
    bpy.types.TOPBAR_MT_file_export.append(menu_func_export)

def unregister():
    bpy.utils.unregister_class(EXPORT_OT_capcom_mot_v2)
    bpy.types.TOPBAR_MT_file_export.remove(menu_func_export)

if __name__ == "__main__":
    register()