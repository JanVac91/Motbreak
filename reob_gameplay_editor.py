#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
REOB Gameplay Editor  v0.7
Resident Evil Outbreak File 2 (JP, SLPM_656.92)

Schede:
  - Main - Players   energia (HP max), genere (SLPM), scala X/Z/Y, altezza (2.DAT), tipo scarpe per costume (2.DAT)
  - NPC              una riga per NPC con tutti i campi modificabili:
                       statistiche (0.DAT), aspetto (2.DAT), scarpe + personaggio modello (2.DAT)
  - Attacchi nemici  record da 32 byte (2.DAT)

Nomi NPC: pulsante "Carica nomi NPC (CSV)". Colonne: NBD INDEX, DECIMAL, IN GAME, NAME [, DA SOSTITUIRE, HD, HD MODDATO]
  Nella scheda NPC si possono modificare il nome e i promemoria "da sostituire", "HD" (esiste HNxx)
  e "HD moddato" (1 = sì). "Rileva HD da cartella" spunta HD per ogni HNxx.NBD trovato.
  si salvano nel CSV con "Salva nomi CSV" o con Salva (Ctrl+S). Prima scrittura: copia .bak.
  NBD INDEX = indice decimale dell'NPC (= npcId, Nxxx.NBD); DECIMAL = indice + 1;
  IN GAME = indice + 1 in esadecimale. Separatore ; oppure , (riconosciuto da solo).
  Senza file vengono usati i nomi scritti nel codice (MODEL_NAMES).

Uso:
  python reob_gameplay_editor.py                                   -> interfaccia grafica
  python reob_gameplay_editor.py --dump CARTELLA [--table npc] [--names nomi.csv]

Al primo salvataggio di ogni file viene creata una copia <file>.bak (mai sovrascritta).

Fonti: hill73n, Fothsid, UnKn0wN/NoData, Machi, Carl_Vercetti.
"""

import csv
import io
import json
import os
import shutil
import struct
import sys

# =============================================================================
# DEFINIZIONI
# =============================================================================

GAME_FILES = {
    "0.DAT": 117376,
    "2.DAT": 2173184,
    "SLPM_656.92": 1356096,
}

PLAYERS = ["KEVIN", "MARK", "JIM", "GEORGE", "DAVID", "ALYSSA", "YOKO", "CINDY"]

# ID NPC (Nxxx.NBD) -> nome   (da "NPC_gender_scaling_elevation_mesh_enable", File 2)
MODEL_NAMES = {
    0: "MACDOWELL", 1: "RODRIGUEZ", 2: "CONRAD", 3: "HUNK:B", 4: "HUNK", 5: "MIGUEL",
    6: "MIGUEL beta", 7: "LUKE", 8: "MACDOWELL beta", 9: "ARNOLD", 10: "MATT", 11: "BILLY",
    12: "HURSH", 13: "HURSH duplicate", 14: "HURSH leechman", 15: "original leechman",
    16: "PETER", 17: "MARVIN", 18: "FRED", 19: "ANDY", 20: "MARVIN wounded", 21: "JEAN",
    22: "TONY", 23: "PATRICK zombie", 24: "PATRICK", 25: "LLOYD", 26: "AUSTIN", 27: "CLINT",
    28: "BONE", 29: "BOB", 30: "JACK zombie", 31: "NATHAN", 32: "SAMUEL", 33: "MACDOWELL beta",
    34: "WILL", 35: "WILL zombie", 36: "ROGER", 37: "MACDOWELL beta", 38: "CARTER", 39: "GREG",
    40: "FROST", 41: "FROST:B", 42: "JAKE", 43: "GARY", 44: "RICHARD", 45: "MICKEY zombie",
    46: "MICKEY", 47: "AL", 48: "AXEMAN", 49: "AL:B", 50: "BEN", 51: "LUCY", 52: "REGAN",
    53: "REGAN:B", 54: "MONICA", 55: "LINDA", 56: "RITA", 57: "MACDOWELL duplicate",
    58: "MARY", 59: "KATE", 60: "MACDOWELL beta", 61: "MACDOWELL beta", 62: "DANNY",
    63: "DANNY:B", 64: "GILL", 65: "GILL:B", 69: "ETHAN duplicate", 72: "CINDY cameo WT",
    73: "KEITH", 80: "KURT", 81: "KURT:B", 82: "GARY:B", 83: "AL:C", 86: "DOROTHY",
    90: "YOKO:Z", 99: "MR.GREY", 100: "RAYMOND", 101: "ARTHUR", 102: "AARON", 103: "DORIAN",
    104: "ELLIOTT", 105: "ERIC", 106: "HARRY", 107: "MR.RED", 108: "MR.BLUE", 109: "MR.GREEN",
    110: "MR.GOLD", 111: "MR.BLACK", 112: "KARL", 113: "DUSTIN", 114: "DUSTIN alternative",
    115: "DEREK", 116: "MS.WHITE", 117: "MS.PEACH", 118: "MS.WATER", 119: "LEN",
    120: "NICOLAS", 121: "SEAN", 122: "PHILIP", 123: "DON", 124: "MATTHEW", 125: "ROBERT",
    126: "CHUCK", 127: "GINGER", 128: "LAURA", 129: "AMELIA", 130: "ETHAN", 131: "ETHAN zombie",
    132: "HOWARD", 133: "hospital zombie 1", 134: "ISAAC", 135: "hospital zombie 2",
    136: "KATHY", 137: "KATHY zombie", 138: "ELENA", 139: "ELENA zombie", 140: "FRANK",
    141: "KATHY wounded", 150: "RODNEY", 199: "CINDY missing skirt",
    200: "KEVIN cameo", 201: "MARK cameo", 202: "JIM cameo", 203: "GEORGE cameo",
    204: "DAVID cameo", 205: "ALYSSA cameo", 206: "YOKO cameo", 207: "CINDY cameo",
}

# nomi caricati da CSV (sovrascrivono MODEL_NAMES) e promemoria "da sostituire"
NPC_NAMES = {}
NPC_REPLACE = set()
NPC_HD = set()        # ha il modello HD (HNxx, stessa riga dati di Nxx)
NPC_HDMOD = set()     # modello HD già moddato

# --- enum (valore -> descrizione) -------------------------------------------
E_CHAR = {i: n.capitalize() for i, n in enumerate(PLAYERS)}
E_HP = {0: "500-800", 1: "900-1200", 2: "1300-1600", 3: "2000-2500", 4: "2600-3000",
        5: "3100-3500", 6: "3600-4000", 7: "2000-2999 (non usato)"}
E_DANGER = {0: "HP pieni", 1: "25% HP - 1 (Danger)"}
E_VIRUS = {0: "super lento", 1: "lento", 2: "più lento", 3: "medio", 4: "più veloce",
           5: "veloce", 6: "super veloce", 7: "(non usato)"}
E_ANIM = {0: "super lenta", 1: "lenta", 2: "più lenta", 3: "media", 4: "più veloce",
          5: "(non usato)", 6: "(non usato)", 7: "(non usato)"}
E_ADLIB = {0: "verde / anim. maschili", 1: "giallo / anim. femminili"}
E_GENDER = {0: "maschio", 1: "femmina"}
E_DMG = {0: "light hurt", 1: "heavy hurt", 2: "ground hurt", 3: "licker hurt",
         4: "strano (back hurt davanti)", 5: "strano (back hurt heavy)", 6: "fly",
         7: "licker hurt", 11: "nessuna reazione"}
E_VFX = {0: "niente", 1: "sangue", 2: "polvere"}
E_STEPS = {0x00: "generico", 0x10: "generico 2 (più leggero)", 0x20: "tacco femminile",
           0x30: "piedi nudi"}
E_GRAB = {0x09: "one hit kill", 0x48: "a terra", 0x81: "presa", 0x82: "presa alla gamba (zombie)",
          0x8B: "presa dalla finestra (uccide)"}

# --- indirizzi (offset nei file) ---------------------------------------------
OFF_GENDER = 0x14A030       # SLPM, 1 byte per personaggio
OFF_PSCALE = 0x1E5540       # 2.DAT, 12 byte per personaggio (3 float)
OFF_PHEIGHT = 0x1E55A0      # 2.DAT, float per personaggio: altezza (offset) -> obj+0xAA8 (come Height adder NPC)
OFF_PHP = 0x1E5760          # 2.DAT, int16 per personaggio: HP massimo (letto a 0x63F568)
OFF_PSTEPS = 0x1FB000       # 2.DAT, 5 byte per personaggio (1 per costume)
OFF_NSTATS = 0x17080        # 0.DAT, 12 byte, termina con npcId 999
OFF_NLOOK = 0x1E1140        # 2.DAT, 20 byte, 209 record (indice = npcId)
N_NLOOK = 209
OFF_NSTEPS = 0x1FAED0       # 2.DAT, 2 byte per NPC (+0 pers. modello, +1 scarpe), 152 voci
N_NSTEPS = 152

ATTACK_START = 0x1DE4CE
ATTACK_COUNT = 209
ATTACK_NAMES = {
    0x1DE9CE: "ZOMBIE schiaffo singolo",
    0x1DF34E: "ZOMBIE combo 1",
    0x1DF36E: "ZOMBIE combo 2",
    0x1DE50E: "ZOMBIE vomito",
    0x1DF2AE: "ZOMBIE presa normale",
    0x1DE5AE: "CANE attacco / HYENA salto",
    0x1DE6CE: "CANE presa",
    0x1DE78E: "SCISSOR TAIL attacco",
    0x1DF1EE: "HUNTER GAMMA schiaffo a terra",
    0x1DEE6E: "HUNTER GAMMA schiaffo dall'acqua",
    0x1DF4AE: "RAGNO attacco girandosi",
    0x1DEEEE: "RAGNO acido",
    0x1DEECE: "RAGNO salto",
    0x1DFECE: "HYENA attacco ravvicinato",
    0x1DF90E: "MR X combo 1",
    0x1DEAAE: "ELEFANTE pestone",
}


def F(name, typ, enum=None, note="", off=0, dec=False):
    """Definizione di una colonna/campo. 'off' serve solo per i record a struttura fissa.
    dec=True: intero mostrato e scritto in decimale (es. HP)."""
    return {"name": name, "type": typ, "enum": enum, "note": note, "off": off, "dec": dec}


# --- colonne delle viste -----------------------------------------------------
PLAYER_COLS = (
    [F("Energia (HP max)", "i16", note="DECIMALE. 2.DAT 0x1E5760", dec=True)]
    + [F("Genere", "u8", E_GENDER, "SLPM 0x14A030")]
    + [F("Scala X", "f32", note="1.0 = standard"), F("Scala Z", "f32"), F("Scala Y", "f32")]
    + [F("Altezza (offset)", "f32", note="0 = standard, negativo = più in basso (Mark -5)")]
    + [F("Scarpe costume %d" % k, "u8", E_STEPS,
         "uomini: costumi 4-5 non usati" if k >= 4 else "") for k in range(1, 6)]
)

NPC_STATS_FIELDS = [   # (offset nel record 0.DAT, colonna)
    (2, F("Tipo personaggio", "u8", E_CHAR, "statistiche (0.DAT)")),
    (3, F("HP pool", "u8", E_HP)),
    (4, F("Inizia in Danger", "u8", E_DANGER)),
    (5, F("Virus rate", "u8", E_VIRUS)),
    (6, F("Velocità anim.", "u8", E_ANIM)),
    (8, F("Forza", "f32", note="1.0 = 100%")),
]
NPC_LOOK_FIELDS = [    # (offset nel record aspetto 2.DAT, colonna)
    (2, F("Genere anim. / ad-lib", "u8", E_ADLIB, "aspetto (2.DAT)")),
    (5, F("byte 05 (?)", "u8", note="01 FRED/REGAN, 02 AARON")),
    (6, F("word 06 (?)", "u16", note="HP cameo? FF7F per quasi tutti")),
    (8, F("Scala", "f32", note="1.0 = standard")),
    (12, F("Altezza (offset)", "f32", note="0 = standard, negativo = più in basso")),
    (16, F("Mesh disattivate", "bits32", note="1 bit per mesh, 1 = nascosta")),
]
NPC_STEPS_FIELDS = [   # (offset nella voce passi 2.DAT, colonna)
    (1, F("Scarpe", "u8", E_STEPS, "letto da SLPM 0x1B87B0")),
    (0, F("Pers. modello (?)", "u8", E_CHAR, "ipotesi: set voce/anim. (donne 5-7)")),
]
NPC_COLS = [c for _, c in NPC_STATS_FIELDS + NPC_LOOK_FIELDS + NPC_STEPS_FIELDS]

ATTACK_COLS = [
    F("ID attacco", "u8", note="indice crescente (con eccezioni)", off=0),
    F("byte 01 (?)", "u8", off=1),
    F("Tipo danno / stun", "u8", E_DMG, off=3),
    F("VFX", "u8", E_VFX, off=4),
    F("Stato", "u8", note="effetto di stato?", off=5),
    F("byte 09 (?)", "u8", note="0 hurt, 1 = nessuna reazione? (prese)", off=9),
    F("byte 0A (?)", "u8", off=10),
    F("byte 0C (?)", "u8", off=12),
    F("byte 12 (?)", "u8", off=18),
    F("byte 13 (?)", "u8", off=19),
    F("Riga tabella danni", "u8", note="riga della tabella danni 2.DAT 0x1F4AD0", off=20),
    F("Presa / animazione", "u16", E_GRAB, note="82 presa gamba, 8B finestra, 09 one-hit-kill", off=22),
    F("byte 18 (?)", "u8", off=24),
    F("byte 19 (?)", "u8", off=25),
    F("byte 1C (?)", "u8", off=28),
    F("byte 1D (?)", "u8", off=29),
    F("byte 1E (?)", "u8", off=30),
    F("byte 1F (?)", "u8", off=31),
]


def npc_name(i):
    return NPC_NAMES.get(i) or MODEL_NAMES.get(i, "")


# --- costruzione delle righe --------------------------------------------------
# Una riga = {"idx", "info": [valori colonne fisse], "label", "cells": {colonna: (file, offset)},
#             "raw": (file, offset, size) o None}

def build_players(gd):
    rows = []
    for i, p in enumerate(PLAYERS):
        cells = {}
        if gd.has("SLPM_656.92"):
            cells["Genere"] = ("SLPM_656.92", OFF_GENDER + i)
        if gd.has("2.DAT"):
            cells["Energia (HP max)"] = ("2.DAT", OFF_PHP + 2 * i)
            base = OFF_PSCALE + 12 * i
            cells["Scala X"] = ("2.DAT", base)
            cells["Scala Z"] = ("2.DAT", base + 4)
            cells["Scala Y"] = ("2.DAT", base + 8)
            cells["Altezza (offset)"] = ("2.DAT", OFF_PHEIGHT + 4 * i)
            for k in range(5):
                cells["Scarpe costume %d" % (k + 1)] = ("2.DAT", OFF_PSTEPS + 5 * i + k)
        rows.append({"idx": i, "info": [], "label": p, "cells": cells, "raw": None})
    return rows


def npc_stats_index(gd):
    """npcId -> offset del record statistiche in 0.DAT."""
    out = {}
    if not gd.has("0.DAT"):
        return out
    buf = gd.data["0.DAT"]
    o = OFF_NSTATS
    while o + 12 <= len(buf) and len(out) < 5000:
        nid = struct.unpack_from("<H", buf, o)[0]
        if nid == 999:
            break
        out.setdefault(nid, o)
        o += 12
    return out


def npc_look_index(gd):
    """npcId -> offset del record aspetto in 2.DAT (cerca l'ID nel record, altrimenti usa la posizione)."""
    out = {}
    if not gd.has("2.DAT"):
        return out
    buf = gd.data["2.DAT"]
    for r in range(N_NLOOK):
        o = OFF_NLOOK + 20 * r
        out.setdefault(struct.unpack_from("<H", buf, o)[0], o)
    for r in range(N_NLOOK):
        out.setdefault(r, OFF_NLOOK + 20 * r)
    return out


def build_npcs(gd):
    stats = npc_stats_index(gd)
    look = npc_look_index(gd)
    n = max([N_NLOOK, N_NSTEPS] + [k + 1 for k in stats if k < 1000])
    rows = []
    for i in range(n):
        cells = {}
        if i in stats:
            for o, c in NPC_STATS_FIELDS:
                cells[c["name"]] = ("0.DAT", stats[i] + o)
        if i in look:
            for o, c in NPC_LOOK_FIELDS:
                cells[c["name"]] = ("2.DAT", look[i] + o)
        if gd.has("2.DAT") and i < N_NSTEPS:
            for o, c in NPC_STEPS_FIELDS:
                cells[c["name"]] = ("2.DAT", OFF_NSTEPS + 2 * i + o)
        if not cells:
            continue
        rows.append({"idx": i, "info": ["%X" % (i + 1), "\u2714" if i in NPC_REPLACE else "",
                              "\u2714" if i in NPC_HD else "", "\u2714" if i in NPC_HDMOD else ""], "label": npc_name(i), "cells": cells, "raw": None})
    return rows


def build_attacks(gd):
    rows = []
    if not gd.has("2.DAT"):
        return rows
    for i in range(ATTACK_COUNT):
        o = ATTACK_START + 32 * i
        cells = {c["name"]: ("2.DAT", o + c["off"]) for c in ATTACK_COLS}
        rows.append({"idx": i, "info": ["%08X" % o], "label": ATTACK_NAMES.get(o, ""),
                     "cells": cells, "raw": ("2.DAT", o, 32)})
    return rows


VIEWS = [
    {"key": "players", "title": "Main - Players", "info_cols": [], "cols": PLAYER_COLS,
     "build": build_players,
     "note": "Energia: 2.DAT 0x1E5760 (decimale) | Genere: SLPM 0x14A030 | Scala: 2.DAT 0x1E5540 | Altezza: 2.DAT 0x1E55A0 | Scarpe: 2.DAT 0x1FB000 (5 per personaggio)"},
    {"key": "npc", "title": "NPC", "info_cols": ["in game", "sostituire", "HD", "HD mod"], "cols": NPC_COLS,
     "build": build_npcs,
     "note": "# = NBD INDEX (npcId). Statistiche 0.DAT 0x17080 (solo alcuni NPC) | "
             "Aspetto 2.DAT 0x1E1140 | Scarpe 2.DAT 0x1FAED0 (npcId 0-151). '—' = campo assente."},
    {"key": "attacks", "title": "Attacchi nemici", "info_cols": ["offset"], "cols": ATTACK_COLS,
     "build": build_attacks,
     "note": "2.DAT 0x1DE4CE, record da 32 byte. Carl_Vercetti."},
]

# =============================================================================
# NUCLEO (lettura / scrittura, nessuna dipendenza dalla GUI)
# =============================================================================

TYPE_SIZE = {"u8": 1, "u16": 2, "i16": 2, "u32": 4, "bits32": 4, "f32": 4}
TYPE_FMT = {"u8": "<B", "u16": "<H", "i16": "<h", "u32": "<I", "bits32": "<I", "f32": "<f"}


def fmt_value(fld, v):
    """Valore -> testo mostrato. Interi in esadecimale (come nell'hex editor)."""
    t = fld["type"]
    if t == "f32":
        s = ("%.6f" % v).rstrip("0").rstrip(".")
        return s if s not in ("", "-0") else "0"
    if t == "bits32":
        return "%08X" % v
    if fld.get("dec"):
        return str(v)
    width = TYPE_SIZE[t] * 2
    s = ("%0*X" % (width, v & ((1 << (8 * TYPE_SIZE[t])) - 1)))
    if fld["enum"] is not None and v in fld["enum"]:
        s += " - " + fld["enum"][v]
    return s


def parse_value(fld, text):
    """Testo -> valore. Accetta '03', '03 - medio', '0x03'; float con . o ,"""
    t = fld["type"]
    text = text.strip()
    if t == "f32":
        v = float(text.replace(",", "."))
        struct.pack("<f", v)
        return v
    if not text:
        raise ValueError("%s: valore vuoto" % fld["name"])
    tok = text.split()[0]
    if fld.get("dec"):
        v = int(tok, 0)
    else:
        if tok.lower().startswith("0x"):
            tok = tok[2:]
        v = int(tok, 16)
    if t == "i16":
        lo, hi = -0x8000, 0x7FFF
    else:
        lo, hi = 0, (1 << (8 * TYPE_SIZE[t])) - 1
    if not lo <= v <= hi:
        raise ValueError("%s: valore fuori intervallo (%s)" % (fld["name"], v if fld.get("dec") else "%X" % v))
    return v


def _truthy(t):
    return t.strip().lower() in ("1", "si", "sì", "s", "x", "yes", "y", "true", "vero", "\u2714", "\u2713")


class NameBook:
    """Nomi NPC e promemoria "da sostituire", letti/scritti nel CSV
    NBD INDEX; DECIMAL; IN GAME; NAME; DA SOSTITUIRE. I dati stanno in NPC_NAMES / NPC_REPLACE."""

    HEADER = ["NBD INDEX", "DECIMAL", "IN GAME", "NAME", "DA SOSTITUIRE", "HD", "HD MODDATO"]
    SETS = (NPC_REPLACE, NPC_HD, NPC_HDMOD)

    def __init__(self):
        self.path = None
        self.delim = ";"
        self.enc = "utf-8-sig"
        self._saved = ({}, set(), set(), set())

    # -- lettura ---------------------------------------------------------------
    def load(self, path):
        raw = open(path, "rb").read()
        text, enc = None, "utf-8-sig"
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        sample = text[:4096]
        try:
            delim = csv.Sniffer().sniff(sample, delimiters=";,\t").delimiter
        except csv.Error:
            delim = ";" if sample.count(";") >= sample.count(",") else ","
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
        # colonne: per nome se c'è l'intestazione, altrimenti per posizione
        col = {"nbd": 0, "dec": 1, "game": 2, "name": 3, "repl": 4, "hd": 5, "hdmod": 6}
        start = 0
        head = [c.strip().upper() for c in rows[0]] if rows else []
        if any("NBD" in h or "NAME" in h for h in head):
            start = 1
            col["repl"] = col["hd"] = col["hdmod"] = None
            for k, h in enumerate(head):
                if "HD" in h and "MOD" in h:
                    col["hdmod"] = k
                elif h == "HD" or h.startswith("HD "):
                    col["hd"] = k
                elif "NBD" in h:
                    col["nbd"] = k
                elif "SOSTIT" in h or "REPLACE" in h:
                    col["repl"] = k
                elif "DEC" in h:
                    col["dec"] = k
                elif "GAME" in h:
                    col["game"] = k
                elif "NAME" in h or "NOME" in h:
                    col["name"] = k

        def cell(r, k):
            c = col[k]
            return r[c].strip() if c is not None and c < len(r) else ""

        names, repl, hd, hdmod = {}, set(), set(), set()
        for r in rows[start:]:
            name = cell(r, "name")
            rep = _truthy(cell(r, "repl"))
            fhd = _truthy(cell(r, "hd"))
            fmod = _truthy(cell(r, "hdmod"))
            if not (name or rep or fhd or fmod):
                continue
            idx = None
            try:
                idx = int(float(cell(r, "nbd").replace(",", ".")))
            except ValueError:
                try:
                    idx = int(float(cell(r, "dec").replace(",", "."))) - 1
                except ValueError:
                    try:
                        g = cell(r, "game")
                        idx = int(g[2:] if g.lower().startswith("0x") else g, 16) - 1
                    except ValueError:
                        idx = None
            if idx is None or idx < 0:
                continue
            if name:
                names[idx] = name
            if rep:
                repl.add(idx)
            if fhd or fmod:
                hd.add(idx)
            if fmod:
                hdmod.add(idx)
        NPC_NAMES.clear()
        NPC_NAMES.update(names)
        for dst, src in zip(self.SETS, (repl, hd, hdmod)):
            dst.clear()
            dst.update(src)
        self.path, self.delim, self.enc = path, delim, enc
        self.mark_saved()
        return len(names), len(repl), len(hd), len(hdmod)

    # -- stato -------------------------------------------------------------------
    def mark_saved(self):
        self._saved = (dict(NPC_NAMES),) + tuple(set(x) for x in self.SETS)

    def dirty(self):
        return NPC_NAMES != self._saved[0] or any(x != y for x, y in zip(self.SETS, self._saved[1:]))

    def row_dirty(self, i):
        return NPC_NAMES.get(i) != self._saved[0].get(i) or any(
            (i in x) != (i in y) for x, y in zip(self.SETS, self._saved[1:]))

    def flags(self, i):
        return tuple(i in x for x in self.SETS)

    def set_row(self, i, name, replace, hd=False, hdmod=False):
        name = name.strip()
        if not name:
            NPC_NAMES.pop(i, None)
        elif i in NPC_NAMES or name != MODEL_NAMES.get(i, ""):
            NPC_NAMES[i] = name
        hd = hd or hdmod
        for st, on in zip(self.SETS, (replace, hd, hdmod)):
            if on:
                st.add(i)
            else:
                st.discard(i)

    def revert_row(self, i):
        if i in self._saved[0]:
            NPC_NAMES[i] = self._saved[0][i]
        else:
            NPC_NAMES.pop(i, None)
        for st, sv in zip(self.SETS, self._saved[1:]):
            if i in sv:
                st.add(i)
            else:
                st.discard(i)

    # -- scrittura ---------------------------------------------------------------
    def save(self, path=None):
        path = path or self.path
        if not path:
            raise ValueError("Nessun file CSV indicato")
        if os.path.exists(path) and not os.path.exists(path + ".bak"):
            shutil.copy2(path, path + ".bak")
        enc = self.enc if self.enc in ("cp1252", "latin-1") else "utf-8-sig"
        idxs = sorted(set(range(N_NLOOK)) | set(MODEL_NAMES) | set(NPC_NAMES) | NPC_REPLACE | NPC_HD | NPC_HDMOD)
        with open(path, "w", newline="", encoding=enc, errors="replace") as fh:
            w = csv.writer(fh, delimiter=self.delim)
            w.writerow(self.HEADER)
            for i in idxs:
                w.writerow([i, i + 1, "%02X" % (i + 1), npc_name(i)] + ["1" if i in st else "" for st in self.SETS])
        self.path = path
        self.mark_saved()
        return len(idxs)


def load_names_csv(path):
    """Compatibilità: carica il CSV in BOOK e ritorna {indice: nome}."""
    BOOK.load(path)
    return dict(NPC_NAMES)


BOOK = NameBook()


class GameData:
    """Contiene i file del gioco in memoria e le copie originali per il confronto."""

    def __init__(self):
        self.paths = {}
        self.data = {}
        self.orig = {}
        self.warnings = []

    @staticmethod
    def find_files(folder, max_depth=3):
        found = {}
        wanted = {n.upper(): n for n in GAME_FILES}
        base_depth = folder.rstrip(os.sep).count(os.sep)
        for root, dirs, files in os.walk(folder):
            if root.count(os.sep) - base_depth >= max_depth:
                dirs[:] = []
            for f in files:
                key = wanted.get(f.upper())
                if key and key not in found:
                    found[key] = os.path.join(root, f)
        return found

    def load(self, paths):
        self.warnings = []
        for name, p in paths.items():
            with open(p, "rb") as fh:
                b = fh.read()
            exp = GAME_FILES.get(name)
            if exp and len(b) != exp:
                self.warnings.append("%s: dimensione %d, attesa %d (versione diversa?)" % (name, len(b), exp))
            self.paths[name] = p
            self.data[name] = bytearray(b)
            self.orig[name] = bytes(b)

    def has(self, name):
        return name in self.data

    # -- celle (file, offset) -------------------------------------------------
    def get(self, cell, fld, original=False):
        f, o = cell
        src = self.orig if original else self.data
        return struct.unpack_from(TYPE_FMT[fld["type"]], src[f], o)[0]

    def set(self, cell, fld, value):
        f, o = cell
        struct.pack_into(TYPE_FMT[fld["type"]], self.data[f], o, value)

    def cell_modified(self, cell, fld):
        f, o = cell
        n = TYPE_SIZE[fld["type"]]
        return self.data[f][o:o + n] != self.orig[f][o:o + n]

    def row_modified(self, view, row):
        if row["raw"]:
            f, o, n = row["raw"]
            if self.data[f][o:o + n] != self.orig[f][o:o + n]:
                return True
        return any(self.cell_modified(row["cells"][c["name"]], c)
                   for c in view["cols"] if c["name"] in row["cells"])

    def revert_row(self, view, row):
        if row["raw"]:
            f, o, n = row["raw"]
            self.data[f][o:o + n] = self.orig[f][o:o + n]
        for c in view["cols"]:
            if c["name"] in row["cells"]:
                f, o = row["cells"][c["name"]]
                n = TYPE_SIZE[c["type"]]
                self.data[f][o:o + n] = self.orig[f][o:o + n]

    def set_raw(self, row, raw):
        f, o, n = row["raw"]
        if len(raw) != n:
            raise ValueError("Servono esattamente %d byte (ne hai scritti %d)" % (n, len(raw)))
        self.data[f][o:o + n] = raw

    def row_values(self, view, row):
        return [fmt_value(c, self.get(row["cells"][c["name"]], c)) if c["name"] in row["cells"] else "—"
                for c in view["cols"]]

    def dirty_files(self):
        return [n for n in self.data if bytes(self.data[n]) != self.orig[n]]

    # -- salvataggio ----------------------------------------------------------
    def save(self):
        saved = []
        for name in self.dirty_files():
            p = self.paths[name]
            bak = p + ".bak"
            if not os.path.exists(bak):
                shutil.copy2(p, bak)
            with open(p, "wb") as fh:
                fh.write(self.data[name])
            self.orig[name] = bytes(self.data[name])
            saved.append(name)
        return saved

    # -- CSV ------------------------------------------------------------------
    def export_csv(self, view, path):
        rows = view["build"](self)
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["#"] + view["info_cols"] + ["nome"] + [c["name"] for c in view["cols"]])
            for r in rows:
                w.writerow([r["idx"]] + r["info"] + [r["label"]] + self.row_values(view, r))

    def import_csv(self, view, path):
        """Applica le colonne con nome campo, abbinando le righe per '#'. Ritorna il n. di righe cambiate."""
        rows = {r["idx"]: r for r in view["build"](self)}
        with open(path, newline="", encoding="utf-8-sig") as fh:
            data = list(csv.reader(fh, delimiter=";"))
        head = data[0]
        colpos = {c["name"]: head.index(c["name"]) for c in view["cols"] if c["name"] in head}
        changed = 0
        for line in data[1:]:
            if not line or not line[0].strip().isdigit():
                continue
            row = rows.get(int(line[0]))
            if row is None:
                continue
            hit = False
            for c in view["cols"]:
                p = colpos.get(c["name"])
                if p is None or p >= len(line) or c["name"] not in row["cells"]:
                    continue
                txt = line[p]
                cell = row["cells"][c["name"]]
                if txt.strip() in ("", "—") or txt == fmt_value(c, self.get(cell, c)):
                    continue
                self.set(cell, c, parse_value(c, txt))
                hit = True
            changed += hit
        return changed


# =============================================================================
# CONSOLE
# =============================================================================

def dump(folder, only=None):
    gd = GameData()
    found = gd.find_files(folder)
    if not found:
        print("Nessun file trovato in", folder)
        return
    gd.load(found)
    for w in gd.warnings:
        print("ATTENZIONE:", w)
    for view in VIEWS:
        if only and view["key"] != only:
            continue
        rows = view["build"](gd)
        print("\n## %s  (%d righe)" % (view["title"], len(rows)))
        for r in rows:
            vals = " | ".join("%s=%s" % (c["name"], v) for c, v in zip(view["cols"], gd.row_values(view, r)))
            print("%3d %s %-22s %s" % (r["idx"], " ".join(r["info"]), r["label"][:22], vals))


# =============================================================================
# INTERFACCIA GRAFICA
# =============================================================================

def run_gui():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reob_gameplay_editor.json")

    def load_cfg():
        try:
            with open(cfg_path, encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return {}

    def save_cfg(c):
        try:
            with open(cfg_path, "w", encoding="utf-8") as fh:
                json.dump(c, fh, indent=1)
        except Exception:
            pass

    gd = GameData()
    root = tk.Tk()
    root.title("REOB Gameplay Editor - File 2 JP")
    root.geometry("1400x800")

    top = ttk.Frame(root, padding=6)
    top.pack(fill="x")
    status = tk.StringVar(value="Scegli la cartella del gioco estratto (quella che contiene BIN\\0.DAT, BIN\\2.DAT e SLPM_656.92).")

    nb = ttk.Notebook(root)
    nb.pack(fill="both", expand=True, padx=6, pady=(0, 6))
    ttk.Label(root, textvariable=status, anchor="w", relief="sunken", padding=3).pack(fill="x", side="bottom")

    tabs = []

    class ViewTab:
        def __init__(self, view):
            self.view = view
            self.rows = []
            self.byidx = {}
            self.cur = None
            self.frame = ttk.Frame(nb)
            nb.add(self.frame, text=view["title"])

            # destra: pannello di modifica (scorrevole, i campi NPC sono tanti)
            rwrap = ttk.LabelFrame(self.frame, text="Modifica", padding=4)
            rwrap.pack(side="right", fill="y", padx=(6, 0))
            canvas = tk.Canvas(rwrap, width=540, highlightthickness=0)
            vs = ttk.Scrollbar(rwrap, orient="vertical", command=canvas.yview)
            right = ttk.Frame(canvas)
            right.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
            canvas.create_window((0, 0), window=right, anchor="nw")
            canvas.configure(yscrollcommand=vs.set)
            canvas.pack(side="left", fill="y", expand=True)
            vs.pack(side="right", fill="y")

            self.title_var = tk.StringVar(value="(seleziona una riga)")
            ttk.Label(right, textvariable=self.title_var, font=("TkDefaultFont", 10, "bold")).grid(
                row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
            self.is_npc = view["key"] == "npc"
            r0 = 1
            if self.is_npc:
                ttk.Label(right, text="Nome").grid(row=1, column=0, sticky="w", pady=1)
                self.name_var = tk.StringVar()
                ttk.Entry(right, textvariable=self.name_var, width=26).grid(row=1, column=1, sticky="w", pady=1)
                ttk.Label(right, text="solo CSV nomi", foreground="#777", font=("TkDefaultFont", 8)).grid(
                    row=1, column=2, sticky="w", padx=4)
                self.repl_var = tk.BooleanVar()
                self.hd_var = tk.BooleanVar()
                self.hdmod_var = tk.BooleanVar()
                fl = ttk.Frame(right)
                fl.grid(row=2, column=0, columnspan=3, sticky="w", pady=(1, 6))
                ttk.Checkbutton(fl, text="Da sostituire (promemoria modello)", variable=self.repl_var).pack(side="left")
                ttk.Checkbutton(fl, text="Ha modello HD (HNxx)", variable=self.hd_var,
                                command=lambda: self.hd_var.get() or self.hdmod_var.set(False)).pack(side="left", padx=8)
                ttk.Checkbutton(fl, text="HD moddato", variable=self.hdmod_var,
                                command=lambda: self.hdmod_var.get() and self.hd_var.set(True)).pack(side="left")
                r0 = 3
            self.widgets = []
            for r, c in enumerate(view["cols"], start=r0):
                ttk.Label(right, text=c["name"]).grid(row=r, column=0, sticky="w", pady=1)
                var = tk.StringVar()
                if c["enum"] is not None:
                    w = TYPE_SIZE[c["type"]] * 2
                    vals = ["%0*X - %s" % (w, k, v) for k, v in sorted(c["enum"].items())]
                    wd = ttk.Combobox(right, textvariable=var, values=vals, width=24)
                else:
                    wd = ttk.Entry(right, textvariable=var, width=26)
                wd.grid(row=r, column=1, sticky="w", pady=1)
                addr = tk.StringVar()
                ttk.Label(right, textvariable=addr, foreground="#777", font=("TkDefaultFont", 8)).grid(
                    row=r, column=2, sticky="w", padx=4)
                self.widgets.append((c, var, wd, addr))
            r = len(view["cols"]) + r0
            self.raw = None
            if view["key"] == "attacks":
                ttk.Label(right, text="Hex grezzo").grid(row=r, column=0, sticky="nw", pady=(8, 0))
                self.raw = tk.Text(right, width=33, height=4, font=("Courier", 9), wrap="word")
                self.raw.grid(row=r, column=1, columnspan=2, sticky="w", pady=(8, 0))
                r += 1
            self.orig_var = tk.StringVar()
            ttk.Label(right, textvariable=self.orig_var, foreground="#777", wraplength=440,
                      justify="left", font=("TkDefaultFont", 8)).grid(row=r, column=0, columnspan=3, sticky="w", pady=4)
            bb = ttk.Frame(right)
            bb.grid(row=r + 1, column=0, columnspan=3, sticky="w", pady=6)
            ttk.Button(bb, text="Applica", command=self.apply).pack(side="left")
            ttk.Button(bb, text="Ripristina originale", command=self.revert).pack(side="left", padx=6)
            self.shown = {}
            self.raw_shown = ""

            # sinistra: filtro + lista
            left = ttk.Frame(self.frame)
            fbar = ttk.Frame(left)
            fbar.pack(fill="x", pady=3)
            ttk.Label(fbar, text="Cerca:").pack(side="left")
            self.flt = tk.StringVar()
            self.flt.trace_add("write", lambda *a: self.refresh())
            ttk.Entry(fbar, textvariable=self.flt, width=24).pack(side="left", padx=4)
            self.only_mod = tk.BooleanVar()
            ttk.Checkbutton(fbar, text="solo modificati", variable=self.only_mod,
                            command=self.refresh).pack(side="left", padx=6)
            self.only_repl = tk.BooleanVar()
            self.only_hd = tk.BooleanVar()
            self.only_hdmod = tk.BooleanVar()
            if view["key"] == "npc":
                fbar2 = ttk.Frame(left)
                fbar2.pack(fill="x", pady=(0, 3))
                ttk.Label(fbar2, text="Promemoria:").pack(side="left")
                for txt, var in (("solo da sostituire", self.only_repl), ("solo HD", self.only_hd),
                                 ("solo HD moddati", self.only_hdmod)):
                    ttk.Checkbutton(fbar2, text=txt, variable=var, command=self.refresh).pack(side="left", padx=4)
                ttk.Button(fbar2, text="Rileva HD da cartella...", command=self.detect_hd).pack(side="right", padx=2)
            ttk.Button(fbar, text="Esporta CSV", command=self.export).pack(side="right", padx=2)
            ttk.Button(fbar, text="Importa CSV", command=self.import_).pack(side="right", padx=2)
            ttk.Label(left, text=view["note"], foreground="#555", wraplength=760, justify="left").pack(fill="x")

            cols = ["#"] + view["info_cols"] + ["nome"] + [c["name"] for c in view["cols"]]
            tf = ttk.Frame(left)
            tf.pack(fill="both", expand=True)
            self.tree = ttk.Treeview(tf, columns=cols, show="headings", selectmode="browse")
            for c in cols:
                self.tree.heading(c, text=c)
                w = 40 if c == "#" else 70 if c in view["info_cols"] else 160 if c == "nome" else 100
                fld = next((f for f in view["cols"] if f["name"] == c), None)
                if fld is not None and fld["enum"] is not None:
                    w = 140
                self.tree.column(c, width=w, stretch=False, anchor="w")
            ys = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
            xs = ttk.Scrollbar(tf, orient="horizontal", command=self.tree.xview)
            self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
            self.tree.grid(row=0, column=0, sticky="nsew")
            ys.grid(row=0, column=1, sticky="ns")
            xs.grid(row=1, column=0, sticky="ew")
            tf.rowconfigure(0, weight=1)
            tf.columnconfigure(0, weight=1)
            self.tree.tag_configure("mod", background="#fff2a8")
            self.tree.bind("<<TreeviewSelect>>", lambda e: self.select())
            left.pack(side="left", fill="both", expand=True)

        def refresh(self):
            self.tree.delete(*self.tree.get_children())
            self.rows = self.view["build"](gd) if gd.data else []
            self.byidx = {r["idx"]: r for r in self.rows}
            q = self.flt.get().strip().lower()
            for r in self.rows:
                vals = [r["idx"]] + r["info"] + [r["label"]] + gd.row_values(self.view, r)
                if q and q not in " ".join(str(x) for x in vals).lower():
                    continue
                mod = gd.row_modified(self.view, r) or (self.is_npc and BOOK.row_dirty(r["idx"]))
                if self.only_mod.get() and not mod:
                    continue
                if self.only_repl.get() and r["idx"] not in NPC_REPLACE:
                    continue
                if self.only_hd.get() and r["idx"] not in NPC_HD:
                    continue
                if self.only_hdmod.get() and r["idx"] not in NPC_HDMOD:
                    continue
                self.tree.insert("", "end", iid=str(r["idx"]), values=vals, tags=("mod",) if mod else ())
            if self.cur is not None and self.tree.exists(str(self.cur)):
                self.tree.selection_set(str(self.cur))
                self.tree.see(str(self.cur))

        def select(self):
            sel = self.tree.selection()
            if sel:
                self.cur = int(sel[0])
                self.load_editor()

        def load_editor(self):
            row = self.byidx.get(self.cur)
            if row is None:
                return
            self.title_var.set("#%d  %s" % (row["idx"], row["label"]))
            self.shown = {}
            origs = []
            if self.is_npc:
                i = row["idx"]
                self.name_var.set(npc_name(i))
                fl = BOOK.flags(i)
                for var, v in zip((self.repl_var, self.hd_var, self.hdmod_var), fl):
                    var.set(v)
                self.name_shown = (npc_name(i),) + fl
                if BOOK.row_dirty(i):
                    tags = [t for t, sv in zip(("da sostituire", "HD", "HD moddato"), BOOK._saved[1:]) if i in sv]
                    origs.append("Nel CSV salvato: nome = %s%s" % (BOOK._saved[0].get(i) or MODEL_NAMES.get(i, "") or "(vuoto)",
                                 ("  [" + ", ".join(tags) + "]") if tags else ""))
            for c, var, wd, addr in self.widgets:
                cell = row["cells"].get(c["name"])
                if cell is None:
                    var.set("—")
                    wd.state(["disabled"])
                    addr.set("")
                else:
                    wd.state(["!disabled"])
                    var.set(fmt_value(c, gd.get(cell, c)))
                    addr.set("%s %06X" % (cell[0].replace("SLPM_656.92", "SLPM"), cell[1]))
                    if gd.cell_modified(cell, c):
                        origs.append("%s = %s" % (c["name"], fmt_value(c, gd.get(cell, c, original=True))))
                self.shown[c["name"]] = var.get()
            if self.raw is not None and row["raw"]:
                f, o, n = row["raw"]
                self.raw.delete("1.0", "end")
                self.raw_shown = bytes(gd.data[f][o:o + n]).hex(" ").upper()
                self.raw.insert("1.0", self.raw_shown)
                origs.append("hex originale: " + bytes(gd.orig[f][o:o + n]).hex(" ").upper())
            self.orig_var.set("Valori originali dei campi modificati:\n" + "\n".join(origs) if origs else "")

        def apply(self):
            row = self.byidx.get(self.cur)
            if row is None:
                return
            if self.is_npc:
                now = (self.name_var.get().strip(), self.repl_var.get(), self.hd_var.get(), self.hdmod_var.get())
                if now != self.name_shown:
                    BOOK.set_row(row["idx"], *now)
            try:
                if self.raw is not None and row["raw"]:
                    raw_txt = " ".join(self.raw.get("1.0", "end").split()).upper()
                    if raw_txt != self.raw_shown:
                        gd.set_raw(row, bytes.fromhex(raw_txt))
                        after_change()
                        return
                for c, var, wd, addr in self.widgets:
                    cell = row["cells"].get(c["name"])
                    if cell is None or var.get() == self.shown[c["name"]]:
                        continue   # non toccato: non riscrivere (evita arrotondamenti dei float)
                    gd.set(cell, c, parse_value(c, var.get()))
            except Exception as e:
                messagebox.showerror("Valore non valido", str(e))
                return
            after_change()

        def revert(self):
            row = self.byidx.get(self.cur)
            if row is not None:
                gd.revert_row(self.view, row)
                if self.is_npc:
                    BOOK.revert_row(row["idx"])
                after_change()

        def detect_hd(self):
            d = filedialog.askdirectory(title="Cartella con i modelli HNxx.NBD")
            if not d:
                return
            import re
            found = set()
            for root_, dirs, files in os.walk(d):
                for f in files:
                    m = re.match(r"^HN(\d+)\.NBD$", f, re.I)
                    if m:
                        found.add(int(m.group(1)))
            new = found - NPC_HD
            NPC_HD.update(found)
            after_change()
            status.set("Rilevati %d modelli HN in %s (%d nuovi spuntati come HD, non ancora salvati nel CSV)"
                       % (len(found), d, len(new)))

        def export(self):
            if not gd.data:
                return
            p = filedialog.asksaveasfilename(defaultextension=".csv", initialfile=self.view["key"] + ".csv",
                                             filetypes=[("CSV", "*.csv")])
            if p:
                gd.export_csv(self.view, p)
                status.set("Esportato " + p)

        def import_(self):
            if not gd.data:
                return
            p = filedialog.askopenfilename(filetypes=[("CSV", "*.csv")])
            if not p:
                return
            try:
                n = gd.import_csv(self.view, p)
            except Exception as e:
                messagebox.showerror("Import CSV", str(e))
                return
            after_change()
            status.set("Importate %d righe modificate da %s (non ancora salvate)" % (n, p))

    def after_change():
        for t in tabs:
            t.refresh()
        cur = tabs[nb.index(nb.select())]
        if cur.cur is not None:
            cur.load_editor()
        d = gd.dirty_files() + (["nomi CSV"] if BOOK.dirty() else [])
        root.title("REOB Gameplay Editor - File 2 JP" + ("  * modificato: " + ", ".join(d) if d else ""))

    def open_folder(folder=None):
        cfg = load_cfg()
        if folder is None:
            folder = filedialog.askdirectory(initialdir=cfg.get("folder") or None,
                                             title="Cartella del gioco estratto")
        if not folder:
            return
        found = GameData.find_files(folder)
        for name in GAME_FILES:
            if name not in found:
                if messagebox.askyesno("File mancante", "%s non trovato nella cartella.\nVuoi indicarlo a mano?" % name):
                    p = filedialog.askopenfilename(title="Seleziona " + name)
                    if p:
                        found[name] = p
        if not found:
            return
        gd.__init__()
        gd.load(found)
        cfg["folder"] = folder
        save_cfg(cfg)
        for t in tabs:
            t.cur = None
        after_change()
        msg = "Caricati: " + ", ".join(found)
        if gd.warnings:
            messagebox.showwarning("Attenzione", "\n".join(gd.warnings))
            msg += "   |   " + " ; ".join(gd.warnings)
        status.set(msg)

    def open_names(path=None):
        cfg = load_cfg()
        if path is None:
            path = filedialog.askopenfilename(title="CSV nomi NPC (NBD INDEX; DECIMAL; IN GAME; NAME)",
                                              filetypes=[("CSV", "*.csv"), ("Tutti", "*.*")])
        if not path:
            return
        if BOOK.dirty() and not messagebox.askyesno("Nomi NPC", "Ci sono nomi non salvati: caricando un altro CSV si perdono. Continuare?"):
            return
        try:
            n, nr, nh, nm = BOOK.load(path)
        except Exception as e:
            messagebox.showerror("Nomi NPC", str(e))
            return
        cfg["names"] = path
        save_cfg(cfg)
        after_change()
        status.set("Nomi NPC: %d nomi, %d da sostituire, %d HD, %d HD moddati, da %s" % (n, nr, nh, nm, path))

    def save_names(ask=True):
        """Salva il CSV dei nomi. Ritorna True se salvato (o niente da salvare)."""
        path = BOOK.path
        if not path:
            path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="nomi_npc.csv",
                                                title="Salva nomi NPC (CSV)", filetypes=[("CSV", "*.csv")])
            if not path:
                return False
        try:
            n = BOOK.save(path)
        except Exception as e:
            messagebox.showerror("Nomi NPC", str(e))
            return False
        cfg = load_cfg()
        cfg["names"] = path
        save_cfg(cfg)
        after_change()
        status.set("Nomi NPC salvati: %d righe in %s" % (n, path))
        return True

    def save():
        d = gd.dirty_files()
        if not d:
            if BOOK.dirty():
                save_names()
            else:
                status.set("Nessuna modifica da salvare.")
            return
        if not messagebox.askyesno("Salva", "Scrivo le modifiche su:\n" + "\n".join(gd.paths[n] for n in d)
                                   + "\n\n(alla prima scrittura viene creata una copia .bak)"):
            return
        try:
            saved = gd.save()
        except Exception as e:
            messagebox.showerror("Errore di salvataggio", str(e))
            return
        after_change()
        msg = "Salvati: " + ", ".join(saved)
        if BOOK.dirty() and save_names():
            msg += " + nomi CSV"
        status.set(msg)

    def on_close():
        if (gd.dirty_files() or BOOK.dirty()) and not messagebox.askyesno(
                "Esci", "Ci sono modifiche non salvate (file di gioco o nomi CSV). Uscire comunque?"):
            return
        root.destroy()

    ttk.Button(top, text="Apri cartella gioco...", command=open_folder).pack(side="left")
    ttk.Button(top, text="Carica nomi NPC (CSV)...", command=open_names).pack(side="left", padx=6)
    ttk.Button(top, text="Salva nomi CSV", command=save_names).pack(side="left", padx=6)
    ttk.Button(top, text="Salva", command=save).pack(side="left", padx=6)
    ttk.Label(top, text="Righe gialle = modificate. Interi in esadecimale (energia in decimale). '—' = campo non presente per quella riga.",
              foreground="#555").pack(side="left", padx=12)

    for view in VIEWS:
        tabs.append(ViewTab(view))
    root.protocol("WM_DELETE_WINDOW", on_close)
    root.bind("<Control-s>", lambda e: save())

    cfg = load_cfg()
    if cfg.get("names") and os.path.isfile(cfg["names"]):
        try:
            BOOK.load(cfg["names"])
        except Exception:
            pass
    if cfg.get("folder") and os.path.isdir(cfg["folder"]):
        root.after(100, lambda: open_folder(cfg["folder"]))
    root.mainloop()


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--names" in args:
        BOOK.load(args[args.index("--names") + 1])
    if len(args) >= 2 and args[0] == "--dump":
        only = args[args.index("--table") + 1] if "--table" in args else None
        dump(args[1], only)
    else:
        run_gui()
