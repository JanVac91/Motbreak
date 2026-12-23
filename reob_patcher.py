#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
REOB patcher - Resident Evil Outbreak File 2 (JP), file 2.DAT (game.bin) e 1.DAT (demo.bin, menu)
Applica (o toglie) patch scelte a un 2.DAT o a un 1.DAT (il file si riconosce dal nome del modulo). Non modifica mai l'originale: salva un nuovo file.

  python reob_patcher.py            -> finestra
  python reob_patcher.py --cli 2.DAT out.DAT grab_sounds pl_anim no_virus ...   (senza finestra)
  python reob_patcher.py --list     -> elenco gruppi
  python reob_patcher.py --cli --suoni 2.DAT suoni.txt out.DAT   -> scrive la tabella eventi (gruppo pl_anim gia' applicato)

Gruppi 2.DAT: grab_sounds, pl_anim, pl_hurt, pl_morso, no_virus, gamma_attacchi, licker_presa, zombie_vomito, pl_banco, fermo_l3.
Gruppi 1.DAT: menu_banco.

Indirizzi = RAM PS2; offset nel file (2.DAT e 1.DAT) = indirizzo - 0x543000.
Ogni patch controlla i byte originali: se non coincidono (altra versione del gioco, o gia' toccata
da altro) il gruppo e' segnato "in conflitto" e non viene scritto.

Codici dei tasti (mappa predefinita, SLPM 0x217620; parole 0x3135F0/F8, 0x3136E0 ecc.):
Su 0x1, Giu 0x2, Sinistra 0x4, Destra 0x8, X 0x10, Cerchio 0x20, R2 0x40, L2 0x80, Quadrato 0x100,
Triangolo 0x200, R1 0x400, L1 0x800, L3 0x1000, R3 0x2000, Select 0x4000, Start 0x8000.
"""
import sys, struct, os

BASE = 0x543000

# ---------------------------------------------------------------- assemblatore minimo MIPS
H   = 0x56ACB0   # voce giocatore da evento animazione
RET = 0x5769A0
def j(t):   return 0x08000000 | ((t >> 2) & 0x3FFFFFF)
def jal(t): return 0x0C000000 | ((t >> 2) & 0x3FFFFFF)
def b_to(src, dst): return 0x10000000 | (((dst - (src + 4)) >> 2) & 0xFFFF)
def bne(src, dst, rs, rt): return 0x14000000 | (rs << 21) | (rt << 16) | (((dst - (src + 4)) >> 2) & 0xFFFF)
NOP = 0
MOVS_F12_F20 = 0x4600A306
def addiu(rt, rs, imm): return 0x24000000 | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
def daddu(rd, rs, rt): return (rs << 21) | (rt << 16) | (rd << 11) | 0x2D
LD_RA_SP = 0xDFBF0000
def lhu(rt, rs, imm): return 0x94000000 | (rs << 21) | (rt << 16) | imm
A0, A1, A2, A3, V0, V1, T1, S0, ZERO = 4, 5, 6, 7, 2, 3, 9, 16, 0

# zona A (0x715B10, dopo l'ultima funzione) e zona B (0x543028, padding dell'header)
SVG_Z = 0x715B10; SV_A = 0x715B30; SV_B = 0x715B38; WA = 0x715B40; C17 = 0x715B50
W1D = 0x543028; SV_1D = 0x543038; C14 = 0x543058

def words(ws): return b"".join(struct.pack("<I", w & 0xFFFFFFFF) for w in ws)

def code_blocks():
    out = {}
    out[SVG_Z] = [daddu(A0, T1, ZERO), MOVS_F12_F20, daddu(A1, S0, ZERO), addiu(A2, ZERO, 2), jal(H), addiu(A3, ZERO, 1), j(RET), NOP]
    out[SV_A]  = [j(SVG_Z), addiu(T1, ZERO, 0x1A)]
    out[SV_B]  = [j(SVG_Z), addiu(T1, ZERO, 0x26)]
    out[WA]    = [jal(0x56B150), NOP, j(SV_A), NOP]
    c = C17
    out[C17]   = [addiu(V1, ZERO, 0x17), bne(c+4, c+40, A1, V1), lhu(A2, A0, 0x212),
                  addiu(V0, ZERO, 0x36), bne(c+16, c+40, A2, V0), daddu(A1, A0, ZERO),
                  addiu(A0, ZERO, 1), daddu(A2, ZERO, ZERO), jal(H), addiu(A3, ZERO, 0x18),
                  j(0x56AB5C), LD_RA_SP]
    out[W1D]   = [jal(0x56B560), NOP, j(SV_1D), NOP]
    out[SV_1D] = [addiu(A0, ZERO, 0x18), MOVS_F12_F20, daddu(A1, S0, ZERO), daddu(A2, ZERO, ZERO), jal(H), addiu(A3, ZERO, 5), j(0x57759C), NOP]
    c = C14
    out[C14]   = [addiu(V1, ZERO, 0x33), bne(c+4, c+24, A0, V1), daddu(A2, ZERO, ZERO),
                  addiu(A0, ZERO, 70), jal(H), addiu(A3, ZERO, 0x18),
                  j(0x576FB4), LD_RA_SP]
    return out

# ---------------------------------------------------------------- gruppi
# patch = (indirizzo, byte nuovi, byte originali attesi[, alternative riconosciute come originale])
# I gruppi vengono registrati in GROUPS (nell'ordine in cui compaiono nella finestra) dopo la sezione del morso.
GROUPS = []   # (id, titolo, descrizione, [patch])

def _code(caves, sites):
    blk = code_blocks(); p = []
    for a in caves:
        w = blk[a]; p.append((a, words(w), b"\0" * (4 * len(w))))
    for a, new, old in sites: p.append((a, words([new]), words([old])))
    return p

# ---- Player Sounds when enemy grabs: zombie (FF 01), pianta (nemico 14), nemico 17, elefante (nemico 1D) ----
_GRAB = _code([SVG_Z, SV_A, SV_B, WA, C14, C17, W1D, SV_1D], [
    # zombie (FF 01): voce di dolore quando lo morde uno zombie
    (0x576884, j(SV_A),  b_to(0x576884, RET)),
    (0x5768A4, j(SV_A),  b_to(0x5768A4, RET)),
    (0x5768C4, j(SV_B),  b_to(0x5768C4, RET)),
    (0x5768E4, j(SV_B),  b_to(0x5768E4, RET)),
    (0x57697C, j(SV_B),  b_to(0x57697C, RET)),
    (0x576998, jal(WA),  jal(0x56B150)),
    # nemico 14 (anim 0x33): lo afferra la pianta
    (0x576F94, j(C14), b_to(0x576F94, 0x576FB4)),
    # nemico 17 (anim 0x36): non verificata in gioco
    (0x56A9F8, j(C17), b_to(0x56A9F8, 0x56AB5C)),
    # nemico 1D (anim 0x33/0x34): lo lancia l'elefante
    (0x577594, jal(W1D), jal(0x56B560)),
])

def le2(v): return struct.pack("<H", v)

# ---------------------------------------------------------------- animazioni dal file del personaggio
ROW0 = 0x733680
def _rowaddr(n): return ROW0 + 8 * n
def _r(flags, q, a, b): return struct.pack("<4H", flags, q, a, b)
def _anchor(base): return _r(0x00F0, 0, 0, base)            # riga di rimando F0: riga = base + personaggio
_EMPTY, _ZERO = _r(0x0020, 0, 0, 0), _r(0, 0, 0, 0)
_C8 = _r(0x0010, 0, 0xC8, 0xC8)
def _action(lst, anchors, base, old_row, target):
    """anchors = [(riga, contenuto originale)]; base = blocco di 8 righe; target = contenuto delle 8 righe."""
    for row, old in anchors: lst.append((_rowaddr(row), _anchor(base), old))
    for c in range(8): lst.append((_rowaddr(base + c), target, old_row))
_PL = []
# Caution (ID dal personaggio)
_action(_PL, [(0x75, _r(0x10, 0, 0x82, 0))], 0x2F6, _EMPTY, _r(0x20, 0, 0x6C, 0x6C))          # idle
for c in range(8):                                                                                # transizioni verso l'idle (solo gambe)
    _PL.append((_rowaddr(0x1E6 + c), _r(0x20, 0, 0, 0x6C), _r(0x20, 0, 0, 0x6B)))
    _PL.append((_rowaddr(0x1EE + c), _r(0x20, 0, 0, 0x6C), _r(0x20, 0, 0, 0x64)))
_action(_PL, [(0x30E, _C8)], 0x2FE, _C8,    _r(0x20, 0, 0x6D, 0x6D))                              # cammina
_action(_PL, [(0x30F, _C8)], 0x306, _C8,    _r(0x20, 0, 0x6E, 0x6E))                              # indietro
_action(_PL, [(0x310, _C8)], 0x2EE, _EMPTY, _r(0x20, 0, 0x6F, 0x6F))                              # corsa
_PL += [(0x732A2A, le2(0x30E), le2(3)), (0x732DEA, le2(0x30E), le2(0xBD)),                       # caselle Caution (tabelle A e B)
        (0x732A32, le2(0x30F), le2(4)), (0x732DF2, le2(0x30F), le2(0xBE)),
        (0x732A3A, le2(0x310), le2(5)), (0x732DFA, le2(0x310), le2(0xBF))]
# Danger
_action(_PL, [(0x7D, _r(0x10, 0, 0x83, 0x83))], 0x1BE, _EMPTY, _r(0x20, 0, 0x70, 0x70))         # idle
_action(_PL, [(0x7F, _r(0x10, 0, 0x89, 0x89))], 0x2DE, _EMPTY, _r(0x20, 0, 0x75, 0x75))         # cammina
_action(_PL, [(0x80, _r(0x10, 2, 0x88, 0x88))], 0xFA2, _ZERO,  _r(0x20, 2, 0x76, 0x76))         # indietro (blocco dopo la tabella)
_action(_PL, [(0x81, _r(0x10, 0, 0x89, 0x89))], 0x2E6, _EMPTY, _r(0x20, 0, 0x77, 0x77))         # corsa
_PL.append((0x732A3C, le2(0x81), le2(0x81), (le2(0x136),)))                                       # casella Danger corsa
# Ground (a terra)
_action(_PL, [(0xB0, _r(0x10, 1, 0x84, 0x84))], 0xFAA, _ZERO, _r(0x20, 1, 0x71, 0x71))          # idle
for _r_ in (0xB2, 0xB4, 0xB5):                                  # Ground avanti e indietro tornano allo stage: ripara la versione precedente
    _PL.append((_rowaddr(_r_), _r(0x10, 1, 0x8E, 0x8E), _r(0x10, 1, 0x8E, 0x8E), (_anchor(0xFB2),)))
_PL.append((_rowaddr(0xB3), _r(0x10, 2, 0x8F, 0x8F), _r(0x10, 2, 0x8F, 0x8F), (_anchor(0xFBA),)))
for _c_ in range(8):
    _PL.append((_rowaddr(0xFB2 + _c_), _ZERO, _ZERO, (_r(0x20, 1, 0x72, 0x72),)))
    _PL.append((_rowaddr(0xFBA + _c_), _ZERO, _ZERO, (_r(0x20, 2, 0x73, 0x73),)))
_HURT = []
_action(_HURT, [(0x1A1, _r(0x10, 0, 0x345, 0))], 0xFC2, _ZERO, _r(0x20, 0, 0x132, 0x132))     # hurt 0x345 -> 0x132 (busto e gambe)
_action(_HURT, [(0x1A9, _r(0x10, 0, 0x347, 0))], 0xFCA, _ZERO, _r(0x20, 0, 0x133, 0x133))     # hurt 0x347 -> 0x133
for _row_, _old_ in ((0x1A4, _r(0x10, 0, 0x346, 0x346)), (0x1AC, _r(0x10, 0, 0x348, 0x348))):  # ripara la versione precedente (0x346/0x348)
    _HURT.append((_rowaddr(_row_), _old_, _old_, (_anchor(0xFC2 if _row_ == 0x1A4 else 0xFCA),)))

# ---- suoni degli ID nuovi e tabella eventi --------------------------------------------------------------
# Il selettore 0x56A7F0 e' agganciato a un blocco di codice (ENG). Il blocco: 1) traduce gli ID del personaggio
# negli ID originali; 2) cerca l'ID nella tabella eventi (scritta da suoni.txt) e fa suonare gli eventi trovati;
# 3) se non ci sono eventi e un ID e' cambiato, chiama il dispatcher 0x56B640; 4) all'uscita rimette gli ID.
def _sltiu(rt, rs, imm): return 0x2C000000 | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
def _lui(rt, imm): return 0x3C000000 | (rt << 16) | imm
def _ori(rt, rs, imm): return 0x34000000 | (rs << 21) | (rt << 16) | imm
def _lbu(rt, rs, imm): return 0x90000000 | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
def _lw(rt, rs, imm): return 0x8C000000 | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
def _sw(rt, rs, imm): return 0xAC000000 | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
def _sh(rt, rs, imm): return 0xA4000000 | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
def _sb(rt, rs, imm): return 0xA0000000 | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
def _lwc1(ft, rs, imm): return 0xC4000000 | (rs << 21) | (ft << 16) | (imm & 0xFFFF)
def _swc1(ft, rs, imm): return 0xE4000000 | (rs << 21) | (ft << 16) | (imm & 0xFFFF)
def _sll(rd, rt, sa): return (rt << 16) | (rd << 11) | (sa << 6)
def _beq(src, dst, rs, rt): return 0x10000000 | (rs << 21) | (rt << 16) | (((dst - (src + 4)) >> 2) & 0xFFFF)
def _bne(src, dst, rs, rt): return 0x14000000 | (rs << 21) | (rt << 16) | (((dst - (src + 4)) >> 2) & 0xFFFF)
JR_RA = 0x03E00008
SD_RA = 0xFFBF0000
AT, SP = 1, 29
F12 = 12
SND_C = 0x739E10        # traduttore: v0 = ID nuovo -> v0 = ID originale (usa v1 e at)
SND_T = SND_C + 0x2C    # tabella ID 0x6C..0x77 -> ID originale (0 = invariato)
SND_R = SND_C + 0x38    # uscita del selettore: rimette gli ID originali
SND_OLDH = 0x739ED0     # (versioni precedenti: ingresso del selettore; ora vuoto)
ENG = 0x72A540          # blocco di codice (area da verificare libera: 0x72A540-0x72AD8F)
BT = 0x72ACE0           # hook del morso (gruppo pl_morso): 0x72ACE0-0x72AD8F
TBL_END = BT            # la tabella eventi finisce dove inizia l'hook del morso
SND_TAB = bytes([0, 0x65, 0x66, 0x67, 0x83, 0x84, 0x8E, 0x8F, 0, 0x89, 0x89, 0x89])
def _asm(base, items):
    """items: parola | ('L', nome) | ('beq'|'bne', rs, rt, nome) | ('j', nome|indirizzo) ; due passate"""
    pos, lab = base, {}
    for it in items:
        if isinstance(it, tuple) and it[0] == 'L': lab[it[1]] = pos
        else: pos += 4
    out, pos = [], base
    for it in items:
        if isinstance(it, tuple) and it[0] == 'L': continue
        if isinstance(it, tuple):
            k = it[0]
            if k in ('beq', 'bne'): w = (_beq if k == 'beq' else _bne)(pos, lab[it[3]], it[1], it[2])
            else: w = j(lab[it[1]] if isinstance(it[1], str) else it[1])
        else: w = it
        out.append(w); pos += 4
    return out, lab
def _off(a, hi=0x73): return (a - (hi << 16)) & 0xFFFF
def _snd_tr():
    c = SND_C; E_ = c + 9 * 4
    return [addiu(V1, V0, -0x6C), _sltiu(AT, V1, 12), _beq(c + 8, E_, AT, ZERO), _lui(AT, 0x74), daddu(AT, AT, V1),
            _lbu(AT, AT, _off(SND_T, 0x74)), _beq(c + 24, E_, AT, ZERO), NOP, daddu(V0, AT, ZERO), JR_RA, NOP]
def _snd_hook():
    S = SND_S; T = SND_TBL
    a1, a2, a3 = 5, 6, 7
    items = [
        addiu(SP, SP, -0x10), SD_RA, _lui(AT, 0x73), _sw(A0, AT, _off(S)), _swc1(F12, AT, _off(S + 12)), _sb(ZERO, AT, _off(S + 16)),
        lhu(V0, A0, 0x1F2), _sh(V0, AT, _off(S + 4)), jal(SND_C), NOP, _sh(V0, A0, 0x1F2),
        lhu(V0, A0, 0x212), _lui(AT, 0x73), _sh(V0, AT, _off(S + 6)), jal(SND_C), NOP, _sh(V0, A0, 0x212),
        _lui(AT, 0x73), lhu(V1, AT, _off(S + 6)), _lui(a1, T >> 16), _ori(a1, a1, T & 0xFFFF),
        ('L', 'LOOP'), lhu(V0, a1, 0), ('beq', V0, ZERO, 'DONE'), NOP, ('bne', V0, V1, 'NEXT'), NOP,
        _lui(AT, 0x73), _lw(V1, AT, _off(S)), _sw(a1, AT, _off(S + 8)), addiu(V0, ZERO, 1), _sb(V0, AT, _off(S + 16)),
        _lbu(V0, a1, 4), _lwc1(F12, AT, _off(S + 12)), lhu(A0, a1, 2), _lbu(a2, a1, 5), _lbu(a3, a1, 6),
        ('beq', V0, ZERO, 'DOSTEP'), daddu(a1, V1, ZERO),
        _lbu(V0, V1, 2), ('bne', V0, ZERO, 'AFTER'), NOP, jal(0x56ACB0), NOP, ('j', 'AFTER'), NOP,
        ('L', 'DOSTEP'), jal(0x56AB70), NOP,
        ('L', 'AFTER'), _lui(AT, 0x73), _lw(a1, AT, _off(S + 8)), lhu(V1, AT, _off(S + 6)),
        ('L', 'NEXT'), addiu(a1, a1, 8), ('j', 'LOOP'), NOP,
        ('L', 'DONE'), _lui(AT, 0x73), _lbu(V0, AT, _off(S + 16)), ('beq', V0, ZERO, 'OLD'), NOP, j(0x56A8F8), NOP,
        ('L', 'OLD'), _lw(A0, AT, _off(S)), _lwc1(F12, AT, _off(S + 12)), lhu(V1, AT, _off(S + 4)), lhu(V0, A0, 0x1F2),
        ('bne', V0, V1, 'CALL'), lhu(V1, AT, _off(S + 6)), lhu(V0, A0, 0x212), ('bne', V0, V1, 'CALL'), NOP,
        j(0x56A7FC), addiu(V1, ZERO, 0xFF),
        ('L', 'CALL'), jal(0x56B640), NOP, j(0x56A8F8), NOP]
    return _asm(ENG, items)[0]
def _snd_rest():
    S = SND_S
    return [_lui(AT, 0x73), _lw(V1, AT, _off(S)), lhu(AT, AT, _off(S + 4)), _sh(AT, V1, 0x1F2),
            _lui(AT, 0x73), lhu(AT, AT, _off(S + 6)), _sh(AT, V1, 0x212), JR_RA, NOP]
SND_S = ENG + 0x1C0; SND_TBL = ENG + 0x1E0          # provvisori: la lunghezza del codice non dipende da questi valori
_n = len(_snd_hook()) * 4
SND_S = ENG + ((_n + 0x1F) & ~0xF)          # scratch (32 byte) subito dopo il codice
SND_TBL = (SND_S + 0x20 + 0xFF) & ~0xFF      # tabella eventi, 8 byte per evento, id 0 = fine
assert SND_TBL + 16 <= TBL_END
SND_MAXEV = (TBL_END - SND_TBL) // 8 - 1
def _old_snd():
    """versione precedente (traduttore nei due dispatcher): riconosciuta come 'originale' e sostituita"""
    SC, SW = 0x739E10, 0x739ED0
    T = SC + 0x44
    def tr(c):
        H_, E_ = c + 10 * 4, c + 15 * 4
        w = [addiu(V1, V0, -0x6C), _sltiu(AT, V1, 12), _beq(c + 8, H_, AT, ZERO), _lui(AT, 0x74), daddu(AT, AT, V1),
             _lbu(AT, AT, (T - 0x740000) & 0xFFFF), _beq(c + 24, H_, AT, ZERO), NOP, b_to(c + 32, E_), daddu(V0, AT, ZERO),
             addiu(V1, V0, -0x132), _sltiu(AT, V1, 2), _beq(c + 48, E_, AT, ZERO), _sll(V1, V1, 1), addiu(V0, V1, 0x346),
             JR_RA, NOP]
        return w
    tab = bytes([0, 0x65, 0x66, 0x67, 0x83, 0x84, 0x8E, 0x8F, 0, 0x89, 0x89, 0x89])
    w = [daddu(S0, A0, ZERO), jal(SC), daddu(V0, V1, ZERO), daddu(V1, V0, ZERO), j(0x56B65C), addiu(V0, ZERO, 0x26C),
         jal(SC), lhu(V0, S0, 0x212), j(0x56BB88), NOP,
         daddu(S0, A0, ZERO), jal(SC), NOP, j(0x57044C), addiu(V1, ZERO, 0x26C),
         jal(SC), lhu(V0, S0, 0x212), j(0x570978), NOP]
    return words(tr(SC)) + tab, words(w)
_V1_Z1 = bytes.fromhex("94ff43240c00612c0b0020100200a12c01002138000901002d0823007400033c2d082300649e219003002010000000000800e0032d102000cefe43240200612c0200201040180300460362240800e003000000000065666783848e8f008989890000000000656667000065660065666700000000")   # versioni precedenti
_V1_Z2 = bytes.fromhex("f0ffbd270000bfffe90c85907400013c409f24acf2018294449f22a484e71c0c00000000f20182a4120282947400013c469f22a484e71c0c00000000120282a4ff000324ffa915087400013c409f238c449f2194f20161a47400013c469f2194120261a40800e003")
_V2_Z1 = bytes.fromhex("94ff43240c00612c060020107400013c2d0823003c9e219002002010000000002d1020000800e003000000000065666783848e8f008989897400013c489f238c4c9f2194f20161a47400013c4e9f2194120261a40800e00300000000000000000000000000000000000000000000000000000000")
_V2_Z2 = bytes.fromhex("f0ffbd270000bfff7400013c489f24acf20182944c9f22a484e71c0c00000000f20182a4120282947400013c4e9f22a484e71c0c00000000120282a47400013c4c9f2394f2018294060043144e9f2394120282940300431400000000ffa91508ff00032490ad150c000000003eaa150800000000")
_SND = []
_hb = words(_snd_hook())
_new1 = (words(_snd_tr()) + SND_TAB + words(_snd_rest())).ljust(116, b"\0")
assert SND_C + 0x38 + 36 <= 0x739E90
_o1, _o2 = _old_snd()
_SND.append((SND_C, _new1, b"\0" * 116, (_o1.ljust(116, b"\0"), _V1_Z1, _V2_Z1)))
_SND.append((SND_OLDH, b"\0" * 116, b"\0" * 116, (_o2.ljust(116, b"\0"), _V1_Z2.ljust(116, b"\0"), _V2_Z2)))
_SND.append((ENG, _hb, b"\0" * len(_hb)))
_SND.append((0x56A7F0, words([j(ENG)]), words([addiu(SP, SP, -0x10)]), (words([j(0x739ED0)]),)))
_SND.append((0x56A8FC, words([j(SND_R)]), words([JR_RA]), (words([j(0x739F18)]),)))
_SND_OLD_SITES = [(0x56B654, daddu(S0, A0, ZERO), j(0x739ED0)), (0x56BB84, lhu(V0, S0, 0x212), j(0x739ED0 + 24)),
                  (0x570444, daddu(S0, A0, ZERO), j(0x739ED0 + 40)), (0x570974, lhu(V0, S0, 0x212), j(0x739ED0 + 60)),
                  (0x56B760, b_to(0x56B760, 0x56BB88), b_to(0x56B760, 0x56BB84)),
                  (0x570568, b_to(0x570568, 0x570978), b_to(0x570568, 0x570974))]
for _a, _orig, _alt in _SND_OLD_SITES:
    _SND.append((_a, words([_orig]), words([_orig]), (words([_alt]),)))     # ripara le versioni precedenti

# ---- morso dello zombie dal file del personaggio ---------------------------------------------------------
# La presa dello zombie cerca le animazioni 0x44/0x45 (avanti) e 0x46/0x47 (dietro) nella tabella dello zombie (ep01_tbl.bin).
# L'hook agganciato all'ingresso di 0x55E190 (imposta animazione) le fa cercare nella tabella del file del personaggio
# (obj+0x51C) con gli ID 0x72 (avanti) e 0x73 (dietro), e all'uscita rimette l'ID originale in obj+0x1F2+0x20*canale.
# Vale solo per il giocatore (obj+2 == 0) preso da uno zombie (CE8 == 0xFF, CE9 == 1).
def _morso(S, RST_):
    T0 = 8; RA = 31
    items = [
        addiu(SP, SP, -0x70),                                                   # istruzione sostituita dal salto
        _lbu(V1, A0, 2), ('bne', V1, ZERO, 'GO'), _lbu(V1, A0, 0xCE8),
        addiu(AT, ZERO, 0xFF), ('bne', V1, AT, 'GO'), _lbu(V1, A0, 0xCE9),
        addiu(AT, ZERO, 1), ('bne', V1, AT, 'GO'), addiu(V1, A2, -0x44),
        _sltiu(AT, V1, 4), ('beq', AT, ZERO, 'GO'), NOP,
        _lui(T0, 0x73), _sw(RA, T0, _off(S)), _sw(A0, T0, _off(S + 4)), _sh(A2, T0, _off(S + 8)), _sh(A3, T0, _off(S + 12)),
        _sltiu(AT, V1, 2), addiu(A2, ZERO, 0x73), ('beq', AT, ZERO, 'SET'), NOP,
        addiu(A2, ZERO, 0x72),
        ('L', 'SET'), _lw(A1, A0, 0x51C), _lui(RA, RST_ >> 16), _ori(RA, RA, RST_ & 0xFFFF),
        ('L', 'GO'), j(0x55E198), NOP,
        ('L', 'RST'),
        _lui(T0, 0x73), _lw(V1, T0, _off(S + 4)), lhu(AT, T0, _off(S + 8)), lhu(T1, T0, _off(S + 12)), _sll(T1, T1, 5),
        daddu(V1, V1, T1), _sh(AT, V1, 0x1F2), _lw(RA, T0, _off(S)), JR_RA, NOP]
    return _asm(BT, items)
_w0, _lab0 = _morso(BT + 0x80, 0)
BT_RST = _lab0['RST']
_w1, _lab1 = _morso(BT + 0x80, BT_RST)
BT_S = BT + ((len(_w1) * 4 + 0xF) & ~0xF)          # scratch (16 byte) subito dopo il codice
assert BT_S + 16 <= 0x72AD90
_w1, _lab1 = _morso(BT_S, BT_RST)
assert _lab1['RST'] == BT_RST and BT + len(_w1) * 4 <= BT_S
_MORSO = [(BT, words(_w1).ljust(BT_S + 16 - BT, b"\0"), b"\0" * (BT_S + 16 - BT)),
          (0x55E190, words([j(BT)]), words([addiu(SP, SP, -0x70)]))]

# ---- virus disattivato -------------------------------------------------------------------------------------
# Il virus e' obj+0xBC4 (intero a 32 bit, centesimi di percento: 817 = "8.17%"; oggetto giocatore = 0x47BD30 + indice*0x1100).
def _nv(a, new, old): return (a, words([new]), words([old]))
_NOVIRUS = [
    # 1. non sale nel tempo. Funzione 0x63B1F0, fine: calcola il nuovo valore, chiama 0x63BBD0(oggetto, vecchio, nuovo)
    #    e salva a obj+0xBC4. Ora passa "nuovo = vecchio" alla routine e salta la store: il valore non cambia mai
    #    e la routine non vede nessuna variazione (niente soglie, suoni o trasformazione).
    _nv(0x63BB90, daddu(A2, A1, ZERO), daddu(A2, S0, ZERO)),         # daddu a2,s0,zero -> daddu a2,a1,zero
    _nv(0x63BB94, NOP,                 0xAE300BC4),                  # sw s0,0xBC4(s1)  -> nop
    # 2. non sale con i colpi. Funzione 0x633950 ("aggiungi virus"): il ramo di somma non viene piu' preso,
    #    la funzione esce restituendo 0 come negli altri casi di uscita.
    _nv(0x633A1C, b_to(0x633A1C, 0x633B18), 0x10400003),             # beq v0,zero,0x633A2C -> beq zero,zero,0x633B18
    # 3. l'HUD del virus non viene avviato. Funzione 0x6BC0C0 (chiamata ogni frame da 0x63B1F0): crea la risorsa,
    #    suona l'effetto e imposta i flag. Esce subito. Le due istruzioni vanno cambiate insieme: la seconda
    #    e' lo slot di ritardo del salto.
    _nv(0x6BC0C0, JR_RA, addiu(SP, SP, -0x20)),                      # addiu sp,sp,-0x20 -> jr ra
    _nv(0x6BC0C4, NOP,   _lui(AT, 0x31)),                            # lui at,0x31       -> nop
    # 4. l'HUD del virus non viene disegnato. Funzione 0x6BC1C0: legge la percentuale (0x63BD60) e disegna anello e cifre.
    #    Esce subito. Anche qui le due istruzioni insieme: sd ra,0x20(sp) non deve girare con lo sp non abbassato.
    _nv(0x6BC1C0, JR_RA, addiu(SP, SP, -0x30)),                      # addiu sp,sp,-0x30 -> jr ra
    _nv(0x6BC1C4, NOP,   SD_RA | 0x20),                              # sd ra,0x20(sp)    -> nop
]

# ---- attacchi dei nemici ---------------------------------------------------------------------------------
# Le funzioni di decisione scrivono lo stato (obj+8) e il sotto-stato (obj+9) del nemico. Numero casuale: 0x1AE5C0 (SLPM), a0 = 1.
def _andi(rt, rs, imm): return 0x30000000 | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
RAND = 0x1AE5C0
# Hunter Gamma (tipo 0x17), decisione 0x582030 (s1 = gamma, s0 = bersaglio), ramo fuori dall'acqua.
# Originale: pausa obj+0xC finita, 0x57E660 vero, HP del bersaglio <= HP max / 4 e |dislivello| < 20 -> 2/3 (ingoio);
# altrimenti 0x582218 (schiaffo 2/7 entro 120, o cammina). Ora il controllo HP sparisce e, se pausa, portata e
# dislivello vanno bene, il sotto-stato e' a caso: 7 (schiaffo) 50%, 3 (ingoio) 25%, 0 (schiaffo forte) 25%:
# v0 = (0x00030707 >> ((rand & 3) * 8)) & 0xFF. Blocco 0x5821C4-0x582214 riscritto (prima |dislivello|, poi il caso).
# Le versioni precedenti (tirata 2/1 o 2/5: senza acqua non parte) sono riconosciute come originale e sostituite.
_GM_A = 0x5821C4
_GM_ORIG = [0x86030542, 0x86040540, 0x04610003, 0x00031083, 0x24620003, 0x00021083, 0x0044082A, 0x1420000D,
            MOVS_F12_F20, 0x0C064794, NOP, 0x3C0241A0, 0x44820800, NOP, 0x46010034, 0x45000005,
            0x24030002, 0x24020003, 0xA2230008, 0x1000001F, 0xA2220009]
_GM_V1 = list(_GM_ORIG)                                   # versione precedente (gamma_ingoio: solo ingoio al 50%)
_GM_V1[0:8] = [jal(RAND), addiu(A0, ZERO, 1), _andi(V0, V0, 1), _beq(0x5821D0, 0x582218, V0, ZERO), NOP, NOP, NOP, NOP]
_GM_NEW = [MOVS_F12_F20, 0x0C064794, NOP,                 # 1C4 f0 = |dislivello| (0x191E50)
           0x3C0241A0, 0x44820800, NOP,                   # 1D0 f1 = 20.0
           0x46010034,                                    # 1DC c.olt.s f0,f1
           0x45000000 | ((0x582218 - 0x5821E4) >> 2), NOP,  # 1E0 bc1f 0x582218 (schiaffo o cammina, come prima)
           jal(RAND), addiu(A0, ZERO, 1),                 # 1E8 numero casuale
           _andi(V0, V0, 3), _sll(V0, V0, 3),             # 1F0 v0 = (rand & 3) * 8
           _lui(AT, 0x0003), _ori(AT, AT, 0x0707),        # 1F8 at = 0x00030707
           0x00411006, _andi(V0, V0, 0xFF),               # 200 srlv v0,at,v0 ; andi 0xFF
           addiu(V1, ZERO, 2), 0xA2230008,                # 208 sb v1,8(s1) -> stato 2
           b_to(0x582210, 0x582290), 0xA2220009]          # 210 b 0x582290 ; sb v0,9(s1)
assert len(_GM_NEW) == len(_GM_ORIG) == 21
_GM_V2 = list(_GM_NEW); _GM_V2[13:15] = [_lui(AT, 0x0100), _ori(AT, AT, 0x0703)]   # versioni precedenti di gamma_attacchi
_GM_V3 = list(_GM_NEW); _GM_V3[13:15] = [_lui(AT, 0x0500), _ori(AT, AT, 0x0703)]
_GAMMA = [(_GM_A, words(_GM_NEW), words(_GM_ORIG), (words(_GM_V1), words(_GM_V2), words(_GM_V3)))]
# Licker (tipo 0x00), decisione 0x5FC130 (s1 = licker). Smistamento su obj+0xBBB (0 pavimento, 1 parete, 2 soffitto).
# Pavimento, bersaglio di fronte (angolo +-0x2000) ed entro 130: prima sempre 2/0 (graffio). Ora sotto-stato a caso
# 0/1/2 = graffio (2/0), lingua (2/1), lancio della presa (2/2), un terzo ciascuno ((rand & 0xFFF) * 3 >> 12).
# Oltre 130 resta tutto come prima (lingua a caso fino a 600, poi movimento). Parete e soffitto invariati.
# Per fare spazio il blocco del pavimento sale di 5 istruzioni: il primo lh va nello slot di ritardo del salto alla parete
# (anche la parete comincia con lo stesso lh), sparisce l'uscita per BBB > 2 (BBB vale solo 0, 1, 2) e i nop di ritardo
# ospitano istruzioni innocue per l'altro ramo. a0 = 1 e a1 = 2 arrivano dallo smistamento (0x5FC19C/0x5FC1A4).
_LK_A = 0x5FC1AC
_LK_ORIG = [NOP,                                                                    # 0x5FC1AC nop (ritardo beq parete)
            _beq(0x5FC1B0, 0x5FC1C0, V1, ZERO), NOP, b_to(0x5FC1B8, 0x5FC3F0), LD_RA_SP | 0x20,
            0x86230BF4, 0x28612000, 0x1020000F, 0x24040001, 0x2861E001, 0x1420000B, NOP,
            0xC6210BEC, 0x3C034302, 0x44830000, NOP, 0x46000836, 0x45000004, NOP,
            0xA2250008, 0x1000007B, 0xA2200009]
_LK_V1 = list(_LK_ORIG)                                                             # versione precedente (17 nov, prima prova)
_LK_V1[1] = jal(RAND); _LK_V1[3] = _andi(V0, V0, 1); _LK_V1[4] = _bne(0x5FC1BC, 0x5FC354, V0, ZERO); _LK_V1[18] = addiu(A1, ZERO, 2)
_LK_NEW = [0x86230BF4,                                  # 1AC lh v1,0xBF4(s1)      (ritardo del beq parete)
           0x28612000,                                  # 1B0 slti at,v1,0x2000
           _beq(0x5FC1B4, 0x5FC208, AT, ZERO),          # 1B4 beqz at,0x5FC208     (fuori angolo: lingua o movimento)
           0x2861E001,                                  # 1B8 slti at,v1,-0x1FFF
           _bne(0x5FC1BC, 0x5FC208, AT, ZERO),          # 1BC bnez at,0x5FC208
           0xC6210BEC,                                  # 1C0 lwc1 f1,0xBEC(s1)    (ritardo)
           0x3C034302, 0x44830000, NOP,                 # 1C4 f0 = 130.0
           0x46000836,                                  # 1D0 c.ole.s f1,f0
           0x45000000 | ((0x5FC208 - 0x5FC1D8) >> 2),   # 1D4 bc1f 0x5FC208
           0xA2250008,                                  # 1D8 sb a1,8(s1)          (stato 2; l'altro ramo lo riscrive sempre)
           jal(RAND), NOP,                              # 1DC numero casuale (a0 = 1)
           _andi(V0, V0, 0xFFF), _sll(V1, V0, 1), 0x00431021, 0x00021302,   # 1E4 v0 = (v0 & 0xFFF) * 3 >> 12
           b_to(0x5FC1F4, 0x5FC3EC), 0xA2220009,        # 1F4 b fine ; sb v0,9(s1)
           NOP, NOP]
assert len(_LK_NEW) == len(_LK_ORIG) == 22
_LICKER = [(_LK_A, words(_LK_NEW), words(_LK_ORIG), (words(_LK_V1),))]
# Zombie (tipo 0x01), decisione degli attacchi 0x6877F0 (s3 = zombie, s2 = bersaglio; f21 = dislivello, f20 = raggio,
# s0 = sotto-stato; a 0x687A60 0x611720 controlla il raggio e 0x685980 imposta 2/s0). Il vomito e' 2/3 (animazione 0xC8:
# conato al fotogramma 5, oggetto vomito al 50). In originale lo sceglie solo con dislivello < -25 (scale), raggio 100.
# In piano (|dislivello| <= 25) prima: afferrabile (0x57E660) 20% 0xC, 20% 9, 60% presa 6; non afferrabile 50% 0xC, 50% 9.
# Ora: afferrabile 20% 0xC, 20% 9, 40% presa 6, 20% vomito; non afferrabile un terzo ciascuno 0xC, 9, vomito.
# Il vomito salta al blocco originale 0x687A54 (raggio 100, s0 = 3); gli altri attacchi raggio 150 come prima.
# Blocco 0x6879B4-0x687A53 riscritto (unico ingresso dall'esterno: 0x6879AC -> 0x6879EC, inizio del ramo afferrabile).
_ZV_A = 0x6879B4
_ZV_END, _ZV_PUKE = 0x687A60, 0x687A54
SLTI = lambda rt, rs, imm: 0x28000000 | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
_ZV_ORIG = [0x0C06B970, 0x24040001, 0x3042FFFF, 0x30420001, 0x10400005, NOP, 0x3C024316, 0x4482A000, 0x10000022, 0x2410000C,
            0x3C024316, 0x4482A000, 0x1000001E, 0x24100009, 0x0C06B970, NOP, 0x3043FFFF, 0x24020064, 0x0062001A, NOP,
            NOP, 0x00001010, 0x0002163C, 0x0002163F, 0x28410014, 0x10200005, 0x28410028, 0x3C024316, 0x4482A000, 0x1000000D,
            0x2410000C, 0x10200005, 0x3C024316, 0x3C024316, 0x4482A000, 0x10000007, 0x24100009, 0x4482A000, 0x10000004, 0x24100006]
_ZV_NEW = [
    # non afferrabile: resto di rand / 3 -> 0 = 0xC, 1 = 9, 2 = vomito
    jal(RAND), addiu(A0, ZERO, 1),                               # 9B4
    _andi(V1, V0, 0xFFFF), addiu(V0, ZERO, 3), 0x0062001A,       # 9BC div zero,v1,v0
    _lui(AT, 0x4316), 0x4481A000, 0x00001010,                    # 9C8 f20 = 150.0 ; mfhi v0
    addiu(AT, ZERO, 2), _beq(0x6879D8, _ZV_PUKE, V0, AT),        # 9D4 2 -> vomito
    addiu(S0, ZERO, 9),                                          # 9DC (ritardo) s0 = 9
    b_to(0x6879E0, 0x687A40), addiu(AT, ZERO, 0xC), NOP,         # 9E0 -> movz (0 -> 0xC)
    # afferrabile (ingresso da 0x6879AC, a0 = 1): resto di rand / 100
    jal(RAND), NOP,                                              # 9EC
    _andi(V1, V0, 0xFFFF), addiu(V0, ZERO, 0x64), 0x0062001A,    # 9F4
    _lui(AT, 0x4316), 0x4481A000, 0x00001010,                    # A00 f20 = 150.0 ; mfhi v0
    SLTI(AT, V0, 0x14), _bne(0x687A10, _ZV_END, AT, ZERO), addiu(S0, ZERO, 0xC),   # A0C < 20 -> 0xC
    SLTI(AT, V0, 0x28), _bne(0x687A1C, _ZV_END, AT, ZERO), addiu(S0, ZERO, 9),     # A18 < 40 -> 9
    SLTI(AT, V0, 0x50), _bne(0x687A28, _ZV_END, AT, ZERO), addiu(S0, ZERO, 6),     # A24 < 80 -> presa 6
    b_to(0x687A30, _ZV_PUKE), NOP, NOP, NOP,                     # A30 resto -> vomito
    0x0022800A, b_to(0x687A44, _ZV_END), NOP, NOP, NOP]          # A40 movz s0,at,v0 (v0 == 0 -> 0xC)
assert len(_ZV_NEW) == len(_ZV_ORIG) == 40
_ZOMBIE = [(_ZV_A, words(_ZV_NEW), words(_ZV_ORIG))]
# ---- banco animazioni scelto per giocatore ---------------------------------------------------------------
# Il banco pl%02d_pc_000.bin viene caricato da SLPM 0x1D89C0(n) nello slot n (0x4AD500 + n*0x1F48; salta se lo slot e'
# gia' caricato); lo slot va in obj+0x51C e obj+0xD10 (0x63F724, 0x63F770). In originale n = obj+0xBB0 (type).
# Ora n = banco: tabella BANCHI[obj+3] in RAM (obj+3 = indice 0..7: 0-3 giocatori, 4-7 NPC), valore 0 = banco del type,
# 1..8 = banco 0..7. BANCHI sta nella memoria libera tra la fine dell'SLPM (0x341D00) e lo 0.DAT (0x343000).
# 0x5BFC40 (risorse dell'entrata i) salta il caricamento se un'altra entrata ha lo stesso type: i due salti (0x5BFD44,
# 0x5BFD64) sono tolti, il caricatore viene chiamato sempre e salta da solo gli slot gia' caricati.
# Limite: quando un'entrata cambia personaggio il gioco libera lo slot del type vecchio, non quello del banco.
# Versione 1 (7 dic, chiave banco*16+type nella tabella 0x755B44): rompeva i banchi diversi da 0, riconosciuta e tolta.
BANCHI = 0x342F00
PB = 0x72B000          # zona di codice (zeri, nessun riferimento: 0x72AE07-0x72B490)
T3, S4 = 11, 20
def _addu(rd, rs, rt): return (rs << 21) | (rt << 16) | (rd << 11) | 0x21
def _or(rd, rs, rt): return (rs << 21) | (rt << 16) | (rd << 11) | 0x25
def _srl(rd, rt, sa): return (rt << 16) | (rd << 11) | (sa << 6) | 2
def _lb(rt, rs, imm): return 0x80000000 | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
def _bank(out, t, obj, k):
    """out = banco dell'oggetto obj (usa solo out e t)"""
    return [_lbu(t, obj, 3), _sltiu(out, t, 8), ('beq', out, ZERO, 'D' + k), _lui(out, BANCHI >> 16),
            _addu(out, out, t), _lbu(t, out, BANCHI & 0xFFFF), addiu(t, t, -1), _sltiu(out, t, 8),
            ('beq', out, ZERO, 'D' + k), NOP, ('beq', ZERO, ZERO, 'E' + k), daddu(out, t, ZERO),
            ('L', 'D' + k), _lbu(out, obj, 0xBB0), ('L', 'E' + k)]
_LOAD_IT = [('L', 'LOAD'), _lui(AT, 0x49), _lb(V1, AT, 0x12C8), ('bne', V1, ZERO, 'RET'), NOP] + _bank(V0, V1, A0, 'l') + \
           [j(0x1D89C0), daddu(A0, V0, ZERO), ('L', 'RET'), JR_RA, NOP]
_HELP_IT = [('L', 'HA1')] + _bank(A1, AT, S0, 'a') + [JR_RA, NOP, ('L', 'HT3')] + _bank(T3, AT, S0, 't') + [JR_RA, NOP]
_pbw, _pbl = _asm(PB, _LOAD_IT + _HELP_IT)
_PB_N = 0x118                                            # zona riservata (lunghezza della versione 1)
assert 4 * len(_pbw) <= _PB_N
_v1w, _v1l = _asm(PB, _LOAD_IT + [('L', 'ENTRY'), SD_RA | 0x60] + _bank(V0, AT, A1, 'e') +
                  [_lbu(V1, A1, 0xBB0), _sll(V0, V0, 4), _or(V0, V0, V1), j(0x5BFC48), _sb(V0, SP, 0x68)] + _HELP_IT)
_FREE_OLD = [0x24021F48, 0x00821818, 0x3C02004B, 0x2442D500, 0x0806C63C, 0x00432021, NOP]
def _fix(a, orig, v1): return (a, words(orig), words(orig), (words(v1),))      # ripara la versione 1
_BANCO = [(PB, words(_pbw).ljust(_PB_N, b"\0"), b"\0" * _PB_N, (words(_v1w).ljust(_PB_N, b"\0"),)),
          (0x5BFB20, words([j(_pbl['LOAD']), NOP]), words([addiu(SP, SP, -0x10), _lui(AT, 0x49)])),
          (0x5BFD44, words([NOP]), words([0x1640000B])),                       # bnez s2 -> carica sempre
          (0x5BFD64, words([NOP]), words([0x16400003])),
          (0x63F728, words([jal(_pbl['HA1'])]), words([_lbu(A1, S0, 0xBB0)]), (words([jal(_v1l['HA1'])]),)),
          (0x63F774, words([jal(_pbl['HT3'])]), words([_lbu(T3, S0, 0xBB0)]), (words([jal(_v1l['HT3'])]),)),
          _fix(0x5BFC20, _FREE_OLD, [_srl(A0, A0, 4)] + _FREE_OLD[:6]),
          _fix(0x5BFC40, [addiu(SP, SP, -0x70), SD_RA | 0x60], [j(_v1l['ENTRY']), addiu(SP, SP, -0x70)])]
for _a, _r1, _r0 in ((0x5BFC7C, V0, V0), (0x5BFCC0, A1, A1), (0x5BFD58, V1, V1), (0x5BFD74, V1, V1)):
    _BANCO.append(_fix(_a, [_lbu(_r1, S4, 0xBB0)], [_lbu(_r1, SP, 0x68)]))

# ---- fermo immagine con L3 (pausa senza menu) -------------------------------------------------------------
# Pausa del gioco: byte 0x491364 (0 = gioco, 1 = in pausa). Nello stato di partita (0x5CEED0, stato 2 di 0x4912A0)
# con il flag acceso non gira l'aggiornamento 0x5CF190 (giocatori, nemici, animazioni, virus, timer): restano i tasti
# per oggetto (0x1B08B0), il menu di pausa 0x6BDE70(4, giocatore) e l'HUD 0x6BBDC0. Anche gli effetti in SLPM
# 0x1AF4E0/0x1B38A0/0x1B3FA0 e il disegno 0x6C6B20 guardano il flag. A fine frame 0x5CED80 gestisce il tasto: con i
# controlli gia' passati (non online, gp-0x6348 == 0, 0x491367 != 1, 0x5CEE50() == 0) legge i tasti premuti del pad 1
# (0x3136E0) e con Select (0x4000) inverte il flag (chiudendo il menu con 0x6BE350 se c'era).
# Hook a 0x5CEDD0 (lui at,0x31 / lw v1,0x36E0(at)): L3 (0x1000) accende il flag e FZ (0x342F20, RAM libera dopo BANCHI);
# con FZ acceso L3 spegne entrambi e Select viene ignorato. Se la pausa si spegne per altre vie, FZ si azzera da solo.
# Con FZ acceso: la chiamata al menu (0x5CEF6C) viene saltata e i tasti di gioco del frame (0x491360) vengono azzerati
# prima dell'HUD (0x5CEF74), cosi' Triangolo/Start non aprono inventario o mappa. Codice in 0x72B200 (zeri, nessun riferimento).
# Prima versione (8 dic) con R3 (0x2000): R3 da solo e' anche l'ad-lib (0x6932F0), spostato su L3 (nessun controllo diretto
# nel 2.DAT/SLPM). La versione R3 e' riconosciuta come originale e sostituita.
FZ = 0x342F20
FZ_C = 0x72B200
FZ_KEY = 0x1000           # L3
def _freeze_code(key=FZ_KEY):
    fz = FZ & 0xFFFF
    items = [
        ('L', 'PZ'), _lui(AT, 0x34), _lbu(V0, AT, fz), ('beq', V0, ZERO, 'NORMAL'), _lui(AT, 0x49),
        _lbu(V0, AT, 0x1364), ('bne', V0, ZERO, 'FROZEN'), _lui(AT, 0x34),
        _sb(ZERO, AT, fz),                                                      # pausa tolta da altro: FZ = 0
        ('L', 'NORMAL'), _lui(AT, 0x31), _lw(V1, AT, 0x36E0), _andi(V0, V1, key),
        ('beq', V0, ZERO, 'BACK'), _lui(AT, 0x49),
        _lbu(V0, AT, 0x1364), ('bne', V0, ZERO, 'BACK'), addiu(V0, ZERO, 1),   # gia' in pausa con Select: tasto ignorato
        _sb(V0, AT, 0x1364), _lui(AT, 0x34), j(0x5CEE3C), _sb(V0, AT, fz),      # fermo immagine
        ('L', 'BACK'), j(0x5CEDD8), NOP,                                        # Select come in originale (v1 = tasti)
        ('L', 'FROZEN'), _lui(AT, 0x31), _lw(V1, AT, 0x36E0), _andi(V0, V1, key),
        ('beq', V0, ZERO, 'RET'), _lui(AT, 0x49),
        _sb(ZERO, AT, 0x1364), _lui(AT, 0x34), _sb(ZERO, AT, fz),               # di nuovo: riparte
        ('L', 'RET'), j(0x5CEE3C), NOP,
        ('L', 'MW'), _lui(AT, 0x34), _lbu(AT, AT, fz), ('bne', AT, ZERO, 'MR'), NOP, j(0x6BDE70), NOP,
        ('L', 'MR'), JR_RA, NOP,
        ('L', 'HW'), _lui(AT, 0x34), _lbu(AT, AT, fz), ('beq', AT, ZERO, 'HGO'), _lui(AT, 0x49),
        _sw(ZERO, AT, 0x1360),
        ('L', 'HGO'), j(0x6BBDC0), NOP]
    return _asm(FZ_C, items)
_fzw, _fzl = _freeze_code()
_fzw_r3, _fzl_r3 = _freeze_code(0x2000)                     # versione precedente (R3)
assert FZ_C + 4 * len(_fzw) <= 0x72B300 and _fzl == _fzl_r3
_FREEZE = [(FZ_C, words(_fzw), b"\0" * (4 * len(_fzw)), (words(_fzw_r3),)),
           (0x5CEDD0, words([j(_fzl['PZ']), NOP]), words([_lui(AT, 0x31), _lw(V1, AT, 0x36E0)])),
           (0x5CEF6C, words([jal(_fzl['MW'])]), words([jal(0x6BDE70)])),
           (0x5CEF74, words([jal(_fzl['HW'])]), words([jal(0x6BBDC0)]))]

# ---- menu: scelta del banco nella schermata del personaggio (file 1.DAT = demo.bin) ----------------------
# Schermata di scelta del personaggio: demo.bin 0x553C30(cursore s2, contesto s1), stato in s1+9 (tabella 0x56C370).
# Stato 1 = scelta: s1+0xE tasti premuti, s1+0x10 premuti + ripetizione (da SLPM 0x3135F0/0x313608).
# Codici tasti: vedi in cima al file (L1 0x800, R1 0x400); il menu usa 1/2 (costume), 4/8 (personaggio),
# 0x10 conferma, 0x20 annulla, 0x200. Conferma: 0x5544C0 scrive il personaggio a 0x308078.
# Hook a 0x553F08 (sw zero,-0x5308(at), at = s1+0x10000; nello slot di ritardo lhu v1,0xE(s1)): MENU legge R1/L1
# (+1 / -1 su BANCHI[0] = 0x342F00, giro 0..8), suona l'effetto 2 (come il cambio costume) e scrive "PLx"
# (x = A per il banco del type, 0..7 per pl00..pl07) con 0x1B5050 (colore), 0x1B4FF0 (posizione), 0x1B5090 (testo).
# ra salvato a 0x342F10. Codice in due zone senza riferimenti: 0x543028-0x54307F (header + inizio .text, come la
# zona B del 2.DAT) e 0x564430-0x56447F (fine .text).
MENU_FILE = b"demo.bin"
MZ_A, MZ_B = 0x543028, 0x564430
MENU_X, MENU_Y = 0x40, 0x40      # posizione della scritta
SND_MOVE, F_COLOR, F_POS, F_PRINT = 0x1B8000, 0x1B5050, 0x1B4FF0, 0x1B5090
T0_, T1_, T2_, T3_, S1_, RA_ = 8, 9, 10, 11, 17, 31
def _bnel(rs, rt): return 0x54000000 | (rs << 21) | (rt << 16) | 1        # salta solo l'istruzione di ritardo
def _beql(rs, rt): return 0x50000000 | (rs << 21) | (rt << 16) | 1
def _menu_code():
    STR = MZ_B + 0x4C                                      # "PL?" nell'ultima parola della zona B
    a_items = [('L', 'C'),
        _sw(ZERO, AT, -0x5308), lhu(T0_, S1_, 0x10), _lui(T1_, 0x34), _sw(RA_, T1_, 0x2F10), _lbu(A0, T1_, 0x2F00),
        _andi(T2_, T0_, 0x400), _bnel(T2_, ZERO), addiu(A0, A0, 1),
        _andi(T3_, T0_, 0x800), _bnel(T3_, ZERO), addiu(A0, A0, 8),
        _sltiu(T2_, A0, 9), _beql(T2_, ZERO), addiu(A0, A0, -9),
        _lbu(T2_, T1_, 0x2F00), ('beq', T2_, A0, 'DRAW'), _sb(A0, T1_, 0x2F00),
        jal(SND_MOVE), addiu(A0, ZERO, 2),
        ('L', 'DRAW'), j(MZ_B), _lui(A0, 0x8080)]
    b_items = [
        jal(F_COLOR), _ori(A0, A0, 0x8080), addiu(A0, ZERO, MENU_X), jal(F_POS), addiu(A1, ZERO, MENU_Y),
        _lui(T1_, 0x34), _lbu(V0, T1_, 0x2F00), addiu(V0, V0, 0x2F), _sltiu(T2_, V0, 0x30), _bnel(T2_, ZERO), addiu(V0, ZERO, 0x41),
        _lui(A0, STR >> 16), addiu(A0, A0, STR & 0xFFFF), jal(F_PRINT), _sb(V0, A0, 2),
        _lui(T1_, 0x34), _lw(RA_, T1_, 0x2F10), JR_RA, lhu(V1, S1_, 0xE)]
    aw, al = _asm(MZ_A, a_items)
    bw, _ = _asm(MZ_B, b_items)
    assert MZ_B + 4 * len(bw) <= STR
    return words(aw), words(bw).ljust(STR - MZ_B, b"\0") + b"PL?\0", al['C']
_ma, _mb, MENU_C = _menu_code()
assert len(_ma) <= 0x58 and len(_mb) <= 0x50, (len(_ma), len(_mb))
_MENU = [(MZ_A, _ma, b"\0" * len(_ma)), (MZ_B, _mb, b"\0" * len(_mb)),
         (0x553F08, words([jal(MENU_C)]), words([_sw(ZERO, AT, -0x5308)]))]


GROUPS.append(("grab_sounds",
    "Player Sounds when enemy grabs",
    "Voce di dolore del giocatore quando lo afferrano: zombie (FF 01), pianta (nemico 14), nemico 17 (non verificata in gioco) "
    "ed elefante che lo lancia (nemico 1D).",
    _GRAB))
GROUPS.append(("pl_anim",
    "Caution, Danger e Ground idle dal file del personaggio (con i suoni delle animazioni)",
    "Richiede in tutti i pl0N_pc_000 gli ID 0x6C-0x6F, 0x70, 0x75-0x77, 0x71 (sp_ids.py). Ground avanti e indietro tornano allo stage. "
    "Fa suonare passi e respiro agli ID 0x6C-0x77 con qualunque valore di CE9 e abilita la tabella eventi di suoni.txt (zona 0x72A540-0x72ACDF).",
    _PL + _SND))
GROUPS.append(("pl_hurt",
    "Hurt 0x345 e 0x347 dal file del personaggio",
    "Richiede in tutti i pl0N_pc_000 gli ID 0x132 (hurt 0x345) e 0x133 (hurt 0x347) (sp_ids.py).",
    _HURT))
GROUPS.append(("pl_morso",
    "Morso dello zombie dal file del personaggio (0x72 avanti, 0x73 dietro)",
    "Richiede in tutti i pl0N_pc_000 gli ID 0x72 (morso avanti 0x44/0x45) e 0x73 (morso dietro 0x46/0x47) (sp_ids.py --ep). Zona 0x72ACE0-0x72AD8F.",
    _MORSO))
GROUPS.append(("no_virus",
    "Virus disattivato",
    "Il virus non aumenta ne' nel tempo ne' con i colpi, per tutti e 4 i giocatori, e l'anello con la percentuale non viene avviato "
    "ne' disegnato (nessun suono dell'HUD). Le pillole antivirus non servono piu'. Un virus gia' presente (es. portato da uno stage "
    "precedente) non scende.",
    _NOVIRUS))
GROUPS.append(("gamma_attacchi",
    "Hunter Gamma: schiaffo, ingoio e schiaffo forte a terra",
    "Fuori dall'acqua il Gamma sceglie a caso: schiaffo meta' delle volte, ingoio e schiaffo forte un quarto ciascuno, in qualunque stato sia il personaggio.",
    _GAMMA))
GROUPS.append(("licker_presa",
    "Licker: presa anche da terra",
    "A terra, da vicino, il Licker sceglie a caso tra graffio, lingua e presa (prima la presa la faceva solo dal soffitto).",
    _LICKER))
GROUPS.append(("zombie_vomito",
    "Zombie: vomito anche in piano",
    "Lo zombie vomita anche quando e' alla stessa altezza del personaggio, se e' vicino, oltre che sulle scale.",
    _ZOMBIE))
GROUPS.append(("pl_banco",
    "Banco animazioni scelto per ogni personaggio",
    "Ogni giocatore e NPC puo' usare il banco di animazioni di un altro personaggio, anche con lo stesso type.",
    _BANCO))
GROUPS.append(("fermo_l3",
    "Fermo immagine con L3 (pausa senza menu)",
    "In partita L3 mette il gioco in pausa come Select, ma senza menu: resta l'immagine ferma con l'HUD. Ripremendo L3 riparte. "
    "Durante il fermo Select e gli altri tasti non fanno niente. Codice in 0x72B200-0x72B2FF, flag in RAM 0x342F20.",
    _FREEZE))
GROUPS.append(("menu_banco",
    "1.DAT: scelta del banco nel menu del personaggio (L1/R1)",
    "Nella scelta del personaggio L1/R1 cambiano il banco di animazioni del giocatore 1; la scritta PL mostra A (automatico) o 0-7 (pl00-pl07). "
    "Va nell'1.DAT; serve il gruppo del banco nel 2.DAT.",
    _MENU, MENU_FILE))

# ---- tabella eventi da suoni.txt --------------------------------------------------------------------
# riga: ID  fotogramma  evento [argomenti]      (# = commento; fotogramma = numero del fotogramma, parte da 0)
EVENTI = {   # nome: (tipo 0=passo 1=voce, a2 = quante varianti, a3 = ID base)
    "passo": (0, 0, 0), "trascino": (0, 3, 0),
    "fiato_corsa": (1, 2, 8), "fiato_ferito": (1, 2, 0xA),
    "hurt": (1, 2, 1), "hurt_bad": (1, 0, 5), "pianta": (1, 0, 0x18), "tosse": (1, 0, 0x19),
    "sforzo": (1, 0, 0x10),     # segnaposto: voce 0x10
}
def parse_suoni(text):
    """ritorna (bytes_tabella, [messaggi]); lancia ValueError con la riga sbagliata"""
    ev = []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.split("#")[0].strip()
        if not line: continue
        p = line.split()
        try:
            if len(p) < 3: raise ValueError("servono ID, fotogramma ed evento")
            i, fr = int(p[0], 0), int(p[1], 0)
            nome = p[2].lower()
            if nome == "voce":
                if len(p) < 4: raise ValueError("'voce' vuole l'ID della voce (e, facoltativo, quante varianti)")
                ev_t = (1, int(p[4], 0) if len(p) > 4 else 0, int(p[3], 0))
            elif nome in EVENTI: ev_t = EVENTI[nome]
            else: raise ValueError("evento sconosciuto '%s' (nomi: %s, voce N [varianti])" % (nome, ", ".join(EVENTI)))
            if not (1 <= i <= 0xFFFF and 0 <= fr <= 0xFFFF): raise ValueError("ID o fotogramma fuori campo")
        except ValueError as ex:
            raise ValueError("suoni.txt riga %d: %s" % (n, ex))
        ev.append((i, fr) + ev_t)
    if len(ev) > SND_MAXEV: raise ValueError("troppi eventi: %d (massimo %d)" % (len(ev), SND_MAXEV))
    tab = b"".join(struct.pack("<HHBBBB", i, fr, t, a2, a3, 0) for i, fr, t, a2, a3 in ev)
    return tab, ["%d eventi scritti nella tabella" % len(ev)]
def write_suoni(buf, text):
    """scrive la tabella eventi nel 2.DAT (serve il gruppo pl_anim applicato)"""
    if state(buf, "pl_anim") != "applied":
        raise ValueError("Applica prima il gruppo 'Caution, Danger e Ground idle dal file del personaggio (con i suoni delle animazioni)'.")
    tab, msgs = parse_suoni(text)
    out = bytearray(buf)
    o = SND_TBL - BASE; n = TBL_END - SND_TBL
    out[o:o + n] = (tab + b"\0" * 8).ljust(n, b"\0")
    return out, msgs
def read_suoni(buf):
    """tabella eventi del 2.DAT -> (riepilogo, [righe nel formato di suoni.txt]); None per l'1.DAT"""
    if module(buf) != b"game.bin": return None
    if state(buf, "pl_anim") != "applied":
        return "Tabella suoni: non attiva (manca il gruppo pl_anim)", []
    names = {v: k for k, v in reversed(list(EVENTI.items()))}
    righe = []
    o = SND_TBL - BASE
    while o + 8 <= TBL_END - BASE:
        i, fr, t, a2, a3, _z = struct.unpack_from("<HHBBBB", buf, o)
        if i == 0: break
        if (t, a2, a3) in names: ev = names[(t, a2, a3)]
        elif t == 1: ev = "voce 0x%X" % a3 + (" %d" % a2 if a2 else "")
        else: ev = "# passo sconosciuto (varianti %d, base 0x%X)" % (a2, a3)
        righe.append("0x%X  %d  %s" % (i, fr, ev))
        o += 8
    if not righe: return "Tabella suoni: vuota", []
    return "Tabella suoni: %d eventi" % len(righe), righe
EXCLUSIVE = []    # coppie di gruppi che scrivono sulle stesse righe (oggi nessuna)

GROUP_IDS = [g[0] for g in GROUPS]
def group(gid):
    for g in GROUPS:
        if g[0] == gid: return g
    raise KeyError(gid)

# ---------------------------------------------------------------- logica
def _slice(buf, addr, n):
    o = addr - BASE
    return None if o < 0 or o + n > len(buf) else bytes(buf[o:o + n])

def group_file(gid):
    g = group(gid)
    return g[4] if len(g) > 4 else b"game.bin"
def module(buf): return bytes(buf[0x20:0x28])          # nome del modulo (8 caratteri: game.bin, demo.bin)

def state(buf, gid):
    """'orig' | 'applied' | 'partial' (alcuni byte gia' a posto) | 'conflict' | 'bad' | 'other' (gruppo di un altro file)"""
    if module(buf) != group_file(gid): return "other"
    ps = group(gid)[3]
    n_o = n_a = 0
    for p in ps:
        a, new, old = p[:3]; alts = p[3] if len(p) > 3 else ()
        cur = _slice(buf, a, len(new))
        if cur is None: return "bad"
        if new == old and cur == new: continue          # patch neutra (serve solo a riparare i valori in 'alts')
        if cur == new: n_a += 1
        elif cur == old or cur in alts: n_o += 1
        else: return "conflict"
    if n_a == 0: return "orig"
    if n_o == 0: return "applied"
    return "partial"

def check_file(buf):
    if buf[:4] != b"MWo3" or module(buf) not in (b"game.bin", MENU_FILE):
        return "Non sembra il 2.DAT (game.bin) o l'1.DAT (demo.bin) di Outbreak File 2."
    if module(buf) == b"game.bin" and len(buf) < 0x200000: return "2.DAT troppo corto."
    return None

def apply(buf, want):
    """want = {gid: True/False}. Ritorna (bytearray, [messaggi]); lancia ValueError se qualcosa e' in conflitto."""
    for a, b in EXCLUSIVE:
        if want.get(a) and want.get(b):
            raise ValueError("I gruppi '%s' e '%s' sono esclusivi: scrivono sulle stesse righe. Scegline uno." % (a, b))
    out = bytearray(buf); msgs = []; bad = []
    for gid, on in want.items():
        st = state(out, gid)
        title = group(gid)[1]
        if st == "other":
            if on: msgs.append("non applicato (e' per l'altro file): " + title)
            continue
        if st in ("conflict", "bad"):
            if on: bad.append(title)
            else: msgs.append("non toccato (byte diversi, es. scritti da un gruppo esclusivo): " + title)
            continue
        if on and st in ("orig", "partial"):
            for p in group(gid)[3]: out[p[0] - BASE:p[0] - BASE + len(p[1])] = p[1]
            msgs.append("applicato: " + title)
        elif (not on) and st in ("applied", "partial"):
            for p in group(gid)[3]: out[p[0] - BASE:p[0] - BASE + len(p[2])] = p[2]
            msgs.append("tolto: " + title)
        else:
            msgs.append(("gia' applicato: " if st == "applied" else "invariato: ") + title)
    if bad: raise ValueError("Byte diversi dall'originale (altra versione o gia' modificati da altro):\n - " + "\n - ".join(bad))
    return out, msgs

def pnach_text(gids):
    L = ["// REOB patcher - gruppi: " + ", ".join(gids)]
    for gid in gids:
        L.append("// " + group(gid)[1])
        for a, new, old in [p[:3] for p in group(gid)[3]]:
            if len(new) % 4 == 0:
                for i in range(0, len(new), 4):
                    L.append("patch=1,EE,%08X,word,%08X" % (a + i, struct.unpack_from("<I", new, i)[0]))
            else:
                for i in range(0, len(new), 2):
                    L.append("patch=1,EE,%08X,short,%04X" % (a + i, struct.unpack_from("<H", new, i)[0]))
    return "\n".join(L) + "\n"

STATE_TXT = {"orig": "originale", "applied": "gia' applicata", "partial": "parziale (alcuni byte gia' applicati)", "conflict": "IN CONFLITTO (byte diversi)", "bad": "file troppo corto", "other": "(per l'altro file)"}

# ---------------------------------------------------------------- riga di comando
def cli(args):
    if args and args[0] == "--list":
        for g in GROUPS: print("%-18s %s" % (g[0], g[1]))
        return 0
    if args and args[0] == "--suoni":          # --cli --suoni in.DAT suoni.txt out.DAT
        if len(args) < 4: print(__doc__); return 1
        try: out, msgs = write_suoni(open(args[1], "rb").read(), open(args[2], encoding="utf-8").read())
        except ValueError as ex: print(ex); return 1
        open(args[3], "wb").write(out); print("\n".join(msgs)); print("salvato:", args[3]); return 0
    if len(args) < 3:
        print(__doc__); return 1
    src, dst, ids = args[0], args[1], args[2:]
    buf = open(src, "rb").read()
    e = check_file(buf)
    if e: print(e); return 1
    if ids == ["tutto"]: ids = GROUP_IDS
    for i in ids:
        if i not in GROUP_IDS: print("gruppo sconosciuto:", i); return 1
    want = {g: (g in ids) for g in GROUP_IDS if g in ids}
    try: out, msgs = apply(buf, want)
    except ValueError as ex: print(ex); return 1
    open(dst, "wb").write(out); print("\n".join(msgs)); print("salvato:", dst); return 0

# ---------------------------------------------------------------- finestra
def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext
    root = tk.Tk(); root.title("REOB patcher - Outbreak File 2 (2.DAT / 1.DAT)")
    root.geometry("760x680")
    st = {"buf": None, "path": None, "suoni": None}
    pathvar = tk.StringVar(value="(nessun file)")
    suonivar = tk.StringVar(value="(nessun suoni.txt: la tabella eventi resta com'e')")
    vars_ = {g[0]: tk.BooleanVar(value=False) for g in GROUPS}
    stlab = {}

    def log(t):
        logbox.configure(state="normal"); logbox.insert("end", t + "\n"); logbox.see("end"); logbox.configure(state="disabled")

    def refresh():
        for gid in GROUP_IDS:
            if st["buf"] is None: stlab[gid].config(text="", fg="black"); continue
            s = state(st["buf"], gid)
            other = [b if a == gid else a for a, b in EXCLUSIVE if gid in (a, b)]
            if s == "conflict" and any(state(st["buf"], o) == "applied" for o in other):
                stlab[gid].config(text="non usato: c'e' il gruppo esclusivo applicato", fg="#555"); continue
            stlab[gid].config(text=STATE_TXT[s], fg={"orig": "#555", "applied": "#0a7a0a", "partial": "#b36b00", "conflict": "#c00000", "bad": "#c00000", "other": "#999"}[s])

    def openf():
        p = filedialog.askopenfilename(title="Scegli il 2.DAT o l'1.DAT", filetypes=[("DAT", "*.DAT *.dat"), ("Tutti", "*.*")])
        if not p: return
        buf = open(p, "rb").read(); e = check_file(buf)
        if e: messagebox.showerror("File non valido", e); return
        st["buf"], st["path"] = buf, p
        pathvar.set(p)
        for gid in GROUP_IDS: vars_[gid].set(state(buf, gid) in ("applied", "partial"))
        refresh(); log("Aperto: %s (%d byte)" % (p, len(buf))); log_suoni(buf)

    def pick_suoni():
        p = filedialog.askopenfilename(title="Scegli suoni.txt", filetypes=[("Testo", "*.txt"), ("Tutti", "*.*")])
        if not p: return
        try: _, m = parse_suoni(open(p, encoding="utf-8").read())
        except ValueError as ex: messagebox.showerror("suoni.txt", str(ex)); return
        st["suoni"] = p; suonivar.set(p); log("suoni.txt: " + m[0])

    def log_suoni(buf):
        r = read_suoni(buf)
        if r is None: return
        log(r[0])
        for riga in r[1]: log("   " + riga)

    def export_suoni():
        if st["buf"] is None: messagebox.showinfo("Manca il file", "Apri prima un 2.DAT."); return
        r = read_suoni(st["buf"])
        if r is None or not r[1]: messagebox.showinfo("Niente da esportare", r[0] if r else "Serve un 2.DAT."); return
        p = filedialog.asksaveasfilename(title="Esporta la tabella in suoni.txt", defaultextension=".txt", initialfile="suoni_esportati.txt")
        if not p: return
        with open(p, "w", encoding="utf-8") as f:
            f.write("# esportato da %s\n# ID  fotogramma  evento\n" % os.path.basename(st["path"]) + "\n".join(r[1]) + "\n")
        log("Esportata la tabella suoni: " + p)

    def wanted(): return {gid: vars_[gid].get() for gid in GROUP_IDS}

    def save():
        if st["buf"] is None: messagebox.showinfo("Manca il file", "Apri prima un 2.DAT o un 1.DAT."); return
        try:
            out, msgs = apply(st["buf"], wanted())
            if st["suoni"]:
                out, m2 = write_suoni(out, open(st["suoni"], encoding="utf-8").read()); msgs += m2
        except ValueError as ex: messagebox.showerror("Conflitto", str(ex)); return
        base = os.path.splitext(os.path.basename(st["path"]))[0]
        p = filedialog.asksaveasfilename(title="Salva il file patchato", initialfile=base + "_patched.DAT", defaultextension=".DAT")
        if not p: return
        if os.path.abspath(p) == os.path.abspath(st["path"]) and not messagebox.askyesno("Sovrascrivere?", "Stai per sovrascrivere il file originale. Continuare?"): return
        open(p, "wb").write(out)
        for m in msgs: log(m)
        log("Salvato: " + p)
        st["buf"], st["path"] = bytes(out), p; pathvar.set(p); refresh(); log_suoni(st["buf"])

    def pnach():
        ids = [g for g in GROUP_IDS if vars_[g].get()]
        if not ids: messagebox.showinfo("Niente da esportare", "Spunta almeno un gruppo."); return
        p = filedialog.asksaveasfilename(title="Salva .pnach", defaultextension=".pnach", initialfile="reob_patch.pnach")
        if not p: return
        open(p, "w").write(pnach_text(ids)); log("Esportato .pnach: " + p)

    top = tk.Frame(root); top.pack(fill="x", padx=10, pady=8)
    tk.Button(top, text="Apri 2.DAT / 1.DAT...", command=openf).pack(side="left")
    tk.Label(top, textvariable=pathvar, anchor="w").pack(side="left", padx=10, fill="x", expand=True)

    sf = tk.Frame(root); sf.pack(fill="x", padx=10)
    tk.Button(sf, text="Tabella suoni (suoni.txt)...", command=pick_suoni).pack(side="left")
    tk.Button(sf, text="Esporta tabella in suoni.txt...", command=export_suoni).pack(side="right")
    tk.Label(sf, textvariable=suonivar, anchor="w", fg="#444").pack(side="left", padx=10)
    box = tk.Frame(root); box.pack(fill="both", expand=False, padx=10)
    for gid, title, desc, ps, *_ in GROUPS:
        f = tk.Frame(box, bd=1, relief="groove"); f.pack(fill="x", pady=3)
        r1 = tk.Frame(f); r1.pack(fill="x")
        tk.Checkbutton(r1, text=title, variable=vars_[gid], font=("TkDefaultFont", 10, "bold")).pack(side="left")
        stlab[gid] = tk.Label(r1, text=""); stlab[gid].pack(side="right", padx=8)
        tk.Label(f, text=desc, justify="left", wraplength=700, fg="#444").pack(anchor="w", padx=24, pady=(0, 4))

    bt = tk.Frame(root); bt.pack(fill="x", padx=10, pady=8)
    tk.Button(bt, text="Applica e salva nuovo file...", command=save).pack(side="left")
    tk.Button(bt, text="Esporta .pnach (gruppi spuntati)...", command=pnach).pack(side="left", padx=8)
    tk.Label(root, text="Una casella spuntata = patch presente nel file di uscita; tolta = patch rimossa (se c'era).", fg="#555").pack(anchor="w", padx=10)
    logbox = scrolledtext.ScrolledText(root, height=8, state="disabled"); logbox.pack(fill="both", expand=True, padx=10, pady=8)
    root.mainloop()

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("--cli", "--list"):
        sys.exit(cli(sys.argv[2:] if sys.argv[1] == "--cli" else ["--list"]))
    gui()
