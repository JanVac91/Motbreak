#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
any2outbreak.py - Modello 3D qualsiasi (FBX, GLB/GLTF, DAE, VRM, XPS) -> personaggio RE Outbreak (FBX + NBD)
=============================================================================================================

USO
    python any2outbreak.py                  apre la finestra (scelta del file, ossa, impostazioni, anteprima 3D)
    python any2outbreak.py --console        come prima: domande nel terminale
    python any2outbreak.py modello.fbx      conversione diretta senza finestra
    python any2outbreak.py modello.glb --tris 10000 --max-verts 2000 --swap-lr --shoulder-lift 15 --blender "C:\\...\\blender.exe"

SERVE nella stessa cartella: xps2outbreak.py e fbx2nbd.py (quelli gia' del progetto). Serve Blender installato
(lo trova da solo; altrimenti --blender "percorso\\blender.exe" oppure la variabile d'ambiente BLENDER).

FINESTRA (v2)
  * Modello: scegli il file (FBX, GLB, GLTF, DAE, VRM, XPS, .mesh); viene analizzato (ossa, pesi) in pochi
    secondi. Per gli XPS le texture vanno accanto al file, come per xps2outbreak.
  * Ossa: tabella "osso del modello -> Node Outbreak" (riconoscimento automatico + scelta a mano, anche per
    piu' ossa insieme; "segue il genitore" = i suoi vertici vanno al Node del primo genitore). In arancione le
    ossa con pesi non riconosciute, in blu quelle scelte a mano; in rosso cosa manca per convertire.
  * Impostazioni: triangoli massimi, vertici per mesh, atlas, orientamento, sinistra/destra, spalle alzate.
  * Rigging: T-pose si'/no, spalle alzate, braccia girate sul loro asse (palmi), corpo spostato su/giu' e
    avanti/indietro rispetto alle ossa, morbidezza dei pesi per spalle, gomiti, polsi, anche, ginocchia,
    caviglie e collo, quota bacino/cosce, quanto si muovono sopracciglia, palpebre e mascella.
  * Anteprima 3D nel browser: il personaggio convertito con lo scheletro Outbreak, colori dei pesi per Node,
    pose di prova (camminata, braccia, gomiti, accovacciato, mani, viso). Si aggiorna da sola quando cambi
    qualcosa nella finestra. Le scelte si salvano in <nome>_any2ob.json accanto al modello.

Accanto al modello crea:
    <nome>_OB.fbx / <nome>_OB.nbd      personaggio con lo scheletro Outbreak (Node1..Node35)
    <nome>_OB_preview.png              anteprima (T-pose, pesi, posa di prova)
    <nome>_OB_corpo.png / _testa.png   atlas delle texture (512 e 256)
    <nome>_mapping.json                quale osso del modello e' finito su quale Node

Cosa fa in piu' rispetto a xps2outbreak
  * importa il modello con Blender (FBX, GLB/GLTF, DAE, VRM): scheletro, pesi, UV, normali e texture
    (anche quelle incorporate nel file)
  * riconosce i nomi delle ossa di Mixamo, Unreal, Unity, Rigify, VRM, 3ds Max Biped, DAZ, XPS e Outbreak;
    le ossa di controllo (IK, pole, ctrl...) vengono ignorate
  * se le braccia non sono in T-pose (A-pose, braccia lungo i fianchi, gomiti piegati) le porta in T-pose
    prima dell'adattamento allo scheletro Outbreak
  * spalle alzate (opzionale): alza le clavicole e rimette le braccia orizzontali (come daz2ob)
  * ossa senza corrispondenza (capelli, gonne, accessori) seguono il genitore; mani senza dita vanno sul polso
  * il resto (adattamento allo scheletro fisso, riduzione, atlas, NBD) e' quello di xps2outbreak
"""
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

__version__ = "2.6.0"
LIFT_DEFAULT = 15

HERE = os.path.dirname(os.path.abspath(__file__))
QUALITA = [(8000, "leggero"), (10000, "consigliato"), (12000, "piu' dettaglio")]
EXTS = (".fbx", ".glb", ".gltf", ".dae", ".vrm", ".xps", ".mesh")

NODE_DESCR = {
    "Node1": "radice", "Node2": "bacino (radice)", "Node3": "bacino", "Node4": "coscia SX", "Node5": "ginocchio SX",
    "Node6": "caviglia SX", "Node7": "coscia DX", "Node8": "ginocchio DX", "Node9": "caviglia DX",
    "Node10": "addome", "Node11": "petto", "Node12": "clavicola SX", "Node13": "braccio SX",
    "Node14": "avambraccio SX", "Node15": "polso SX", "Node16": "clavicola DX", "Node17": "braccio DX",
    "Node18": "avambraccio DX", "Node19": "polso DX", "Node20": "collo", "Node21": "testa",
    "Node22": "testa (fisso)", "Node23": "sopracciglio SX", "Node24": "palpebra SX", "Node25": "sopracciglio DX",
    "Node26": "palpebra DX", "Node27": "mascella", "Node28": "mano DX", "Node29": "pollice DX",
    "Node30": "indice e medio DX", "Node31": "anulare e mignolo DX", "Node32": "mano SX", "Node33": "pollice SX",
    "Node34": "indice e medio SX", "Node35": "anulare e mignolo SX"}
NEED = ["Node4", "Node5", "Node6", "Node7", "Node8", "Node9", "Node13", "Node14", "Node15",
        "Node17", "Node18", "Node19", "Node21"]
# giunture: (padre, figlio, osso dopo il figlio per la direzione), mezza larghezza massima della sfumatura (cm)
JOINTS = {"spalle": ([("Node12", "Node13", "Node14"), ("Node16", "Node17", "Node18")], 12.0),
          "gomiti": ([("Node13", "Node14", "Node15"), ("Node17", "Node18", "Node19")], 8.0),
          "polsi": ([("Node14", "Node15", "Node32"), ("Node18", "Node19", "Node28")], 5.0),
          "anche": ([("Node3", "Node4", "Node5"), ("Node3", "Node7", "Node8")], 12.0),
          "ginocchia": ([("Node4", "Node5", "Node6"), ("Node7", "Node8", "Node9")], 9.0),
          "caviglie": ([("Node5", "Node6", None), ("Node8", "Node9", None)], 6.0),
          "collo": ([("Node11", "Node20", None), ("Node20", "Node21", None)], 6.0)}
JOINT_RADIUS = {"spalle": 11.0, "gomiti": 8.0, "polsi": 6.0, "anche": 12.0, "ginocchia": 9.0, "caviglie": 9.0,
                "collo": 9.0}      # distanza massima dall'asse dell'osso (cm): non tocca l'altra gamba / il busto
JOINT_ORDER = ["spalle", "gomiti", "polsi", "anche", "ginocchia", "caviglie", "collo"]
FACE_PARTS = {"face_brow": ("Node23", "Node25"), "face_lid": ("Node24", "Node26"), "face_jaw": ("Node27",)}
RIG_DEFAULTS = {"tpose": True, "auto_palm": True, "fix_stray": True, "twist": 0.0, "thick": 50.0, "scale_bal": 0.0, "body_dy": 0.0, "body_dz": 0.0, "hip_share": 0.0,
                "face_brow": 100.0, "face_lid": 100.0, "face_jaw": 100.0}
RIG_DEFAULTS.update({"soft_" + k: 0.0 for k in JOINT_ORDER})
DEFAULTS = {"tris": 10000, "max_verts": 2000, "atlas": True, "atlas_body": 512, "atlas_head": 256,
            "orient_auto": True, "yaw": 0, "swap": False, "lift": 0.0, "map_user": {}}
DEFAULTS.update(RIG_DEFAULTS)


def _load_xps2ob():
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    try:
        import xps2outbreak
    except ImportError:
        raise SystemExit("ERRORE: xps2outbreak.py deve stare nella stessa cartella di any2outbreak.py (%s)" % HERE)
    if not hasattr(xps2outbreak, "_A2O_READ_XPS"):
        xps2outbreak._A2O_READ_XPS = xps2outbreak.read_xps       # lettore XPS originale (read_xps verra' sostituito)
    return xps2outbreak


# ================================================================================================
# Avvio fuori da Blender: domande nel terminale, poi Blender in background, poi NBD
# ================================================================================================
def find_blender(hint=None):
    import glob
    cands = [c for c in (hint, os.environ.get("BLENDER"), shutil.which("blender")) if c]
    pats = [r"C:\Program Files\Blender Foundation\Blender*\blender.exe",
            r"C:\Program Files (x86)\Blender Foundation\Blender*\blender.exe",
            r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe",
            r"C:\Program Files\Steam\steamapps\common\Blender\blender.exe",
            "/Applications/Blender.app/Contents/MacOS/Blender", "/usr/bin/blender", "/snap/bin/blender"]
    for p in pats:
        cands += sorted(glob.glob(p), reverse=True)
    me = os.path.abspath(__file__)
    for c in cands:
        if os.path.isfile(c):
            return [c, "-b", "--factory-startup", "--python", me, "--"]
    import importlib.util
    if importlib.util.find_spec("bpy") is not None:          # Python con il modulo bpy (pip install bpy)
        return [sys.executable, me]
    return None


def ask_file():
    while True:
        try:
            p = input("Trascina qui il modello (.fbx .glb .gltf .dae .vrm .xps) e premi Invio: ").strip().strip('"').strip("'")
        except EOFError:
            return None
        if not p:
            return None
        p = os.path.expanduser(p)
        if os.path.isfile(p) and p.lower().endswith(EXTS):
            return p
        print("  non e' un file valido (%s). Formati: %s" % (p, " ".join(EXTS)))


def ask_swap():
    try:
        s = input("Invertire sinistra e destra? (s/N): ").strip().lower()
    except EOFError:
        return False
    return s in ("s", "si", "y", "yes")


def ask_shoulders():
    """Gradi di cui alzare le spalle (0 = no)."""
    try:
        s = input("Alzare le spalle? (s/N, oppure scrivi i gradi; 's' = %d): " % LIFT_DEFAULT).strip().lower()
    except EOFError:
        return 0.0
    if s in ("s", "si", "y", "yes"):
        return float(LIFT_DEFAULT)
    try:
        return max(0.0, min(45.0, float(s.replace(",", "."))))
    except ValueError:
        return 0.0


def ask_quality():
    print("\nQualita' (triangoli massimi del personaggio):")
    for i, (n, d) in enumerate(QUALITA, 1):
        print("  %d) %6d  %s" % (i, n, d))
    print("  oppure scrivi un numero a piacere")
    while True:
        try:
            s = input("Scelta [2]: ").strip()
        except EOFError:
            return QUALITA[1][0]
        if not s:
            return QUALITA[1][0]
        if s in ("1", "2", "3"):
            return QUALITA[int(s) - 1][0]
        if s.isdigit() and int(s) >= 500:
            return int(s)
        print("  scrivi 1, 2, 3 oppure un numero di triangoli (almeno 500)")


def pause():
    try:
        if sys.stdin and sys.stdin.isatty():
            input("\nPremi Invio per chiudere...")
    except Exception:
        pass


def out_path(src):
    stem = os.path.splitext(os.path.abspath(src))[0]
    out = stem + "_OB.fbx"
    if os.path.abspath(out) == os.path.abspath(src):
        out = stem + "_OB2.fbx"
    return out


def run_one(cmd, src, tris, no_nbd, xo, max_verts=2000, swap=False, lift=0.0):
    src = os.path.abspath(src)
    out = out_path(src)
    print("=" * 70)
    print("Conversione di %s  (massimo %d triangoli)" % (os.path.basename(src), tris))
    if src.lower().endswith((".xps", ".mesh")):
        job = ["--xps2ob", src, out, str(tris), "512", "256", str(max_verts)]
    else:
        job = ["--any2ob", src, out, str(tris), str(max_verts), "1" if swap else "0", str(lift)]
    res = subprocess.run(cmd + job, capture_output=True, text=True, errors="replace")
    lines = [ln for ln in (res.stdout or "").splitlines() if ln.startswith(("XPS2OB", "ANY2OB"))]
    print("\n".join(ln.replace("XPS2OB ", "").replace("ANY2OB ", "") for ln in lines))
    if not os.path.isfile(out) or res.returncode != 0:
        tail = "\n".join(((res.stdout or "") + "\n" + (res.stderr or "")).strip().splitlines()[-15:])
        print("ERRORE: l'FBX non e' stato creato.\n" + tail)
        return False
    if not no_nbd:
        print("-" * 70)
        if not xo.to_nbd(out, os.path.splitext(out)[0] + ".nbd"):
            return False
    return True


def launcher(argv):
    xo = _load_xps2ob()
    blender, files, tris, no_nbd = None, [], None, False
    max_verts = 2000
    swap = None                                # None = chiedi (solo modo interattivo)
    lift = None                                # gradi di spalle alzate; None = chiedi (solo interattivo)
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--blender" and i + 1 < len(argv):
            blender = argv[i + 1]
            i += 2
        elif a in ("--tris", "--max-tris") and i + 1 < len(argv):
            tris = int(argv[i + 1])
            i += 2
        elif a == "--swap-lr":
            swap = True
            i += 1
        elif a == "--shoulder-lift":
            if i + 1 < len(argv) and re.fullmatch(r"\d+([.,]\d+)?", argv[i + 1]):
                lift = max(0.0, min(45.0, float(argv[i + 1].replace(",", "."))))
                i += 2
            else:
                lift = float(LIFT_DEFAULT)
                i += 1
        elif a == "--max-verts" and i + 1 < len(argv):
            max_verts = int(argv[i + 1])
            i += 2
        elif a == "--no-nbd":
            no_nbd = True
            i += 1
        elif a == "--console":
            i += 1
        else:
            files.append(a.strip('"'))
            i += 1
    print("any2outbreak %s - modello 3D qualsiasi -> personaggio Outbreak\n" % __version__)
    cmd = find_blender(blender)
    if cmd is None:
        print("ERRORE: non trovo Blender. Indicalo con --blender \"percorso\\blender.exe\" "
              "oppure con la variabile d'ambiente BLENDER.")
        pause()
        return 1
    bad = 0
    interactive = not files
    while True:
        if interactive:
            f = ask_file()
            if not f:
                break
            files = [f]
        if tris is None or interactive:
            t = tris if (tris and not interactive) else ask_quality()
        else:
            t = tris
        sw = swap if swap is not None else (ask_swap() if interactive else False)
        lf = lift if lift is not None else (ask_shoulders() if interactive else 0.0)
        for f in files:
            if not os.path.isfile(f) or not f.lower().endswith(EXTS):
                print("salto %s (non e' un file %s)" % (f, "/".join(EXTS)))
                bad += 1
            elif not run_one(cmd, f, t, no_nbd, xo, max_verts, sw, lf):
                bad += 1
        if not interactive:
            break
        files = []
        print("=" * 70)
        print("Finito. Un altro modello? (Invio vuoto per uscire)\n")
    print("Fatto." if not bad else "Finito con %d errori." % bad)
    pause()
    return 1 if bad else 0


# ================================================================================================
# Dentro Blender: importa il modello e lo trasforma nei dati che xps2outbreak.convert si aspetta
# ================================================================================================
_STATE = {}


def log(msg):
    print("XPS2OB   " + msg)
    sys.stdout.flush()


def warn(msg):
    print("XPS2OB   ATTENZIONE: " + msg)
    sys.stdout.flush()


_SKIP = re.compile(r"(^|[_.\-: ])(ik|pole|ctrl|ctl|control|mch|org|tgt|tweak|helper|socket|attach)($|[_.\-: 0-9])", re.I)
_SKIP_HARD = re.compile(r"(^|[_.\-: ])(col|collision|collider)($|[_.\-: 0-9])", re.I)   # ossa di collisione


_MIRROR = {"Node4": "Node7", "Node5": "Node8", "Node6": "Node9", "Node12": "Node16", "Node13": "Node17",
           "Node14": "Node18", "Node15": "Node19", "Node32": "Node28", "Node33": "Node29", "Node34": "Node30",
           "Node35": "Node31", "Node23": "Node25", "Node24": "Node26"}
_MIRROR.update({v: k for k, v in list(_MIRROR.items())})


def set_naming(names, weighted=None):
    """Convenzioni del modello che servono al riconoscimento: dita numerate da 0 (3ds Max Biped: Finger0 = pollice);
    ossa con pesi (un osso "_ik" con pesi e' un osso vero, es. Resident Evil: bn_l_thigh_ik)."""
    _STATE["finger0"] = any(re.search(r"(?i)finger[\s_]*0", n) for n in names)
    digs = [int(m.group(1)) for m in (re.search(r"(?i)finger[\s_]*(\d)", n) for n in names) if m]
    _STATE["finger_max"] = (max(digs) - (0 if _STATE["finger0"] else 1)) if digs else 4   # 2 = mano a 3 dita
    if weighted is not None:
        _STATE["weighted"] = set(weighted)


def auto_map(xo, bones):
    """Riconoscimento automatico di tutte le ossa [(nome, padre, pos)] -> {nome: Node o None}, con le correzioni
    che servono il contesto: colonna divisa tra addome (Node10) e petto (Node11) in base all'altezza."""
    auto = {n: classify_name(xo, n, c[0]) for n, _, c in bones}
    idx = {b[0]: i for i, b in enumerate(bones)}
    pel = [i for i, b in enumerate(bones) if auto[b[0]] == "Node3"]
    neck = [i for i, b in enumerate(bones) if auto[b[0]] in ("Node20", "Node12", "Node16")]
    if pel and neck:
        y0 = min(bones[i][2][1] for i in pel)
        chest = bones[neck[0]][1]                       # osso da cui partono collo / clavicole
        while chest >= 0 and auto.get(bones[chest][0]) not in ("Node10", "Node11"):
            chest = bones[chest][1]
        if chest >= 0:
            y1 = bones[chest][2][1]
            if y1 > y0:
                cut = y0 + 0.6 * (y1 - y0)
                for n, p, c in bones:
                    if auto[n] in ("Node10", "Node11") and re.search(r"(?i)spine|chest|abdomen|torso|back", n):
                        auto[n] = "Node11" if c[1] >= cut - 1e-6 else "Node10"
                auto[bones[chest][0]] = "Node11"
    kids = {}
    for i, (n, p, c) in enumerate(bones):
        kids.setdefault(p, []).append(i)
    weighted = _STATE.get("weighted", set())

    def subtree(i):
        out, st = [], [i]
        while st:
            k = st.pop()
            out.append(k)
            st.extend(kids.get(k, []))
        return out
    for up, fo, hand_nodes, fingers, sgn in (("Node13", "Node14", ("Node32", "Node15"), ("Node33", "Node34", "Node35"), 1.0),
                                             ("Node17", "Node18", ("Node28", "Node19"), ("Node29", "Node30", "Node31"), -1.0)):
        # braccio in due ossa con lo stesso nome (arm00 = braccio, arm01 = avambraccio): il figlio e' l'avambraccio
        if not any(v == fo for v in auto.values()):
            ups = [i for i, b in enumerate(bones) if auto[b[0]] == up]
            for i in ups:
                ch = [k for k in kids.get(i, []) if auto[bones[k][0]] == up]
                if ch:
                    for k in subtree(ch[0]):
                        if auto[bones[k][0]] == up:
                            auto[bones[k][0]] = fo
                    break
        # dita senza nome riconoscibile (es. fn_l_01..06): sotto la mano, catene ordinate per posizione
        hands = [i for i, b in enumerate(bones) if auto[b[0]] in hand_nodes]
        for h in hands:
            chains = [k for k in kids.get(h, []) if auto[bones[k][0]] is None
                      and any(bones[q][0] in weighted for q in subtree(k))]
            if not chains or any(auto[bones[k][0]] in fingers for k in kids.get(h, [])):
                continue
            hx = bones[h][2][0]
            base = {k: tuple(float(v) for v in bones[k][2]) for k in chains}
            thumb = min(chains, key=lambda k: abs(base[k][0] - hx) - 0.3 * base[k][2])   # vicino al polso e davanti
            rest = sorted([k for k in chains if k != thumb], key=lambda k: -base[k][2])  # da davanti a dietro
            plan = {1: [1], 2: [1, 2], 3: [1, 1, 2], 4: [1, 1, 2, 2]}.get(len(rest), [1] * (len(rest) // 2) + [2] * (len(rest) - len(rest) // 2))
            order = [(thumb, 0)] + list(zip(rest, plan))
            if len(chains) == 1:
                order = [(chains[0], 1)]
            for k, f in order:
                for q in subtree(k):
                    if auto[bones[q][0]] is None:
                        auto[bones[q][0]] = fingers[f]
    _ = idx, sgn
    return auto


def classify_name(xo, name, x):
    """Come _classify_name, ma con --swap-lr scambia sinistra e destra (nomi dei lati invertiti nel modello)."""
    r = _classify_name(xo, name, x)
    if r and _STATE.get("swap") and not re.fullmatch(r"(?i)node\s*\d+", name.strip()):
        return _MIRROR.get(r, r)
    return r


def _classify_name(xo, name, x):
    """Nome osso -> 'NodeN' o None. Aggiunge a xps2outbreak.classify: ossa Outbreak, ossa di controllo."""
    m = re.fullmatch(r"(?i)node\s*(\d+)", name.strip())
    if m:
        n = "Node%d" % int(m.group(1))
        return n if n in xo.SKEL else None
    n = re.sub(r"(?i)bip0*1", " ", name)
    n = re.sub(r"(?i)mixamorig\d*", " ", n)
    n = re.sub(r"(^|[_.\-: ])([LR])(?=[A-Z][a-z])", r"\1\2 ", n)       # LUpperArm, RThigh -> L UpperArm, R Thigh
    if _SKIP_HARD.search(n):
        return None
    if _SKIP.search(n):
        if name not in _STATE.get("weighted", ()):
            return None                                 # osso di controllo senza pesi
        n = _SKIP.sub(lambda m: m.group(1) + " " + m.group(3), n)     # "_ik" con pesi: osso vero
    toks = xo._tokens(n)
    if any(re.fullmatch(r"sw[lr]?", t) for t in toks):     # ossa "swing" (capelli, gonne): seguono il genitore
        return None
    j = "".join(toks)
    side_l = "l" in toks or "left" in toks
    side_r = "r" in toks or "right" in toks

    def lr(a, b):
        return a if (side_l or (not side_r and x > 0)) else b
    # dita con nomi "corti" (Resident Evil: fore = indice, third = anulare, little = mignolo) + numero
    if any(t.isdigit() for t in toks) or re.search(r"\d", n):
        for keys, l_, r_ in ((("fore", "index", "pointer"), "Node34", "Node30"), (("third", "ring"), "Node35", "Node31"),
                             (("little", "pinky", "pinkie"), "Node35", "Node31")):
            if any(t in keys or re.fullmatch(r"(%s)\d+" % "|".join(keys), t) for t in toks):
                return lr(l_, r_)
    if "brow" in j and any(t in ("center", "centre", "mid", "middle") for t in toks) and not (side_l or side_r) \
            and abs(x) < 0.02:
        return "Node21"                                  # sopracciglio centrale: resta con la testa
    if "eye" in j and any(t in ("upper", "up", "top") for t in toks) and "brow" not in j:
        return lr("Node24", "Node26")                    # palpebra superiore
    if any(t in ("rip", "rips") for t in toks):          # "rip" = lip (giapponese)
        return "Node27" if any(t in ("under", "lower", "bottom", "down") for t in toks) else "Node21"
    fm = re.search(r"(?i)finger[\s_]*(\d)(\d)?(?!\d)", n)
    if fm and not any(t in toks for t in ("thumb", "index", "middle", "ring", "pinky", "little")):
        # 3ds Max Biped e simili: Finger0 = pollice ... Finger4 = mignolo, la cifra dopo e' la falange
        # (Finger01, Finger42). Numerazione da 1 (XPS: finger1 = pollice) se il modello non ha Finger0.
        f = int(fm.group(1)) - (0 if _STATE.get("finger0", False) else 1)
        side_l = "l" in toks or "left" in toks
        side_r = "r" in toks or "right" in toks
        left = side_l or (not side_r and x > 0)
        if f == 0:
            return "Node33" if left else "Node29"
        if f == 2 and _STATE.get("finger_max", 4) == 2:     # mano a 3 dita (pollice, indice, le altre insieme)
            return "Node35" if left else "Node31"
        if f in (1, 2):
            return "Node34" if left else "Node30"
        if f in (3, 4):
            return "Node35" if left else "Node31"
    if "middle" in toks and any(t.isdigit() for t in toks):             # UE/Unity: middle_01_l
        if "l" in toks or "left" in toks:
            return "Node34"
        if "r" in toks or "right" in toks:
            return "Node30"
        return "Node34" if x > 0 else "Node30"
    if re.search(r"(?i)fore[\s_]*(arm)?[\s_]*twist", n):               # Siren: bn_l_foretwist0/1 = avambraccio
        if "l" in toks or "left" in toks:
            return "Node14"
        if "r" in toks or "right" in toks:
            return "Node18"
        return "Node14" if x > 0 else "Node18"
    return xo.classify(n, x)


def import_model(path):
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path, ignore_leaf_bones=True, use_anim=False)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".vrm":
        tmp = os.path.join(_STATE["tmp"], "vrm_copy.glb")
        shutil.copyfile(path, tmp)
        bpy.ops.import_scene.gltf(filepath=tmp)
    elif ext == ".dae":
        bpy.ops.wm.collada_import(filepath=path)
    else:
        raise RuntimeError("formato %s non supportato (FBX, GLB, GLTF, DAE, VRM, XPS)" % ext)


def _visible(ob):
    try:
        return not (ob.hide_viewport or ob.hide_get())
    except Exception:
        return not ob.hide_viewport


def _find_image(mat):
    """Immagine del colore base del materiale (risale i nodi collegati a Base Color), o None."""
    if not mat or not mat.use_nodes or not mat.node_tree:
        return None
    nt = mat.node_tree

    def up(sock, depth=0):
        if depth > 6:
            return None
        for lk in sock.links:
            nd = lk.from_node
            if nd.type == 'TEX_IMAGE' and nd.image:
                return nd.image
            for s in nd.inputs:
                r = up(s, depth + 1)
                if r is not None:
                    return r
        return None

    bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is not None and "Base Color" in bsdf.inputs:
        r = up(bsdf.inputs["Base Color"])
        if r is not None:
            return r
    for n in nt.nodes:
        if n.type == 'TEX_IMAGE' and n.image:
            return n.image
    return None


def _base_color(mat):
    try:
        if mat and mat.use_nodes:
            bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
            if bsdf is not None:
                c = bsdf.inputs["Base Color"].default_value
                return tuple(c[:3])
        if mat:
            return tuple(mat.diffuse_color[:3])
    except Exception:
        pass
    return (0.8, 0.8, 0.8)


def export_texture(xo, np, img, mat):
    """Salva l'immagine (anche incorporata) nella cartella temporanea; ritorna il nome del file."""
    tmp = _STATE["tmp"]
    cache = _STATE.setdefault("tex", {})
    if _STATE.get("scan") is not None:                  # solo analisi: le texture non servono
        key = img.name if img is not None else ("color", mat.name if mat else "")
        cache.setdefault(key, "x")
        return "x"
    if img is None:
        c = _base_color(mat)
        key = ("color",) + tuple(round(x, 3) for x in c)
        if key not in cache:
            name = "colore_%02d.png" % len(cache)
            rgb = np.full((8, 8, 3), 0, np.uint8)
            rgb[:] = [int(min(1.0, max(0.0, x)) ** (1 / 2.2) * 255 + 0.5) for x in c]
            xo.write_png(os.path.join(tmp, name), rgb)
            cache[key] = name
        return cache[key]
    if img.name in cache:
        return cache[img.name]
    base = re.sub(r"[^A-Za-z0-9_.-]+", "_", os.path.splitext(img.name)[0]) or "texture"
    name = "tex%02d_%s.png" % (len(cache), base)
    try:
        w, h = img.size
        if max(w, h) > 2048:                                    # texture enormi: troppo pesanti per l'atlas
            k = 2048.0 / max(w, h)
            img.scale(max(1, int(w * k)), max(1, int(h * k)))
        img.filepath_raw = os.path.join(tmp, name)
        img.file_format = 'PNG'
        img.save()
    except Exception as e:
        warn("texture '%s' non salvata (%s): uso il colore del materiale" % (img.name, e))
        cache[img.name] = export_texture(xo, np, None, mat)
        return cache[img.name]
    cache[img.name] = name
    return name


def rot_between(np, a, b):
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(a @ b)
    if np.linalg.norm(v) < 1e-9:
        if c > 0:
            return np.eye(3)
        ax = np.cross(a, [0.0, 1.0, 0.0])
        if np.linalg.norm(ax) < 1e-6:
            ax = np.cross(a, [1.0, 0.0, 0.0])
        ax /= np.linalg.norm(ax)
        return 2.0 * np.outer(ax, ax) - np.eye(3)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K * (1.0 / (1.0 + c))


_LEFT_NODES = {"Node4", "Node5", "Node6", "Node12", "Node13", "Node14", "Node15", "Node23", "Node24",
               "Node32", "Node33", "Node34", "Node35"}
_RIGHT_NODES = {"Node7", "Node8", "Node9", "Node16", "Node17", "Node18", "Node19", "Node25", "Node26",
                "Node28", "Node29", "Node30", "Node31"}


def auto_orient(np, xo, bones, subs):
    """Porta il modello in piedi (testa verso +Y), con la sinistra del personaggio verso +X (fronte +Z).
    Serve per file ruotati (es. con la testa verso +X). Ritorna la rotazione 3x3 da applicare, o None."""
    P = np.vstack([m["P"] for m in subs])
    pos = np.array([b[2] for b in bones], float)
    depth = []
    for i in range(len(bones)):
        d, p = 0, bones[i][1]
        while p >= 0 and d < len(bones):
            d += 1
            p = bones[p][1]
        depth.append(d)
    heads = [i for i, b in enumerate(bones) if classify_name(xo, b[0], 1.0) == "Node21"]
    feet = [i for i, b in enumerate(bones)
            if (classify_name(xo, b[0], 1.0) == "Node6" or classify_name(xo, b[0], -1.0) == "Node9")
            and not any(t in ("toe", "toes", "ball") for t in xo._tokens(b[0]))]
    if not heads or not feet:
        return None
    hd = min(depth[i] for i in heads)
    head = pos[[i for i in heads if depth[i] == hd]].mean(0)
    fd = min(depth[i] for i in feet)
    ankle = pos[[i for i in feet if depth[i] <= fd + 1]].mean(0)
    up = head - ankle
    height = float(np.linalg.norm(up))
    if height < 1e-9:
        return None
    R_up = rot_between(np, up, np.array([0.0, 1.0, 0.0]))
    pos2 = pos @ R_up.T
    P2 = P @ R_up.T
    # fronte del personaggio: dalle punte dei piedi, poi da naso/occhi, poi dalla suola
    def front_dir():
        a2 = pos2[[i for i in feet if depth[i] <= fd + 1]].mean(0)
        toes = [i for i, b in enumerate(bones) if any(t in ("toe", "toes", "ball") for t in xo._tokens(b[0]))]
        if toes:
            f = pos2[toes].mean(0) - a2
            f[1] = 0.0
            if np.linalg.norm(f) > 0.01 * height:
                return f
        face = [i for i, b in enumerate(bones)
                if ("nose" in b[0].lower() or ("eye" in b[0].lower()
                                               and not any(k in b[0].lower() for k in ("brow", "lid", "lash"))))]
        if face:
            f = pos2[face].mean(0) - head @ R_up.T
            f[1] = 0.0
            if np.linalg.norm(f) > 0.01 * height:
                return f
        low = P2[:, 1] <= P2[:, 1].min() + 0.04 * (P2[:, 1].max() - P2[:, 1].min())
        f = P2[low].mean(0) - a2
        f[1] = 0.0
        return f if np.linalg.norm(f) > 0.01 * height else None

    # asse sinistra-destra: dai nomi con lato esplicito (L/R, left/right), altrimenti dal fronte
    name_lat = None
    L = [pos2[i] for i, b in enumerate(bones) if classify_name(xo, b[0], 0.0) in _LEFT_NODES]
    R = [pos2[i] for i, b in enumerate(bones) if classify_name(xo, b[0], 0.0) in _RIGHT_NODES]
    if L and R:
        v = np.mean(L, axis=0) - np.mean(R, axis=0)
        v[1] = 0.0
        if np.linalg.norm(v) > 0.02 * height:
            name_lat = v
    f = front_dir()
    shape_lat = None if f is None else np.array([f[2], 0.0, -f[0]])
    lat = name_lat if name_lat is not None else shape_lat
    if name_lat is not None and shape_lat is not None and float(np.dot(name_lat, shape_lat)) < 0:
        log("ATTENZIONE: i nomi sinistra/destra sono invertiti rispetto al corpo (la 'sinistra' del modello sta "
            "a destra guardando il personaggio da davanti). Attiva 'Inverti sinistra/destra' (--swap-lr) "
            "per scambiarli: ora mi fido della forma del corpo")
        lat = shape_lat
    R_yaw = np.eye(3)
    if lat is not None:
        R_yaw = rot_between(np, lat, np.array([1.0, 0.0, 0.0]))
    Rt = R_yaw @ R_up
    _STATE["orient_known"] = lat is not None
    ang = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(Rt) - 1.0) / 2.0))))
    if ang < 3.0:
        return None
    log("modello ruotato di %.0f gradi per metterlo in piedi (testa su, fronte +Z)%s" % (
        ang, "" if lat is not None else " - lato destra/sinistra non determinabile: controlla"))
    if ang >= 90.0:
        log("ATTENZIONE: rotazione grande (%.0f gradi): controlla nell'anteprima che il personaggio guardi avanti "
            "e che la sinistra sia giusta; se no usa 'Ruota ancora' o 'Inverti sinistra/destra'" % ang)
    return Rt


def tpose_matrices(np, bones, resolved, primary, lift=0.0, arms=True):
    """Una matrice 4x4 per osso che porta braccia e avambracci in T-pose (orizzontali, tesi).
    lift > 0: prima alza le spalle (clavicole Node12/Node16) di `lift` gradi e poi rimette le braccia
    orizzontali, cosi' sale solo la spalla (come daz2ob).
    -> (lista matrici, True se qualcosa e' stato mosso)"""
    nb = len(bones)
    M = [np.eye(4) for _ in range(nb)]
    H = {n: np.array(bones[i][2], float) for n, i in primary.items()}
    any_move = False

    def aff(R, p):
        A = np.eye(4)
        A[:3, :3] = R
        A[:3, 3] = p - R @ p
        return A

    for lado, cl, (up, fo, wr), hands, sgn in (
            ("sinistro", "Node12", ("Node13", "Node14", "Node15"), ("Node32", "Node33", "Node34", "Node35"), 1.0),
            ("destro", "Node16", ("Node17", "Node18", "Node19"), ("Node28", "Node29", "Node30", "Node31"), -1.0)):
        if not all(n in H for n in (up, fo, wr)):
            continue
        s, e, w = H[up], H[fo], H[wr]
        Mc = np.eye(4)
        if lift and cl in H:
            # spalla: ruota la clavicola attorno alla sua testa, asse Z (davanti), + a sinistra (+X), - a destra
            a = math.radians(lift) * sgn
            Rc = np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])
            Mc = aff(Rc, H[cl])
            s, e, w = (Rc @ (x - H[cl]) + H[cl] for x in (s, e, w))
        t = np.array([sgn, 0.0, 0.0])
        if not arms:                                       # T-pose spenta: braccia come nel modello
            t = (e - s) / np.linalg.norm(e - s)
        R1 = rot_between(np, e - s, t)
        a1 = math.degrees(math.acos(max(-1.0, min(1.0, float((e - s) @ t / np.linalg.norm(e - s))))))
        e2 = s + R1 @ (e - s)
        w2 = s + R1 @ (w - s)
        R2 = rot_between(np, w2 - e2, t if arms else (w2 - e2) / np.linalg.norm(w2 - e2))
        a2 = math.degrees(math.acos(max(-1.0, min(1.0, float((w2 - e2) @ t / np.linalg.norm(w2 - e2))))))
        lifted = bool(lift) and cl in H
        if a1 < 5.0 and a2 < 5.0 and not lifted:
            continue
        M1 = aff(R1, s) @ Mc
        M2 = aff(R2, e2) @ M1
        for i, (name, par, co) in enumerate(bones):
            nd = resolved.get(name)
            if nd == cl and lifted:
                M[i] = Mc
            elif nd == up:
                M[i] = M1
            elif nd in (fo, wr) or nd in hands:
                M[i] = M2
        any_move = True
        if lifted:
            log("spalla %s alzata di %.0f gradi" % (lado, lift))
        if a1 >= 5.0 or a2 >= 5.0:
            log("braccio %s portato in T-pose (spalla %.0f gradi, gomito %.0f gradi dall'orizzontale)" % (lado, a1, a2))
    return M, any_move


def palm_angles(np, bones, resolved, primary, subs):
    """Di quanti gradi girare ogni braccio (stessa convenzione del cursore: + = palmo verso avanti) perche' la mano
    sia piatta come nei personaggi Outbreak (palmo in giu', pollice avanti). Il piano della mano viene dai vertici
    della mano (componente principale piu' corta = normale). -> (sinistro, destro) o None se non si capisce."""
    H = {n: np.array(bones[i][2], float) for n, i in primary.items()}
    names = [b[0] for b in bones]
    out = []
    for wr, hand, sgn in (("Node15", ("Node15", "Node32", "Node33", "Node34", "Node35"), 1.0),
                          ("Node19", ("Node19", "Node28", "Node29", "Node30", "Node31"), -1.0)):
        if wr not in H:
            out.append(None)
            continue
        pts = []
        for m in subs:
            P = m["P"]
            for v, (idx, ws) in enumerate(zip(m["BI"], m["BW"])):
                if not idx:
                    continue
                b = idx[int(np.argmax(ws))]
                if resolved.get(names[b]) in hand and (P[v][0] - H[wr][0]) * sgn > -0.5:
                    pts.append(P[v])
        if len(pts) < 20:
            out.append(None)
            continue
        Q = np.array(pts, float)
        Q -= Q.mean(0)
        w, V = np.linalg.eigh(Q.T @ Q)
        nrm = V[:, 0]
        r = math.degrees(math.atan2(nrm[2], nrm[1]))     # normale: angolo da +Y verso +Z (attorno a X)
        r = -r
        while r > 90.0:
            r -= 180.0
        while r <= -90.0:
            r += 180.0
        out.append(-r)
    return tuple(out)


def twist_matrices(np, bones, resolved, primary, deg, deg_r=None):
    """Gira le braccia sul loro asse (palmi in giu'/avanti): avambraccio e mano di tutti i gradi, braccio di
    meta'. Positivo = palmo che va verso avanti, a specchio sui due lati."""
    H = {n: np.array(bones[i][2], float) for n, i in primary.items()}
    nb = len(bones)
    M = [np.eye(4) for _ in range(nb)]

    def rot_axis(axis, a, p):
        axis = axis / np.linalg.norm(axis)
        K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
        R = np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K
        A = np.eye(4)
        A[:3, :3] = R
        A[:3, 3] = p - R @ p
        return A
    done = False
    for up, fo, wr, hands, sgn, dg in (("Node13", "Node14", "Node15", ("Node32", "Node33", "Node34", "Node35"), 1.0, deg),
                                       ("Node17", "Node18", "Node19", ("Node28", "Node29", "Node30", "Node31"), -1.0,
                                        deg if deg_r is None else deg_r)):
        if not all(n in H for n in (up, fo, wr)) or not dg:
            continue
        a = -math.radians(dg) * sgn                        # + = palmo verso avanti, uguale sui due lati
        Mu = rot_axis(H[fo] - H[up], a * 0.5, H[up])
        Mf = rot_axis(H[wr] - H[fo], a, H[fo])
        for i, (name, par, co) in enumerate(bones):
            nd = resolved.get(name)
            if nd == up:
                M[i] = Mu
            elif nd in (fo, wr) or nd in hands:
                M[i] = Mf
        done = True
    return M if done else None


def fix_stray(np, me, P, W, SK, nodes):
    """Gruppetti di vertici legati per intero a un osso lontano (es. punta del piede sul bacino): nel gioco si
    stirano verso quell'osso. Prendono i pesi dei vertici vicini. -> numero di vertici corretti."""
    xo = _STATE["xo"]
    key = np.round(P * 20.0).astype(np.int64)
    _, wid = np.unique(key, axis=0, return_inverse=True)      # vertici nello stesso punto (cuciture UV) = uno
    wid = np.asarray(wid).reshape(-1)
    nw = int(wid.max()) + 1
    dom = np.full(nw, -1)
    dom[wid] = np.argmax(W, axis=1)
    ed = np.zeros(len(me.edges) * 2, np.int64)
    me.edges.foreach_get("vertices", ed)
    E = wid[ed.reshape(-1, 2)]
    E = E[E[:, 0] != E[:, 1]]
    par = np.arange(nw)

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    for a, b in E:
        if dom[a] == dom[b]:
            ra, rb = find(a), find(b)
            if ra != rb:
                par[ra] = rb
    roots = np.array([find(i) for i in range(nw)])
    comp_size = np.bincount(roots, minlength=nw)
    kids = {}
    for n, p in xo.PARENTS.items():
        if p:
            kids.setdefault(p, []).append(n)
    wpos = np.zeros((nw, 3))
    wpos[wid] = P
    fixed = 0
    for r in np.unique(roots):
        if comp_size[r] > 30:
            continue
        mem = np.nonzero(roots == r)[0]
        node = nodes[dom[r]]
        c = wpos[mem].mean(0)
        a = SK[node]
        dist = np.linalg.norm(c - a)
        for ch in kids.get(node, []):                    # distanza dal segmento dell'osso
            b = SK[ch]
            ab = b - a
            t = np.clip(((c - a) @ ab) / max(1e-9, ab @ ab), 0.0, 1.0)
            dist = min(dist, np.linalg.norm(c - (a + t * ab)))
        if dist < 30.0:
            continue
        ms = set(mem.tolist())
        nb = [b for a_, b in E if a_ in ms and b not in ms] + [a_ for a_, b in E if b in ms and a_ not in ms]
        if not nb:
            continue
        rows = W[np.isin(wid, nb)]
        newrow = rows.mean(0)
        if newrow.sum() <= 0:
            continue
        sel = np.isin(wid, mem)
        W[sel] = newrow / newrow.sum()
        fixed += int(sel.sum())
    return fixed


def adjust_weights(np, objs, o):
    """Pesi sui Node dopo l'adattamento (coordinate Outbreak): sfumatura delle giunture, bacino/cosce, viso.
    Poi massimo 4 Node per vertice, via i pesi < 1%, normalizzati."""
    xo = _STATE["xo"]
    nodes = ["Node%d" % i for i in range(1, 36)]
    col = {n: k for k, n in enumerate(nodes)}
    SK = {n: np.array(xo.SKEL[n], float) for n in nodes}
    changed = []
    for ob in objs:
        me = ob.data
        nv = len(me.vertices)
        if not nv or not all(n in ob.vertex_groups for n in nodes):
            continue
        W = np.zeros((nv, 35))
        gi = {g.index: col.get(g.name) for g in ob.vertex_groups}
        for v in me.vertices:
            for g in v.groups:
                k = gi.get(g.group)
                if k is not None:
                    W[v.index, k] += g.weight
        W0 = W.copy()
        co = np.zeros(nv * 3)
        me.vertices.foreach_get("co", co)
        P = co.reshape(-1, 3)
        if o.get("fix_stray", True):
            fixed = fix_stray(np, me, P, W, SK, nodes)
            if fixed:
                log("%s: %d vertici con pesi su un osso lontano (errore del modello): presi i pesi dei vicini"
                    % (ob.name, fixed))
        tot = np.maximum(W.sum(1), 1e-9)
        # giunture: dentro la fascia la quota del figlio segue una curva morbida lungo l'osso
        for name in JOINT_ORDER:
            val = float(o.get("soft_" + name) or 0.0)
            if val <= 0:
                continue
            pairs, rmax = JOINTS[name]
            r = max(0.3, rmax * val / 100.0)
            for pa, ch, nx in pairs:
                J = SK[ch]
                ax = (SK[nx] - J) if nx else (J - SK[pa])
                ax = ax / np.linalg.norm(ax)
                a, b = col[pa], col[ch]
                s_ = W[:, a] + W[:, b]
                d = (P - J) @ ax
                rad = np.linalg.norm((P - J) - d[:, None] * ax[None, :], axis=1)
                fall = np.clip((1.5 * r - np.abs(d)) / (0.5 * r), 0.0, 1.0)
                sel = (s_ >= 0.5 * tot) & (fall > 0) & (s_ > 0) & (rad < JOINT_RADIUS[name])
                if abs(J[0]) > 1.0:                        # giunture di lato: solo la sua meta' del corpo
                    sel &= np.sign(P[:, 0]) == np.sign(J[0])
                if not sel.any():
                    continue
                x = np.clip((d[sel] + r) / (2 * r), 0.0, 1.0)
                target = x * x * (3 - 2 * x)
                cur = W[sel, b] / s_[sel]
                ratio = cur + (target - cur) * fall[sel]
                W[sel, b] = s_[sel] * ratio
                W[sel, a] = s_[sel] * (1.0 - ratio)
        # bacino <-> cosce: solo dove ci sono gia' entrambi
        k = float(o.get("hip_share") or 0.0) / 100.0
        if k:
            for th in ("Node4", "Node7"):
                a, b = col["Node3"], col[th]
                s_ = W[:, a] + W[:, b]
                sel = (W[:, a] > 0) & (W[:, b] > 0)
                if sel.any():
                    r3 = (W[sel, a] / s_[sel]) ** (2.0 ** (-1.5 * k))
                    W[sel, a] = s_[sel] * r3
                    W[sel, b] = s_[sel] * (1.0 - r3)
        # viso: quota di sopracciglia, palpebre, mascella rispetto alla testa (Node21)
        for key, fnodes in FACE_PARTS.items():
            f = float(o.get(key, 100.0)) / 100.0
            if abs(f - 1.0) < 1e-3:
                continue
            for fn in fnodes:
                a, b = col["Node21"], col[fn]
                s_ = W[:, a] + W[:, b]
                sel = W[:, b] > 0
                if sel.any():
                    W[sel, b] = np.minimum(s_[sel], W[sel, b] * f)
                    W[sel, a] = s_[sel] - W[sel, b]
        if np.allclose(W, W0):
            continue
        # massimo 4, via < 1%, normalizzati
        order = np.argsort(-W, axis=1)
        out = np.zeros_like(W)
        rows = np.arange(nv)[:, None]
        top = order[:, :4]
        out[rows, top] = W[rows, top]
        out /= np.maximum(out.sum(1, keepdims=True), 1e-9)
        out[out < 0.01] = 0.0
        empty = out.sum(1) <= 0
        out[empty, order[empty, 0]] = 1.0
        out /= out.sum(1, keepdims=True)
        for kk, n in enumerate(nodes):
            vg = ob.vertex_groups[n]
            vg.remove(list(range(nv)))
            idx = np.nonzero(out[:, kk] > 0)[0]
            if len(idx):
                ww = np.round(out[idx, kk], 4)
                for w in np.unique(ww):
                    vg.add([int(i) for i in idx[ww == w]], float(w), 'REPLACE')
        changed.append(int((np.abs(out - W0 / np.maximum(W0.sum(1, keepdims=True), 1e-9)).sum(1) > 0.05).sum()))
    if changed:
        log("pesi ritoccati (giunture, bacino, viso): %d vertici cambiati" % sum(changed))


def apply_pose(np, M, bones, subs):
    """Skinning lineare con le matrici M: sposta ossa, vertici e normali delle sotto-mesh."""
    nb = len(bones)
    I = np.eye(4)
    moved = [i for i in range(nb) if not np.allclose(M[i], I)]
    newb = []
    for i, (name, par, co) in enumerate(bones):
        p = M[i] @ np.array([co[0], co[1], co[2], 1.0])
        newb.append((name, par, (float(p[0]), float(p[1]), float(p[2]))))
    for m in subs:
        P, N = m["P"], m["N"]
        n = len(P)
        W = np.zeros((n, nb))
        for v, (idx, ws) in enumerate(zip(m["BI"], m["BW"])):
            for b, w in zip(idx, ws):
                W[v, b] += w
        tot = W.sum(1)
        tot[tot <= 0] = 1.0
        P2, N2 = P.copy(), N.copy()
        for b in moved:
            wb = (W[:, b] / tot)[:, None]
            if not wb.any():
                continue
            R, t = M[b][:3, :3], M[b][:3, 3]
            P2 += wb * ((P @ R.T + t) - P)
            N2 += wb * ((N @ R.T) - N)
        N2 /= np.maximum(np.linalg.norm(N2, axis=1, keepdims=True), 1e-9)
        m["P"], m["N"] = P2, N2
    return newb


def _load_blender(xo, np, path):
    """FBX, GLB/GLTF, DAE, VRM: importa con Blender -> (ossa, sotto-mesh nel formato di xps2outbreak)."""
    import bpy
    import_model(path)
    objs = list(bpy.data.objects)
    arms = [o for o in objs if o.type == 'ARMATURE']
    meshes = [o for o in objs if o.type == 'MESH' and _visible(o) and len(o.data.polygons) > 0
              and not any(c.name == "glTF_not_exported" for c in o.users_collection)]   # forme ausiliarie dell'importer glTF
    if not meshes:
        raise RuntimeError("il file non contiene mesh visibili")
    if not arms:
        raise RuntimeError("il modello non ha uno scheletro (armatura): serve per avere i pesi. Modelli senza "
                           "scheletro (OBJ...) non sono ancora supportati: riggalo (Mixamo, Rigify...) ed esporta FBX")

    def arm_of(o):
        for md in o.modifiers:
            if md.type == 'ARMATURE' and md.object in arms:
                return md.object
        p = o.parent
        while p is not None:
            if p in arms:
                return p
            p = p.parent
        return None

    use = {}
    for o in meshes:
        a = arm_of(o)
        if a is not None:
            use[a] = use.get(a, 0) + len(o.data.vertices)
    arm = max(use, key=use.get) if use else max(arms, key=lambda a: len(a.data.bones))
    if use:                                    # mesh senza armatura (forme di servizio, ecc.): non fanno parte del personaggio
        extra = [o for o in meshes if arm_of(o) is None]
        if extra:
            log("scarto %d mesh senza scheletro: %s" % (len(extra), ", ".join(o.name for o in extra)))
            meshes = [o for o in meshes if o not in extra]
    if len(arms) > 1:
        log("piu' armature nel file: uso '%s'" % arm.name)
    arm.data.pose_position = 'REST'
    bl_bones = list(arm.data.bones)
    bidx = {b.name: i for i, b in enumerate(bl_bones)}
    Aw = np.array(arm.matrix_world)

    def cv(p):                                  # Blender (Z su, fronte -Y) -> Y su, fronte +Z
        return (float(p[0]), float(p[2]), float(-p[1]))

    bones = []
    for b in bl_bones:
        h = Aw[:3, :3] @ np.array(b.head_local) + Aw[:3, 3]
        bones.append((b.name, bidx[b.parent.name] if b.parent else -1, cv(h)))
    log("importato: %d ossa, %d mesh" % (len(bones), len(meshes)))
    set_naming([b[0] for b in bones])

    subs = []
    for ob in meshes:
        me = ob.data
        me.calc_loop_triangles()
        nt = len(me.loop_triangles)
        if nt == 0:
            continue
        tl = np.empty(nt * 3, np.int64)
        me.loop_triangles.foreach_get("loops", tl)
        tl = tl.reshape(-1, 3)
        tp = np.empty(nt, np.int64)
        me.loop_triangles.foreach_get("polygon_index", tp)
        pmat = np.zeros(len(me.polygons), np.int64)
        me.polygons.foreach_get("material_index", pmat)
        tm = pmat[tp]
        lv = np.empty(len(me.loops), np.int64)
        me.loops.foreach_get("vertex_index", lv)
        nvert = len(me.vertices)
        co = np.empty(nvert * 3, np.float64)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        Wm = np.array(ob.matrix_world)
        Pw = co @ Wm[:3, :3].T + Wm[:3, 3]
        Pw = np.c_[Pw[:, 0], Pw[:, 2], -Pw[:, 1]]
        uv = np.zeros((len(me.loops), 2))
        if me.uv_layers.active is not None:
            tmp = np.empty(len(me.loops) * 2, np.float64)
            me.uv_layers.active.data.foreach_get("uv", tmp)
            uv = tmp.reshape(-1, 2)
        else:
            warn("la mesh '%s' non ha UV: texture non utilizzabile" % ob.name)
        nrm = np.empty(len(me.loops) * 3, np.float64)
        try:
            me.corner_normals.foreach_get("vector", nrm)
        except Exception:
            me.loops.foreach_get("normal", nrm)
        nrm = nrm.reshape(-1, 3) @ np.linalg.inv(Wm[:3, :3])
        nrm = np.c_[nrm[:, 0], nrm[:, 2], -nrm[:, 1]]
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
        # pesi per vertice
        gname = {g.index: g.name for g in ob.vertex_groups}
        vw = [[] for _ in range(nvert)]
        for v in me.vertices:
            for g in v.groups:
                bi = bidx.get(gname.get(g.group))
                if bi is not None and g.weight > 0.0:
                    vw[v.index].append((bi, float(g.weight)))
        if not any(vw):                                       # mesh rigida: tutto su un solo osso
            bi = None
            if ob.parent is arm and ob.parent_type == 'BONE' and ob.parent_bone in bidx:
                bi = bidx[ob.parent_bone]
            else:
                cen = np.array(Pw).mean(0)
                bi = min(range(len(bones)), key=lambda k: float(((np.array(bones[k][2]) - cen) ** 2).sum()))
            log("mesh '%s' senza pesi: legata all'osso %s" % (ob.name, bones[bi][0]))
            vw = [[(bi, 1.0)] for _ in range(nvert)]
        slots = list(ob.material_slots)
        mats_used = sorted(set(int(x) for x in tm))
        for mi in mats_used:
            sel = tm == mi
            L = tl[sel]                                       # (k, 3) loop
            vi = lv[L]
            uvs = uv[L].reshape(-1, 2)
            ns = nrm[L].reshape(-1, 3)
            keym = np.c_[vi.reshape(-1), np.round(uvs * 10000.0), np.round(ns * 1000.0)]
            _, ui, inv = np.unique(keym, axis=0, return_index=True, return_inverse=True)
            inv = np.asarray(inv).reshape(-1)
            vsel = vi.reshape(-1)[ui]
            tris = inv.reshape(-1, 3)
            mat = slots[mi].material if mi < len(slots) else None
            tname = export_texture(xo, np, _find_image(mat), mat)
            suffix = "" if len(mats_used) == 1 else "_" + (mat.name if mat else str(mi))
            subs.append({"name": ob.name + suffix, "textures": [tname],
                         "P": Pw[vsel], "N": ns[ui], "UV": np.c_[uvs[ui, 0], 1.0 - uvs[ui, 1]],
                         "BI": [[b for b, _ in vw[v]] for v in vsel],
                         "BW": [[w for _, w in vw[v]] for v in vsel],
                         "F": [(int(a), int(c), int(b)) for a, b, c in tris]})   # XPS: senso orario
    if not subs:
        raise RuntimeError("nessun triangolo utilizzabile nelle mesh")
    return bones, subs


def _load_xps(xo, np, path):
    """XPS / .mesh: letto da xps2outbreak, texture copiate accanto (cartella temporanea) come per gli altri formati.
    Coordinate gia' Y su, fronte +Z; facce gia' in senso orario come si aspetta convert()."""
    data = getattr(xo, "_A2O_READ_XPS", xo.read_xps)(path)
    bones = [(n, int(p), tuple(float(x) for x in c)) for n, p, c in data["bones"]]
    log("importato (XPS): %d ossa, %d mesh" % (len(bones), len(data["meshes"])))
    xdir = os.path.dirname(os.path.abspath(path))
    files = {f.lower(): f for f in os.listdir(xdir)} if os.path.isdir(xdir) else {}
    tmp = _STATE["tmp"]
    cache = _STATE.setdefault("tex", {})
    subs, missing = [], []
    nb = len(bones)
    for m in data["meshes"]:
        if not m["F"]:
            continue
        tn = m["textures"][0] if m["textures"] else ""
        if tn not in cache:
            src = files.get(tn.lower()) if tn else None
            if src:
                shutil.copyfile(os.path.join(xdir, src), os.path.join(tmp, tn))
                cache[tn] = tn
            else:
                missing.append(tn or "(nessuna)")
                name = "mancante_%02d.png" % len(cache)
                xo.write_png(os.path.join(tmp, name), np.full((8, 8, 3), 128, np.uint8))
                cache[tn] = name
        BI, BW = [], []
        for idx, ws in zip(m["BI"], m["BW"]):
            pr = [(int(b), float(w)) for b, w in zip(idx, ws) if 0 <= int(b) < nb and float(w) > 0]
            BI.append([b for b, _ in pr])
            BW.append([w for _, w in pr])
        subs.append({"name": m["name"], "textures": [cache[tn]], "P": np.asarray(m["P"], float),
                     "N": np.asarray(m["N"], float), "UV": np.asarray(m["UV"], float), "BI": BI, "BW": BW,
                     "F": [tuple(int(x) for x in f) for f in m["F"]]})
    if missing:
        warn("texture non trovate accanto al file (%d): %s -> grigio. Copia le texture accanto al .xps e rilancia"
             % (len(missing), ", ".join(missing[:5]) + (" ..." if len(missing) > 5 else "")))
    if not subs:
        raise RuntimeError("nessun triangolo utilizzabile nelle mesh")
    set_naming([b[0] for b in bones])
    return bones, subs


def read_any(_ignored_path):
    """Sostituisce xps2outbreak.read_xps: importa il modello e ritorna lo stesso dizionario."""
    import numpy as np
    xo = _STATE["xo"]
    path = _STATE["path"]
    if path.lower().endswith((".xps", ".mesh")):
        bones, subs = _load_xps(xo, np, path)
    else:
        bones, subs = _load_blender(xo, np, path)
    wcount = {}
    for m in subs:
        for idx_, ws_ in zip(m["BI"], m["BW"]):
            for b_, w_ in zip(idx_, ws_):
                if w_ > 0.01:
                    wcount[b_] = wcount.get(b_, 0) + 1
    set_naming([b[0] for b in bones], [bones[b][0] for b in wcount])

    # --- UV: ogni isola riportata nel riquadro 0..1 (spostamento di interi, la texture e' la stessa). Isole messe
    # su riquadri lontani fanno credere all'atlas che la texture si ripeta decine di volte e il resto (viso!)
    # finisce minuscolo
    moved_isl = 0
    for m in subs:
        UV = np.asarray(m["UV"], float)
        F = np.asarray(m["F"], np.int64)
        if not len(F) or not len(UV):
            continue
        par = np.arange(len(UV))

        def find(a):
            while par[a] != a:
                par[a] = par[par[a]]
                a = par[a]
            return a
        for a_, b_, c_ in F:
            ra, rb, rc = find(a_), find(b_), find(c_)
            par[rb] = ra
            par[find(rc)] = ra
        roots = np.array([find(i) for i in range(len(UV))])
        for r in np.unique(roots):
            sel = roots == r
            off = np.floor(UV[sel].min(0) + 1e-6)
            if off.any():
                UV[sel] -= off
                moved_isl += 1
        m["UV"] = UV
    if moved_isl:
        log("UV: %d isole riportate nel riquadro 0..1 (atlas piu' nitido)" % moved_isl)
    # texture che si ripete (es. capelli con v da 0 a 16): l'atlas le darebbe 16 volte lo spazio e il resto
    # (viso!) diventerebbe minuscolo. Ne uso una copia ridotta: ogni ripetizione conta come una sola.
    if _STATE.get("scan") is None:
        import bpy
        for m in subs:
            UV = np.asarray(m["UV"], float)
            if not len(UV) or not m["textures"] or m["textures"][0] == "x":
                continue
            span = UV.max(0) - UV.min(0)
            if span.max() <= 3.0:                      # 2-3 ripetizioni: l'atlas ci sta comunque
                continue
            src = os.path.join(_STATE["tmp"], m["textures"][0])
            if not os.path.isfile(src):
                continue
            try:
                img = bpy.data.images.load(src)
                w, h = img.size
                nw, nh = max(8, int(round(w / max(1.0, span[0])))), max(8, int(round(h / max(1.0, span[1]))))
                img.scale(nw, nh)
                name = os.path.splitext(m["textures"][0])[0] + "_rip.png"
                img.filepath_raw = os.path.join(_STATE["tmp"], name)
                img.file_format = 'PNG'
                img.save()
                bpy.data.images.remove(img)
                m["textures"] = [name]
                log("texture ripetuta %.0f x %.0f volte in '%s': nell'atlas conta come una" % (span[0], span[1], m["name"]))
            except Exception as e:
                warn("texture ripetuta non ridotta (%s)" % e)

    # --- orientamento: in piedi, sinistra del personaggio verso +X (automatico e/o rotazione scelta a mano)
    Rt = auto_orient(np, xo, bones, subs) if _STATE.get("orient_auto", True) else None
    yaw = float(_STATE.get("yaw") or 0.0)
    if yaw:
        a = math.radians(yaw)
        Ry = np.array([[math.cos(a), 0.0, math.sin(a)], [0.0, 1.0, 0.0], [-math.sin(a), 0.0, math.cos(a)]])
        Rt = Ry @ (Rt if Rt is not None else np.eye(3))
        log("ruotato a mano di altri %.0f gradi" % yaw)
    if Rt is not None:
        bones = [(n, p, tuple(Rt @ np.array(c))) for n, p, c in bones]
        for m in subs:
            m["P"] = m["P"] @ Rt.T
            m["N"] = m["N"] @ Rt.T

    # --- mappatura dei nomi (json accanto al modello o scelte della finestra; il resto automatico)
    names = [b[0] for b in bones]
    override = None
    jp = _STATE["map_tmp"]
    if os.path.isfile(jp):
        try:
            data = json.load(open(jp, encoding="utf-8"))
            if data.get("format") == xo.MAP_FORMAT:
                override = {k: (v or None) for k, v in data.get("mapping", {}).items()}
        except Exception:
            override = None
    if override is None:
        override = {}
    am = auto_map(xo, bones)
    for n, _, co in bones:
        if n not in override:
            override[n] = am[n]
    # il json viene riletto da convert(): sempre completo (le ossa non scelte con il riconoscimento di qui)
    json.dump({"format": xo.MAP_FORMAT, "version": 1,
               "_info": "osso del modello -> Node Outbreak. \"\" = segue il genitore. Modifica 'mapping' e rilancia.",
               "mapping": {n: (override[n] or "") for n in names}},
              open(jp, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    auto, resolved, primary, orphans, _ = xo.build_mapping(bones, None, override)

    # --- T-pose delle braccia
    arms = bool(_STATE.get("tpose", True))
    M, moved = tpose_matrices(np, bones, resolved, primary, _STATE.get("lift", 0.0), arms)
    if moved:
        bones = apply_pose(np, M, bones, subs)
    else:
        log("braccia gia' in T-pose" if arms else "T-pose spenta: braccia come nel modello")
    tw = float(_STATE.get("twist") or 0.0)
    if _STATE.get("scan") is None:
        al, ar = 0.0, 0.0
        if _STATE.get("auto_palm", True):
            pa = palm_angles(np, bones, resolved, primary, subs)
            al, ar = (pa[0] or 0.0), (pa[1] or 0.0)
            if abs(al) >= 3 or abs(ar) >= 3:
                log("mani messe piatte (palmo in giu'): braccio sinistro %+.0f gradi, destro %+.0f" % (al, ar))
        dl, dr = al + tw, ar + tw
        if abs(dl) > 0.5 or abs(dr) > 0.5:
            M2 = twist_matrices(np, bones, resolved, dict(primary), dl, dr)
            if M2 is not None:
                bones = apply_pose(np, M2, bones, subs)
                if tw:
                    log("braccia girate a mano di altri %+.0f gradi" % tw)
    dy, dz = float(_STATE.get("body_dy") or 0.0), float(_STATE.get("body_dz") or 0.0)
    if (dy or dz) and _STATE.get("scan") is None and "Node4" in primary and "Node7" in primary:
        allp = np.vstack([m["P"] for m in subs])
        hip = (np.array(bones[primary["Node4"]][2]) + np.array(bones[primary["Node7"]][2])) / 2
        unit = max(1e-9, (hip[1] - float(allp[:, 1].min()))) / 94.0          # 1 cm Outbreak nel modello
        for m in subs:
            m["P"] = m["P"] + np.array([0.0, dy * unit, dz * unit])
        log("corpo spostato rispetto alle ossa: %+.1f cm su, %+.1f cm avanti" % (dy, dz))
    if _STATE.get("scan") is not None:                   # analisi per la finestra: ossa, pesi, posizioni
        cnt = np.zeros(len(bones), np.int64)
        for m in subs:
            for idx, ws in zip(m["BI"], m["BW"]):
                for b, w in zip(idx, ws):
                    if w > 0.01:
                        cnt[b] += 1
        _STATE["scan"].update(bones=[{"name": n, "parent": p, "pos": [round(float(x), 4) for x in c],
                                      "nv": int(cnt[i])} for i, (n, p, c) in enumerate(bones)],
                              tris=int(sum(len(m["F"]) for m in subs)), meshes=len(subs),
                              textures=len(_STATE.get("tex", {})))
        return None
    for m in subs:
        m["P"] = [tuple(p) for p in m["P"]]
        m["N"] = [tuple(n) for n in m["N"]]
        m["UV"] = [tuple(u) for u in m["UV"]]
    ntri = sum(len(m["F"]) for m in subs)
    log("dati pronti: %d sotto-mesh, %d triangoli, %d texture" % (len(subs), ntri, len(_STATE.get("tex", {}))))
    return {"bones": bones, "meshes": subs}


def _patch_flip(xo):
    """xps2outbreak gira il modello di 180 gradi se le punte dei piedi sembrano dietro il bacino: con i tacchi
    alti sbaglia (il personaggio finisce girato, con il viso dietro la testa). Qui l'orientamento lo decide gia'
    any2outbreak: quella prova resta solo se il fronte non si e' potuto capire. La modifica e' in memoria,
    xps2outbreak.py non cambia."""
    import inspect
    if getattr(xo, "_A2O_PATCHED", False):
        return True
    try:
        src = inspect.getsource(xo.convert)
    except (OSError, TypeError):
        return False
    old = "if len(toes) and toes[:, 2].mean()"
    if old not in src:
        return False
    src = src.replace(old, "if _A2O_FLIP and len(toes) and toes[:, 2].mean()")
    # proporzioni (v2.5): scala generale bilanciata, spessore che segue l'allungamento di arti e busto
    extra = [("s = (94.0 - 0.0) / max(1e-9, hipmid[1] - ground)",
              "s = _A2O_SCALE(J, ground, hipmid, (94.0 - 0.0) / max(1e-9, hipmid[1] - ground))"),
             ("S = np.eye(3) + (k - 1.0) * np.outer(d, d)",
              "S = (k ** _A2O_THICK) * (np.eye(3) - np.outer(d, d)) + k * np.outer(d, d)"),
             ("return Q + d0 * (1.0 - t) + d1 * t",
              "return _A2O_TORSO(np, Q + d0 * (1.0 - t) + d1 * t, Q, hs, ss, ht, st)")]
    ok = [a for a, b in extra if a in src]
    for a, b in extra:
        if a in src:
            src = src.replace(a, b)
    xo._A2O_PROP = len(ok) == len(extra)
    if not xo._A2O_PROP:
        warn("questa versione di xps2outbreak non permette di regolare le proporzioni")
    exec(compile(src, xo.__file__, "exec"), xo.__dict__)
    xo._A2O_PATCHED = True
    xo._A2O_FLIP = True
    xo._A2O_THICK = 0.0
    xo._A2O_BAL = 0.0
    xo._A2O_SCALE = _a2o_scale
    xo._A2O_TORSO = _a2o_torso
    return True


def _a2o_scale(J, ground, hipmid, s_hip):
    """Scala generale: dal bacino (come sempre) verso la media di bacino, spalle e lunghezza delle braccia."""
    import numpy as np
    xo = _STATE["xo"]
    t = float(getattr(xo, "_A2O_BAL", 0.0))
    if t <= 0:
        return s_hip
    rs = [s_hip]
    if "Node13" in J and "Node17" in J:
        sh = (J["Node13"][1] + J["Node17"][1]) / 2 - ground
        if sh > 1e-9:
            rs.append((xo.SKEL["Node13"][1]) / sh)
    arms = []
    for a, b in (("Node13", "Node15"), ("Node17", "Node19")):
        if a in J and b in J:
            L = float(np.linalg.norm(np.array(J[b]) - np.array(J[a])))
            if L > 1e-9:
                arms.append(float(np.linalg.norm(np.array(xo.SKEL[b]) - np.array(xo.SKEL[a]))) / L)
    if arms:
        rs.append(sum(arms) / len(arms))
    s_bal = float(np.exp(np.mean(np.log(rs))))
    s = s_hip * (s_bal / s_hip) ** t
    log("scala generale x%.3f (dal bacino x%.3f, bilanciata x%.3f, %d%%)" % (s, s_hip, s_bal, round(t * 100)))
    return s


def _a2o_torso(np, Qn, Q0, hs, ss, ht, st):
    """Busto allungato o accorciato per stare tra anche e spalle Outbreak: lo spessore (x, z) lo segue in parte.
    Pieno fino alla linea delle spalle, poi sfuma: collo e testa non cambiano."""
    xo = _STATE["xo"]
    a = float(getattr(xo, "_A2O_THICK", 0.0))
    L0, L1 = ss[1] - hs[1], st[1] - ht[1]
    if a <= 0 or L0 <= 1e-6:
        return Qn
    f = min(2.0, max(0.5, L1 / L0)) ** a
    if abs(f - 1.0) < 1e-3:
        return Qn
    fade = np.clip(1.0 - (Q0[:, 1] - ss[1]) / max(1e-6, 0.12 * L0), 0.0, 1.0)
    k = 1.0 + (f - 1.0) * fade
    out = Qn.copy()
    out[:, 0] *= k
    out[:, 2] *= k
    return out


def job_any(src, out, tris, max_verts=0, swap=False, lift=0.0, opts=None):
    """Conversione dentro Blender. opts (dalla finestra): atlas, orientamento, ossa scelte a mano, anteprima."""
    opts = opts or {}
    xo = _load_xps2ob()
    stem = os.path.splitext(src)[0]
    tmp = tempfile.mkdtemp(prefix="any2ob_")
    fake = os.path.join(tmp, os.path.basename(src))
    map_real = stem + "_mapping.json"
    map_tmp = os.path.splitext(fake)[0] + "_mapping.json"
    preview_dir = opts.get("preview_dir")
    if opts.get("map_user") is not None:                  # scelte della finestra (solo le ossa scelte a mano)
        with open(map_tmp, "w", encoding="utf-8") as fh:
            json.dump({"format": xo.MAP_FORMAT, "version": 1, "mapping": opts["map_user"]}, fh)
    elif os.path.isfile(map_real):
        shutil.copyfile(map_real, map_tmp)
    _STATE.update(xo=xo, path=src, tmp=tmp, map_tmp=map_tmp, tex={}, swap=bool(swap), lift=float(lift or 0),
                  orient_auto=bool(opts.get("orient_auto", True)), yaw=float(opts.get("yaw") or 0), scan=None)
    _STATE.update({k: opts.get(k, v) for k, v in RIG_DEFAULTS.items()})
    _orig_export = xo.export_fbx

    def export_with_weights(bpy, arm, objs, out_):         # pesi ritoccati prima di scrivere l'FBX
        import numpy as np
        adjust_weights(np, [o for o in objs if o.name.split(".")[0] != "Mesh1"], _STATE)
        return _orig_export(bpy, arm, objs, out_)
    xo.export_fbx = export_with_weights
    if swap:
        log("sinistra/destra invertite")
    xo.read_xps = read_any
    xo.SHOULDER_LIFT = float(lift or 0)
    patched = _patch_flip(xo)
    if patched:
        xo._A2O_THICK = max(0.0, min(1.0, float(_STATE.get("thick", 50.0)) / 100.0))
        xo._A2O_BAL = max(0.0, min(1.0, float(_STATE.get("scale_bal", 0.0)) / 100.0))
    _orig_read = read_any

    def read_and_decide(p):
        r = _orig_read(p)
        if patched:                                     # fronte noto (o scelto a mano): niente giro automatico
            xo._A2O_FLIP = bool(_STATE.get("orient_auto", True)) and not _STATE.get("orient_known")
        return r
    xo.read_xps = read_and_decide
    if preview_dir:
        xo.preview = lambda *a, **k: None                # l'anteprima PNG non serve: c'e' quella nel browser
        out = os.path.join(tmp, "anteprima_OB.fbx")
    ab, ah = (int(opts.get("atlas_body", 512)), int(opts.get("atlas_head", 256))) if opts.get("atlas", True) else (0, 0)
    try:
        xo.convert(fake, out, tris, ab, ah, max_verts)
        if preview_dir:
            write_preview_scene(preview_dir)
    finally:
        if os.path.isfile(map_tmp) and not preview_dir:
            shutil.copyfile(map_tmp, map_real)
        shutil.rmtree(tmp, ignore_errors=True)


def scan_model(src, out_json, swap=False, opts=None):
    """Solo analisi (per la finestra): importa, orienta, T-pose; scrive ossa e pesi in out_json."""
    opts = opts or {}
    xo = _load_xps2ob()
    tmp = tempfile.mkdtemp(prefix="any2ob_")
    _STATE.update(xo=xo, path=src, tmp=tmp, map_tmp=os.path.join(tmp, "m_mapping.json"), tex={}, swap=bool(swap),
                  lift=0.0, orient_auto=bool(opts.get("orient_auto", True)), yaw=float(opts.get("yaw") or 0), scan={})
    try:
        read_any(src)
        with open(out_json, "w", encoding="utf-8") as fh:
            json.dump(_STATE["scan"], fh)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def write_preview_scene(outdir):
    """Dopo convert(): le mesh finite (coordinate Outbreak) con UV, normali, pesi sui Node e texture, per il
    visualizzatore nel browser. scene.json + scene.bin + t0.png..."""
    import bpy
    import numpy as np
    os.makedirs(outdir, exist_ok=True)
    blob = bytearray()
    draws, texs = [], {}

    def put(arr):
        off = len(blob)
        blob.extend(np.ascontiguousarray(arr).tobytes())
        while len(blob) % 4:
            blob.append(0)
        return off

    def tex_index(mat):
        img = None
        if mat and mat.node_tree:
            img = next((n.image for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image), None)
        if img is None:
            return -1
        if img.name in texs:
            return texs[img.name]
        i = len(texs)
        dst = os.path.join(outdir, "t%d.png" % i)
        try:
            src = bpy.path.abspath(img.filepath) if img.filepath else ""
            if src and os.path.isfile(src) and src.lower().endswith(".png"):
                shutil.copyfile(src, dst)
            else:
                img.filepath_raw = dst
                img.file_format = 'PNG'
                img.save()
        except Exception as e:
            warn("texture per l'anteprima non salvata (%s)" % e)
            return -1
        texs[img.name] = i
        return i

    total = 0
    for o in sorted((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: o.name):
        if o.name.split(".")[0] == "Mesh1":
            continue
        me = o.data
        me.calc_loop_triangles()
        nt = len(me.loop_triangles)
        if not nt:
            continue
        L = np.empty(nt * 3, np.int64)
        me.loop_triangles.foreach_get("loops", L)
        tm = np.empty(nt, np.int64)
        me.loop_triangles.foreach_get("material_index", tm)
        lv = np.empty(len(me.loops), np.int64)
        me.loops.foreach_get("vertex_index", lv)
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        nr = np.empty(len(me.loops) * 3, np.float32)
        try:
            me.corner_normals.foreach_get("vector", nr)
        except Exception:
            me.loops.foreach_get("normal", nr)
        nr = nr.reshape(-1, 3)
        uv = np.zeros((len(me.loops), 2), np.float32)
        if me.uv_layers.active is not None:
            t_ = np.empty(len(me.loops) * 2, np.float32)
            me.uv_layers.active.data.foreach_get("uv", t_)
            uv = t_.reshape(-1, 2)
        gi = {g.index: g.name for g in o.vertex_groups}
        J = np.zeros((len(me.vertices), 4), np.uint8)
        W = np.zeros((len(me.vertices), 4), np.float32)
        for v in me.vertices:
            ws = sorted(((g.weight, gi.get(g.group, "")) for g in v.groups if g.weight > 0), reverse=True)[:4]
            ws = [(w, n) for w, n in ws if n.startswith("Node") and n[4:].isdigit()]
            tot = sum(w for w, _ in ws) or 1.0
            for k, (w, n) in enumerate(ws):
                J[v.index, k] = int(n[4:])
                W[v.index, k] = w / tot
        for mi in sorted(set(int(x) for x in tm)):
            Lc = L[np.repeat(tm == mi, 3)]
            vi = lv[Lc]
            mat = me.materials[mi] if mi < len(me.materials) else None
            draws.append({"mesh": o.name, "n": int(len(vi)), "tex": tex_index(mat),
                          "oP": put(co[vi].astype(np.float32)), "oN": put(nr[Lc].astype(np.float32)),
                          "oU": put(uv[Lc].astype(np.float32)), "oJ": put(J[vi]), "oW": put(W[vi])})
            total += len(vi) // 3
    xo = _STATE["xo"]
    skel = [[0.0, 0.0, 0.0]] + [list(xo.SKEL["Node%d" % i]) for i in range(1, 36)]
    par = [-1] + [(int(xo.PARENTS["Node%d" % i][4:]) if xo.PARENTS["Node%d" % i] else 0) for i in range(1, 36)]
    with open(os.path.join(outdir, "scene.bin"), "wb") as fh:
        fh.write(bytes(blob))
    with open(os.path.join(outdir, "scene.json"), "w", encoding="utf-8") as fh:
        json.dump({"draws": draws, "skel": skel, "parents": par, "tris": int(total),
                   "names": ["Node0"] + ["Node%d %s" % (i, NODE_DESCR["Node%d" % i]) for i in range(1, 36)],
                   "ntex": len(texs)}, fh)
    log("anteprima 3D pronta: %d triangoli, %d parti, %d texture" % (total, len(draws), len(texs)))


def blender_main(argv):
    if argv[0] == "--any2ob-job":
        j = json.load(open(argv[1], encoding="utf-8"))
        job_any(j["src"], j["out"], int(j["tris"]), int(j.get("max_verts", 0)), bool(j.get("swap")),
                float(j.get("lift") or 0), j)
    elif argv[0] == "--any2ob-scan":
        j = json.load(open(argv[1], encoding="utf-8"))
        scan_model(j["src"], j["out_json"], bool(j.get("swap")), j)
    elif argv[0] == "--any2ob":
        job_any(argv[1], argv[2], int(argv[3]), int(argv[4]) if len(argv) > 4 else 0,
                len(argv) > 5 and argv[5] == "1", float(argv[6]) if len(argv) > 6 else 0.0)


# ================================================================================================
# Finestra (Tk) + anteprima 3D nel browser
# ================================================================================================
VIEWER_HTML = r"""<!doctype html>
<html lang="it"><head><meta charset="utf-8"><title>any2outbreak - anteprima 3D</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#1d2026;--panel:#262a31;--fg:#e6e8eb;--mut:#9aa3ad;--acc:#e0a040;--err:#ff6b5b}
*{box-sizing:border-box}html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);font:13px/1.4 system-ui,sans-serif}
#wrap{display:flex;height:100%}#cv{flex:1;min-width:0;display:block;cursor:grab}
#side{width:270px;background:var(--panel);padding:10px 12px;overflow:auto}
h3{margin:12px 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--mut)}
button{background:#353b45;color:var(--fg);border:1px solid #48505c;border-radius:4px;padding:4px 7px;margin:2px 1px;cursor:pointer;font:inherit}
button.on{background:var(--acc);color:#1d2026;border-color:var(--acc)}
select{width:100%;background:#353b45;color:var(--fg);border:1px solid #48505c;border-radius:4px;padding:3px}
label{display:block;margin:3px 0}#st{padding:6px 8px;border-radius:4px;background:#353b45;margin-bottom:6px}
#st.err{background:#5a2a26;color:#ffd6d1}#st.busy{background:#4a4026}
#legend{font-size:11px;color:var(--mut)}.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}
@media (max-width:700px){#wrap{flex-direction:column}#side{width:100%;height:45%}}
</style></head><body><div id="wrap"><canvas id="cv"></canvas><div id="side">
<div id="st">In attesa dell'anteprima...</div><div id="info" style="color:var(--mut)"></div>
<h3>Colori</h3><div id="modes"><button data-m="tex" class="on">Texture</button><button data-m="w">Pesi</button><button data-m="n">Un Node</button></div>
<select id="node"></select><label><input type="checkbox" id="follow" checked> segui l'osso scelto nella finestra</label>
<div id="legend"></div>
<h3>Posa</h3><div id="poses"></div>
<h3>Vista</h3><div id="views"><button data-v="all">Intero</button><button data-v="face">Viso</button><button data-v="hand">Mano</button><button data-v="feet">Piedi</button><button data-v="back">Dietro</button></div>
<label><input type="checkbox" id="skel" checked> scheletro Outbreak</label>
<label><input type="checkbox" id="wire"> triangoli</label>
<label><input type="checkbox" id="smooth" checked> smooth</label>
<p style="color:var(--mut);font-size:11px">Trascina = ruota, tasto destro o Maiusc = sposta, rotellina = zoom.</p>
</div></div>
<script>
"use strict";
const $=id=>document.getElementById(id);
const cv=$("cv"),gl=cv.getContext("webgl2",{antialias:true});
if(!gl){$("st").textContent="Il browser non supporta WebGL2";$("st").className="err";}
function sh(t,s){const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))throw gl.getShaderInfoLog(o);return o;}
function prog(vs,fs){const p=gl.createProgram();gl.attachShader(p,sh(gl.VERTEX_SHADER,vs));gl.attachShader(p,sh(gl.FRAGMENT_SHADER,fs));gl.linkProgram(p);return p;}
const P1=prog(`#version 300 es
in vec3 aP;in vec3 aN;in vec2 aU;in vec3 aC;uniform mat4 uM;out vec3 vN;out vec2 vU;out vec3 vC;out vec3 vP;
void main(){gl_Position=uM*vec4(aP,1.);vN=aN;vU=aU;vC=aC;vP=aP;}`,`#version 300 es
precision highp float;in vec3 vN;in vec2 vU;in vec3 vC;in vec3 vP;uniform sampler2D uT;uniform int uMode;uniform int uFlat;uniform int uHasT;out vec4 o;
void main(){vec3 n=uFlat==1?normalize(cross(dFdx(vP),dFdy(vP))):normalize(vN);vec3 l=normalize(vec3(.35,.6,.75));
float d=.38+.62*abs(dot(n,l));vec3 b=uMode==0?(uHasT==1?texture(uT,vU).rgb:vec3(.75)):vC;o=vec4(b*d,1.);}`);
const P2=prog(`#version 300 es
in vec3 aP;in vec3 aC;uniform mat4 uM;out vec3 vC;void main(){gl_Position=uM*vec4(aP,1.);gl_PointSize=6.;vC=aC;}`,`#version 300 es
precision highp float;in vec3 vC;out vec4 o;void main(){o=vec4(vC,1.);}`);
let S=null,draws=[],ver=-1,mode="tex",sel=21,lastFocus="",pose="T-pose",t0=performance.now(),dirty=true;
let cam={yaw:.5,pitch:.12,dist:260,tgt:[0,88,0]};
function hsv(h,s,v){const i=Math.floor(h*6),f=h*6-i,p=v*(1-s),q=v*(1-f*s),t=v*(1-(1-f)*s);return [[v,t,p],[q,v,p],[p,v,t],[p,q,v],[t,p,v],[v,p,q]][i%6];}
const NC=[[.5,.5,.5]];for(let k=1;k<36;k++)NC.push(hsv((k*.381966)%1,.75,.95));
// ---- pose (assi Outbreak: X sinistra del personaggio, Y su, Z avanti). [asse, gradi] applicati in ordine
const POSES={
 "T-pose":t=>({}),
 "Prova":t=>({13:{r:[["Z",-62]]},17:{r:[["Z",62]]},14:{r:[["Y",-28]]},18:{r:[["Y",28]]},4:{r:[["X",-32]]},5:{r:[["X",48]]},7:{r:[["X",14]]},8:{r:[["X",10]]},10:{r:[["Y",10]]},11:{r:[["X",8]]},21:{r:[["Y",-22]]},27:{t:[0,-2.5,0]},23:{t:[0,1.2,0]},25:{t:[0,1.2,0]}}),
 "Cammina":t=>{const s=Math.sin(t*3.2);return {4:{r:[["X",-32*s]]},7:{r:[["X",32*s]]},5:{r:[["X",8+38*Math.max(0,-s)]]},8:{r:[["X",8+38*Math.max(0,s)]]},
   13:{r:[["Z",-72],["X",24*s]]},17:{r:[["Z",72],["X",-24*s]]},14:{r:[["X",-15]]},18:{r:[["X",-15]]},2:{t:[0,-1.5*Math.abs(s),0]},10:{r:[["Y",6*s]]}};},
 "Braccia giu'":t=>({13:{r:[["Z",-75]]},17:{r:[["Z",75]]}}),
 "Braccia su":t=>({13:{r:[["Z",65]]},17:{r:[["Z",-65]]},12:{r:[["Z",12]]},16:{r:[["Z",-12]]}}),
 "Gomiti":t=>{const a=60+50*Math.sin(t*2);return {13:{r:[["Z",-55]]},17:{r:[["Z",55]]},14:{r:[["Y",-a]]},18:{r:[["Y",a]]},15:{r:[["Z",-25]]},19:{r:[["Z",25]]}};},
 "Accovacciato":t=>({4:{r:[["X",-100],["Z",8]]},7:{r:[["X",-100],["Z",-8]]},5:{r:[["X",115]]},8:{r:[["X",115]]},6:{r:[["X",-15]]},9:{r:[["X",-15]]},2:{t:[0,-42,8]},10:{r:[["X",25]]},11:{r:[["X",10]]},13:{r:[["Z",-60],["X",-30]]},17:{r:[["Z",60],["X",-30]]}}),
 "Torsione":t=>{const s=Math.sin(t*1.6);return {10:{r:[["Y",22*s],["X",10]]},11:{r:[["Y",18*s],["Z",10*s]]},20:{r:[["X",-12]]},21:{r:[["Y",-28*s],["X",12]]},13:{r:[["Z",-40]]},17:{r:[["Z",40]]}};},
 "Mani":t=>{const a=(.5+.5*Math.sin(t*2.4));return {34:{r:[["Z",-80*a]]},35:{r:[["Z",-90*a]]},33:{r:[["Y",35*a],["Z",-25*a]]},30:{r:[["Z",80*a]]},31:{r:[["Z",90*a]]},29:{r:[["Y",-35*a],["Z",25*a]]},15:{r:[["X",20*Math.sin(t*1.3)]]},19:{r:[["X",20*Math.sin(t*1.3)]]}};},
 "Viso":t=>{const a=.5+.5*Math.sin(t*2.5);return {27:{r:[["X",14*a]],t:[0,-1.2*a,0]},23:{t:[0,1.4*a,0]},25:{t:[0,1.4*a,0]},24:{t:[0,-.9*a,0]},26:{t:[0,-.9*a,0]},21:{r:[["Y",-20]]}};},
};
const ANIM=new Set(["Cammina","Gomiti","Torsione","Mani","Viso"]);
function rot(ax,d){const a=d*Math.PI/180,c=Math.cos(a),s=Math.sin(a);
 if(ax==="X")return [1,0,0,0,c,-s,0,s,c];if(ax==="Y")return [c,0,s,0,1,0,-s,0,c];return [c,-s,0,s,c,0,0,0,1];}
function mm3(a,b){const r=new Array(9);for(let i=0;i<3;i++)for(let j=0;j<3;j++)r[i*3+j]=a[i*3]*b[j]+a[i*3+1]*b[3+j]+a[i*3+2]*b[6+j];return r;}
function poseMats(t){ // G[k] = [R(9), T(3)]  p' = R p + T
 const def=POSES[pose](t),G=[];
 for(let k=0;k<36;k++){
  const d=def[k]||{},p=S.skel[k];let Rl=[1,0,0,0,1,0,0,0,1];
  for(const [ax,deg] of (d.r||[]))Rl=mm3(rot(ax,deg),Rl);
  const tr=d.t||[0,0,0];
  const Tl=[p[0]+tr[0]-(Rl[0]*p[0]+Rl[1]*p[1]+Rl[2]*p[2]),p[1]+tr[1]-(Rl[3]*p[0]+Rl[4]*p[1]+Rl[5]*p[2]),p[2]+tr[2]-(Rl[6]*p[0]+Rl[7]*p[1]+Rl[8]*p[2])];
  const pa=S.parents[k];
  if(pa<0||k===0){G.push([Rl,Tl]);continue;}
  const [Rp,Tp]=G[pa];
  G.push([mm3(Rp,Rl),[Rp[0]*Tl[0]+Rp[1]*Tl[1]+Rp[2]*Tl[2]+Tp[0],Rp[3]*Tl[0]+Rp[4]*Tl[1]+Rp[5]*Tl[2]+Tp[1],Rp[6]*Tl[0]+Rp[7]*Tl[1]+Rp[8]*Tl[2]+Tp[2]]]);
 }
 return G;}
function skin(G){
 for(const d of draws){
  const n=d.n,P=d.P,N=d.N,J=d.J,W=d.W,oP=d.outP,oN=d.outN;
  for(let i=0;i<n;i++){
   let x=0,y=0,z=0,nx=0,ny=0,nz=0;const px=P[i*3],py=P[i*3+1],pz=P[i*3+2],qx=N[i*3],qy=N[i*3+1],qz=N[i*3+2];
   for(let k=0;k<4;k++){const w=W[i*4+k];if(w<=0)continue;const [r,tt]=G[J[i*4+k]];
    x+=w*(r[0]*px+r[1]*py+r[2]*pz+tt[0]);y+=w*(r[3]*px+r[4]*py+r[5]*pz+tt[1]);z+=w*(r[6]*px+r[7]*py+r[8]*pz+tt[2]);
    nx+=w*(r[0]*qx+r[1]*qy+r[2]*qz);ny+=w*(r[3]*qx+r[4]*qy+r[5]*qz);nz+=w*(r[6]*qx+r[7]*qy+r[8]*qz);}
   oP[i*3]=x;oP[i*3+1]=y;oP[i*3+2]=z;oN[i*3]=nx;oN[i*3+1]=ny;oN[i*3+2]=nz;}
  gl.bindBuffer(gl.ARRAY_BUFFER,d.bP);gl.bufferData(gl.ARRAY_BUFFER,oP,gl.DYNAMIC_DRAW);
  gl.bindBuffer(gl.ARRAY_BUFFER,d.bN);gl.bufferData(gl.ARRAY_BUFFER,oN,gl.DYNAMIC_DRAW);}
}
function colors(){
 for(const d of draws){const C=new Float32Array(d.n*3);
  for(let i=0;i<d.n;i++){let r=0,g=0,b=0;
   if(mode==="w"){for(let k=0;k<4;k++){const w=d.W[i*4+k];if(w<=0)continue;const c=NC[d.J[i*4+k]];r+=w*c[0];g+=w*c[1];b+=w*c[2];}}
   else{let w=0;for(let k=0;k<4;k++)if(d.J[i*4+k]===sel)w+=d.W[i*4+k];
    if(w<=0.001){r=.42;g=.45;b=.5;}else{const a=Math.min(1,w);r=.95;g=.25+.7*(1-a);b=.1*(1-a);}}
   C[i*3]=r;C[i*3+1]=g;C[i*3+2]=b;}
  gl.bindBuffer(gl.ARRAY_BUFFER,d.bC);gl.bufferData(gl.ARRAY_BUFFER,C,gl.STATIC_DRAW);}
 legend();}
function legend(){const L=$("legend");
 if(mode==="w"){const used=new Set();for(const d of draws)for(let i=0;i<d.n*4;i+=4)used.add(d.J[i]);
  L.innerHTML=[...used].sort((a,b)=>a-b).filter(k=>k>0).map(k=>`<div><span class="sw" style="background:rgb(${NC[k].map(x=>x*255|0)})"></span>${S.names[k]}</div>`).join("");}
 else if(mode==="n")L.innerHTML="Grigio = nessun peso, giallo = poco, rosso = 100%";else L.innerHTML="";}
async function load(v){
 const base="/files/"+v+"/";const sc=await (await fetch(base+"scene.json")).json();const bin=await (await fetch(base+"scene.bin")).arrayBuffer();
 for(const d of draws){for(const b of [d.bP,d.bN,d.bU,d.bC,d.bL])gl.deleteBuffer(b);}
 const texs=[];for(let i=0;i<sc.ntex;i++)texs.push(await loadTex(base+"t"+i+".png"));
 S=sc;draws=sc.draws.map(d=>{const n=d.n;const o={n,tex:d.tex>=0?texs[d.tex]:null,
   P:new Float32Array(bin,d.oP,n*3),N:new Float32Array(bin,d.oN,n*3),U:new Float32Array(bin,d.oU,n*2),J:new Uint8Array(bin,d.oJ,n*4),W:new Float32Array(bin,d.oW,n*4),
   outP:new Float32Array(n*3),outN:new Float32Array(n*3),bP:gl.createBuffer(),bN:gl.createBuffer(),bU:gl.createBuffer(),bC:gl.createBuffer(),bL:gl.createBuffer()};
  gl.bindBuffer(gl.ARRAY_BUFFER,o.bU);gl.bufferData(gl.ARRAY_BUFFER,o.U,gl.STATIC_DRAW);
  const li=new Uint32Array(n*2);for(let t=0;t<n;t+=3){li.set([t,t+1,t+1,t+2,t+2,t],t*2);}
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,o.bL);gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,li,gl.STATIC_DRAW);o.nl=li.length;return o;});
 const ns=$("node");if(!ns.options.length){for(let k=1;k<36;k++){const op=document.createElement("option");op.value=k;op.textContent=sc.names[k];ns.appendChild(op);}ns.value=sel;}
 $("info").textContent=sc.tris+" triangoli, "+draws.length+" parti";
 colors();dirty=true;ver=v;}
function loadTex(url){return new Promise(res=>{const im=new Image();im.onload=()=>{const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);
 gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,true);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,im);gl.generateMipmap(gl.TEXTURE_2D);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);res(t);};im.onerror=()=>res(null);im.src=url;});}
// ---- camera
function persp(f,a,n,fa){const t=1/Math.tan(f/2);return [t/a,0,0,0,0,t,0,0,0,0,(fa+n)/(n-fa),-1,0,0,2*fa*n/(n-fa),0];}
function lookAt(e,c,u){let z=[e[0]-c[0],e[1]-c[1],e[2]-c[2]];let l=Math.hypot(...z);z=z.map(v=>v/l);
 let x=[u[1]*z[2]-u[2]*z[1],u[2]*z[0]-u[0]*z[2],u[0]*z[1]-u[1]*z[0]];l=Math.hypot(...x);x=x.map(v=>v/l);
 const y=[z[1]*x[2]-z[2]*x[1],z[2]*x[0]-z[0]*x[2],z[0]*x[1]-z[1]*x[0]];
 return [x[0],y[0],z[0],0,x[1],y[1],z[1],0,x[2],y[2],z[2],0,-(x[0]*e[0]+x[1]*e[1]+x[2]*e[2]),-(y[0]*e[0]+y[1]*e[1]+y[2]*e[2]),-(z[0]*e[0]+z[1]*e[1]+z[2]*e[2]),1];}
function mul4(a,b){const r=new Array(16);for(let i=0;i<4;i++)for(let j=0;j<4;j++){let s=0;for(let k=0;k<4;k++)s+=a[k*4+j]*b[i*4+k];r[i*4+j]=s;}return r;}
function eye(){const c=Math.cos(cam.pitch);return [cam.tgt[0]+cam.dist*c*Math.sin(cam.yaw),cam.tgt[1]+cam.dist*Math.sin(cam.pitch),cam.tgt[2]+cam.dist*c*Math.cos(cam.yaw)];}
let drag=null;cv.addEventListener("contextmenu",e=>e.preventDefault());
cv.addEventListener("mousedown",e=>{drag={x:e.clientX,y:e.clientY,pan:e.button===2||e.shiftKey};cv.style.cursor="grabbing";});
addEventListener("mouseup",()=>{drag=null;cv.style.cursor="grab";});
addEventListener("mousemove",e=>{if(!drag)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;drag.x=e.clientX;drag.y=e.clientY;
 if(drag.pan){const k=cam.dist/600,c=Math.cos(cam.yaw),s=Math.sin(cam.yaw);cam.tgt[0]-=dx*k*c;cam.tgt[2]+=dx*k*s;cam.tgt[1]+=dy*k;}
 else{cam.yaw-=dx*.008;cam.pitch=Math.max(-1.45,Math.min(1.45,cam.pitch+dy*.008));}dirty=true;});
cv.addEventListener("wheel",e=>{e.preventDefault();cam.dist=Math.max(8,Math.min(900,cam.dist*Math.exp(e.deltaY*.001)));dirty=true;},{passive:false});
const VIEWS={all:{yaw:.5,pitch:.12,dist:260,tgt:[0,88,0]},face:{yaw:.35,pitch:.05,dist:42,tgt:[0,160,4]},hand:{yaw:1.1,pitch:.5,dist:45,tgt:[70,143,0]},
 feet:{yaw:.6,pitch:.35,dist:70,tgt:[0,10,4]},back:{yaw:Math.PI,pitch:.12,dist:260,tgt:[0,88,0]}};
for(const b of document.querySelectorAll("#views button"))b.onclick=()=>{cam=JSON.parse(JSON.stringify(VIEWS[b.dataset.v]));dirty=true;};
for(const b of document.querySelectorAll("#modes button"))b.onclick=()=>setMode(b.dataset.m);
function setMode(m){mode=m;for(const b of document.querySelectorAll("#modes button"))b.classList.toggle("on",b.dataset.m===m);if(S)colors();dirty=true;}
$("node").onchange=()=>{sel=+$("node").value;setMode("n");};
for(const id of ["skel","wire","smooth"])$(id).onchange=()=>dirty=true;
const pb=$("poses");for(const k of Object.keys(POSES)){const b=document.createElement("button");b.textContent=k;b.onclick=()=>{pose=k;t0=performance.now();
 for(const x of pb.children)x.classList.toggle("on",x===b);dirty=true;};if(k===pose)b.classList.add("on");pb.appendChild(b);}
function frame(now){
 requestAnimationFrame(frame);
 const w=cv.clientWidth*devicePixelRatio|0,h=cv.clientHeight*devicePixelRatio|0;if(cv.width!==w||cv.height!==h){cv.width=w;cv.height=h;dirty=true;}
 if(!S||!(dirty||ANIM.has(pose)))return;dirty=false;
 const G=poseMats((now-t0)/1000);skin(G);
 gl.viewport(0,0,w,h);gl.clearColor(.29,.31,.35,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.enable(gl.DEPTH_TEST);
 const M=mul4(persp(.62,w/Math.max(1,h),2,3000),lookAt(eye(),cam.tgt,[0,1,0]));
 gl.useProgram(P1);gl.uniformMatrix4fv(gl.getUniformLocation(P1,"uM"),false,M);gl.uniform1i(gl.getUniformLocation(P1,"uMode"),mode==="tex"?0:1);
 gl.uniform1i(gl.getUniformLocation(P1,"uFlat"),$("smooth").checked?0:1);
 const at=n=>gl.getAttribLocation(P1,n);
 for(const d of draws){
  const bind=(b,loc,k)=>{if(loc<0)return;gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,k,gl.FLOAT,false,0,0);};
  bind(d.bP,at("aP"),3);bind(d.bN,at("aN"),3);bind(d.bU,at("aU"),2);bind(d.bC,at("aC"),3);
  gl.uniform1i(gl.getUniformLocation(P1,"uHasT"),d.tex?1:0);gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,d.tex);
  gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(1,1);gl.drawArrays(gl.TRIANGLES,0,d.n);gl.disable(gl.POLYGON_OFFSET_FILL);}
 gl.useProgram(P2);gl.uniformMatrix4fv(gl.getUniformLocation(P2,"uM"),false,M);
 const a2=gl.getAttribLocation(P2,"aP"),c2=gl.getAttribLocation(P2,"aC");
 if($("wire").checked){for(const d of draws){gl.bindBuffer(gl.ARRAY_BUFFER,d.bP);gl.enableVertexAttribArray(a2);gl.vertexAttribPointer(a2,3,gl.FLOAT,false,0,0);
  gl.disableVertexAttribArray(c2);gl.vertexAttrib3f(c2,.08,.09,.1);gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,d.bL);gl.drawElements(gl.LINES,d.nl,gl.UNSIGNED_INT,0);}}
 if($("skel").checked){const J=[],L=[],C=[],CL=[];
  for(let k=1;k<36;k++){const [r,tt]=G[k],p=S.skel[k];J.push([r[0]*p[0]+r[1]*p[1]+r[2]*p[2]+tt[0],r[3]*p[0]+r[4]*p[1]+r[5]*p[2]+tt[1],r[6]*p[0]+r[7]*p[1]+r[8]*p[2]+tt[2]]);}
  for(let k=2;k<36;k++){const pa=S.parents[k];if(pa<1)continue;L.push(...J[k-1],...J[pa-1]);const hi=(mode==="n"&&k===sel);CL.push(...(hi?[1,.2,.2]:[1,.85,.2]),...(hi?[1,.2,.2]:[1,.85,.2]));}
  for(let k=1;k<36;k++)C.push(...((mode==="n"&&k===sel)?[1,.2,.2]:[1,.95,.4]));
  gl.disable(gl.DEPTH_TEST);const bb=gl.createBuffer(),cb=gl.createBuffer();
  const draw=(arr,cols,prim,n)=>{gl.bindBuffer(gl.ARRAY_BUFFER,bb);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(arr),gl.STREAM_DRAW);gl.enableVertexAttribArray(a2);gl.vertexAttribPointer(a2,3,gl.FLOAT,false,0,0);
   gl.bindBuffer(gl.ARRAY_BUFFER,cb);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(cols),gl.STREAM_DRAW);gl.enableVertexAttribArray(c2);gl.vertexAttribPointer(c2,3,gl.FLOAT,false,0,0);gl.drawArrays(prim,0,n);};
  draw(L,CL,gl.LINES,L.length/3);draw(J.flat(),C,gl.POINTS,J.length);gl.deleteBuffer(bb);gl.deleteBuffer(cb);}
}
requestAnimationFrame(frame);
async function poll(){
 try{const s=await (await fetch("/state",{cache:"no-store"})).json();const st=$("st");
  st.textContent=s.error?("Errore: "+s.error):(s.busy?("Aggiornamento in corso... "+(s.msg||"")):(s.msg||"Pronto"));st.className=s.error?"err":(s.busy?"busy":"");
  if(s.version>0&&s.version!==ver)await load(s.version);
  if($("follow").checked&&s.focus&&s.focus!==lastFocus){lastFocus=s.focus;const k=+s.focus.replace("Node","");if(k>0){sel=k;$("node").value=k;setMode("n");}}
 }catch(e){$("st").textContent="Finestra chiusa?";$("st").className="err";}
 setTimeout(poll,700);}
poll();
</script></body></html>"""


def settings_path(src):
    return os.path.splitext(os.path.abspath(src))[0] + "_any2ob.json"


def load_settings(src):
    s = dict(DEFAULTS)
    s["map_user"] = {}
    try:
        with open(settings_path(src), encoding="utf-8") as fh:
            d = json.load(fh)
        s.update({k: d[k] for k in DEFAULTS if k in d})
    except (OSError, ValueError):
        pass
    return s


def gui(blender_hint=None):
    import queue
    import threading
    import time
    import webbrowser
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    xo = _load_xps2ob()
    cmd = find_blender(blender_hint)
    root = tk.Tk()
    root.title("any2outbreak %s" % __version__)
    root.geometry("1060x760")
    root.minsize(760, 520)
    Q = queue.Queue()
    st = {"src": "", "scan": None, "settings": dict(DEFAULTS), "auto": {}, "resolved": {}, "busy": False,
          "pending": False, "version": 0, "dirs": {}, "msg": "", "error": "", "focus": "", "server": None,
          "after": None, "loading": False}
    work = tempfile.mkdtemp(prefix="any2ob_gui_")

    # ---------------------------------------------------------------- parte alta: file
    top = ttk.Frame(root, padding=(8, 8, 8, 4))
    top.pack(fill="x")
    ttk.Label(top, text="Modello").pack(side="left")
    v_src = tk.StringVar()
    ttk.Entry(top, textvariable=v_src).pack(side="left", fill="x", expand=True, padx=6)

    def browse():
        p = filedialog.askopenfilename(filetypes=[("Modelli 3D", " ".join("*" + e for e in EXTS)), ("Tutti", "*")])
        if p:
            v_src.set(p)
            open_model()
    ttk.Button(top, text="Sfoglia...", command=browse).pack(side="left")
    ttk.Button(top, text="Analizza", command=lambda: open_model()).pack(side="left", padx=(4, 0))

    nb = ttk.Notebook(root)
    nb.pack(fill="both", expand=True, padx=8)
    t_bones = ttk.Frame(nb, padding=6)
    t_set = ttk.Frame(nb, padding=10)
    t_rig = ttk.Frame(nb, padding=10)
    nb.add(t_bones, text=" Ossa ")
    nb.add(t_rig, text=" Rigging ")
    nb.add(t_set, text=" Impostazioni ")

    # ---------------------------------------------------------------- scheda Ossa
    tb = ttk.Frame(t_bones)
    tb.pack(fill="both", expand=True)
    cols = ("nv", "auto", "scelto", "risultato")
    tree = ttk.Treeview(tb, columns=cols, selectmode="extended")
    for c, t, w in (("#0", "Osso del modello", 260), ("nv", "Vertici", 70), ("auto", "Automatico", 170),
                    ("scelto", "Scelto a mano", 170), ("risultato", "Va su", 210)):
        tree.heading(c, text=t)
        tree.column(c, width=w, stretch=(c in ("#0", "risultato")))
    sb = ttk.Scrollbar(tb, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="left", fill="y")
    tree.tag_configure("user", foreground="#1f5fbf")
    tree.tag_configure("unk", foreground="#c06000")
    tree.tag_configure("empty", foreground="#999999")
    bb = ttk.Frame(t_bones)
    bb.pack(fill="x", pady=(6, 0))
    ttk.Label(bb, text="Ossa selezionate:").pack(side="left")
    CHOICES = ["(automatico)", "segue il genitore"] + ["%s - %s" % (n, NODE_DESCR[n]) for n in
                                                       ("Node%d" % i for i in range(2, 36))]
    v_choice = tk.StringVar(value=CHOICES[0])
    cb_choice = ttk.Combobox(bb, textvariable=v_choice, values=CHOICES, state="readonly", width=30)
    cb_choice.pack(side="left", padx=4)
    ttk.Button(bb, text="Applica", command=lambda: apply_choice()).pack(side="left")
    v_only = tk.BooleanVar(value=False)
    ttk.Checkbutton(bb, text="solo ossa con pesi", variable=v_only, command=lambda: fill_tree()).pack(side="left", padx=12)
    ttk.Button(bb, text="Tutto automatico", command=lambda: reset_map()).pack(side="right")
    lb_miss = ttk.Label(t_bones, text="", foreground="#c0392b", wraplength=980, justify="left")
    lb_miss.pack(fill="x", pady=(4, 0))
    ttk.Label(t_bones, foreground="#666", wraplength=980, justify="left",
              text="Blu = scelto a mano, arancione = osso con pesi non riconosciuto (va sul Node del genitore), "
                   "grigio = senza vertici. Selezione multipla con Ctrl/Maiusc. Nell'anteprima 3D l'osso "
                   "selezionato si vede in modalita' 'Un Node'.").pack(fill="x")

    # ---------------------------------------------------------------- scheda Impostazioni
    S0 = DEFAULTS
    v_tris = tk.StringVar(value=str(S0["tris"]))
    v_mv = tk.StringVar(value=str(S0["max_verts"]))
    v_atlas = tk.BooleanVar(value=S0["atlas"])
    v_ab = tk.StringVar(value=str(S0["atlas_body"]))
    v_ah = tk.StringVar(value=str(S0["atlas_head"]))
    v_oa = tk.BooleanVar(value=S0["orient_auto"])
    v_yaw = tk.StringVar(value="0")
    v_swap = tk.BooleanVar(value=S0["swap"])
    v_lift = tk.DoubleVar(value=S0["lift"])

    def row(parent, r, text, widget, hint=""):
        ttk.Label(parent, text=text).grid(row=r, column=0, sticky="w", pady=4)
        widget.grid(row=r, column=1, sticky="w", pady=4, padx=8)
        if hint:
            ttk.Label(parent, text=hint, foreground="#666").grid(row=r, column=2, sticky="w")
    fq = ttk.LabelFrame(t_set, text="Qualita'", padding=8)
    fq.pack(fill="x")
    row(fq, 0, "Triangoli massimi", ttk.Spinbox(fq, from_=500, to=40000, increment=500, textvariable=v_tris, width=8,
                                                command=lambda: changed()), "8000 leggero, 10000 consigliato, 12000 piu' dettaglio")
    row(fq, 1, "Vertici massimi per mesh", ttk.Spinbox(fq, from_=0, to=20000, increment=250, textvariable=v_mv, width=8,
                                                       command=lambda: changed()), "0 = una mesh per materiale (2000 come i personaggi originali)")
    fa = ttk.Frame(fq)
    ttk.Checkbutton(fa, text="unisci le texture in due atlas: corpo", variable=v_atlas, command=lambda: changed()).pack(side="left")
    ttk.Combobox(fa, textvariable=v_ab, values=["256", "512", "1024"], width=5, state="readonly").pack(side="left", padx=4)
    ttk.Label(fa, text="testa").pack(side="left")
    ttk.Combobox(fa, textvariable=v_ah, values=["128", "256", "512"], width=5, state="readonly").pack(side="left", padx=4)
    row(fq, 2, "Texture", fa)
    fo = ttk.LabelFrame(t_set, text="Orientamento", padding=8)
    fo.pack(fill="x", pady=8)
    ttk.Checkbutton(fo, text="automatico (in piedi, testa su, guarda avanti)", variable=v_oa,
                    command=lambda: changed(rescan=True)).grid(row=0, column=0, columnspan=3, sticky="w")
    row(fo, 1, "Ruota ancora di", ttk.Combobox(fo, textvariable=v_yaw, values=["0", "90", "180", "270"], width=5,
                                                state="readonly"), "gradi attorno all'asse verticale (se guarda di lato o indietro)")
    ttk.Checkbutton(fo, text="inverti sinistra/destra (nomi dei lati scambiati nel modello)", variable=v_swap,
                    command=lambda: changed(rescan=True)).grid(row=2, column=0, columnspan=3, sticky="w")
    # ---------------------------------------------------------------- scheda Rigging
    RV = {}                                              # chiave -> (variabile, etichetta, formato)

    def slider(parent, r, key, text, lo, hi, fmt, hint="", step=1.0):
        v = tk.DoubleVar(value=float(DEFAULTS[key]))
        fr = ttk.Frame(parent)
        lb = ttk.Label(fr, text="", width=10)

        def cmd_(x, v=v, lb=lb, fmt=fmt):
            v.set(round(float(x) / step) * step)
            lb.configure(text=fmt % v.get())
        ttk.Scale(fr, from_=lo, to=hi, variable=v, length=200, command=cmd_).pack(side="left")
        lb.pack(side="left", padx=6)
        row(parent, r, text, fr, hint)
        RV[key] = (v, lb, fmt)
        lb.configure(text=fmt % v.get())
    v_tpose = tk.BooleanVar(value=True)
    rl, rr = ttk.Frame(t_rig), ttk.Frame(t_rig)
    rl.grid(row=0, column=0, sticky="nw", padx=(0, 10))
    rr.grid(row=0, column=1, sticky="nw")
    fb = ttk.LabelFrame(rl, text="Braccia (prima dell'adattamento allo scheletro)", padding=8)
    fb.pack(fill="x")
    ttk.Checkbutton(fb, text="porta le braccia in T-pose (consigliato: le spalle si deformano meglio)",
                    variable=v_tpose, command=lambda: changed()).grid(row=0, column=0, columnspan=3, sticky="w")
    v_palm = tk.BooleanVar(value=True)
    v_stray = tk.BooleanVar(value=True)
    ttk.Checkbutton(fb, text="mani piatte in automatico (palmo in giu', come i personaggi Outbreak)",
                    variable=v_palm, command=lambda: changed()).grid(row=3, column=0, columnspan=3, sticky="w")
    fl = ttk.Frame(fb)
    lb_lift = ttk.Label(fl, text="0 gradi", width=10)
    ttk.Scale(fl, from_=0, to=45, variable=v_lift, length=200,
              command=lambda v: (v_lift.set(round(float(v))), lb_lift.configure(text="%d gradi" % v_lift.get()))).pack(side="left")
    lb_lift.pack(side="left", padx=6)
    row(fb, 1, "Alza le spalle", fl, "15 = come daz2ob")
    slider(fb, 2, "twist", "Gira le braccia", -90, 90, "%+.0f gradi", "in piu', + = palmi avanti")
    ttk.Checkbutton(rl, text="correggi i vertici legati a un osso lontano (errori del modello)", variable=v_stray,
                    command=lambda: changed()).pack(anchor="w", pady=(6, 0))
    fc = ttk.LabelFrame(rl, text="Corpo rispetto alle ossa", padding=8)
    fc.pack(fill="x", pady=8)
    slider(fc, 0, "body_dy", "Su / giu'", -8, 8, "%+.1f cm", "", 0.5)
    slider(fc, 1, "body_dz", "Avanti / indietro", -8, 8, "%+.1f cm", "", 0.5)
    ttk.Label(fc, text="Sposta la mesh, le ossa restano dove sono.", foreground="#666").grid(row=2, column=0, columnspan=3, sticky="w")
    fp = ttk.LabelFrame(rr, text="Proporzioni (lo scheletro Outbreak e' fisso)", padding=8)
    fp.pack(fill="x", pady=(0, 8))
    slider(fp, 0, "thick", "Spessore segue lunghezza", 0, 100, "%.0f %%")
    slider(fp, 1, "scale_bal", "Scala: bacino -> media", 0, 100, "%.0f %%")
    ttk.Label(fp, foreground="#666", wraplength=380, justify="left",
              text="Spessore: un pezzo accorciato per stare nelle ossa si assottiglia, uno allungato si ingrossa "
                   "(0 = cambia solo la lunghezza). Scala: 0 = decide il bacino; 100 = media di bacino, spalle e "
                   "braccia (meno deformazioni se il modello ha proporzioni diverse da Outbreak).").grid(row=2, column=0, columnspan=3, sticky="w")
    fw = ttk.LabelFrame(rr, text="Pesi: morbidezza delle giunture (0 = come il modello)", padding=8)
    fw.pack(fill="x")
    for i, k in enumerate(JOINT_ORDER):
        slider(fw, i, "soft_" + k, k.capitalize(), 0, 100, "%.0f %%")
    slider(fw, len(JOINT_ORDER), "hip_share", "Bacino / cosce", -100, 100, "%+.0f")
    ttk.Label(fw, foreground="#666", wraplength=380, justify="left",
              text="100% = sfumatura larga (spalle e anche fino a 12 cm per parte, gomiti e ginocchia 8-9, polsi, "
                   "caviglie e collo 5-6). Bacino/cosce: + = la parte alta delle cosce segue di piu' il "
                   "bacino.").grid(row=len(JOINT_ORDER) + 1, column=0, columnspan=3, sticky="w")
    ff = ttk.LabelFrame(rl, text="Viso: quanto si muovono rispetto alla testa", padding=8)
    ff.pack(fill="x", pady=8)
    for i, (k, t) in enumerate((("face_brow", "Sopracciglia"), ("face_lid", "Palpebre"), ("face_jaw", "Mascella"))):
        slider(ff, i, k, t, 0, 200, "%.0f %%")
    ttk.Label(ff, text="100% = come il modello, 0 = ferme con la testa.", foreground="#666").grid(row=3, column=0, columnspan=3, sticky="w")

    def reset_rig():
        for k, (v, lb, fmt) in RV.items():
            v.set(float(RIG_DEFAULTS[k]))
            lb.configure(text=fmt % v.get())
        v_tpose.set(True)
        v_palm.set(True)
        v_stray.set(True)
        changed()
    ttk.Button(rl, text="Azzera il rigging", command=reset_rig).pack(anchor="w", pady=4)
    for w in (v_ab, v_ah):
        w.trace_add("write", lambda *a: changed())
    v_yaw.trace_add("write", lambda *a: changed(rescan=True))

    # ---------------------------------------------------------------- pulsanti e registro
    bot = ttk.Frame(root, padding=(8, 6))
    bot.pack(fill="x")
    ttk.Button(bot, text="Anteprima 3D nel browser", command=lambda: open_viewer()).pack(side="left")
    ttk.Button(bot, text="Converti (FBX + NBD)", command=lambda: convert_now()).pack(side="left", padx=6)
    ttk.Button(bot, text="Apri cartella", command=lambda: open_folder()).pack(side="left")
    lb_state = ttk.Label(bot, text="", foreground="#555")
    lb_state.pack(side="left", padx=12)
    lf = ttk.Frame(root, padding=(8, 0, 8, 8))
    lf.pack(fill="both")
    txt = tk.Text(lf, height=8, wrap="word", font=("TkFixedFont", 9))
    sbl = ttk.Scrollbar(lf, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sbl.set, state="disabled")
    txt.pack(side="left", fill="both", expand=True)
    sbl.pack(side="left", fill="y")

    def logw(s):
        txt.configure(state="normal")
        txt.insert("end", s.rstrip() + "\n")
        txt.see("end")
        txt.configure(state="disabled")

    if cmd is None:
        logw("ATTENZIONE: non trovo Blender. Installalo, oppure avvia con --blender \"percorso\\blender.exe\" "
             "o imposta la variabile d'ambiente BLENDER.")

    # ---------------------------------------------------------------- impostazioni <-> finestra
    def read_vars():
        s = st["settings"]

        def num(v, d):
            try:
                return int(float(v.get()))
            except (ValueError, tk.TclError):
                return d
        s.update(tris=max(500, num(v_tris, 10000)), max_verts=max(0, num(v_mv, 2000)), atlas=bool(v_atlas.get()),
                 atlas_body=num(v_ab, 512), atlas_head=num(v_ah, 256), orient_auto=bool(v_oa.get()),
                 yaw=num(v_yaw, 0), swap=bool(v_swap.get()), lift=float(v_lift.get()), tpose=bool(v_tpose.get()),
                 auto_palm=bool(v_palm.get()), fix_stray=bool(v_stray.get()))
        for k, (v, _lb, _f) in RV.items():
            s[k] = float(v.get())
        return s

    def show_vars(s):
        st["loading"] = True
        v_tris.set(str(s["tris"]))
        v_mv.set(str(s["max_verts"]))
        v_atlas.set(s["atlas"])
        v_ab.set(str(s["atlas_body"]))
        v_ah.set(str(s["atlas_head"]))
        v_oa.set(s["orient_auto"])
        v_yaw.set(str(int(s["yaw"])))
        v_swap.set(s["swap"])
        v_lift.set(float(s["lift"]))
        lb_lift.configure(text="%d gradi" % v_lift.get())
        v_tpose.set(bool(s.get("tpose", True)))
        v_palm.set(bool(s.get("auto_palm", True)))
        v_stray.set(bool(s.get("fix_stray", True)))
        for k, (v, lb, fmt) in RV.items():
            v.set(float(s.get(k, RIG_DEFAULTS[k])))
            lb.configure(text=fmt % v.get())
        st["loading"] = False

    def save_settings():
        if not st["src"]:
            return
        try:
            with open(settings_path(st["src"]), "w", encoding="utf-8") as fh:
                json.dump(dict(read_vars(), version=__version__), fh, indent=1, ensure_ascii=False)
        except OSError as e:
            logw("impostazioni non salvate: %s" % e)

    def changed(rescan=False):
        if st["loading"] or not st["src"]:
            return
        read_vars()
        save_settings()
        if rescan:
            run_scan()
        else:
            recompute()
            schedule_preview()

    for w in (v_tris, v_mv):
        w.trace_add("write", lambda *a: root.after(10, changed))
    v_lift.trace_add("write", lambda *a: None)
    root.bind_all("<ButtonRelease-1>", lambda e: (changed() if str(e.widget).find("scale") >= 0 else None), add="+")

    # ---------------------------------------------------------------- ossa
    def bones_tuple():
        return [(b["name"], b["parent"], tuple(b["pos"])) for b in st["scan"]["bones"]]

    def recompute():
        if not st["scan"]:
            return
        _STATE["swap"] = bool(st["settings"]["swap"])
        bt = bones_tuple()
        set_naming([b[0] for b in bt], [b["name"] for b in st["scan"]["bones"] if b["nv"] > 0])
        auto = auto_map(xo, bt)
        mu = st["settings"]["map_user"]
        override = {n: ((mu[n] or None) if n in mu else auto[n]) for n, _, _ in bt}
        _a, resolved, primary, orphans, _f = xo.build_mapping(bt, None, override)
        st["auto"], st["resolved"], st["orphans"] = auto, resolved, {bt[i][0] for i in orphans}
        miss = [n for n in NEED if n not in primary]
        lb_miss.configure(text=("Mancano: " + ", ".join("%s (%s)" % (n, NODE_DESCR[n]) for n in miss) +
                                ". Scegli a mano l'osso giusto, altrimenti la conversione si ferma.") if miss else "")
        fill_tree()

    def fill_tree():
        if not st["scan"]:
            return
        sel = set(tree.selection())
        tree.delete(*tree.get_children())
        bones = st["scan"]["bones"]
        mu = st["settings"]["map_user"]
        only = v_only.get()
        depth = []
        for b in bones:
            d, p = 0, b["parent"]
            while p >= 0 and d < len(bones):
                d, p = d + 1, bones[p]["parent"]
            depth.append(d)
        for i in sorted(range(len(bones)), key=lambda k: (depth[k], k)):
            b = bones[i]
            if only and b["nv"] == 0:
                continue
            n = b["name"]
            a = st["auto"].get(n)
            r = st["resolved"].get(n)
            ch = ("segue il genitore" if mu[n] in ("", None) else "%s - %s" % (mu[n], NODE_DESCR.get(mu[n], ""))) \
                if n in mu else ""
            if r:
                res = "%s - %s%s" % (r, NODE_DESCR.get(r, ""), "" if (mu.get(n) if n in mu else a) else "  (dal genitore)")
            else:
                res = "nodo piu' vicino ai vertici" if n in st.get("orphans", ()) and b["nv"] else "-"
            tags = ("user",) if n in mu else (("empty",) if b["nv"] == 0 else (("unk",) if not a else ()))
            parent = "" if only or b["parent"] < 0 else "b%d" % b["parent"]
            if parent and not tree.exists(parent):
                parent = ""
            tree.insert(parent, "end", iid="b%d" % i, text=n, open=depth[i] < 6,
                        values=(b["nv"], ("%s - %s" % (a, NODE_DESCR.get(a, ""))) if a else "-", ch, res), tags=tags)
        for s in sel:
            if tree.exists(s):
                tree.selection_add(s)

    def selected_names():
        return [st["scan"]["bones"][int(i[1:])]["name"] for i in tree.selection()] if st["scan"] else []

    def apply_choice():
        names = selected_names()
        if not names:
            return
        c = v_choice.get()
        mu = st["settings"]["map_user"]
        for n in names:
            if c == "(automatico)":
                mu.pop(n, None)
            elif c == "segue il genitore":
                mu[n] = ""
            else:
                mu[n] = c.split(" ")[0]
        save_settings()
        recompute()
        schedule_preview()

    def reset_map():
        if st["settings"]["map_user"] and not messagebox.askyesno("any2outbreak", "Togliere tutte le scelte a mano?"):
            return
        st["settings"]["map_user"] = {}
        save_settings()
        recompute()
        schedule_preview()

    def on_select(_e=None):
        names = selected_names()
        if names:
            r = st["resolved"].get(names[0])
            st["focus"] = r or ""
            mu = st["settings"]["map_user"]
            n = names[0]
            v_choice.set("(automatico)" if n not in mu else ("segue il genitore" if not mu[n] else
                                                              "%s - %s" % (mu[n], NODE_DESCR.get(mu[n], ""))))
    tree.bind("<<TreeviewSelect>>", on_select)

    # ---------------------------------------------------------------- Blender in background
    def run_blender(args, tag, on_done):
        if cmd is None:
            messagebox.showerror("any2outbreak", "Non trovo Blender.")
            return

        def worker():
            lines = []
            try:
                p = subprocess.Popen(cmd + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     errors="replace", bufsize=1)
                for ln in p.stdout:
                    lines.append(ln)
                    if ln.startswith(("XPS2OB", "ANY2OB")):
                        Q.put(("log", ln.replace("XPS2OB ", "").replace("ANY2OB ", "").rstrip()))
                p.wait()
                rc = p.returncode
            except OSError as e:
                rc, lines = 1, ["%s" % e]
            err = ""
            if rc != 0:
                errs = [ln for ln in lines if "ERRORE" in ln]
                err = (errs[-1].split("ERRORE:", 1)[-1].strip() if errs else
                       "".join(lines[-6:]).strip() or "Blender ha restituito %d" % rc)
            Q.put(("done", tag, rc, err, on_done))
        threading.Thread(target=worker, daemon=True).start()

    def run_scan():
        src = st["src"]
        if not src:
            return
        s = read_vars()
        out = os.path.join(work, "scan.json")
        jf = os.path.join(work, "scan_job.json")
        with open(jf, "w", encoding="utf-8") as fh:
            json.dump({"src": src, "out_json": out, "swap": s["swap"], "orient_auto": s["orient_auto"],
                       "yaw": s["yaw"]}, fh)
        lb_state.configure(text="analisi del modello...")
        logw("--- analisi di %s" % os.path.basename(src))

        def done(rc, err):
            lb_state.configure(text="")
            if rc != 0:
                logw("ERRORE: " + err)
                return
            st["scan"] = json.load(open(out, encoding="utf-8"))
            sc = st["scan"]
            logw("%d ossa, %d triangoli, %d parti, %d texture" % (len(sc["bones"]), sc["tris"], sc["meshes"],
                                                                 sc["textures"]))
            known = {b["name"] for b in sc["bones"]}
            mu = st["settings"]["map_user"]
            for k in [k for k in mu if k not in known]:
                mu.pop(k)
            recompute()
            schedule_preview()
        run_blender(["--any2ob-scan", jf], "scan", done)

    def open_model():
        src = v_src.get().strip().strip('"')
        if not src or not os.path.isfile(src):
            messagebox.showerror("any2outbreak", "File non trovato:\n%s" % src)
            return
        st["src"] = os.path.abspath(src)
        s = load_settings(src)
        if not os.path.isfile(settings_path(src)):
            mp = os.path.splitext(st["src"])[0] + "_mapping.json"
            if os.path.isfile(mp):                     # mappatura fatta prima a mano: la tengo come scelte
                try:
                    s["_import_map"] = json.load(open(mp, encoding="utf-8")).get("mapping", {})
                except (OSError, ValueError):
                    pass
        st["settings"] = s
        show_vars(s)
        st["scan"] = None
        tree.delete(*tree.get_children())
        root.title("any2outbreak %s - %s" % (__version__, os.path.basename(src)))
        run_scan_then_import()

    def run_scan_then_import():
        imp = st["settings"].pop("_import_map", None)
        if imp:
            src0, tries = st["src"], [0]

            def after_scan():
                if st["src"] != src0:
                    return
                if not st["scan"]:
                    tries[0] += 1
                    if tries[0] < 1200:
                        root.after(300, after_scan)
                    return
                _STATE["swap"] = bool(st["settings"]["swap"])
                set_naming([b["name"] for b in st["scan"]["bones"]], [b["name"] for b in st["scan"]["bones"] if b["nv"] > 0])
                am = auto_map(xo, bones_tuple())
                for b in st["scan"]["bones"]:
                    n = b["name"]
                    a = am.get(n) or ""
                    if n in imp and (imp[n] or "") != a:
                        st["settings"]["map_user"][n] = imp[n] or ""
                if st["settings"]["map_user"]:
                    logw("scelte prese da %s_mapping.json: %d ossa" % (
                        os.path.splitext(os.path.basename(st["src"]))[0], len(st["settings"]["map_user"])))
                save_settings()
                recompute()
            root.after(300, after_scan)
        run_scan()

    # ---------------------------------------------------------------- anteprima
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, data, ctype, code=200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            p = self.path.split("?")[0]
            if p == "/":
                return self._send(VIEWER_HTML.encode("utf-8"), "text/html; charset=utf-8")
            if p == "/state":
                return self._send(json.dumps({"version": st["version"], "busy": st["busy"], "msg": st["msg"],
                                              "error": st["error"], "focus": st["focus"]}).encode(), "application/json")
            m = re.fullmatch(r"/files/(\d+)/([A-Za-z0-9_.]+)", p)
            if m and int(m.group(1)) in st["dirs"]:
                f = os.path.join(st["dirs"][int(m.group(1))], m.group(2))
                if os.path.isfile(f):
                    ct = {"json": "application/json", "png": "image/png"}.get(f.rsplit(".", 1)[-1], "application/octet-stream")
                    return self._send(open(f, "rb").read(), ct)
            self._send(b"non trovato", "text/plain", 404)

    def open_viewer():
        if not st["src"]:
            messagebox.showinfo("any2outbreak", "Scegli prima un modello.")
            return
        if st["server"] is None:
            srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("ANY2OB_PORT", "0") or 0)), H)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            st["server"] = srv
        webbrowser.open("http://127.0.0.1:%d/" % st["server"].server_address[1])
        if not st["version"] and not st["busy"]:
            run_preview()

    def schedule_preview():
        if st["server"] is None or not st["scan"]:
            return
        if st["after"]:
            root.after_cancel(st["after"])
        st["after"] = root.after(900, run_preview)

    def job_for(preview):
        s = read_vars()
        j = {"src": st["src"], "out": out_path(st["src"]), "tris": s["tris"], "max_verts": s["max_verts"],
             "swap": s["swap"], "lift": s["lift"], "atlas": s["atlas"], "atlas_body": s["atlas_body"],
             "atlas_head": s["atlas_head"], "orient_auto": s["orient_auto"], "yaw": s["yaw"],
             "map_user": dict(s["map_user"])}
        j.update({k: s.get(k, v) for k, v in RIG_DEFAULTS.items()})
        if preview:
            j["preview_dir"] = preview
        return j

    def run_preview():
        st["after"] = None
        if not st["src"] or st["server"] is None:
            return
        if st["busy"]:
            st["pending"] = True
            return
        st["busy"], st["error"], st["msg"] = True, "", ""
        n = st["version"] + 1
        d = os.path.join(work, "v%d" % n)
        jf = os.path.join(work, "job_v%d.json" % n)
        with open(jf, "w", encoding="utf-8") as fh:
            json.dump(job_for(d), fh)
        t0 = time.time()
        lb_state.configure(text="anteprima in aggiornamento...")
        logw("--- anteprima 3D")

        def done(rc, err):
            st["busy"] = False
            if rc == 0 and os.path.isfile(os.path.join(d, "scene.json")):
                st["dirs"][n] = d
                st["version"] = n
                st["msg"] = "Pronto (%.0f s)" % (time.time() - t0)
                for old in [k for k in st["dirs"] if k < n - 2]:
                    shutil.rmtree(st["dirs"].pop(old), ignore_errors=True)
            else:
                st["error"] = err or "anteprima non riuscita"
                logw("ERRORE: " + st["error"])
            lb_state.configure(text=st["msg"] if not st["error"] else "errore (vedi sotto)")
            if st["pending"]:
                st["pending"] = False
                run_preview()
        run_blender(["--any2ob-job", jf], "preview", done)

    def convert_now():
        if not st["src"]:
            messagebox.showinfo("any2outbreak", "Scegli prima un modello.")
            return
        jf = os.path.join(work, "job_convert.json")
        j = job_for(None)
        with open(jf, "w", encoding="utf-8") as fh:
            json.dump(j, fh)
        lb_state.configure(text="conversione...")
        logw("=" * 60 + "\nConversione di %s (massimo %d triangoli)" % (os.path.basename(st["src"]), j["tris"]))

        def done(rc, err):
            if rc != 0 or not os.path.isfile(j["out"]):
                logw("ERRORE: " + (err or "l'FBX non e' stato creato"))
                lb_state.configure(text="errore (vedi sotto)")
                return
            logw("FBX: %s" % j["out"])
            if not os.path.isfile(os.path.join(HERE, "fbx2nbd.py")):
                logw("ATTENZIONE: fbx2nbd.py non e' accanto a any2outbreak.py: NBD non creato")
                lb_state.configure(text="FBX creato")
                return
            lb_state.configure(text="NBD...")

            def nbd():
                import io
                import contextlib
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    ok = xo.to_nbd(j["out"], os.path.splitext(j["out"])[0] + ".nbd")
                Q.put(("log", buf.getvalue()))
                Q.put(("state", "Fatto: FBX e NBD creati" if ok else "NBD non creato (vedi sotto)"))
            threading.Thread(target=nbd, daemon=True).start()
        run_blender(["--any2ob-job", jf], "convert", done)

    def open_folder():
        if not st["src"]:
            return
        d = os.path.dirname(st["src"])
        try:
            if sys.platform.startswith("win"):
                os.startfile(d)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", d])
            else:
                subprocess.Popen(["xdg-open", d])
        except Exception as e:
            logw("cartella non aperta: %s" % e)

    def pump():
        try:
            while True:
                m = Q.get_nowait()
                if m[0] == "log":
                    if m[1].strip():
                        logw(m[1])
                elif m[0] == "state":
                    lb_state.configure(text=m[1])
                elif m[0] == "done":
                    m[4](m[2], m[3])
        except queue.Empty:
            pass
        root.after(80, pump)
    pump()

    def on_close():
        try:
            if st["server"] is not None:
                st["server"].shutdown()
        finally:
            shutil.rmtree(work, ignore_errors=True)
            root.destroy()
    root.protocol("WM_DELETE_WINDOW", on_close)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args and os.path.isfile(args[0]):
        v_src.set(args[0])
        root.after(200, open_model)
    root.mainloop()
    return 0


def main():
    argv = sys.argv[1:]
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    if argv and argv[0] in ("--any2ob-job", "--any2ob-scan", "--any2ob"):
        try:
            blender_main(argv)
        except Exception as e:
            import traceback
            traceback.print_exc()
            print("XPS2OB ERRORE: %s" % e)
            sys.stdout.flush()
            sys.exit(2)
        return 0
    if argv and argv[0] == "--xps2ob":
        xo = _load_xps2ob()
        try:
            xo.convert(argv[1], argv[2], int(argv[3]), int(argv[4]), int(argv[5]), int(argv[6]))
        except Exception as e:
            print("XPS2OB ERRORE: %s" % e)
            sys.exit(2)
        return 0
    files = [a for i, a in enumerate(argv) if not a.startswith("--") and not (i and argv[i - 1] == "--blender")]
    if "--console" in argv or (files and "--gui" not in argv):
        return launcher(argv)
    blender = argv[argv.index("--blender") + 1] if "--blender" in argv and argv.index("--blender") + 1 < len(argv) else None
    import importlib.util
    if importlib.util.find_spec("tkinter") is None:
        print("Tkinter non disponibile: uso le domande nel terminale")
        return launcher(argv)
    return gui(blender)


if __name__ == "__main__":
    sys.exit(main())
