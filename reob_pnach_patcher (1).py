#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
REOB pnach patcher 1.14.0 - Resident Evil Outbreak File 2 (JP, SLPM_656.92)

Scrive i gruppi di reob_patcher.py come cheat di PCSX2 (<CRC>.pnach) invece di modificare il 2.DAT / 1.DAT.
Il 2.DAT e l'1.DAT nell'ISO restano originali: ogni gruppo diventa un gruppo del pnach che si accende e si spegne
da PCSX2 (o da qui).

  python reob_pnach_patcher.py                       -> finestra
  python reob_pnach_patcher.py --list                -> elenco gruppi
  python reob_pnach_patcher.py --cli --cheats CARTELLA [--crc BBB9D740] [--suoni suoni.txt]
                               [--dat2 2.DAT] [--dat1 1.DAT] gruppo gruppo ...   (oppure: tutto / niente)

Serve reob_patcher.py nella stessa cartella: le patch (indirizzi, byte nuovi e originali) vengono da li'.

Come funziona
- 1.DAT (menu, demo.bin) e 2.DAT (partita, game.bin) vengono caricati allo stesso indirizzo 0x543000, quindi ogni
  riga e' condizionata all'ID del modulo caricato (halfword a 0x543004): E0nn0003 per il 2.DAT (game.bin),
  E0nn0002 per l'1.DAT (demo.bin), verificati sui file del gioco.
- 1.1.0: dentro la condizione dell'ID ce ne sono altre due su due "sentinelle", halfword del modulo subito prima e
  subito dopo la patch che nessun gruppo modifica e che nell'altro modulo valgono diversamente. Serve per il passaggio menu -> partita
  (e ritorno): per qualche frame il modulo nuovo e' gia' in memoria ma l'intestazione dice ancora il vecchio ID, e
  con la 1.0.x le patch dell'1.DAT finivano nel codice del 2.DAT (blocco a 0x553F10 entrando in partita).
  Per calcolare le sentinelle servono il 2.DAT e l'1.DAT che stanno nell'ISO.
- 1.2.0: gruppi solo per il pnach (non sono in reob_patcher): salta loghi e intro (1.DAT), salta i filmati negli
  scenari e salta finali / morte / continue (0.DAT, sempre caricato a 0x343000, condizione ID 1). Usano il salto
  "interruttore di debug 0x0E" che il gioco gia' ha in ogni lettore di filmati, solo nei punti scelti.
- 1.3.0: salta_intro rifatto (la 1.2.0 rendeva nero il titolo): usa il salto con Start dello stato dell'intro.
  salta_fmv_scenari rifatto sul vero lettore delle scene (0x34D220) + "filmato finito" + arresto nel ciclo dei
  filmati, attivo solo mentre e' caricato il 2.DAT (nel menu rimette i byte originali). Tolto salta_fmv_finali.
- 1.4.0: vai_al_menu (dal menu d'avvio dritto al menu principale, codice in 0x7900000); salta_intro corretto (la
  1.3.0 cambiava l'attesa nel primo frame del menu, quando la patch non e' ancora applicata). Le patch fuori dal file
  del modulo (zone di codice nella RAM alta) hanno solo la condizione sull'ID.
- 1.5.0: telecamera alle spalle (obsrvfun JP 14) che si accende e si spegne con R3 in partita: interruttore a
  0x342F48, cambiato da una routine agganciata all'aggiornamento della partita; il pnach scrive le patch della
  telecamera o i byte originali secondo l'interruttore.
- 1.5.1: con l'interruttore acceso scrive anche la modalita' della telecamera (byte 0x3B31F5 = 1) a ogni frame:
  prima, dopo averla spenta, riaccendendola restava la telecamera normale fino al cambio di stanza.
- 1.6.0: con la telecamera alle spalle lo stick destro la gira intorno al personaggio (X) e la alza / abbassa (Y,
  +-45 gradi), e non fa piu' partire l'ad-lib. Rotazione in 0x342F4A, inclinazione in 0x342F4C (azzerate quando la
  telecamera si spegne).
- 1.6.1: la telecamera alle spalle si gira anche nel fermo immagine L3: nel ramo della pausa (0x5CEF7C) una routine
  legge lo stick destro e fa girare solo il compito della telecamera (0x5AA6C0), salvato dallo stub in 0x342F50.
- 1.7.0: zoom con R2 (avvicina) e L2 (allontana): distanza 60-400 (partenza 200) scritta dalla routine in 0x7199E4;
  con la telecamera accesa R2 e L2 sono tolti dai tasti del gioco (R2 non mira piu'). Spenta: distanza originale.
- 1.8.0: stamina (gruppo 'stamina'): correndo il tuo personaggio si stanca; a zero si ferma qualche secondo con
  un'animazione da stanco; barra in basso. Numeri (secondi di corsa, di stanchezza, di ricarica, animazione) nel
  riquadro Stamina della finestra, salvati in reob_pnach_patcher.json.
- 1.8.1: stamina: la corsa sono le azioni 6, 7 e 8 (cambiando direzione l'azione cambia); a fine animazione da
  stanco (0x63B190 != 0) la riparte invece di finire la stanchezza; barra disegnata a pezzi affiancati (il fondo
  disegnato per ultimo copriva il verde).
- 1.8.2: stamina: da stanco azione, sotto-stato e velocita' vengono rimessi a ogni frame (il gioco rimetteva la corsa e
  la stanchezza finiva subito al 20%); finisce prima solo se cambia il modo del personaggio (colpito, presa...).
- 1.9.0: stamina: l'animazione da stanco viene da un file di animazioni in piu', mp800_tbl.bin (in romdata.afs, mai
  caricato dal gioco), comune a tutti i personaggi. Il pnach lo carica alla preparazione dello scenario in una tabella
  nostra (0x7902000) e lo libera insieme agli altri. Nel riquadro si sceglie l'ID (3E8). Senza file: animazione da fermo.
- 1.9.1: stamina: l'animazione da stanco non viene piu' fatta ripartire da capo alla fine: 0x55EB00 ritorna 1 sull'ultimo
  fotogramma anche per le animazioni in ciclo, e il gioco torna da solo al fotogramma di ciclo scritto nel file.
- 1.10.0: finestra "Regola la stamina..." (tempi, attesa, ripresa, Danger, resistenza per personaggio, barra con
  anteprima, colori, passaggio, ID uomini / donne). I numeri stanno in una tabella (0x7904000) separata dal codice.
- 1.11.0: stamina: fiatone (voce del personaggio) a meta' dell'animazione da stanco, a ogni giro; suono, punto e
  ripetizione nella finestra delle regolazioni.
- 1.14.0: gruppo "nemico_nostro": alcuni zombie (scelta con "Regola il nemico...") usano le animazioni di mp801_tbl.bin,
  gli altri restano normali. IA, colpi e prese dello zombie non cambiano.
- 1.13.0: passaggio dalla posa da stanco a quella da fermo ("Passaggio finale", 30 fotogrammi di partenza): il
  personaggio resta fermo finche' la fusione non e' finita, cosi' la corsa non la taglia. 0 = come prima.
- 1.12.0: stamina anche per i compagni, ognuno la sua (acceso / spento e consumo in % nella finestra). Prima i compagni
  usavano per errore la stessa stamina del giocatore: offline 0x4912BD vale l'indice di chi si sta aggiornando.
- patch=1: PCSX2 riscrive i byte a ogni frame, solo mentre e' caricato il modulo giusto.
- Il blocco tra le righe "reob_pnach_patcher: inizio / fine" viene riscritto a ogni salvataggio; il resto del
  file (altri cheat, blocco di daz2ob) resta com'e'.
- Con il 2.DAT (o l'1.DAT) originale indicato, ogni gruppo viene controllato sui byte originali.
- Avvisa se un altro gruppo dello stesso pnach scrive sugli stessi indirizzi (va acceso solo uno dei due).
"""
import json
import os
import re
import struct
import sys

__version__ = "1.14.0"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import reob_patcher as rp
except ImportError:
    rp = None

CRC = "BBB9D740"
GAMETITLE = "Biohazard Outbreak File 2 (NTSC-J SLPM-65692)"
BEGIN = "// ---- reob_pnach_patcher: inizio (riscritto dal patcher a ogni salvataggio) ----"
END = "// ---- reob_pnach_patcher: fine ----"
SETTINGS = os.path.join(HERE, "reob_pnach_patcher.json")
# condizione per modulo: (valore a 16 bit, indirizzo)
COND = {b"game.bin": (0x0003, 0x543004), b"demo.bin": (0x0002, 0x543004), b"submain.": (0x0001, 0x343004)}
MOD_NAME = {b"game.bin": "2.DAT", b"demo.bin": "1.DAT", b"submain.": "0.DAT"}
MOD_BASE = {b"game.bin": 0x543000, b"demo.bin": 0x543000, b"submain.": 0x343000}
SHARED = (b"game.bin", b"demo.bin")      # moduli che si danno il cambio a 0x543000 (servono le sentinelle)


def _w(x):
    return struct.pack("<I", x)


def _always(a, old):
    """bnez / beqz -> salto sempre (stesso bersaglio)"""
    return (a, _w(0x10000000 | (old & 0xFFFF)), _w(old))


def _never(a, old):
    """beqz / bnez -> mai (nop)"""
    return (a, _w(0), _w(old))


# Telecamera alle spalle (obsrvfun JP "14. Behind-the-back camera"): byte nuovi e originali (2.DAT). La riga a
# 0x594C2E dell'originale era una parola non allineata: qui sono i 2 byte alti dell'istruzione (beq -> b).
CAM_PATCHES = [(0x597380, b'\x01\x00\x04$', b';\x00\x01<'),
               (0x597384, b';\x00\x01<', b'\xf51$\xa0'),
               (0x597388, b'\xf51$\xa0', b';\x00\x01<'),
               (0x59738C, b';\x00\x01<', b'\x08\x00\xe0\x03'),
               (0x597390, b'\x08\x00\xe0\x03', b'\xd21 \xa0'),
               (0x597394, b'\xd21 \xa0', b'\x00\x00\x00\x00'),
               (0x594D0C, b'\x00\x00\x00\x00', b'%\x00 \xa2'),
               (0x5AA8E4, b'\x00\x00\x00\x00', b'\xe0E\x06\x0c'),
               (0x5952D0, b'\x08\x00\xe0\x03', b';\x00\x01<'),
               (0x5952D4, b'\x00\x00\x00\x00', b'\x04\x00\x03$'),
               (0x5AAB4C, b'\x08\x00\x00\x10', b'I\x00\x01<'),
               (0x5952A0, b'\x08\x00\xe0\x03', b';\x00\x01<'),
               (0x5952A4, b'\x00\x00\x00\x00', b'\x01\x00\x03$'),
               (0x594BBC, b'\x00\x00\x00\x00', b'\xf51 \xa0'),
               (0x5946F4, b'\x00\x00\x00\x00', b'\xf51 \xa0'),
               (0x594C2E, b'\x00\x10', b'\xa3\x10'),
               (0x594C40, b'\x00\x00\x00\x00', b'+\x00D\x10'),
               (0x594C70, b'\x00\x00\x00\x00', b'\x9c\x00b\x14'),
               (0x594C98, b'\x00\x00\x00\x00', b'\x13\x00b\x14'),
               (0x5AA6F8, b'\x00\x00\x00\x00', b'\x04\x00\x80\x10'),
               (0x594CE4, b'\x00\x00\x00\x00', b'%\x00 \xa2'),
               (0x594CEC, b'\x00\x00\x00\x00', b'%\x00 \xa2'),
               (0x594ED4, b'\x00\x00\x00\x00', b'%\x00 \xa2'),
               (0x594EDC, b'\x00\x00\x00\x00', b'\xf51 \xa0'),
               (0x594DA0, b'\x00\x00\x00\x00', b'%\x00 \xa2'),
               (0x594E14, b'\x00\x00\x00\x00', b'%\x00 \xa2'),
               (0x594E24, b'\x00\x00\x00\x00', b'%\x00 \xa2')]
# la distanza 0x7199E4 (-200, originale -105) la scrive la routine dell'interruttore (zoom)
CAM_FLAG = 0x342F48         # u16: 1 = telecamera alle spalle (RAM libera accanto a BANCHI / FZ / contatori)
CAM_TOG = 0x7901000         # routine dell'interruttore (RAM alta)
# routine dell'interruttore e dello stick destro (scripts/cam_asm.py): R3 inverte 0x342F48; con la telecamera accesa
# rotazione 0x342F4A += X*4 (0x31370C), inclinazione 0x342F4C += Y*2 (0x31370E, limite +-0x2000), zoom 0x342F4E
# (-140..+200, R2/L2 tenuti 0x3136E8, distanza -(200+Z) in 0x7199E4); stick destro (0xF00000), R2 e L2 (0xC0) tolti
# da 0x3135F0/F8, 0x313608, 0x491360; spenta: tutto a 0 e distanza originale -105.
_cam_tog = [0x3C010031, 0x8C2236E0, 0x30422000, 0x10400004, 0x3C010034, 0x94222F48, 0x38420001, 0xA4222F48, 0x94222F48, 0x1440000A, 0x00000000, 0xA4202F4A, 0xAC202F50, 0xA4202F4C, 0xA4202F4E, 0x3C18C2D2, 0x3C010072, 0xAC3899E4, 0x08173C64, 0x00000000, 0x3C010031, 0x8422370C, 0x00021080, 0x3C010034, 0x84382F4A, 0x0302C021, 0xA4382F4A, 0x3C010031, 0x8422370E, 0x00021040, 0x3C010034, 0x84382F4C, 0x0302C021, 0x2B19E000, 0x13200002, 0x00000000, 0x2418E000, 0x2B192001, 0x17200002, 0x00000000, 0x24182000, 0xA4382F4C, 0x3C010031, 0x8C2236E8, 0x3C010034, 0x84382F4E, 0x30590080, 0x13200002, 0x00000000, 0x27180004, 0x30590040, 0x13200002, 0x00000000, 0x2718FFFC, 0x2B19FF74, 0x13200002, 0x00000000, 0x2418FF74, 0x2B1900C9, 0x17200002, 0x00000000, 0x241800C8, 0xA4382F4E, 0x271800C8, 0x44980000, 0x46800020, 0x46000007, 0x3C010072, 0xE42099E4, 0x3C010031, 0x8C2235F0, 0x3C19FF0F, 0x3739FF3F, 0x00591024, 0xAC2235F0, 0x8C2235F8, 0x00591024, 0xAC2235F8, 0x8C223608, 0x00591024, 0xAC223608, 0x3C010049, 0x8C221360, 0x00591024, 0xAC221360, 0x3C010034, 0x08173C64, 0xAC202F50]
CAM_STUB = 0x7901200           # angoli della telecamera alle spalle: a1 (rotazione) += 0x342F4A, a0 = 0x342F4C, poi 0x343310
_cam_stub = [0x3C010034, 0x84232F4A, 0x00A32821, 0xAC302F50, 0x080D0CC4, 0x84242F4C]
# gruppi le cui patch "a interruttore" vengono scritte solo con il valore a 1 (altrimenti si rimette l'originale)
# chiamate a 0x343310 (matrice dagli angoli) della telecamera alle spalle 0x5AA6C0: inizio (0x5AA7F0) e ogni frame
# (0x5AA8D4) -> CAM_STUB
CAM_FRZ = 0x7901300            # fermo immagine: stick destro + compito della telecamera (0x342F50), poi 0x1AFB40
_cam_frz = [0x27BDFFF0, 0xFFBF0000, 0x3C010034, 0x90222F20, 0x10400038, 0x00000000, 0x3C010031, 0x8422370C, 0x00021080, 0x3C010034, 0x84382F4A, 0x0302C021, 0xA4382F4A, 0x3C010031, 0x8422370E, 0x00021040, 0x3C010034, 0x84382F4C, 0x0302C021, 0x2B19E000, 0x13200002, 0x00000000, 0x2418E000, 0x2B192001, 0x17200002, 0x00000000, 0x24182000, 0xA4382F4C, 0x3C010031, 0x8C2236E8, 0x3C010034, 0x84382F4E, 0x30590080, 0x13200002, 0x00000000, 0x27180004, 0x30590040, 0x13200002, 0x00000000, 0x2718FFFC, 0x2B19FF74, 0x13200002, 0x00000000, 0x2418FF74, 0x2B1900C9, 0x17200002, 0x00000000, 0x241800C8, 0xA4382F4E, 0x271800C8, 0x44980000, 0x46800020, 0x46000007, 0x3C010072, 0xE42099E4, 0x3C010034, 0x8C242F50, 0x10800003, 0x00000000, 0x0C16A9B0, 0x00000000, 0xDFBF0000, 0x0806BED0, 0x27BD0010]
CAM_HOOKS = [(0x5CEF7C, _w(0x0C000000 | (CAM_FRZ >> 2)), _w(0x0C06BED0)),    # ramo della pausa: jal 0x1AFB40
             (0x5AA7F0, _w(0x0C000000 | (CAM_STUB >> 2)), _w(0x0C0D0CC4)),
             (0x5AA8D4, _w(0x0C000000 | (CAM_STUB >> 2)), _w(0x0C0D0CC4))]
TOGGLED = {"telecamera_r3": (CAM_FLAG, [p[0] for p in CAM_PATCHES] + [p[0] for p in CAM_HOOKS])}
# scritture fatte solo con l'interruttore acceso (niente ripristino): modalita' della telecamera 1 = alle spalle
# (la impostava solo la routine 0x597380, chiamata dalle funzioni della telecamera, p.es. al cambio di stanza)
TOGGLED_FORCE = {"telecamera_r3": [(0x3B31F5, b"\x01")]}


# Stamina (1.10.0, sorgente stam_asm.py): blocco unico di codice a 0x7901400, numeri nella tabella STAM_CFG 0x7904000.
# Il gestore del giocatore in "modo 1" (tabella 2.DAT 0x71FB84, era 0x640870) passa da STAM_W, per tutti i giocatori
# (obj+2 == 0): anche i compagni offline, a cui l'IA preme i tasti. Compagno = obj+3 != 0 con 0x3137D2 == 0 (offline).
# Stato di ognuno a 0x7904100 + 0x20 * obj+3: +0 fatica (u32, 0 = piena), +4 timer da stanco, +6 attesa (u16), +8 stanco (2 = passaggio),
# +9 fiatone gia' suonato (u8), +C fotogramma precedente (float); azzerato quando si prepara lo scenario. Barra = giocatore
# 0x4912BD (0 offline, fuori dall'aggiornamento dei giocatori), rettangolo a 0x342F70.
# - Corsa = azione obj+9 6-8: fatica += consumo del personaggio (obj+0xBB0; in Danger, 0x5CA990 == 3, l'altra tabella; 0 =
#   si ricarica). Altrimenti, finita l'attesa, -= ricarica (azioni 3-8 cammino, le altre da fermo).
# - A MAX: personaggio fermo (sotto-stato 0x5B, rimesso a ogni frame) e animazione; il ciclo lo fa il gioco. Finisce dopo i
#   frame impostati, o subito se cambia il modo obj+8 (colpito, presa...). Poi 0x2050 e la stamina di
#   ripresa; per CFG+8E frame resta fermo mentre le pose si fondono (stato 2, durata pareggiata sui canali da 0x7901CC0).
# - Barra: aggancio ELF 0x1B3FA0 (disegno del 2D), rettangoli affiancati con 0x1AB530 (coordinate 640 x 448), fuori da
#   pausa, fermo immagine e menu (0x543004 == 3, 0x3137B6, 0x3137B2, 0x491364, 0x767254 come l'HUD di 70C1FE97).
# - File di animazioni in piu' mp800_tbl.bin (formato dei pl0N_pc_000 + firma 0x5453 a +2), tabella nostra 0x7902000:
#   0x7901780 animazione: obj+0x51C = tabella nostra solo durante 0x5A4FF0(obj, {0x20, ID, ID}); senza file 0x2050
#   0x79018F0 fiatone: quando il fotogramma obj+0x1E4 supera obj+0x1E8 (fine) * punto -> 0x1B83F0(obj, voce + rand % varianti)
#   0x7901A00 carica (al posto di jal 0x1D88C0 a 0x5BEF7C e 0x5BF1F4): 0x1D3390(nome) + 0x1D8780 se la firma c'e'
#   0x7901AA0 libera (al posto di jal 0x1B1A60 a 0x1B1DF8, fine scenario): 0x1B18F0
#   0x7901AD0 azzera (al posto di jal 0x1B1EA0 a 0x5BE918, avvio del 2.DAT): 0x1B1E80
STAM_W = 0x7901400
STAM_D = 0x7901B40
STAM_CFG = 0x7904000
STAM_MAX = 3600000
STAM_CHARS = ("Kevin", "Mark", "Jim", "George", "David", "Alyssa", "Yoko", "Cindy")      # ordine di obj+0xBB0
STAM_DEFAULT = {"corsa": "6", "fermo": "3", "ricarica": "5", "ricarica_cammino": "5", "attesa": "0", "ripresa": "20",
                "danger": "0", "resistenza": ["100"] * 8,
                "barra": "1", "x": "220", "y": "408", "larghezza": "200", "altezza": "8", "soglia": "30",
                "c_piena": "#00C000", "c_bassa": "#C0C000", "c_stanco": "#500000", "c_fondo": "#202020",
                "fusione": "8", "uscita": "30", "id_m": "3E8", "id_f": "3E8",
                "suono": "corsa", "voce": "8", "varianti": "2", "punto": "50", "ripeti": "1",
                "compagni": "1", "consumo_compagni": "70"}
STAM_SOUNDS = {"nessuno": (0, 0), "corsa": (8, 2), "ferito": (0xA, 2)}     # (voce base, varianti) come suoni.txt; "voce" = libera
STAM_LABEL = {"corsa": "Secondi di corsa", "fermo": "Secondi da stanco", "ricarica": "Ricarica da fermo",
              "ricarica_cammino": "Ricarica camminando", "attesa": "Attesa prima della ricarica",
              "ripresa": "Stamina alla ripresa", "danger": "In Danger", "barra": "Barra visibile", "x": "Barra x",
              "y": "Barra y", "larghezza": "Barra larghezza", "altezza": "Barra altezza", "soglia": "Soglia barra bassa",
              "c_piena": "Colore piena", "c_bassa": "Colore bassa", "c_stanco": "Colore da stanco",
              "c_fondo": "Colore fondo", "fusione": "Passaggio iniziale", "uscita": "Passaggio finale", "id_m": "ID uomini", "id_f": "ID donne",
              "suono": "Suono", "voce": "Voce", "varianti": "Varianti", "punto": "Quando", "ripeti": "Ripeti",
              "compagni": "Compagni", "consumo_compagni": "Consumo dei compagni"}
_stam_x = [
    0x90880002, 0x1500006E, 0x00000000, 0x908B0003, 0x3C190790, 0x316B0007, 0x000B5940, 0x01795821,
    0x8F2F4000, 0x11E00066, 0x90890003, 0x11200006, 0x3C0A0031, 0x914A37D2, 0x15400003, 0x972A408C,
    0x1140005F, 0x00000000, 0x90880008, 0x24090001, 0x11090007, 0x00000000, 0x916C4108, 0x11800058,
    0x8F28400C, 0xA1604108, 0x0819021C, 0xAD684100, 0x27BDFFD0, 0xAFBF0020, 0xAFA40010, 0x916C4108,
    0x15800051, 0x00000000, 0x908E0009, 0x25CEFFFA, 0x2DCF0003, 0x11E0002F, 0x00000000, 0x0C172A64,
    0x90840003, 0x8FA40010, 0x908B0003, 0x3C190790, 0x316B0007, 0x000B5940, 0x01795821, 0x908E0BB0,
    0x31CE0007, 0x000E7080, 0x032E7021, 0x908F0003, 0x11E00005, 0x3C0F0031, 0x91EF37D2, 0x15E00002,
    0x00000000, 0x25CE0080, 0x240F0003, 0x144F0002, 0x8DD84020, 0x8DD84040, 0x13000016, 0x8D6D4100,
    0x01B86821, 0x972E4012, 0xA56E4106, 0x8F2F4000, 0x01AFC02B, 0x17000024, 0x00000000, 0xAD6F4100,
    0x240E0001, 0xA16E4108, 0xA1604109, 0xAD60410C, 0xA5604106, 0x972E4010, 0xA56E4104, 0x0DE405E0,
    0x24080001, 0x8FA40010, 0x2408005B, 0x10000019, 0xA088000A, 0x908B0003, 0x3C190790, 0x316B0007,
    0x000B5940, 0x01795821, 0x956E4106, 0x11C00003, 0x25CEFFFF, 0x1000000D, 0xA56E4106, 0x908E0009,
    0x25CEFFFD, 0x2DCE0006, 0x15C00002, 0x8F2F4008, 0x8F2F4004, 0x8D6D4100, 0x01AFC02B, 0x13000002,
    0x01AF6823, 0x00006825, 0xAD6D4100, 0x0C19021C, 0x8FA40010, 0x8FBF0020, 0x03E00008, 0x27BD0030,
    0x0819021C, 0x00000000, 0x24090002, 0x1589000C, 0x2408005B, 0x95684104, 0x2508FFFF, 0x1D000007,
    0xA5684104, 0xA1604108, 0x90890009, 0x1520FFEF, 0x2408000A, 0x1000FFED, 0xA088000A, 0x2408000A,
    0xA0800009, 0xA088000A, 0xAC8000C0, 0xAC8000C4, 0xAC8000C8, 0x94880546, 0x3508001F, 0xA4880546,
    0x240800FF, 0x0C18EC64, 0xA0880032, 0x8FA40010, 0x908B0003, 0x3C190790, 0x316B0007, 0x000B5940,
    0x01795821, 0x916C4108, 0x258CFFFE, 0x15800007, 0x00000000, 0x10400019, 0x00000000, 0x0DE405C0,
    0x00000000, 0x10000015, 0x00000000, 0x10400009, 0x00000000, 0x0DE405E0, 0x24080000, 0x8FA40010,
    0x908B0003, 0x3C190790, 0x316B0007, 0x000B5940, 0x01795821, 0x95684104, 0x2508FFFF, 0x1900000E,
    0xA5684104, 0x0DE405B3, 0x8FA40010, 0x0DE4063C, 0x8FA40010, 0x1000FFBF, 0x00000000, 0x0DE405B3,
    0x8FA40010, 0x1000FFBB, 0x00000000, 0x3C083F80, 0x08157AC0, 0x44886000, 0x9729408E, 0xA5694104,
    0x0009482B, 0x00094840, 0xA1694108, 0x8F28400C, 0x0DE405C0, 0xAD684100, 0x1000FFAE, 0x00000000,
    0x27BDFFE0, 0xAFBF0010, 0x8FA40030, 0x24080001, 0xA0880008, 0xA0800009, 0xA088000A, 0x0C18EC50,
    0xA080000B, 0x8FA40030, 0x44806000, 0x3C080790, 0x9508408E, 0x15000002, 0x00000000, 0x2408000A,
    0x44886800, 0x00000000, 0x46806B60, 0x0C1692FC, 0x24052050, 0x0C157BEC, 0x8FA40030, 0x0DE40730,
    0x8FA40030, 0x8FBF0010, 0x03E00008, 0x27BD0020, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x27BDFFD0, 0xAFBF0020, 0x8FA40040, 0x1100000A, 0x24080001, 0xA0880008, 0xA0800009, 0xA088000A,
    0xA080000B, 0xAC8000C0, 0xAC8000C4, 0x0C18EC50, 0xAC8000C8, 0x8FA40040, 0x3C090790, 0x35292000,
    0x91280001, 0x1100001C, 0x00000000, 0x0DE40630, 0x00000000, 0x11000018, 0x00000000, 0x0C157BFC,
    0x00000000, 0x8FA40040, 0x3C090790, 0x35292000, 0x8C8A051C, 0xAFAA0014, 0xAC89051C, 0x24080020,
    0xAFA80018, 0x97A80010, 0xA7A8001C, 0xA7A8001E, 0x27A50018, 0x44806000, 0x3C080790, 0x8D084018,
    0x0C1693FC, 0x44886800, 0x8FA40040, 0x8FAA0014, 0x10000007, 0xAC8A051C, 0x24052050, 0x44806000,
    0x3C080790, 0x8D084018, 0x0C1692FC, 0x44886800, 0x0C157BEC, 0x8FA40040, 0x8FBF0020, 0x03E00008,
    0x27BD0030, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x3C0A0790, 0x90880BB1, 0x11000002, 0x95484014, 0x95484016, 0xA7A80010, 0x00084040, 0x01094021,
    0x03E00008, 0x95080FA4, 0x00000000, 0x00000000, 0x908B0003, 0x3C190790, 0x316B0007, 0x000B5940,
    0x01795821, 0xC560410C, 0xC48101E4, 0xE561410C, 0x97284082, 0x11000022, 0xC48201E8, 0xC7234088,
    0x46031082, 0x00000000, 0x46020034, 0x00000000, 0x4500001B, 0x00000000, 0x46011036, 0x00000000,
    0x45000017, 0x97294084, 0x15200003, 0x916A4109, 0x15400013, 0x00000000, 0x240A0001, 0xA16A4109,
    0x27BDFFE0, 0xAFBF0010, 0xAFA40000, 0x0C06B970, 0x24040001, 0x3C190790, 0x97284082, 0x3042FFFF,
    0x0048001B, 0x00004810, 0x97254080, 0x00A92821, 0x0C06E0FC, 0x8FA40000, 0x8FBF0010, 0x27BD0020,
    0x03E00008, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x27BDFFE0, 0xAFBF0010, 0x3C040790, 0x34844100, 0x00002825, 0x0C041F1C, 0x24060100, 0x0C076230,
    0x00000000, 0x3C080790, 0x91082001, 0x15000013, 0x3C040790, 0x34841B10, 0x3C050031, 0x8CA537FC,
    0x3C060002, 0x34C60001, 0x0C074CE4, 0x00003825, 0x1040000A, 0x3C040031, 0x8C8437FC, 0x94880002,
    0x34095453, 0x15090005, 0x3C050790, 0x34A52000, 0x00403025, 0x0C0761E0, 0x00003825, 0x8FBF0010,
    0x03E00008, 0x27BD0020, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x27BDFFE0, 0xAFBF0010, 0x3C040790, 0x0C06C63C, 0x34842000, 0x8FBF0010, 0x0806C698, 0x27BD0020,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x27BDFFE0, 0xAFBF0010, 0x3C040790, 0x0C06C7A0,
    0x34842000, 0x8FBF0010, 0x0806C7A8, 0x27BD0020, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x61746164, 0x6D6F725C, 0x746F6D5C, 0x5C6E6F69,
    0x79616C70, 0x6D5C7265, 0x30303870, 0x6C62745F, 0x6E69622E, 0x00000000, 0x00000000, 0x00000000,
    0x3C080054, 0x95093004, 0x240A0003, 0x152A0057, 0x3C080031, 0x910937B6, 0x11200054, 0x910937B2,
    0x15200052, 0x3C080049, 0x91091364, 0x1520004F, 0x3C080076, 0x91097254, 0x1520004C, 0x00000000,
    0x3C180790, 0x8F0F4000, 0x11E00048, 0x97094068, 0x11200046, 0x3C0B0049, 0x916B12BD, 0x316B0007,
    0x000B5940, 0x01785821, 0x8D6D4100, 0x916C4108, 0x3C0B0034, 0x240A0002, 0x152A0003, 0x00000000,
    0x11A0003A, 0x00000000, 0x27BDFFC0, 0xAFBF0030, 0xAFA40000, 0xAFA50004, 0xAFA60008, 0xAFA7000C,
    0xAFAC0028, 0x97084060, 0xA5682F70, 0x97094062, 0xA5692F72, 0x970A4066, 0x012A4821, 0xA5692F76,
    0x01ED6823, 0x970E4064, 0x01AE0019, 0x00007012, 0x01CF001B, 0x00007012, 0xAFAE0024, 0x01C87021,
    0xAFAE0020, 0x8FA90024, 0x19200009, 0xA56E2F74, 0x8F09406C, 0x01A9482B, 0x11200002, 0x8F084070,
    0x8F084074, 0xAD682F78, 0x0C06AD4C, 0x25642F70, 0x3C0B0034, 0x3C180790, 0x8FAE0020, 0xA56E2F70,
    0x97084060, 0x97094064, 0x01094021, 0xA5682F74, 0x01C8482A, 0x11200007, 0x8FA90028, 0x11200002,
    0x8F08407C, 0x8F084078, 0xAD682F78, 0x0C06AD4C, 0x25642F70, 0x8FBF0030, 0x8FA40000, 0x8FA50004,
    0x8FA60008, 0x8FA7000C, 0x27BD0040, 0x27BDFFD0, 0x0806CFEA, 0x3C010031, 0x00000000, 0x00000000,
    0x3C190790, 0x9728408E, 0x11000017, 0x3C090031, 0x912937AC, 0x11200002, 0x00000000, 0x00084042,
    0x25090001, 0x2508FFFF, 0x1900000F, 0x44890000, 0x3C093F80, 0x46800020, 0x44890800, 0x240A0005,
    0x46000803, 0x908B01F1, 0x316B0008, 0x11600004, 0x254AFFFF, 0xE48001F4, 0xE48001F8, 0xA48801FC,
    0x1540FFF8, 0x24840020, 0x03E00008,]


def stamina_config(st=None):
    """impostazioni complete (testo): valori di partenza + quelli salvati, anche dalle versioni precedenti"""
    old = dict((load_settings() if st is None else st).get("stamina", {}))
    c = dict(STAM_DEFAULT)
    if "anim_id" in old:                                          # 1.9.x
        old.setdefault("id_m", old["anim_id"])
        old.setdefault("id_f", old["anim_id"])
    if "ricarica" in old:
        old.setdefault("ricarica_cammino", old["ricarica"])
    c.update({k: v for k, v in old.items() if k in STAM_DEFAULT})
    r = c["resistenza"]
    c["resistenza"] = list(r) if isinstance(r, list) and len(r) == 8 else ["100"] * 8
    return c


def stamina_params(cfg=None):
    """impostazioni -> numeri controllati (ValueError con il nome del campo sbagliato)"""
    c = dict(STAM_DEFAULT)
    c.update(stamina_config() if cfg is None else cfg)

    def num(v, lab, lo, hi):
        try:
            x = float(str(v).strip().replace(",", "."))
        except ValueError:
            x = None
        if x is None or not lo <= x <= hi:
            raise ValueError("Stamina, '%s': serve un numero da %g a %g (scritto: %s)" % (lab, lo, hi, v))
        return x

    def n(k, lo, hi):
        return num(c[k], STAM_LABEL[k], lo, hi)

    def ident(k):
        try:
            x = int(str(c[k]).strip(), 16)
        except ValueError:
            x = 0
        if not 0 < x < 0x7D0:
            raise ValueError("Stamina, '%s': serve un ID esadecimale da 1 a 7CF (scritto: %s)" % (STAM_LABEL[k], c[k]))
        return x

    def color(k):
        m = re.match(r"#?([0-9A-Fa-f]{2})([0-9A-Fa-f]{2})([0-9A-Fa-f]{2})$", str(c[k]).strip())
        if not m:
            raise ValueError("Stamina, '%s': serve un colore come #00C000 (scritto: %s)" % (STAM_LABEL[k], c[k]))
        r, g, b = (int(x, 16) for x in m.groups())
        return 0x80000000 | b << 16 | g << 8 | r
    per_f = STAM_MAX / 60.0
    drain = [per_f / n("corsa", 1, 60) * 100 / num(r, "Resistenza di " + STAM_CHARS[i], 10, 1000)
             for i, r in enumerate(c["resistenza"])]
    dang = n("danger", 0, 1000)
    comp = n("consumo_compagni", 1, 1000) / 100
    w, h = int(n("larghezza", 4, 640)), int(n("altezza", 1, 100))
    x, y = int(n("x", 0, 636)), int(n("y", 0, 447))
    if x + w > 640 or y + h > 448:
        raise ValueError("Stamina: la barra esce dallo schermo (640 x 448)")
    if c["suono"] in STAM_SOUNDS:
        snd = STAM_SOUNDS[c["suono"]]
    else:
        try:
            vo = int(str(c["voce"]).strip(), 16)
        except ValueError:
            vo = -1
        if not 0 <= vo < 0x80:
            raise ValueError("Stamina, 'Voce': serve un ID esadecimale da 0 a 7F (scritto: %s)" % c["voce"])
        snd = (vo, int(n("varianti", 1, 8)))
    return {"COMP": int(str(c["compagni"]) == "1"), "DRAINC": [int(round(d * comp)) for d in drain],
            "DRAINDC": [int(round(d * comp * dang / 100)) for d in drain], "SND": snd, "SNDP": n("punto", 1, 99) / 100, "SNDR": int(str(c["ripeti"]) == "1"), "MAX": STAM_MAX, "REG": int(round(per_f / n("ricarica", 0.5, 120))),
            "REGW": int(round(per_f / n("ricarica_cammino", 0.5, 120))),
            "RESTART": int(round(STAM_MAX * (1 - n("ripresa", 1, 100) / 100))),
            "TIRED": int(round(60 * n("fermo", 0.5, 60))), "DELAY": int(round(60 * n("attesa", 0, 60))),
            "IDM": ident("id_m"), "IDF": ident("id_f"), "BLEND": n("fusione", 0, 60), "OUT": int(round(n("uscita", 0, 120))),
            "DRAIN": [int(round(d)) for d in drain], "DRAIND": [int(round(d * dang / 100)) for d in drain],
            "BAR": (x, y, w, h), "VIS": int(n("barra", 0, 2)), "LOW": int(round(STAM_MAX * n("soglia", 0, 100) / 100)),
            "COL": [color(k) for k in ("c_piena", "c_bassa", "c_stanco", "c_fondo")]}


def stamina_cfg_bytes(p):
    """tabella STAM_CFG (0xE0 byte), vedi stam_asm.py"""
    return (struct.pack("<4I4Hf4x", p["MAX"], p["REG"], p["REGW"], p["RESTART"], p["TIRED"], p["DELAY"], p["IDM"], p["IDF"],
                        p["BLEND"]) + struct.pack("<8I8I", *(p["DRAIN"] + p["DRAIND"])) +
            struct.pack("<4H2HI4I", *(tuple(p["BAR"]) + (p["VIS"], 0, p["LOW"]) + tuple(p["COL"]))) +
            struct.pack("<4Hf", p["SND"][0], p["SND"][1], p["SNDR"], 0, p["SNDP"]) +
            struct.pack("<2H16x16I", p["COMP"], p["OUT"], *(p["DRAINC"] + p["DRAINDC"])))


def stamina_writes(cfg=None):
    code = b"".join(_w(x) for x in _stam_x)
    tab = stamina_cfg_bytes(stamina_params(cfg))

    def jal(a):
        return _w(0x0C000000 | (a >> 2))
    return [(STAM_CFG, tab, b"\0" * len(tab)),
            (STAM_W, code, b"\0" * len(code)),
            (0x71FB84, _w(STAM_W), _w(0x00640870)),
            (0x5BEF7C, jal(0x7901A00), jal(0x1D88C0)),
            (0x5BF1F4, jal(0x7901A00), jal(0x1D88C0)),
            (0x5BE918, jal(0x7901AD0), jal(0x1B1EA0)),
            (0x1B1DF8, jal(0x7901AA0), jal(0x1B1A60)),
            (0x1B3FA0, _w(0x08000000 | (STAM_D >> 2)) + _w(0), _w(0x27BDFFD0) + _w(0x3C010031))]


# Nemico nostro (1.14.0, sorgente nem_asm.py): zombie (tipo 1) con le animazioni di mp801_tbl.bin (formato dei banchi nemici,
# 8 sezioni da 100 ID, 2 canali, firma 0x5453 a +2; contiene solo gli ID da cambiare).
#   0x7905000 / 0x7905020 carica (dopo 0x1D8A50 a 0x5BEF88 e 0x66B980 a 0x5BF1FC): 0x1D3390(nome) + 0x1D87A0 -> tabella 0x7906000
#   0x79050C0 libera (0x1B1E00, fine scenario), 0x7905100 azzera (0x5BE920, avvio del 2.DAT)
#   0x7905140 / 0x7905150 creazione del nemico (al posto di sw v1,0x51C a 0x696AE4 e 0x696FDC): se e' uno dei nostri, copia la
#   tabella dello zombie in 0x7907000, ci mette sopra gli ID del nostro banco e la assegna a obj+0x51C
#   0x7905300 quali: 0 tutti, 1 uno si' e uno no (numero del nemico pari), 2 il primo zombie di ogni stanza
NEM_W = 0x7905000
NEM_CFG = 0x7905300
NEM_MODES = ("tutti gli zombie", "uno si' e uno no", "il primo di ogni stanza")
_nem_x = [
    0x27BDFFE0, 0xAFBF0010, 0x0C076294, 0x00000000, 0x09E4140C, 0x00000000, 0x00000000, 0x00000000,
    0x27BDFFE0, 0xAFBF0010, 0x0C19AE60, 0x00000000, 0x3C080790, 0x91086001, 0x15000014, 0x3C040790,
    0x34845310, 0x3C050031, 0x8CA537FC, 0x3C060002, 0x34C60001, 0x0C074CE4, 0x00003825, 0x1040000B,
    0x3C040031, 0x8C8437FC, 0x94880002, 0x24095453, 0x15090006, 0x3C050790, 0x34A56000, 0x00403025,
    0x240700C8, 0x0C0761E8, 0x00004025, 0x8FBF0010, 0x03E00008, 0x27BD0020, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x27BDFFE0, 0xAFBF0010, 0x3C040790, 0x0C06C638, 0x34846004, 0x3C040790, 0xAC806000, 0x8FBF0010,
    0x0806C6F4, 0x27BD0020, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x27BDFFE0, 0xAFBF0010, 0x3C040790, 0x34846000, 0x00002825, 0x0C041F1C, 0x24060C84, 0x8FBF0010,
    0x0806C3B0, 0x27BD0020, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x09E41455, 0x02A0C825, 0x00000000, 0x00000000, 0x0260C825, 0xAF23051C, 0x93280003, 0x24090001,
    0x1509001D, 0x3C180790, 0x93086001, 0x1100001A, 0x93085300, 0x1100001A, 0x3C0A0076, 0x254A0630,
    0x240B0002, 0x110B000A, 0x028A6023, 0x000C6142, 0x240D0003, 0x018D001B, 0x00006012, 0x318C0001,
    0x1580000D, 0x00000000, 0x1000000D, 0x00000000, 0x928D0022, 0x02807025, 0x25CEFFA0, 0x01CA782B,
    0x15E00007, 0x91CF0022, 0x15ED0005, 0x91CF0002, 0x15E9FFF9, 0x00000000, 0x03E00008, 0x00000000,
    0x370A7000, 0x370B6004, 0x8C680000, 0xAD480000, 0xAF2A051C, 0x246C0004, 0x254A0004, 0x240D0640,
    0x95680000, 0x15000002, 0x256B0002, 0x95880000, 0xA5480000, 0x258C0002, 0x25ADFFFF, 0x15A0FFF8,
    0x254A0002, 0x03E00008, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x61746164, 0x6D6F725C, 0x746F6D5C, 0x5C6E6F69,
    0x79616C70, 0x6D5C7265, 0x31303870, 0x6C62745F, 0x6E69622E,]


def nemico_config():
    """0, 1 o 2 (NEM_MODES)"""
    try:
        v = int(load_settings().get("nemico", {}).get("quali", 1))
    except (TypeError, ValueError, AttributeError):
        v = 1
    return v if 0 <= v < len(NEM_MODES) else 1


def nemico_writes(mode=1):
    x = list(_nem_x)
    x[(NEM_CFG - NEM_W) // 4] = mode
    code = b"".join(_w(v) for v in x)

    def jal(a):
        return _w(0x0C000000 | (a >> 2))
    return [(NEM_W, code, b"\0" * len(code)),
            (0x5BEF88, jal(0x7905000), jal(0x1D8A50)),
            (0x5BF1FC, jal(0x7905020), jal(0x66B980)),
            (0x5BE920, jal(0x7905100), jal(0x1B0EC0)),
            (0x1B1E00, jal(0x79050C0), jal(0x1B1BD0)),
            (0x696AE4, jal(0x7905140), _w(0xAEA3051C)),
            (0x696FDC, jal(0x7905150), _w(0xAE63051C))]


# Gruppi solo pnach. In ogni lettore di filmati il gioco chiede l'interruttore di debug 0x0E (0x1B7A70, sempre 0):
# se fosse acceso salterebbe il filmato come se fosse finito. Qui il salto e' forzato solo nei punti scelti.
EXTRA_GROUPS = [
    ("salta_intro", "1.DAT: salta l'intro all'avvio",
     "Salta il filmato d'introduzione (PS2opening.sfd) come se premessi Start: parte e si chiude subito con la "
     "dissolvenza del gioco, poi arriva il titolo (PRESS START). Le immagini prima (avviso, loghi) restano. "
     "Stato dell'intro 0x54FE60: non aspetta i 150 frame iniziali (0x54FF48) e il salto con Start e' sempre preso (0x54FF84).",
     [_never(0x54FF48, 0x1C400008), _never(0x54FF84, 0x10600014)], b"demo.bin"),
    ("vai_al_menu", "1.DAT: dall'avvio dritto al menu principale",
     "Quando il menu parte nello stato d'attrazione (intro, demo) fa subito il passaggio che fa il titolo dopo i due "
     "Start: chiude il filmato e lo stream audio, poi menu principale. Niente intro e niente PRESS START. La memory "
     "card si carica prima, come sempre; avviso e loghi restano. Dal menu principale indietro c'e' ancora il titolo "
     "(se resti fermo li' e parte la demo, torna al menu principale). Aggancio 0x543314, codice in RAM 0x7900000.",
     [(0x543314, _w(0x0DE40000), _w(0x0C150CD4)), (0x7900000, b"\xe0\xff\xbd'\x10\x00\xbf\xff\x00\x00\xb0\xff-\x80\x80\x00X5\r\x0c\x00\x00\x00\x00\xf8\xb6\x06\x0c\x00\x00\x00\x00\xa8\xe8\x06\x0c\x03\x00\x04$\xac\xee\x06\x0c\x00\x00\x00\x00h\x00\x00\xae\x02\x00\x02$\x00\x00\x02\xa2\x01\x00\x00\xa2\x02\x00\x00\xa2\x08\x00\x00\xa6\x10\x00\xbf\xdf\x00\x00\xb0\xdf\x08\x00\xe0\x03 \x00\xbd'", b"\0" * 88)], b"demo.bin"),
    ("telecamera_r3", "2.DAT: telecamera alle spalle con R3",
     "In partita R3 accende e spegne la telecamera alle spalle del personaggio (codice obsrvfun JP 14). Con la "
     "telecamera accesa lo stick destro la gira intorno al personaggio e la alza / abbassa, e non fa partire "
     "l'ad-lib; R2 avvicina e L2 allontana (e non fanno altro mentre e' accesa); R3 fa ancora partire l'ad-lib. Spegnendola la rotazione torna a zero. In pausa R3 non la cambia. Nel fermo "
     "immagine L3 (gruppo fermo_l3) lo stick destro gira la telecamera anche a gioco fermo. Interruttore a 0x342F48 (resta com'era "
     "tra uno scenario e l'altro). Aggancio 0x5CEFB8 (aggiornamento della partita), routine in RAM 0x7901000.",
     [(0x5CEFB8, _w(0x0C000000 | (CAM_TOG >> 2)), _w(0x0C173C64)),
      (CAM_TOG, b"".join(_w(x) for x in _cam_tog), b"\0" * (4 * len(_cam_tog))),
      (CAM_STUB, b"".join(_w(x) for x in _cam_stub), b"\0" * (4 * len(_cam_stub))),
      (CAM_FRZ, b"".join(_w(x) for x in _cam_frz), b"\0" * (4 * len(_cam_frz)))] +
     [(a, n, o) for a, n, o in CAM_PATCHES] + list(CAM_HOOKS), b"game.bin"),
    ("stamina", "2.DAT: stamina (correndo si stanca)",
     "Il tuo personaggio e, se vuoi, i compagni: correndo la stamina scende, camminando o da fermo si ricarica; a zero si ferma qualche "
     "secondo con l'animazione da stanco di mp800_tbl.bin (va messo nell'ISO al posto di mp800_tbl in romdata.afs; se manca "
     "usa l'animazione da fermo). Se viene colpito la stanchezza finisce subito. Barra (solo la tua) in basso. Tutti i numeri si cambiano "
     "con 'Regola la stamina...'.",
     stamina_writes({}), b"game.bin"),
    ("nemico_nostro", "2.DAT: nemico nostro (zombie con animazioni nostre)",
     "Alcuni zombie usano le animazioni di mp801_tbl.bin (va messo nell'ISO al posto di mp801_tbl in romdata.afs; se manca "
     "restano zombie normali). Il banco contiene solo gli ID da cambiare: tutto il resto (IA, colpi, prese) e' dello zombie. "
     "Quali zombie si sceglie con 'Regola il nemico...'.",
     nemico_writes(), b"game.bin"),
    ("salta_fmv_scenari", "0.DAT: salta i filmati in partita",
     "Durante la partita (2.DAT caricato) salta tutti i filmati: le scene degli scenari (lettore 0x34D220) non partono, "
     "la domanda 'filmato finito?' (0x34D9D0) risponde subito si' e il ciclo dei filmati (0x34D600) ferma quelli gia' "
     "partiti (finale, morte, continue...). Nel menu rimette i byte originali: titolo ed extra non cambiano. "
     "Voci e musica a parte (ADX) non cambiano. Da provare in gioco.",
     [_always(0x34D23C, 0x1440007A), _never(0x34D7D4, 0x10400004), _never(0x34D9E0, 0x10400003)], b"submain."),
]
# gruppi dello 0.DAT attivi solo con un certo modulo a 0x543000: {gruppo: (modulo attivo, modulo in cui si ripristina)}
WHEN = {"salta_fmv_scenari": (b"game.bin", b"demo.bin")}


def refresh_stamina(cfg=None):
    """riscrive le patch del gruppo stamina con i numeri delle impostazioni"""
    for i, g in enumerate(EXTRA_GROUPS):
        if g[0] == "stamina":
            EXTRA_GROUPS[i] = g[:3] + (stamina_writes(cfg),) + g[4:]
        elif g[0] == "nemico_nostro":
            EXTRA_GROUPS[i] = g[:3] + (nemico_writes(nemico_config()),) + g[4:]


def all_groups():
    _need_rp()
    return [tuple(g[:4]) + (g[4] if len(g) > 4 else b"game.bin",) for g in rp.GROUPS] + list(EXTRA_GROUPS)


def all_ids():
    return [g[0] for g in all_groups()]


def grp(gid):
    for g in all_groups():
        if g[0] == gid:
            return g
    raise KeyError(gid)


def gfile(gid):
    return grp(gid)[4]


def is_extra(gid):
    return any(g[0] == gid for g in EXTRA_GROUPS)


def gstate(buf, gid):
    """come reob_patcher.state, anche per i gruppi solo pnach e per lo 0.DAT"""
    if not is_extra(gid):
        return rp.state(buf, gid)
    if bytes(buf[0x20:0x28]) != gfile(gid):
        return "other"
    base = MOD_BASE[gfile(gid)]
    n_o = n_a = 0
    for a, new, old in grp(gid)[3]:
        if not 0 <= a - base < len(buf):
            continue                         # zona di codice fuori dal file (RAM alta)
        cur = bytes(buf[a - base:a - base + len(new)])
        if len(cur) < len(new):
            return "bad"
        if cur == new:
            n_a += 1
        elif cur == old:
            n_o += 1
        else:
            return "conflict"
    return "orig" if n_a == 0 else "applied" if n_o == 0 else "partial"
MAX_COND = 0xFD          # righe per pezzo (le condizioni esterne contano anche quelle interne)
SENT_RANGE = 0x4000      # distanza massima della sentinella dalla patch (le zone di codice nuove stanno tra gli zeri)


# ------------------------------------------------------------------------------------------------ impostazioni
def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(upd):
    d = load_settings()
    d.update(upd)
    with open(SETTINGS, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)


# ------------------------------------------------------------------------------------------------ righe del pnach
def _need_rp():
    if rp is None:
        raise RuntimeError("Manca reob_patcher.py nella cartella di reob_pnach_patcher.py (%s)." % HERE)


def split_writes(addr, data):
    """byte -> [(tipo extended 0/1/2, indirizzo, valore)] con parole a 32 bit dove l'allineamento lo permette"""
    out, i, n = [], 0, len(data)
    while i < n:
        a = addr + i
        if a % 4 == 0 and n - i >= 4:
            out.append((2, a, struct.unpack_from("<I", data, i)[0])); i += 4
        elif a % 2 == 0 and n - i >= 2:
            out.append((1, a, struct.unpack_from("<H", data, i)[0])); i += 2
        else:
            out.append((0, a, data[i])); i += 1
    return out


def _fmt(t, a, v):
    return "patch=1,EE,%X%07X,extended,%08X" % (t, a & 0x0FFFFFFF, v)


def protected_ranges():
    """indirizzi che nessuna sentinella puo' usare: tutte le patch di tutti i gruppi, la tabella suoni, l'intestazione"""
    _need_rp()
    out = set(range(0x543000, 0x543030))
    for g in all_ids():
        for p in grp(g)[3]:
            out.update(range(p[0], p[0] + len(p[1])))
    out.update(range(rp.SND_TBL, rp.TBL_END))
    return out


def _hw(buf, a):
    o = a - rp.BASE
    return struct.unpack_from("<H", buf, o)[0] if 0 <= o and o + 2 <= len(buf) else None


def find_sentinel(mod, lo, hi, bufs, prot, side):
    """halfword prima (side < 0) o dopo (side > 0) di [lo, hi) nel modulo mod: non toccata da nessun gruppo, != 0 e
    diversa dall'altro modulo. Con una sentinella per lato la patch e' scritta solo se tutta la zona tra le due e'
    gia' del modulo giusto (anche a caricamento in corso)."""
    buf = bufs[mod]
    others = [b for m, b in bufs.items() if m != mod]
    for d in range(0, SENT_RANGE, 2):
        a = ((hi + 1) & ~1) + d if side > 0 else ((lo & ~1) - 2 - d)
        if side < 0 and a < 0x543030:
            return None             # inizio del modulo: fa da sentinella l'ID nell'intestazione
        if True:
            if a in prot or a + 1 in prot:
                continue
            v = _hw(buf, a)
            if not v:
                continue
            if any(_hw(o, a) == v for o in others):
                continue
            return a, v
    raise ValueError("nessuna sentinella %s 0x%X nel %s" % ("dopo" if side > 0 else "prima di", lo, MOD_NAME[mod]))


def cond_lines(mod, writes, bufs, prot, extra=None):
    """righe condizionate al modulo (ID) e alle due sentinelle, a pezzi da al massimo 253"""
    val, at = COND[mod]
    L = []
    for k in range(0, len(writes), MAX_COND):
        part = writes[k:k + MAX_COND]
        lo = part[0][1]
        hi = part[-1][1] + (4 if part[-1][0] == 2 else 2 if part[-1][0] == 1 else 1)
        inside = mod in bufs and 0 <= lo - MOD_BASE[mod] < len(bufs[mod])
        if mod in SHARED and inside:
            low = find_sentinel(mod, lo, hi, bufs, prot, -1)
            ha, hv = find_sentinel(mod, lo, hi, bufs, prot, +1)
            conds = [(val, at)] + ([low[::-1]] if low else []) + [(hv, ha)]
        else:
            conds = [(val, at)]              # 0.DAT: sempre caricato, basta l'ID
        if extra:
            conds = conds + [extra]
        for i, (cv, ca) in enumerate(conds):
            L.append("patch=1,EE,E0%02X%04X,extended,%08X" % (len(part) + len(conds) - 1 - i, cv, ca))
        L += [_fmt(*w) for w in part]
    return L


def group_patches(gid):
    """patch effettive del gruppo (senza quelle 'neutre' che servivano solo a riparare versioni vecchie del file)"""
    _need_rp()
    return [p[:3] for p in grp(gid)[3] if p[1] != p[2]]


def suoni_table(text):
    """tabella eventi di suoni.txt + terminatore (8 byte a zero)"""
    _need_rp()
    tab, msgs = rp.parse_suoni(text)
    return tab + b"\0" * 8, msgs


def group_block(gid, bufs, prot, suoni=None):
    """righe del gruppo nel pnach (intestazione, descrizione, righe condizionate)"""
    _need_rp()
    g = grp(gid)
    mod = gfile(gid)
    L = ["[REOB patcher\\%s]" % g[1].replace("]", ")"),
         "description=%s (%s, gruppo '%s'%s). %s" % (
             MOD_NAME[mod], "ID modulo %d" % COND[mod][0], gid,
             " solo pnach" if is_extra(gid) else " di reob_patcher", g[2])]
    if gid in WHEN:
        on, off = WHEN[gid]
        for a, new, old in group_patches(gid):
            for m_, data, what in ((on, new, "con il %s caricato" % MOD_NAME[on]),
                                   (off, old, "con il %s caricato rimette l'originale" % MOD_NAME[off])):
                w_ = split_writes(a, data)
                L.append("// 0x%X %s" % (a, what))
                L.append("patch=1,EE,E0%02X%04X,extended,%08X" % (len(w_), COND[m_][0], COND[m_][1]))
                L += [_fmt(*x) for x in w_]
        return L + [""]
    tog_flag, tog_addrs = TOGGLED.get(gid, (None, ()))
    for a, data in TOGGLED_FORCE.get(gid, []):
        L.append("// 0x%X: con l'interruttore 0x%X = 1 scritto a ogni frame" % (a, tog_flag))
        L += cond_lines(mod, split_writes(a, data), bufs, prot, (1, tog_flag))
    for a, new, old in group_patches(gid):
        if a in tog_addrs:
            L.append("// 0x%X (%d byte): interruttore 0x%X = 1 -> nuovo, 0 -> originale" % (a, len(new), tog_flag))
            L += cond_lines(mod, split_writes(a, new), bufs, prot, (1, tog_flag))
            L += cond_lines(mod, split_writes(a, old), bufs, prot, (0, tog_flag))
            continue
        L.append("// 0x%X (%d byte)" % (a, len(new)))
        L += cond_lines(mod, split_writes(a, new), bufs, prot)
    if gid == "pl_anim" and suoni is not None:
        L.append("// tabella eventi di suoni.txt: 0x%X (%d eventi)" % (rp.SND_TBL, len(suoni) // 8 - 1))
        L += cond_lines(mod, split_writes(rp.SND_TBL, suoni), bufs, prot)
    return L + [""]


def load_bufs(dat2, dat1):
    """i due moduli dell'ISO (servono per le sentinelle)"""
    _need_rp()
    bufs = {}
    for p, mod in ((dat2, b"game.bin"), (dat1, b"demo.bin")):
        if not p:
            raise ValueError("Indica il %s che sta nell'ISO: serve per scrivere il pnach (condizioni sicure tra menu e "
                             "partita)." % MOD_NAME[mod])
        with open(p, "rb") as fh:
            b = fh.read()
        e = rp.check_file(b)
        if e or rp.module(b) != mod:
            raise ValueError("%s: non e' il %s (%s)" % (os.path.basename(p), MOD_NAME[mod], e or rp.module(b).decode()))
        bufs[mod] = b
    return bufs


def build_block(gids, suoni_text=None, bufs=None):
    """blocco completo tra i segnaposto (lista vuota se nessun gruppo)"""
    _need_rp()
    refresh_stamina()
    gids = [g for g in all_ids() if g in gids]
    if not gids:
        return [], []
    if bufs is None or (not bufs and any(gfile(g) in SHARED for g in gids)):
        raise ValueError("Servono il 2.DAT e l'1.DAT dell'ISO.")
    prot = protected_ranges()
    msgs, suoni = [], None
    if suoni_text is not None and "pl_anim" in gids:
        suoni, m = suoni_table(suoni_text)
        msgs += m
    L = [BEGIN,
         "// reob_pnach_patcher %s: %s" % (__version__, ", ".join(gids)),
         "// Ogni riga vale solo con il suo modulo caricato (2.DAT o 1.DAT nell'ISO devono essere ORIGINALI).", ""]
    for gid in gids:
        L += group_block(gid, bufs, prot, suoni)
    return L + [END], msgs


# ------------------------------------------------------------------------------------------------ controlli
def written_addresses(lines):
    """{indirizzo: gruppo} delle righe patch di un pnach (byte per byte)"""
    out, grp = {}, "(fuori dai gruppi)"
    for l in lines:
        l = l.strip()
        if l.startswith("["):
            grp = l[1:l.find("]")] if "]" in l else l[1:]
            continue
        m = re.match(r"patch=\d+,EE,([0-9A-Fa-f]{8}),(extended|word|short|byte),([0-9A-Fa-f]+)", l)
        if not m:
            continue
        a, t = int(m.group(1), 16), m.group(2)
        if t == "extended":
            k = a >> 28
            a &= 0x0FFFFFFF
            n = {0: 1, 1: 2, 2: 4}.get(k)
            if n is None:
                continue
        else:
            n = {"word": 4, "short": 2, "byte": 1}[t]
        for i in range(n):
            out.setdefault(a + i, grp)
    return out


def our_addresses(gids, with_suoni):
    _need_rp()
    out = {}
    for gid in gids:
        for a, new, _old in group_patches(gid):
            for i in range(len(new)):
                out.setdefault(a + i, gid)
        if gid == "pl_anim" and with_suoni:
            for a in range(rp.SND_TBL, rp.TBL_END):
                out.setdefault(a, gid)
    return out


def overlaps(gids, other_lines, with_suoni=True):
    """[(nostro gruppo, gruppo dell'altro cheat, numero di byte, primo indirizzo)]"""
    ours = our_addresses(gids, with_suoni)
    other = written_addresses(other_lines)
    res = {}
    for a, g in ours.items():
        o = other.get(a)
        if o is not None:
            r = res.setdefault((g, o), [0, a])
            r[0] += 1
            r[1] = min(r[1], a)
    return [(g, o, n, a) for (g, o), (n, a) in sorted(res.items(), key=lambda x: x[1][1])]


def check_dat(path, gids):
    """controlla i gruppi del modulo del file indicato: [(gruppo, stato)], nome del modulo"""
    _need_rp()
    with open(path, "rb") as fh:
        buf = fh.read()
    e = None if bytes(buf[0x20:0x28]) == b"submain." and buf[:4] == b"MWo3" else rp.check_file(buf)
    if e:
        raise ValueError("%s: %s" % (os.path.basename(path), e))
    mod = bytes(buf[0x20:0x28])
    return [(g, gstate(buf, g)) for g in gids if gfile(g) == mod], mod


STATE_MSG = {"orig": "byte originali: ok",
             "applied": "il file e' GIA' patchato con questo gruppo: rimetti nell'ISO il file originale, altrimenti "
                        "spegnerlo dal pnach non lo toglie",
             "partial": "il file ha questo gruppo patchato in parte: rimetti nell'ISO il file originale",
             "conflict": "BYTE DIVERSI dall'originale (altra versione o file modificato da altro): non usarlo",
             "bad": "file troppo corto"}


# ------------------------------------------------------------------------------------------------ scrittura
def pnach_path(cheats_dir, crc):
    return os.path.join(cheats_dir, "%s.pnach" % (crc or CRC).strip().upper())


def split_file(text):
    """(prima del blocco, blocco, dopo) ; blocco vuoto se non c'e'"""
    if BEGIN in text and END in text and text.index(BEGIN) < text.index(END):
        a = text.index(BEGIN)
        b = text.index(END) + len(END)
        return text[:a], text[a:b], text[b:]
    return text, "", ""


def write_pnach(cheats_dir, crc, gids, suoni_text=None, on_line=print, dat2="", dat1=""):
    if not cheats_dir or not os.path.isdir(cheats_dir):
        raise ValueError("Cartella cheats di PCSX2 non trovata: %s" % cheats_dir)
    path = pnach_path(cheats_dir, crc)
    old = ""
    if os.path.isfile(path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            old = fh.read()
    need = any(gfile(g) in SHARED for g in gids)
    lines, msgs = build_block(gids, suoni_text, load_bufs(dat2, dat1) if need else {})
    blk = "\n".join(lines) + "\n" if lines else ""
    pre, cur, post = split_file(old)
    if cur:
        new = pre + blk.rstrip("\n") + post if blk else pre.rstrip("\n") + "\n" + post.lstrip("\n")
    elif not old:
        new = ("gametitle=%s\ncomment=Patch di reob_patcher scritte da reob_pnach_patcher.\n\n" % GAMETITLE) + blk
    else:
        new = old.rstrip("\n") + "\n\n" + blk if blk else old
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)
    for m in msgs:
        on_line(m)
    on_line("pnach: %s (%d gruppi)" % (path, len([g for g in all_ids() if g in gids]) if lines else 0))
    return path, new


def report(cheats_dir, crc, gids, suoni_text=None, dat2="", dat1="", on_line=print, dat0=""):
    """controlli prima di scrivere: file originali e sovrapposizioni con gli altri cheat del pnach. True = tutto ok"""
    ok = True
    for p in (dat2, dat1, dat0):
        if not p:
            continue
        try:
            st, mod = check_dat(p, gids)
        except (OSError, ValueError) as e:
            on_line("ATTENZIONE: %s" % e)
            ok = False
            continue
        for g, s in st:
            on_line("%s %-15s %s" % (MOD_NAME[mod], g, STATE_MSG.get(s, s)))
            ok = ok and s == "orig"
    if not dat0 and any(gfile(g) == b"submain." for g in gids):
        on_line("nota: 0.DAT non indicato, byte originali dei gruppi dello 0.DAT non controllati")
    if not dat2 and any(gfile(g) == b"game.bin" for g in gids):
        on_line("nota: 2.DAT originale non indicato, byte originali non controllati")
    if not dat1 and any(gfile(g) == b"demo.bin" for g in gids):
        on_line("nota: 1.DAT non indicato, byte originali dei gruppi dell'1.DAT non controllati")
    path = pnach_path(cheats_dir, crc) if cheats_dir else ""
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            pre, _cur, post = split_file(fh.read())
        ov = overlaps(gids, (pre + "\n" + post).splitlines(), suoni_text is not None)
        for g, o, n, a in ov:
            on_line("SOVRAPPOSTO: '%s' e il gruppo '%s' del pnach scrivono %d byte da 0x%X: accendi solo uno dei due"
                    % (g, o[:100], n, a))
        if not ov:
            on_line("nessuna sovrapposizione con gli altri cheat del pnach")
    return ok


def selected_from_file(text):
    """gruppi gia' scritti nel blocco (per riaprire la finestra con le caselle giuste)"""
    _pre, cur, _post = split_file(text)
    m = re.search(r"// reob_pnach_patcher [^:]*: (.*)", cur)
    return [g.strip() for g in m.group(1).split(",")] if m else []


# ------------------------------------------------------------------------------------------------ riga di comando
def cli(args):
    _need_rp()
    if not args or args[0] == "--list":
        for g in all_groups():
            print("%-18s %-6s %s" % (g[0], MOD_NAME[g[4]], g[1]))
        return 0
    opt = {"--cheats": "", "--crc": CRC, "--suoni": "", "--dat2": "", "--dat1": "", "--dat0": ""}
    gids, i = [], 0
    while i < len(args):
        if args[i] in opt:
            opt[args[i]] = args[i + 1]
            i += 2
            continue
        gids.append(args[i])
        i += 1
    if gids == ["tutto"]:
        gids = list(all_ids())
    elif gids == ["niente"]:
        gids = []
    for g in gids:
        if g not in all_ids():
            print("gruppo sconosciuto: %s" % g)
            return 1
    try:
        txt = open(opt["--suoni"], encoding="utf-8").read() if opt["--suoni"] else None
        report(opt["--cheats"], opt["--crc"], gids, txt, opt["--dat2"], opt["--dat1"], print, opt["--dat0"])
        write_pnach(opt["--cheats"], opt["--crc"], gids, txt, print, opt["--dat2"], opt["--dat1"])
    except (OSError, ValueError, RuntimeError) as e:
        print("ERRORE: %s" % e)
        return 1
    return 0


# ------------------------------------------------------------------------------------------------ finestra
def nemico_dialog(root, log=lambda t: None):
    """quali zombie usano il banco nostro"""
    import tkinter as tk
    from tkinter import ttk
    w = tk.Toplevel(root)
    w.title("Nemico nostro")
    w.resizable(False, False)
    f = ttk.Frame(w, padding=12)
    f.pack()
    ttk.Label(f, text="Zombie che usano le animazioni di mp801_tbl.bin:").pack(anchor="w")
    v = tk.IntVar(w, value=nemico_config())
    for i, t in enumerate(NEM_MODES):
        ttk.Radiobutton(f, text=t, variable=v, value=i).pack(anchor="w", padx=(12, 0), pady=1)

    def ok():
        save_settings({"nemico": {"quali": v.get()}})
        refresh_stamina()
        log("Nemico nostro: %s. Premi 'Scrivi nel pnach'." % NEM_MODES[v.get()])
        w.destroy()
    b = ttk.Frame(f)
    b.pack(anchor="e", pady=(10, 0))
    ttk.Button(b, text="Salva", command=ok).pack(side="left", padx=(0, 8))
    ttk.Button(b, text="Annulla", command=w.destroy).pack(side="left")
    return w


def stamina_dialog(root, log=lambda t: None):
    import tkinter as tk
    from tkinter import ttk, colorchooser, messagebox
    w = tk.Toplevel(root)
    w.title("Stamina - regolazioni")
    w.resizable(False, False)
    w.transient(root)
    c = stamina_config()
    v = {k: tk.StringVar(w, value=str(c[k])) for k in STAM_DEFAULT if k != "resistenza"}
    vr = [tk.StringVar(w, value=str(x)) for x in c["resistenza"]]
    VIS = ("mai", "sempre", "solo quando non e' piena")

    def collect():
        d = {k: x.get().strip() for k, x in v.items()}
        d["resistenza"] = [x.get().strip() for x in vr]
        return d

    def field(p, r, col, k, lo, hi, step, unit):
        ttk.Label(p, text=STAM_LABEL[k] + ":").grid(row=r, column=col, sticky="w", padx=(0 if col == 0 else 14, 4), pady=1)
        ttk.Spinbox(p, from_=lo, to=hi, increment=step, textvariable=v[k], width=6).grid(row=r, column=col + 1, sticky="w")
        ttk.Label(p, text=unit, foreground="#555").grid(row=r, column=col + 2, sticky="w", padx=(3, 0))

    left = ttk.Frame(w, padding=8)
    left.grid(row=0, column=0, sticky="n")
    right = ttk.Frame(w, padding=8)
    right.grid(row=0, column=1, sticky="n")
    f = ttk.LabelFrame(left, text="Tempi", padding=6)
    f.pack(fill="x")
    field(f, 0, 0, "corsa", 1, 60, 0.5, "s per svuotarla")
    field(f, 1, 0, "fermo", 0.5, 60, 0.5, "s")
    field(f, 2, 0, "ripresa", 1, 100, 5, "%")
    field(f, 3, 0, "ricarica", 0.5, 120, 0.5, "s per riempirla")
    field(f, 4, 0, "ricarica_cammino", 0.5, 120, 0.5, "s per riempirla")
    field(f, 5, 0, "attesa", 0, 60, 0.5, "s dopo la corsa")
    field(f, 6, 0, "danger", 0, 1000, 10, "% del consumo (0 = non cala)")
    f = ttk.LabelFrame(right, text="Compagni", padding=6)
    f.pack(fill="x", pady=(0, 8))
    ttk.Checkbutton(f, text="Si stancano anche i compagni", variable=v["compagni"], onvalue="1",
                    offvalue="0").grid(row=0, column=0, columnspan=3, sticky="w")
    field(f, 1, 0, "consumo_compagni", 1, 1000, 10, "% del tuo")
    f = ttk.LabelFrame(left, text="Resistenza (100 = normale, 200 = corre il doppio)", padding=6)
    f.pack(fill="x", pady=(8, 0))
    for i, nm in enumerate(STAM_CHARS):
        ttk.Label(f, text=nm + ":").grid(row=i % 4, column=3 * (i // 4), sticky="w", padx=(0 if i < 4 else 16, 4), pady=1)
        ttk.Spinbox(f, from_=10, to=1000, increment=10, textvariable=vr[i], width=6).grid(row=i % 4, column=3 * (i // 4) + 1)
        ttk.Label(f, text="%", foreground="#555").grid(row=i % 4, column=3 * (i // 4) + 2, padx=(2, 0))
    f = ttk.LabelFrame(left, text="Animazione (mp800_tbl.bin)", padding=6)
    f.pack(fill="x", pady=(8, 0))
    field(f, 0, 0, "fusione", 0, 60, 1, "fotogrammi")
    field(f, 1, 0, "uscita", 0, 120, 5, "fotogrammi, da fermo (30 = mezzo secondo)")
    for r, k in ((2, "id_m"), (3, "id_f")):
        ttk.Label(f, text=STAM_LABEL[k] + ":").grid(row=r, column=0, sticky="w", pady=1)
        ttk.Entry(f, textvariable=v[k], width=8).grid(row=r, column=1, sticky="w")
        ttk.Label(f, text="esadecimale", foreground="#555").grid(row=r, column=2, sticky="w", padx=(3, 0))

    f = ttk.LabelFrame(left, text="Fiatone (voce del personaggio)", padding=6)
    f.pack(fill="x", pady=(8, 0))
    SND = (("nessuno", "nessuno"), ("corsa", "fiato di corsa"), ("ferito", "fiato da ferito"), ("voce", "un'altra voce"))
    ttk.Label(f, text="Suono:").grid(row=0, column=0, sticky="w")
    cs = ttk.Combobox(f, values=[b for _a, b in SND], state="readonly", width=16)
    cs.grid(row=0, column=1, columnspan=2, sticky="w", pady=(0, 2))
    cs.bind("<<ComboboxSelected>>", lambda e: v["suono"].set(SND[cs.current()][0]))
    fv = ttk.Frame(f)
    ttk.Label(fv, text="ID (hex)").pack(side="left", padx=(8, 3))
    ttk.Entry(fv, textvariable=v["voce"], width=4).pack(side="left")
    ttk.Label(fv, text="varianti").pack(side="left", padx=(8, 3))
    ttk.Spinbox(fv, from_=1, to=8, textvariable=v["varianti"], width=3).pack(side="left")
    fv.grid(row=0, column=3, sticky="w")
    field(f, 1, 0, "punto", 1, 99, 5, "% dell'animazione")
    ttk.Checkbutton(f, text="Ripeti a ogni giro dell'animazione", variable=v["ripeti"], onvalue="1",
                    offvalue="0").grid(row=2, column=0, columnspan=4, sticky="w")

    f = ttk.LabelFrame(right, text="Barra (schermo 640 x 448)", padding=6)
    f.pack(fill="x")
    ttk.Label(f, text="Visibile:").grid(row=0, column=0, sticky="w")
    cb = ttk.Combobox(f, values=VIS, state="readonly", width=24)
    cb.grid(row=0, column=1, columnspan=5, sticky="w", pady=(0, 3))
    cb.bind("<<ComboboxSelected>>", lambda e: v["barra"].set(str(cb.current())))
    field(f, 1, 0, "x", 0, 636, 4, "")
    field(f, 1, 3, "y", 0, 447, 4, "")
    field(f, 2, 0, "larghezza", 4, 640, 4, "")
    field(f, 2, 3, "altezza", 1, 100, 1, "")
    field(f, 3, 0, "soglia", 0, 100, 5, "%")
    btn = {}

    def pick(k):
        r = colorchooser.askcolor(color=v[k].get(), parent=w, title=STAM_LABEL[k])
        if r and r[1]:
            v[k].set(r[1].upper())
    cf = ttk.Frame(f)
    cf.grid(row=4, column=0, columnspan=6, sticky="w", pady=(6, 0))
    for i, k in enumerate(("c_piena", "c_bassa", "c_stanco", "c_fondo")):
        btn[k] = tk.Button(cf, text=STAM_LABEL[k], width=15, command=lambda k=k: pick(k))
        btn[k].grid(row=i // 2, column=i % 2, padx=2, pady=2)
    f = ttk.LabelFrame(right, text="Anteprima (trascina la barra per spostarla)", padding=6)
    f.pack(fill="x", pady=(8, 0))
    SC = 0.625
    cv = tk.Canvas(f, width=int(640 * SC), height=int(448 * SC), bg="#3A4048", highlightthickness=1, highlightbackground="#777")
    cv.pack()
    lev = tk.DoubleVar(w, value=70)
    lf = ttk.Frame(f)
    lf.pack(fill="x", pady=(4, 0))
    ttk.Label(lf, text="Stamina di prova:").pack(side="left")
    ttk.Scale(lf, from_=0, to=100, variable=lev, command=lambda _=None: draw()).pack(side="left", fill="x", expand=True, padx=6)
    msg = tk.StringVar(w)
    ttk.Label(right, textvariable=msg, foreground="#B00020", wraplength=400, justify="left").pack(anchor="w", pady=(6, 0))

    def draw(*_):
        i = v["barra"].get()
        cb.current(int(i) if i in ("0", "1", "2") else 1)
        ks = [a for a, _b in SND]
        cs.current(ks.index(v["suono"].get()) if v["suono"].get() in ks else 1)
        (fv.grid if v["suono"].get() == "voce" else fv.grid_remove)()
        cv.delete("all")
        try:
            p = stamina_params(collect())
        except ValueError as e:
            msg.set(str(e))
            return False
        msg.set("")
        hexs = ["#%02X%02X%02X" % (q & 255, q >> 8 & 255, q >> 16 & 255) for q in p["COL"]]
        for k, h in zip(("c_piena", "c_bassa", "c_stanco", "c_fondo"), hexs):
            lum = int(h[1:3], 16) * .3 + int(h[3:5], 16) * .59 + int(h[5:7], 16) * .11
            btn[k].configure(bg=h, activebackground=h, fg="#000" if lum > 120 else "#FFF")
        x, y, bw, bh = p["BAR"]
        val = lev.get() / 100.0
        if p["VIS"] == 0 or (p["VIS"] == 2 and val >= 1):
            cv.create_text(320 * SC, 224 * SC, text="barra nascosta", fill="#AAA")
            return True
        full = int(bw * val)
        R = cv.create_rectangle
        if full:
            R(x * SC, y * SC, (x + full) * SC, (y + bh) * SC, width=0, fill=hexs[1] if val * STAM_MAX < p["LOW"] else hexs[0])
        if full < bw:
            R((x + full) * SC, y * SC, (x + bw) * SC, (y + bh) * SC, width=0, fill=hexs[3] if full else hexs[2])
        return True
    grab = {}

    def press(e):
        try:
            grab["d"] = (e.x / SC - float(v["x"].get()), e.y / SC - float(v["y"].get()))
        except ValueError:
            grab.clear()

    def drag(e):
        if "d" not in grab:
            return
        try:
            bw, bh = int(float(v["larghezza"].get())), int(float(v["altezza"].get()))
        except ValueError:
            return
        v["x"].set(str(max(0, min(640 - bw, int(e.x / SC - grab["d"][0])))))
        v["y"].set(str(max(0, min(448 - bh, int(e.y / SC - grab["d"][1])))))
    cv.bind("<Button-1>", press)
    cv.bind("<B1-Motion>", drag)

    def reset():
        for k, x in v.items():
            x.set(STAM_DEFAULT[k])
        for x in vr:
            x.set("100")

    def save():
        d = collect()
        try:
            stamina_params(d)
        except ValueError as e:
            messagebox.showerror("Stamina", str(e), parent=w)
            return
        save_settings({"stamina": d})
        log("Regolazioni della stamina salvate: valgono dalla prossima 'Scrivi nel pnach'.")
        w.destroy()
    b = ttk.Frame(w, padding=(8, 0, 8, 8))
    b.grid(row=1, column=0, columnspan=2, sticky="we")
    ttk.Button(b, text="Valori di partenza", command=reset).pack(side="left")
    ttk.Button(b, text="Annulla", command=w.destroy).pack(side="right")
    ttk.Button(b, text="Salva", command=save).pack(side="right", padx=6)
    for x in list(v.values()) + vr:
        x.trace_add("write", draw)
    draw()
    return w


def gui():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, scrolledtext
    root = tk.Tk()
    root.title("REOB pnach patcher %s - Outbreak File 2 (cheat PCSX2)" % __version__)
    root.geometry("840x780")
    if rp is None:
        messagebox.showerror("REOB pnach patcher", "Manca reob_patcher.py nella cartella:\n%s" % HERE)
        root.destroy()
        return
    st = load_settings()
    v_dir = tk.StringVar(value=st.get("cheats", ""))
    v_crc = tk.StringVar(value=st.get("crc", CRC))
    v_dat2 = tk.StringVar(value=st.get("dat2", ""))
    v_dat1 = tk.StringVar(value=st.get("dat1", ""))
    v_dat0 = tk.StringVar(value=st.get("dat0", ""))
    v_snd = tk.StringVar(value=st.get("suoni", ""))
    sel0 = set(st.get("groups", []))
    try:
        p0 = pnach_path(v_dir.get(), v_crc.get())
        if v_dir.get() and os.path.isfile(p0):
            sel0 = set(selected_from_file(open(p0, encoding="utf-8", errors="replace").read())) or sel0
    except OSError:
        pass
    vars_ = {g: tk.BooleanVar(value=g in sel0) for g in all_ids()}

    def log(t):
        logbox.configure(state="normal")
        logbox.insert("end", t + "\n")
        logbox.see("end")
        logbox.configure(state="disabled")

    def store(*_):
        save_settings({"cheats": v_dir.get().strip(), "crc": v_crc.get().strip().upper() or CRC,
                       "dat2": v_dat2.get().strip(), "dat1": v_dat1.get().strip(), "suoni": v_snd.get().strip(),
                       "dat0": v_dat0.get().strip(), "groups": [g for g in all_ids() if vars_[g].get()]})

    def row(parent, r, label, var, pick):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w")
        ttk.Entry(parent, textvariable=var, width=78).grid(row=r, column=1, sticky="we", padx=4)
        ttk.Button(parent, text="...", width=3, command=pick).grid(row=r, column=2)

    def pick_file(var, title, types):
        def f():
            p = filedialog.askopenfilename(title=title, filetypes=types)
            if p:
                var.set(p)
        return f

    top = ttk.LabelFrame(root, text="File", padding=6)
    top.pack(fill="x", padx=10, pady=(8, 0))
    top.columnconfigure(1, weight=1)
    row(top, 0, "Cartella cheats:", v_dir,
        lambda: v_dir.set(filedialog.askdirectory(initialdir=v_dir.get() or None) or v_dir.get()))
    ttk.Label(top, text="CRC:").grid(row=1, column=0, sticky="w")
    ttk.Entry(top, textvariable=v_crc, width=10).grid(row=1, column=1, sticky="w", padx=4)
    dat_t = [("DAT", "*.DAT *.dat"), ("Tutti", "*.*")]
    row(top, 2, "2.DAT dell'ISO:", v_dat2, pick_file(v_dat2, "2.DAT che sta nell'ISO (senza gruppi applicati)", dat_t))
    row(top, 3, "1.DAT dell'ISO:", v_dat1, pick_file(v_dat1, "1.DAT che sta nell'ISO (senza gruppi applicati)", dat_t))
    row(top, 4, "0.DAT dell'ISO:", v_dat0, pick_file(v_dat0, "0.DAT che sta nell'ISO (solo per il controllo)", dat_t))
    row(top, 6, "suoni.txt:", v_snd, pick_file(v_snd, "Tabella suoni (suoni.txt)", [("Testo", "*.txt"), ("Tutti", "*.*")]))
    ttk.Label(top, text="Indica i DAT che stanno nell'ISO (senza gruppi applicati): servono per controllarli e per le "
                        "condizioni del pnach. Il patcher non li modifica.", foreground="#555").grid(row=7, column=0, columnspan=3, sticky="w")

    # in basso prima i pulsanti e il registro, cosi' restano visibili; i gruppi scorrono nello spazio rimasto
    logbox = scrolledtext.ScrolledText(root, height=9, state="disabled")
    logbox.pack(side="bottom", fill="x", padx=10, pady=(0, 8))
    bt = ttk.Frame(root)
    bt.pack(side="bottom", fill="x", padx=10, pady=8)
    lf = ttk.LabelFrame(root, text="Gruppi (ognuno diventa un gruppo del pnach, accendibile anche da PCSX2)", padding=4)
    lf.pack(fill="both", expand=True, padx=10, pady=(8, 0))
    cv = tk.Canvas(lf, highlightthickness=0)
    sb = ttk.Scrollbar(lf, orient="vertical", command=cv.yview)
    cv.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    cv.pack(side="left", fill="both", expand=True)
    box = ttk.Frame(cv)
    win = cv.create_window(0, 0, window=box, anchor="nw")
    box.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
    cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))
    cv.bind_all("<MouseWheel>", lambda e: cv.yview_scroll(-1 if e.delta > 0 else 1, "units"))
    cv.bind_all("<Button-4>", lambda e: cv.yview_scroll(-1, "units"))
    cv.bind_all("<Button-5>", lambda e: cv.yview_scroll(1, "units"))
    for gid, title, desc, _ps, mod_ in all_groups():
        f = ttk.Frame(box)
        f.pack(fill="x", pady=1)
        ttk.Checkbutton(f, text="%s  [%s]" % (title, MOD_NAME[mod_]), variable=vars_[gid]).pack(anchor="w")
        ttk.Label(f, text=desc, foreground="#555", wraplength=720, justify="left").pack(anchor="w", padx=22)

    def chosen():
        return [g for g in all_ids() if vars_[g].get()]

    def suoni_text():
        p = v_snd.get().strip()
        if not p or "pl_anim" not in chosen():
            return None
        with open(p, encoding="utf-8") as fh:
            return fh.read()

    def do_check():
        store()
        log("---- controllo")
        try:
            report(v_dir.get().strip(), v_crc.get(), chosen(), suoni_text(), v_dat2.get().strip(), v_dat1.get().strip(), log,
                   v_dat0.get().strip())
        except (OSError, ValueError) as e:
            log("ERRORE: %s" % e)

    def do_write():
        store()
        log("---- scrittura")
        try:
            txt = suoni_text()
            ok = report(v_dir.get().strip(), v_crc.get(), chosen(), txt, v_dat2.get().strip(), v_dat1.get().strip(), log,
                        v_dat0.get().strip())
            if not ok and not messagebox.askyesno("REOB pnach patcher", "Il controllo dei file DAT ha dato avvisi "
                                                  "(vedi sotto). Scrivo lo stesso il pnach?"):
                return
            write_pnach(v_dir.get().strip(), v_crc.get(), chosen(), txt, log, v_dat2.get().strip(), v_dat1.get().strip())
            log("Fatto. In PCSX2 accendi i gruppi 'REOB patcher\\...' (con i cheat attivi).")
        except (OSError, ValueError, RuntimeError) as e:
            messagebox.showerror("REOB pnach patcher", str(e))

    ttk.Button(bt, text="Controlla", command=do_check).pack(side="left")
    ttk.Button(bt, text="Scrivi nel pnach", command=do_write).pack(side="left", padx=8)
    ttk.Button(bt, text="Regola la stamina...", command=lambda: stamina_dialog(root, log)).pack(side="left", padx=(0, 8))
    ttk.Button(bt, text="Regola il nemico...", command=lambda: nemico_dialog(root, log)).pack(side="left", padx=(0, 8))
    ttk.Label(bt, text="Nessuna casella spuntata + Scrivi = blocco tolto dal pnach.", foreground="#555").pack(side="left")
    for v in [v_dir, v_crc, v_dat2, v_dat1, v_dat0, v_snd] + list(vars_.values()):
        v.trace_add("write", store)
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("--cli", "--list"):
        sys.exit(cli(sys.argv[2:] if sys.argv[1] == "--cli" else ["--list"]))
    gui()
