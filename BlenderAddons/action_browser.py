bl_info = {
    "name": "Action Browser",
    "author": "CarlVercetti & Claude",
    "version": (1, 1, 0),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar (N) > Actions",
    "description": "Elenco delle action con ricerca, filtri, anteprima sul rig e unione di piu' action una dopo l'altra",
    "category": "Animation",
}

"""
Action Browser
==============
Un browser delle action al posto del menu a tendina di Blender, pensato per file con
centinaia di action (FBX con molte clip, animazioni convertite per Outbreak...).

* Tab laterale "Actions": scegli il rig, filtra (tutte / solo _OB / non _OB / compatibili col rig),
  cerca per nome, ordina per nome o lunghezza.
* Clic su una riga: l'action va sul rig e (a scelta) l'intervallo della scena si adatta e parte
  la riproduzione. Prev / Next scorrono l'elenco filtrato.
* Sotto-pannello Dettagli: nome (modificabile), frame, curve, ossa in comune col rig, fake user.
* Sotto-pannello Pulizia: elimina le action filtrate (con conferma).
* Sotto-pannello Unisci: spunta le action nell'elenco (casella a sinistra) o aggiungi quella attiva,
  scegli l'ordine e crea una NUOVA action con le action una dopo l'altra: la seconda parte il frame dopo
  la fine della prima, e cosi' via. Le originali non vengono toccate. Con "Continua il movimento" la
  posizione di Node1 (avanzamento orizzontale) di ogni pezzo riparte da dove finisce il precedente.
  Un osso animato solo in una delle action resta fermo all'ultimo valore negli altri tratti.
  Il loop (capcom_loop) viene preso dall'ultima action.

Le action esistenti non vengono modificate: assegna, rinomina, duplica, elimina e unisce (in una nuova).
"""

import math
import re

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, IntProperty, PointerProperty,
                       StringProperty)
from bpy.types import Operator, Panel, PropertyGroup, UIList

OB_RE = re.compile(r"_OB(\.\d+)?$")           # action create da Outbreak Retarget: nome_OB, nome_OB.001
BONE_RE = re.compile(r'pose\.bones\["([^"]+)"\]')

_CACHE = {}                                    # as_pointer() dell'action -> (ossa animate, numero di curve)


# ----------------------------------------------------------------------------
# Lettura delle action
# ----------------------------------------------------------------------------
def action_fcurves(action):
    """Tutte le fcurve di una action (Blender 3.6 - 5.x)."""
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


def action_info(action):
    """(insieme dei nomi delle ossa animate, numero di curve), in cache."""
    key = action.as_pointer()
    hit = _CACHE.get(key)
    if hit is None:
        fcs = action_fcurves(action)
        names = set()
        for fc in fcs:
            m = BONE_RE.match(fc.data_path)
            if m:
                names.add(m.group(1))
        hit = (frozenset(names), len(fcs))
        _CACHE[key] = hit
    return hit


def frame_count(action):
    fr = action.frame_range
    return int(round(fr[1] - fr[0])) + 1


def is_ob(action):
    return OB_RE.search(action.name) is not None


# ----------------------------------------------------------------------------
# Filtro e ordinamento (usato dalla lista e da Prev / Next)
# ----------------------------------------------------------------------------
def rig_of(s, context):
    if s.rig is not None and s.rig.type == 'ARMATURE':
        return s.rig
    ob = context.object
    if ob is not None and ob.type == 'ARMATURE':
        return ob
    return None


def rig_bones(rig):
    return frozenset(b.name for b in rig.data.bones) if rig is not None else None


def action_matches(s, action, bones):
    if s.mode == 'OB' and not is_ob(action):
        return False
    if s.mode == 'NOT_OB' and is_ob(action):
        return False
    if s.mode == 'COMPAT' and bones is not None and not (action_info(action)[0] & bones):
        return False
    q = s.search.strip().lower()
    return not q or q in action.name.lower()


def visible_indices(s, rig):
    """Indici (in bpy.data.actions) delle action che passano il filtro, nell'ordine scelto."""
    bones = rig_bones(rig)
    idx = [i for i, a in enumerate(bpy.data.actions) if action_matches(s, a, bones)]
    if s.sort == 'LEN_DESC':
        idx.sort(key=lambda i: (-frame_count(bpy.data.actions[i]), bpy.data.actions[i].name))
    elif s.sort == 'LEN_ASC':
        idx.sort(key=lambda i: (frame_count(bpy.data.actions[i]), bpy.data.actions[i].name))
    return idx


def filter_flags(s, rig, n, bitflag):
    """(flags, neworder) per UIList.filter_items."""
    vis = visible_indices(s, rig)
    shown = set(vis)
    flags = [bitflag if i in shown else 0 for i in range(n)]
    order = None
    if s.sort != 'NAME':
        rank = {i: r for r, i in enumerate(vis)}
        rest = [i for i in range(n) if i not in rank]
        for r, i in enumerate(rest, start=len(vis)):
            rank[i] = r
        order = [rank[i] for i in range(n)]
    return flags, order


# ----------------------------------------------------------------------------
# Anteprima sul rig
# ----------------------------------------------------------------------------
def fix_slot(ad, action):
    """Blender 4.4+: l'action ha degli slot, ne serve uno assegnato al rig."""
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


def show_action(context, s, action):
    rig = rig_of(s, context)
    if rig is None:
        return "Scegli un'armatura"
    ad = rig.animation_data_create()
    ad.action = action
    fix_slot(ad, action)
    scene = context.scene
    if s.set_range:
        fr = action.frame_range
        scene.frame_start = int(math.floor(fr[0]))
        scene.frame_end = max(scene.frame_start + 1, int(math.ceil(fr[1])))
        scene.frame_set(scene.frame_start)
    if s.autoplay and not context.screen.is_animation_playing:
        try:
            bpy.ops.screen.animation_play()
        except Exception:
            pass
    return None


def _on_select(self, context):
    i = self.index
    if 0 <= i < len(bpy.data.actions):
        err = show_action(context, self, bpy.data.actions[i])
        self.last_error = err or ""


def active_action(s):
    return bpy.data.actions[s.index] if 0 <= s.index < len(bpy.data.actions) else None


# ----------------------------------------------------------------------------
# Impostazioni
# ----------------------------------------------------------------------------
def _poll_armature(_self, obj):
    return obj.type == 'ARMATURE'


class ABR_MergeItem(PropertyGroup):
    action: PointerProperty(name="Action", type=bpy.types.Action)


class ABR_Settings(PropertyGroup):
    rig: PointerProperty(name="Rig", type=bpy.types.Object, poll=_poll_armature,
                         description="Armatura su cui vedere le action. Vuoto: l'armatura selezionata")
    search: StringProperty(name="Cerca", default="", options={'TEXTEDIT_UPDATE'})
    mode: EnumProperty(
        name="Mostra", default='ALL',
        items=[('ALL', "Tutte", "Tutte le action del file"),
               ('OB', "Solo _OB", "Action create da Outbreak Retarget (nome che finisce per _OB)"),
               ('NOT_OB', "Non _OB", "Tutte tranne quelle _OB"),
               ('COMPAT', "Compatibili col rig", "Action che animano almeno un osso del rig scelto")])
    sort: EnumProperty(
        name="Ordina", default='NAME',
        items=[('NAME', "Nome", ""), ('LEN_DESC', "Piu' lunghe", ""), ('LEN_ASC', "Piu' corte", "")])
    index: IntProperty(name="Action", default=-1, update=_on_select)
    autoplay: BoolProperty(name="Riproduci", default=False,
                           description="Avvia la riproduzione quando scegli un'action")
    set_range: BoolProperty(name="Intervallo = action", default=True,
                            description="Adatta inizio e fine della scena all'action scelta")
    last_error: StringProperty(default="")
    merge_items: CollectionProperty(type=ABR_MergeItem)
    merge_index: IntProperty(default=0)
    merge_name: StringProperty(name="Nome", default="",
                               description="Nome della nuova action. Vuoto: i nomi delle action uniti da +")
    merge_root: BoolProperty(name="Continua il movimento", default=False,
                             description="Sposta la posizione di Node1 di ogni pezzo in modo che parta da dove "
                                         "finisce il pezzo precedente (niente salto indietro)")


# ----------------------------------------------------------------------------
# Lista
# ----------------------------------------------------------------------------
class ABR_UL_actions(UIList):
    bl_idname = "ABR_UL_actions"

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        s = context.scene.act_browser
        rig = rig_of(s, context)
        row = layout.row(align=True)
        mk = row.operator("act_browser.merge_toggle", text="",
                          icon='CHECKBOX_HLT' if merge_pos(s, item) >= 0 else 'CHECKBOX_DEHLT', emboss=False)
        mk.index = index
        ico = 'FILE_TICK' if is_ob(item) else 'ACTION'
        if rig is not None and rig.animation_data and rig.animation_data.action == item:
            ico = 'PLAY'
        row.label(text="", icon=ico)
        row.prop(item, "name", text="", emboss=False)
        sub = row.row(align=True)
        sub.alignment = 'RIGHT'
        sub.label(text=f"{frame_count(item)}f")
        if item.use_fake_user:
            sub.label(text="", icon='FAKE_USER_ON')

    def filter_items(self, context, data, propname):
        s = context.scene.act_browser
        acts = getattr(data, propname)
        flags, order = filter_flags(s, rig_of(s, context), len(acts), self.bitflag_filter_item)
        return flags, (order or [])


# ----------------------------------------------------------------------------
# Operatori
# ----------------------------------------------------------------------------
class ABR_OT_step(Operator):
    bl_idname = "act_browser.step"
    bl_label = "Prev / Next"
    bl_description = "Action precedente o successiva dell'elenco filtrato"
    direction: IntProperty(default=1, options={'SKIP_SAVE'})

    def execute(self, context):
        s = context.scene.act_browser
        vis = visible_indices(s, rig_of(s, context))
        if not vis:
            self.report({'INFO'}, "Nessuna action nell'elenco")
            return {'CANCELLED'}
        pos = vis.index(s.index) if s.index in vis else (-1 if self.direction > 0 else len(vis))
        s.index = vis[(pos + self.direction) % len(vis)]
        return {'FINISHED'}


class ABR_OT_play(Operator):
    bl_idname = "act_browser.play"
    bl_label = "Play / Stop"
    bl_description = "Avvia o ferma la riproduzione"

    def execute(self, context):
        bpy.ops.screen.animation_play()
        return {'FINISHED'}


class ABR_OT_refresh(Operator):
    bl_idname = "act_browser.refresh"
    bl_label = "Aggiorna"
    bl_description = "Rilegge le ossa animate da ogni action (dopo aver modificato delle action)"

    def execute(self, context):
        _CACHE.clear()
        return {'FINISHED'}


class ABR_OT_unassign(Operator):
    bl_idname = "act_browser.unassign"
    bl_label = "Togli dal rig"
    bl_description = "Toglie l'action dal rig (non la elimina)"

    def execute(self, context):
        rig = rig_of(context.scene.act_browser, context)
        if rig is None or rig.animation_data is None:
            return {'CANCELLED'}
        rig.animation_data.action = None
        return {'FINISHED'}


class ABR_OT_duplicate(Operator):
    bl_idname = "act_browser.duplicate"
    bl_label = "Duplica"
    bl_description = "Crea una copia dell'action scelta"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.act_browser
        a = active_action(s)
        if a is None:
            return {'CANCELLED'}
        new = a.copy()
        new.use_fake_user = a.use_fake_user
        _CACHE.clear()
        s.index = list(bpy.data.actions).index(new)
        return {'FINISHED'}


def _confirm(op, context, event):
    try:
        return context.window_manager.invoke_confirm(op, event)
    except Exception:
        return context.window_manager.invoke_props_dialog(op)


def _remove_action(action):
    for ob in bpy.data.objects:
        ad = ob.animation_data
        if ad is not None and ad.action == action:
            ad.action = None
    bpy.data.actions.remove(action)


class ABR_OT_delete(Operator):
    bl_idname = "act_browser.delete"
    bl_label = "Elimina action"
    bl_description = "Elimina l'action scelta dal file"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return _confirm(self, context, event)

    def execute(self, context):
        s = context.scene.act_browser
        a = active_action(s)
        if a is None:
            return {'CANCELLED'}
        name = a.name
        s.index = -1
        _remove_action(a)
        _CACHE.clear()
        self.report({'INFO'}, f"Eliminata {name}")
        return {'FINISHED'}


class ABR_OT_delete_filtered(Operator):
    bl_idname = "act_browser.delete_filtered"
    bl_label = "Elimina le action filtrate"
    bl_description = ("Elimina dal file tutte le action che l'elenco mostra ora (filtro e ricerca compresi). "
                      "Annullabile con Ctrl+Z")
    bl_options = {'REGISTER', 'UNDO'}

    count: IntProperty(default=0, options={'SKIP_SAVE'})

    def invoke(self, context, event):
        s = context.scene.act_browser
        self.count = len(visible_indices(s, rig_of(s, context)))
        if self.count == 0:
            self.report({'INFO'}, "Nessuna action nell'elenco")
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        self.layout.label(text=f"Eliminare {self.count} action dal file?", icon='ERROR')
        self.layout.label(text="Sono quelle che l'elenco mostra ora.")

    def execute(self, context):
        s = context.scene.act_browser
        names = [bpy.data.actions[i].name for i in visible_indices(s, rig_of(s, context))]
        s.index = -1
        for n in names:
            a = bpy.data.actions.get(n)
            if a is not None:
                _remove_action(a)
        _CACHE.clear()
        self.report({'INFO'}, f"Eliminate {len(names)} action")
        return {'FINISHED'}


# ----------------------------------------------------------------------------
# Unisci action
# ----------------------------------------------------------------------------
def merge_pos(s, action):
    """Posizione (0...) della prima occorrenza dell'action nella lista da unire, o -1."""
    for i, it in enumerate(s.merge_items):
        if it.action == action:
            return i
    return -1


def key_span(action):
    """(primo, ultimo) frame con una chiave, o None se l'action non ha chiavi."""
    lo, hi = None, None
    for fc in action_fcurves(action):
        for kp in fc.keyframe_points:
            x = kp.co.x
            lo = x if lo is None or x < lo else lo
            hi = x if hi is None or x > hi else hi
    return None if lo is None else (lo, hi)


def _new_fcurve(rig, action, path, idx, group):
    if hasattr(action, "fcurve_ensure_for_datablock"):          # Blender 4.4+
        return action.fcurve_ensure_for_datablock(rig, path, index=idx, group_name=group)
    return action.fcurves.new(path, index=idx, action_group=group)


ROOT_RE = re.compile(r'pose\.bones\["Node1"\]\.location$')


def merge_actions(rig, actions, name, continue_root):
    """Crea una nuova action con le action una dopo l'altra. -> (action, frame totali, avvisi)"""
    warns = []
    chans = {}                      # (path, indice) -> {"group": nome, "keys": [tuple...]}
    last_y = {}                     # (path, indice) -> ultimo valore (per "Continua il movimento")
    end_prev = None
    offsets = []
    root_seen = False
    for n, act in enumerate(actions):
        span = key_span(act)
        if span is None:
            warns.append("%s: nessuna chiave, saltata" % act.name)
            offsets.append(None)
            continue
        off = 0.0 if end_prev is None else end_prev + 1.0 - span[0]
        offsets.append(off)
        for fc in action_fcurves(act):
            if not len(fc.keyframe_points):
                continue
            key = (fc.data_path, fc.array_index)
            ch = chans.setdefault(key, {"group": fc.group.name if fc.group else "", "keys": []})
            first = min(fc.keyframe_points, key=lambda k: k.co.x)
            dy = 0.0
            if continue_root and ROOT_RE.match(fc.data_path):
                root_seen = True
                if key in last_y:
                    dy = last_y[key] - first.co.y
            for kp in fc.keyframe_points:
                ch["keys"].append((kp.co.x + off, kp.co.y + dy,
                                   kp.handle_left.x + off, kp.handle_left.y + dy,
                                   kp.handle_right.x + off, kp.handle_right.y + dy,
                                   kp.interpolation, kp.handle_left_type, kp.handle_right_type, kp.easing))
            lastk = max(fc.keyframe_points, key=lambda k: k.co.x)
            last_y[key] = lastk.co.y + dy
        end_prev = span[1] + off
    if continue_root and not root_seen:
        warns.append("Nessun canale Node1.location: \"Continua il movimento\" non ha avuto effetto")
    if end_prev is None:
        raise ValueError("Nessuna delle action ha chiavi")

    new = bpy.data.actions.new(name)
    ad = rig.animation_data_create()
    prev_action = ad.action
    ad.action = new
    for (path, idx), ch in chans.items():
        keys = sorted(ch["keys"], key=lambda k: k[0])
        fc = _new_fcurve(rig, new, path, idx, ch["group"] or _bone_group(path))
        fc.keyframe_points.add(len(keys))
        for kp, k in zip(fc.keyframe_points, keys):
            kp.co = (k[0], k[1])
            kp.handle_left_type = k[7]
            kp.handle_right_type = k[8]
            kp.handle_left = (k[2], k[3])
            kp.handle_right = (k[4], k[5])
            kp.interpolation = k[6]
            kp.easing = k[9]
        fc.update()
    fix_slot(ad, new)
    last = actions[max(i for i, o in enumerate(offsets) if o is not None)]
    new["capcom_loop"] = bool(last.get("capcom_loop", False))
    lf = last.get("capcom_loop_frame", None)
    if lf is not None:
        new["capcom_loop_frame"] = lf + offsets[max(i for i, o in enumerate(offsets) if o is not None)]
    new.use_fake_user = True
    ad.action = prev_action if prev_action is not None else new
    span0 = key_span(new)
    return new, int(round(span0[1] - span0[0])) + 1, warns


def _bone_group(path):
    m = BONE_RE.match(path)
    return m.group(1) if m else ""


class ABR_OT_merge_toggle(Operator):
    bl_idname = "act_browser.merge_toggle"
    bl_label = "Da unire"
    bl_description = "Aggiunge o toglie questa action dalla lista da unire (la aggiunge in fondo)"
    bl_options = {'INTERNAL'}
    index: IntProperty(default=-1, options={'SKIP_SAVE'})

    def execute(self, context):
        s = context.scene.act_browser
        if not 0 <= self.index < len(bpy.data.actions):
            return {'CANCELLED'}
        a = bpy.data.actions[self.index]
        p = merge_pos(s, a)
        if p >= 0:
            s.merge_items.remove(p)
            s.merge_index = min(s.merge_index, len(s.merge_items) - 1)
        else:
            s.merge_items.add().action = a
            s.merge_index = len(s.merge_items) - 1
        return {'FINISHED'}


class ABR_OT_merge_add(Operator):
    bl_idname = "act_browser.merge_add"
    bl_label = "Aggiungi l'action attiva"
    bl_description = "Aggiunge in fondo l'action scelta nell'elenco (anche se e' gia' nella lista: utile per ripetere un ciclo)"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        s = context.scene.act_browser
        a = active_action(s)
        if a is None:
            self.report({'INFO'}, "Scegli un'action nell'elenco")
            return {'CANCELLED'}
        s.merge_items.add().action = a
        s.merge_index = len(s.merge_items) - 1
        return {'FINISHED'}


class ABR_OT_merge_move(Operator):
    bl_idname = "act_browser.merge_move"
    bl_label = "Sposta"
    bl_description = "Sposta in su o in giu' l'action selezionata nella lista da unire"
    bl_options = {'INTERNAL'}
    direction: IntProperty(default=1, options={'SKIP_SAVE'})

    def execute(self, context):
        s = context.scene.act_browser
        i, j = s.merge_index, s.merge_index + self.direction
        if not (0 <= i < len(s.merge_items) and 0 <= j < len(s.merge_items)):
            return {'CANCELLED'}
        s.merge_items.move(i, j)
        s.merge_index = j
        return {'FINISHED'}


class ABR_OT_merge_remove(Operator):
    bl_idname = "act_browser.merge_remove"
    bl_label = "Togli"
    bl_description = "Toglie dalla lista l'action selezionata (o svuota tutta la lista)"
    bl_options = {'INTERNAL'}
    clear: BoolProperty(default=False, options={'SKIP_SAVE'})

    def execute(self, context):
        s = context.scene.act_browser
        if self.clear:
            s.merge_items.clear()
            s.merge_index = 0
        elif 0 <= s.merge_index < len(s.merge_items):
            s.merge_items.remove(s.merge_index)
            s.merge_index = min(s.merge_index, len(s.merge_items) - 1)
        return {'FINISHED'}


class ABR_OT_merge_run(Operator):
    bl_idname = "act_browser.merge_run"
    bl_label = "Unisci in una nuova action"
    bl_description = ("Crea una nuova action con le action della lista una dopo l'altra. "
                      "Le originali non vengono modificate")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.act_browser
        rig = rig_of(s, context)
        if rig is None:
            self.report({'ERROR'}, "Scegli o seleziona un'armatura")
            return {'CANCELLED'}
        acts = [it.action for it in s.merge_items if it.action is not None]
        if len(acts) < 2:
            self.report({'ERROR'}, "Servono almeno due action nella lista")
            return {'CANCELLED'}
        name = s.merge_name.strip()
        if not name:
            name = "+".join(a.name for a in acts)
            if len(name) > 60:
                name = "%s+%d_altre" % (acts[0].name[:40], len(acts) - 1)
        try:
            new, frames, warns = merge_actions(rig, acts, name, s.merge_root)
        except Exception as e:                       # noqa
            self.report({'ERROR'}, "Unione non riuscita: %s" % e)
            return {'CANCELLED'}
        _CACHE.clear()
        s.index = list(bpy.data.actions).index(new)
        msg = "Creata '%s': %d action, %d frame" % (new.name, len(acts), frames)
        if warns:
            msg += " | " + "; ".join(warns)
        self.report({'WARNING'} if warns else {'INFO'}, msg)
        return {'FINISHED'}


class ABR_UL_merge(UIList):
    bl_idname = "ABR_UL_merge"

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.label(text="%d." % (index + 1))
        if item.action is None:
            row.label(text="(action eliminata)", icon='ERROR')
            return
        row.label(text=item.action.name, icon='ACTION')
        sub = row.row(align=True)
        sub.alignment = 'RIGHT'
        sub.label(text="%df" % frame_count(item.action))


# ----------------------------------------------------------------------------
# Pannelli
# ----------------------------------------------------------------------------
class ABR_PT_main(Panel):
    bl_label = "Action Browser"
    bl_idname = "ABR_PT_main"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Actions"

    def draw(self, context):
        lay = self.layout
        s = context.scene.act_browser
        rig = rig_of(s, context)

        lay.prop(s, "rig")
        if rig is None:
            lay.label(text="Scegli o seleziona un'armatura", icon='INFO')
        row = lay.row(align=True)
        row.prop(s, "mode", text="")
        row.prop(s, "sort", text="")
        row.operator("act_browser.refresh", text="", icon='FILE_REFRESH')
        lay.prop(s, "search", icon='VIEWZOOM', text="")

        vis = visible_indices(s, rig)
        lay.template_list("ABR_UL_actions", "", bpy.data, "actions", s, "index", rows=12)
        lay.label(text=f"{len(vis)} di {len(bpy.data.actions)} action")

        row = lay.row(align=True)
        row.operator("act_browser.step", text="", icon='TRIA_LEFT').direction = -1
        row.operator("act_browser.play", text="Play / Stop", icon='PLAY')
        row.operator("act_browser.step", text="", icon='TRIA_RIGHT').direction = 1
        row = lay.row(align=True)
        row.prop(s, "autoplay", toggle=True)
        row.prop(s, "set_range", toggle=True)
        if s.last_error:
            lay.label(text=s.last_error, icon='ERROR')


class ABR_PT_details(Panel):
    bl_label = "Dettagli"
    bl_idname = "ABR_PT_details"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Actions"
    bl_parent_id = "ABR_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        lay = self.layout
        s = context.scene.act_browser
        a = active_action(s)
        if a is None:
            lay.label(text="Nessuna action scelta", icon='INFO')
            return
        rig = rig_of(s, context)
        fr = a.frame_range
        names, ncurves = action_info(a)
        col = lay.column(align=True)
        col.prop(a, "name", text="")
        col.label(text=f"Frame {fr[0]:g} - {fr[1]:g}  ({frame_count(a)} frame)")
        fps = context.scene.render.fps / max(context.scene.render.fps_base, 1e-6)
        col.label(text=f"Durata {frame_count(a) / fps:.2f} s a {fps:g} fps")
        col.label(text=f"Curve {ncurves}  |  ossa animate {len(names)}")
        if rig is not None:
            common = len(names & rig_bones(rig))
            row = col.row()
            row.alert = common == 0
            row.label(text=f"Ossa in comune col rig: {common} su {len(rig.data.bones)}")
        col.label(text=f"Utenti {a.users}" + ("  |  creata da Outbreak Retarget" if is_ob(a) else ""))
        col.prop(a, "use_fake_user")
        row = lay.row(align=True)
        row.operator("act_browser.duplicate", icon='DUPLICATE')
        row.operator("act_browser.unassign", icon='X')


class ABR_PT_clean(Panel):
    bl_label = "Pulizia"
    bl_idname = "ABR_PT_clean"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Actions"
    bl_parent_id = "ABR_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        lay = self.layout
        s = context.scene.act_browser
        lay.label(text="Agisce sulle action che vedi nell'elenco", icon='INFO')
        lay.operator("act_browser.delete", icon='TRASH')
        lay.operator("act_browser.delete_filtered", icon='TRASH')
        lay.label(text=f"Ora l'elenco ne mostra {len(visible_indices(s, rig_of(s, context)))}")


class ABR_PT_merge(Panel):
    bl_label = "Unisci"
    bl_idname = "ABR_PT_merge"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Actions"
    bl_parent_id = "ABR_PT_main"

    def draw(self, context):
        lay = self.layout
        s = context.scene.act_browser
        lay.label(text="Spunta le action nell'elenco (casella a sinistra)", icon='INFO')
        row = lay.row()
        row.template_list("ABR_UL_merge", "", s, "merge_items", s, "merge_index", rows=4)
        col = row.column(align=True)
        col.operator("act_browser.merge_add", text="", icon='ADD')
        col.operator("act_browser.merge_remove", text="", icon='REMOVE')
        col.separator()
        col.operator("act_browser.merge_move", text="", icon='TRIA_UP').direction = -1
        col.operator("act_browser.merge_move", text="", icon='TRIA_DOWN').direction = 1
        col.separator()
        col.operator("act_browser.merge_remove", text="", icon='X').clear = True
        total = 0
        for it in s.merge_items:
            if it.action is not None:
                total += frame_count(it.action)
        lay.label(text=f"{len(s.merge_items)} action  |  circa {total} frame in tutto")
        lay.prop(s, "merge_name")
        lay.prop(s, "merge_root")
        r = lay.row()
        r.enabled = len(s.merge_items) >= 2
        r.operator("act_browser.merge_run", icon='NLA_PUSHDOWN')


classes = (ABR_MergeItem, ABR_Settings, ABR_UL_actions, ABR_UL_merge, ABR_OT_step, ABR_OT_play, ABR_OT_refresh,
           ABR_OT_unassign, ABR_OT_duplicate, ABR_OT_delete, ABR_OT_delete_filtered, ABR_OT_merge_toggle,
           ABR_OT_merge_add, ABR_OT_merge_move, ABR_OT_merge_remove, ABR_OT_merge_run,
           ABR_PT_main, ABR_PT_details, ABR_PT_merge, ABR_PT_clean)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.act_browser = PointerProperty(type=ABR_Settings)


def unregister():
    del bpy.types.Scene.act_browser
    for c in reversed(classes):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
