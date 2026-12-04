"""
OB Hierarchy - porta un modello Outbreak alla gerarchia "HD" di test_hd.FBX.

Un modello letto dall'NBD originale (es. P07_00.fbx) ha questa struttura:
    Node0 (Empty) > Node1 (Empty) > Node2 (armatura, spostata a y=110) > ossa Node3, Node10...
    mesh figlie di Node2 (con offset -110)
La gerarchia HD (test_hd.FBX) invece e':
    Node0 (armatura) > ossa Node1 > Node2 > Node3 / Node10 ...
    mesh figlie di Node0 (posizione 0)
Cosi' Retarget, Tweaker e le animazioni lavorano sul modello come su test_hd.

Cosa fa il pulsante (con il modello caricato):
  1. crea l'armatura Node0 (stessa rotazione/scala dell'Empty Node0) con le ossa Node1 e Node2 in piu'
     e tutte le ossa originali nella stessa posizione nel mondo; orientamento delle ossa come test_hd
     (asse Y dell'osso = asse Y dell'armatura, roll 0) e stessa lunghezza
  2. Node2 viene SCOLLEGATO da Node1 (use_connect = False): in Pose Mode la sua Location si puo' muovere
  3. le mesh diventano figlie di Node0 (posizione nel mondo e pesi invariati), il modificatore
     Armature punta alla nuova armatura
  4. elimina la vecchia armatura e gli Empty Node0/Node1
  5. se il modello e' gia' HD (Node1 e Node2 sono ossa) scollega solo Node2

Installazione: Edit > Preferences > Add-ons > Install... > ob_hierarchy.py. Pannello: sidebar (N) > "OB Hierarchy".
"""
bl_info = {
    "name": "OB Hierarchy",
    "author": "CarlVercetti & Claude",
    "version": (1, 0, 0),
    "blender": (3, 0, 0),
    "location": "View3D > Sidebar (N) > OB Hierarchy",
    "description": "Porta la gerarchia di un modello Outbreak (es. P07) a quella HD di test_hd (Node0 armatura, Node1/Node2 ossa)",
    "category": "Rigging",
}

import bpy
from mathutils import Matrix, Vector

__version__ = "1.0.0"

# Node2 nella gerarchia HD: lunghezza dell'osso (come test_hd)
NODE1_TOP = 110.0
NODE2_LEN = 0.5


def find_armature(context):
    """Armatura attiva (o di una mesh attiva) con ossa NodeN; altrimenti la prima della scena."""
    def ok(o):
        return o is not None and o.type == 'ARMATURE' and any(b.name.startswith("Node") for b in o.data.bones)
    o = context.view_layer.objects.active
    if o is not None and o.type == 'MESH':
        for m in o.modifiers:
            if m.type == 'ARMATURE' and ok(m.object):
                return m.object
    if ok(o):
        return o
    for o in context.scene.objects:
        if ok(o):
            return o
    return None


def layout_of(arm):
    if arm is None:
        return "none"
    names = {b.name for b in arm.data.bones}
    if "Node1" in names and "Node2" in names:
        return "hd"
    return "orig"


def _set_props(obj, src=None):
    gid = 0
    if src is not None:
        gid = src.get("GroupId", src.get("groupID", 0))
    obj["GroupId"] = gid
    obj["groupID"] = gid


def disconnect_node2(arm):
    """use_connect = False per Node2 (come disconnect_node2.py). True se ha cambiato qualcosa."""
    bpy.context.view_layer.objects.active = arm
    mode = arm.mode
    if mode != 'EDIT':
        bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones.get("Node2")
    changed = bool(eb and eb.use_connect)
    if eb:
        eb.use_connect = False
    bpy.ops.object.mode_set(mode='OBJECT' if mode != 'EDIT' else 'EDIT')
    return changed


def convert(context):
    """-> (messaggio, livello)"""
    old = find_armature(context)
    if old is None:
        return "Nessuna armatura con ossa NodeN nella scena.", 'ERROR'
    if layout_of(old) == "hd":
        ch = disconnect_node2(old)
        return ("Il modello e' gia' HD: Node2 scollegato da Node1." if ch
                else "Il modello e' gia' HD e Node2 era gia' scollegato: niente da fare."), 'INFO'

    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    # catena di Empty sopra l'armatura (Node1, Node0)
    top = old
    chain = []
    while top.parent is not None and top.parent.type == 'EMPTY':
        top = top.parent
        chain.append(top)
    base = top.matrix_world.copy() if chain else old.matrix_world.copy()   # spazio dell'armatura HD (= Node0)
    # trasformazione dallo spazio della vecchia armatura a quello della nuova
    T = base.inverted() @ old.matrix_world

    meshes = [o for o in bpy.data.objects if o.type == 'MESH' and
              (o.parent == old or any(m.type == 'ARMATURE' and m.object == old for m in o.modifiers))]
    old_bones = [(b.name, b.parent.name if b.parent else None, b.matrix_local.copy(), b.length,
                  dict(b.items()), old.pose.bones[b.name].rotation_mode) for b in old.data.bones]
    # ordine dei figli: prima i genitori
    order = []
    seen = set()
    def add(n):
        if n in seen:
            return
        p = next(x[1] for x in old_bones if x[0] == n)
        if p:
            add(p)
        seen.add(n)
        order.append(n)
    for b in old_bones:
        add(b[0])
    info = {b[0]: b for b in old_bones}

    # --- nuova armatura
    data = bpy.data.armatures.new("Node0_tmp")
    new = bpy.data.objects.new("Node0_tmp", data)
    context.scene.collection.objects.link(new)
    new.matrix_world = base
    data.display_type = old.data.display_type
    new.show_in_front = old.show_in_front
    context.view_layer.objects.active = new
    bpy.ops.object.mode_set(mode='EDIT')
    eb = data.edit_bones
    origin = T @ Vector((0.0, 0.0, 0.0))                      # dove sta Node2 (vecchio oggetto armatura)
    n1 = eb.new("Node1")
    n1.head = (0.0, 0.0, 0.0)
    n1.tail = (0.0, origin.y if abs(origin.y) > 1e-6 else NODE1_TOP, 0.0)
    n2 = eb.new("Node2")
    n2.head = origin
    n2.tail = origin + Vector((0.0, NODE2_LEN, 0.0))
    n2.parent = n1
    n2.use_connect = False                                      # Node2 scollegato da Node1
    for n in order:
        _, par, mat, length, props, rmode = info[n]
        e = eb.new(n)
        e.head = (0.0, 0.0, 0.0)
        e.tail = (0.0, 1.0, 0.0)                                 # un osso di lunghezza 0 non ha asse: prima gli do una direzione
        e.matrix = Matrix.Translation((T @ mat).to_translation())      # orientamento di test_hd: assi dell'armatura, roll 0
        e.length = length
        e.parent = eb[par] if par else n2
        e.use_connect = False
    bpy.ops.object.mode_set(mode='OBJECT')
    for pb in new.pose.bones:
        if pb.name in info:
            pb.rotation_mode = info[pb.name][5]
            for k, v in info[pb.name][4].items():
                if not k.startswith("_"):
                    pb[k] = v
            _set_props(pb, pb)
        else:
            pb.rotation_mode = 'QUATERNION'
            _set_props(pb)
    for k, v in old.items():
        if not k.startswith("_"):
            new[k] = v
    _set_props(new, old)

    # --- mesh: figlie della nuova armatura, posizione nel mondo invariata
    for m in meshes:
        w = m.matrix_world.copy()
        m.parent = new
        m.parent_type = 'OBJECT'
        m.matrix_parent_inverse = Matrix.Identity(4)
        m.matrix_world = w
        for mod in m.modifiers:
            if mod.type == 'ARMATURE' and mod.object == old:
                mod.object = new

    # --- pulizia
    old_data = old.data
    todel = [old] + chain
    for o in todel:
        if not o.children:
            bpy.data.objects.remove(o, do_unlink=True)
    if old_data.users == 0:
        bpy.data.armatures.remove(old_data)
    new.name = "Node0"
    new.data.name = "Node0"
    for o in bpy.context.selected_objects:
        o.select_set(False)
    new.select_set(True)
    context.view_layer.objects.active = new
    return ("Gerarchia HD creata: armatura Node0 con %d ossa (Node1 e Node2 inclusi), %d mesh figlie di Node0, "
            "Node2 scollegato da Node1." % (len(new.data.bones), len(meshes))), 'INFO'


class OBH_OT_convert(bpy.types.Operator):
    bl_idname = "obh.convert"
    bl_label = "Porta alla gerarchia HD"
    bl_description = ("Ricostruisce la gerarchia di test_hd sul modello caricato (armatura Node0 con ossa Node1/Node2, "
                      "mesh figlie di Node0) e scollega Node2 da Node1")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        try:
            msg, lvl = convert(context)
        except Exception as e:      # noqa
            self.report({'ERROR'}, "Conversione non riuscita: %s" % e)
            return {'CANCELLED'}
        self.report({lvl}, msg)
        return {'FINISHED'} if lvl != 'ERROR' else {'CANCELLED'}


class OBH_PT_panel(bpy.types.Panel):
    bl_label = "OB Hierarchy"
    bl_idname = "OBH_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "OB Hierarchy"

    def draw(self, context):
        lay = self.layout
        arm = find_armature(context)
        st = layout_of(arm)
        if st == "none":
            lay.label(text="Nessuna armatura NodeN nella scena", icon='ERROR')
            return
        lay.label(text="Armatura: %s" % arm.name, icon='ARMATURE_DATA')
        if st == "hd":
            lay.label(text="Gerarchia HD (Node1/Node2 sono ossa)", icon='CHECKMARK')
            eb = arm.data.bones.get("Node2")
            if eb is not None and eb.use_connect:
                lay.label(text="Node2 e' collegato a Node1", icon='INFO')
            lay.operator("obh.convert", text="Scollega Node2 da Node1")
        else:
            lay.label(text="Gerarchia originale (NBD)", icon='INFO')
            lay.operator("obh.convert", icon='OUTLINER_OB_ARMATURE')


classes = (OBH_OT_convert, OBH_PT_panel)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
