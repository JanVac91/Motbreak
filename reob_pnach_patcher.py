#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
REOB pnach patcher 1.29.4 - Resident Evil Outbreak File 2 (JP, SLPM_656.92)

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
- 1.29.4: brawler: il tipo 1F vale anche se messo in memoria (Cheat Engine), dal prossimo ingresso in stanza.
- 1.29.3: brawler: attivo in tutti gli scenari, anche se compare con un evento; contatori di controllo a 0x791BF20.
- 1.29.2: brawler: il modello si carica anche nelle stanze senza zombie (prima era invisibile).
- 1.29.1: brawler: dolore forte solo quando la vita finisce.
- 1.29.0: brawler = nemico a parte, ID 1F nel .emd (modello E31, grandezza regolabile); suoni: caduta, colpo dello zombie, dolore forte.
- 1.28.0: brawler: hurt e morte sue, animazioni in e31_000.bin (nemico) ed ep31_tbl.bin (giocatore), non serve piu' la stamina.
- 1.27.0: gruppo "brawler": uno zombie diventa un picchiatore (combo L / H, hurt nostre, rialzo del gioco); animazioni in mp800_tbl.bin.
- 1.26.1: tosse_inciampo, stack allineato a 16 quando si chiama il gioco (il personaggio spariva e mancavano le voci).
- 1.26.0: gruppo "tosse_inciampo": tosse da avvelenati, inciampo correndo in Danger (animazioni in mp800_tbl.bin, serve la stamina).
- 1.25.0: zombie_finestra: trascinamento intero mentre lo zombie entra e arriva dove stava la vittima, poi la butta a terra.
- 1.24.0: zombie_finestra: comincia a tirare fuori la vittima, poi la ributta a terra dentro (due numeri in "Regola il morso...").
- 1.23.1: zombie_finestra: con la vittima di spalle lo zombie passa alla presa da dietro (azione 1).
- 1.23.0: gruppo "zombie_finestra": alla finestra lo zombie non uccide, rientra con la vittima e la trascina a terra nella stanza.
- 1.22.0: gruppo "zombie_altezza": nel morso lo zombie si piega (o si alza) fino al collo vero della vittima.
- 1.21.1: sanguisuga: con la vita finita da un colpo la caduta la fa il gioco.
- 1.21.0: sanguisuga: attacco singolo con animazione di colpo nostra (ID 5 di ep55_tbl.bin); uomini e donne separati.
- 1.20.0: nel fermo immagine L3 la camera si gira (stick destro) e si zooma (R2 / L2) anche fuori dalla terza persona.
- 1.19.1: sanguisuga: a vita zero, dopo l'animazione, si resta a terra a strisciare (non piu' game over).
- 1.19.0: sanguisuga: morte dentro la presa (ID 4 di ep55_tbl.bin).
- 1.18.0: tolto il gruppo "nemico_nostro" (zombie con mp801_tbl.bin); descrizioni dei gruppi ridotte a una riga (DESC).
- 1.17.0: sanguisuga: presa vera (vittima bloccata, animazioni in ep55_tbl.bin), salita fino alla faccia, morsi e tasti.
- 1.16.0: sanguisuga: grandezza (110%) e velocita' (130%) regolabili.
- 1.15.0: gruppo "sanguisuga_faccia" (prova): le sanguisughe si attaccano solo alla faccia. Posizione in "Regola il nemico...".
- 1.14.1: da stanco il personaggio (e i compagni) puo' essere colpito e afferrato: prima restava invulnerabile.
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
import base64
import struct
import sys
import zlib

__version__ = "1.29.4"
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
# fermo immagine con la camera normale (sorgente claude/reob_camera_fermo_sorgenti.py): gira occhio e mira (0x313548) attorno al personaggio
CAM_FREE = 0x790A000
CAM_FREE_CODE = zlib.decompress(base64.b64decode(
    "eNqdUr9vUlEU/u59D3qBh7lUNCR2AMrllySFhCqJL3qh9EnrwtixqZO6dO9QxJg4FFIG90YXlxJNXFEHIQ4Obo46aNM/wESNw/NcJBHjYnzJy73vO++c853v"
    "fIMF4eKJUECoF0YyVkHIba0WVBDhjESkB1w89v1NZUOoH74+Z6OgTn0cw/4UAj1VCDe5wgcBaNla4Q/P0mnwV7P44D/rv3sRFCb/0B/ltvHS13i638az/cGC"
    "pHoyC/B+AzrOwDN0H9rAkBKGnWvcdeh7vo/S4NSnR/1mvQqzXkJJ2NnnuaizhEAWcQ6L3jzlL4FNJPikLrjXEMzL0D0Ba3JXWl5Xcm93Meogwj3Pghenf5MU"
    "f3s96DDC0h53731vkDTdJofJhUccmyWqewXM/VJJH+ICUVrkSMk1tGC55dHNTCqxQ3ruHFikYQ23MiXROChjg9LTvfJ0xtT4TZ27kN2mJl5VsBNBsdp0XuE6"
    "l/n9juSwYfVNLTqHZwjThIkZVkKoD9Jkub3BiluahdsRFLduI5K4wVD7jUem+BozOOUOTy+Feg7N+djlbvg9zUYcOihWOHTM7Mnw0XPfRrfO1V9cq3Q3GE28"
    "bk5Pkh56FpPsrxj1OVEPgJSO8TJCWY1w1kKE/MLGpMW4Pq1X/+z7d6a+Mfv85m/TPjeVSoL2F+gv5wNAKQCLXlUGXjtRR9WOLE37VvkOPq4HHVU+sgTsvvnf"
    "Jj+l8o/+Kcdo3VoVivixeX4O+YN4jRvC8gxPPeXJ/uD5dcbTQSWbIO9O/PR5Mzd5/AN5fI88vme8v4tRzuA/AdFGruo="))
CAM_HOOKS = [(0x5CEF7C, _w(0x0C000000 | (0x790A040 >> 2)), _w(0x0C06BED0)),    # ramo della pausa: jal 0x1AFB40
             (0x5AA7F0, _w(0x0C000000 | (CAM_STUB >> 2)), _w(0x0C0D0CC4)),
             (0x5AA8D4, _w(0x0C000000 | (CAM_STUB >> 2)), _w(0x0C0D0CC4))]
TOGGLED = {"telecamera_r3": (CAM_FLAG, [p[0] for p in CAM_PATCHES] + [p[0] for p in CAM_HOOKS if p[0] != 0x5CEF7C])}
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
    0xA0800009, 0xA088000A, 0xAC8000C0, 0xAC8000C4, 0xAC8000C8, 0x8C880BBC, 0x35080100, 0xAC880BBC,
    0x8C880BB8, 0x2409FBFF, 0x01094024, 0x0C18EC64, 0xAC880BB8, 0x8FA40010, 0x908B0003, 0x3C190790,
    0x316B0007, 0x000B5940, 0x01795821, 0x916C4108, 0x258CFFFE, 0x15800009, 0x00000000, 0x10400003,
    0x00000000, 0x0DE405C0, 0x00000000, 0x0DE405B3, 0x8FA40010, 0x1000FFCF, 0x00000000, 0x10400009,
    0x00000000, 0x0DE405E0, 0x24080000, 0x8FA40010, 0x908B0003, 0x3C190790, 0x316B0007, 0x000B5940,
    0x01795821, 0x95684104, 0x2508FFFF, 0x1900000A, 0xA5684104, 0x0DE405B3, 0x8FA40010, 0x0DE4063C,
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


# Sanguisuga sulla faccia (1.15.0, prova). 0x5BCF40 sceglie il punto dove attaccarsi, 0x5BD210 la mette sull'osso a ogni frame.
# Punti: 0x71A220, 16 byte {u32 osso, float x, y, z}. Punto 0 = osso 21 (testa) e ricerca limitata al punto 0, da davanti e da
# dietro (originale: davanti 0-2, dietro 3-9, in acqua 3-5): una sola sanguisuga alla volta sulla faccia.
# Grandezza: scheda del tipo 0x37 nello 0.DAT (0x358600, float a +8, letto da 0x57D400). Velocita': nei movimenti (stato 1) la chiamata
# a 0x55EB00 passa da 0x7905400, che moltiplica il passo dell'animazione per il numero a 0x7905410; anche le curve
# (0x16C per fotogramma) vanno in proporzione. Salto, morso e distacco restano come prima.
LEECH_DEF = {"x": "0", "y": "6", "z": "18", "grandezza": "110", "velocita": "130",
             "morsi": "4", "danno": "2", "tasti": "30", "salita": "60", "striscia": "1", "morte": "1",
             "colpo": "50", "danno_colpo": "2"}
LEECH_LAB = {"x": "Lato", "y": "Altezza", "z": "Distanza dal viso", "grandezza": "Grandezza %", "velocita": "Velocita' %",
             "morsi": "Contatore morsi", "danno": "Danno (1 poco, 2 medio, 3 tanto)", "tasti": "Tasti per liberarsi",
             "salita": "Salita (fotogrammi, 0 = no)", "striscia": "Striscia mentre sale (1 si', 0 no)", "morte": "Animazione a vita 0 (1 si', 0 no)",
             "colpo": "Attacco singolo % (il resto prese)", "danno_colpo": "Danno attacco singolo (1-3)"}
LEECH_LIM = {"grandezza": (30, 400), "velocita": (30, 300), "morsi": (0, 30), "danno": (1, 3), "tasti": (1, 127), "salita": (0, 95),
             "striscia": (0, 1), "morte": (0, 1), "colpo": (0, 100), "danno_colpo": (1, 3)}
LEECH_ROW = (0x18, 0x11, 0x10)      # righe della tabella dei danni nelle prese (0x73C110), usate da 0x63BEF0
# codice della presa (sorgente: claude/reob_sanguisuga_presa_sorgenti.py), da 0x7908000
LEECH_CODE = zlib.decompress(base64.b64decode(
    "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"))


# Zombie che si piega sul personaggio basso durante il morso (sorgente claude/reob_zombie_altezza_sorgenti.c). Le chiamate dello 0.DAT che
# calcolano le ossa dei nemici passano da 0x790C000 / 0x790C00C: dopo il calcolo vero si girano le matrici di schiena, collo e braccia.
ZSP_DEF = {"forza": "100", "piega": "75", "passo": "45", "braccia": "100", "f_durata": "116", "f_entrata": "116", "f_fusione": "12"}
ZSP_LAB = {"forza": "Forza %", "piega": "Piega massima (gradi)", "passo": "Passo indietro massimo", "braccia": "Mani sulla vittima %",
           "f_durata": "Finestra: durata del trascinamento (116 = tutto)", "f_entrata": "Finestra: lo zombie entra in (fotogrammi)",
           "f_fusione": "Finestra: passaggio morbido (fotogrammi)"}
ZSP_LIM = {"forza": (0, 150), "piega": (0, 110), "passo": (0, 100), "braccia": (0, 100), "f_durata": (0, 116), "f_entrata": (1, 116), "f_fusione": (1, 40)}
ZSP_CODE = zlib.decompress(base64.b64decode(
    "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"))

# Zombie alla finestra (sorgente claude/reob_zombie_finestra_sorgenti.c), codice 0x790F000. 0x6199B8 (sotto-stato 0x1E della vittima): parte anche lo
# zombie con l'animazione del trascinamento. 0x619B14 (0x1F): lo zombie arriva dove stava la vittima, poi presa normale a terra.
FIN_CODE = zlib.decompress(base64.b64decode(
    "eNqFVd9rW2UYfs6X0/brkrkMMs1GYeek55hQixQJJcgZPWm76J27GYJX7erqLjdRr9OarReWJhMVL09rV7yITatVejPtRrQDwb+hlYgDL+xgMMTC8XlPsqwO"
    "fwQ+vl/ved/3eZ73/bIX3s66lq/SXuu4m7PUcfhJC7ezZ6Gcq7Np/TZi3l7H5r2OjdmxKY8pb5c2mJqfjL/Fmb8k6rspfLGrsSdbyLcD+K6RxrcN9yCIxTBX"
    "q/UpLxmO54GJRQMzDuf6CdgjOGnA7zdgpzO42Wd4DjJ5O3mJXvx6DjbX0ziBICl7YLmWgJWUGJprhV5H4/mU7DcTyzWL/szOvRdfXjwLJ1qDuBKIObaex4WE"
    "u2hi3DkMJ1IFuPUQhnMMc8HvoeGFoZ3fjs8vOrqI7fhc3e+ZqyjYOdXx6feUV2vMcYB2QIY4xokjUxf/7v2dGPFWibtKHmLCleBJEIObnubXvcyhjznMwvbX"
    "UAC+N/GD82dI6mC1DOYBFOuj8XLQE+W0HCjO/ZxTCBpJjiswvKuz2bxrBciix0lRG/F70WuRQeXskHcPW78WyH2e3I/gm8Ywvm7ksNVw8FXDwpeNAWxSl42u"
    "Ll0NThuI4yPq1OuZ4S7x7VfIZbrN34NKjTFkZeCkY9eoT3iHNnblXfIjnL/D+MIN2txUBHuk36dFJecqOh+sALNLw9iJ+GzrKr+nde2jrtl/1XWoq+vU+n9p"
    "e1TTkDbH8H7wWNu2jpn8P2lMHaitHenxU4RbOUZX4w1qvFkll1VyWiW3VXJcJddVcl4l91VqIL0Q81kDousW7qTccpn13esN6QkwVsot+HALU3DTJdWue3L1"
    "eVEBa0tD+i7OdPJJYCfiYTIxz3w0sfYT66s8sZq2vsJ7u2lolExo94+w/1S7lu46Q/oVnI58rJCjhUnxYaFcgp6P1lO6XHr2XKs/xm/bvk0nzr3UqImK8zIW"
    "oviHYTu+rSc7Md/sxtTnhBurJfknH1lNHyjJOvUo0+zWfrKoikmjRGAcRsndCFj7nzFeD7H0Est58U6/16lfpjlH23mokq9VyS5c5t3PzSLXJm45Zd5x3yog"
    "0/S5PgjXqLPdKo8xPpYb0icX2SP4LZvHkf5wtR+9AXjGAOuANTGTH9LT+CC0km5uR6mo96bXEdxs83SrXHqMCQjWY0iVnvSyaGRGubtJKFuvEo/kPxnlL1jH"
    "idMuCE/7rYfhfnQmOQuvgkXuH4Q3yOt+azQesAmC1TiCwOz0fYiPX3pBn4L0/mjcDxys1F8nrgs/ZvMp9re8BW4QQN6B3BGcBpZffAOmJ/UleKc4rhHvwWsL"
    "eVdDbcaND+V71vZwjDbi5wY1vP/LTH6bw85dok+oLm9cS5+knnrv3Fw5qtl09D4X1d/1vE4+WCeF8xDsbGhit1q2vhzVDzFHZ6LnQ+on9fN/+nX7Qwv3g53/"
    "j8H6kL6GM2Ebq7wFT/pdLUmfS8+yiNf6oVa248Z6qcf45DC0RzivCa577O003wCgPMbO9w08Z8r4C4Sfnys="))


def fin_writes(pos=(116.0, 116.0, 12.0)):
    cfg = struct.pack("<4h", int(round(pos[0])), int(round(pos[1])), int(round(pos[2])), 0)
    return [(0x790F000, FIN_CODE, b"\0" * len(FIN_CODE)), (0x790FF00, cfg, b"\0" * 8),
            (0x6199B8, _w(0x08000000 | (0x790F000 >> 2)) + _w(0), _w(0x24C20001) + _w(0x3C030072)),
            (0x619B14, _w(0x08000000 | (0x790F024 >> 2)) + _w(0), _w(0x3C023F80) + _w(0x44826000))]

# Tosse da avvelenato e inciampo in Danger (sorgente claude/reob_tosse_inciampo_sorgenti.c): 0x640870 (movimento libero) salta a 0x7911000.
# mp800_tbl.bin: 3E9 inciampo + rialzo, 3EA tosse donne, 3EB tosse uomini. Il file lo carica il gruppo stamina.
TT_DEF = {"tosse": "1", "tmin": "10", "tmax": "20", "voce_t": "1", "inciampo": "15", "pausa": "8", "voce_i": "1", "fusione": "15", "compagni": "1"}
TT_LAB = {"tosse": "Tosse se avvelenato (1 si', 0 no)", "tmin": "Tosse: ogni (secondi, minimo)", "tmax": "Tosse: ogni (secondi, massimo)",
          "voce_t": "Tosse: voce (1 si', 0 no)", "inciampo": "Inciampo: % per ogni secondo di corsa (0 = no)",
          "pausa": "Inciampo: pausa minima (secondi)", "voce_i": "Inciampo: voce (1 si', 0 no)", "fusione": "Transizione (fotogrammi)",
          "compagni": "Anche i compagni (1 si', 0 no)"}
TT_LIM = {"tosse": (0, 1), "tmin": (1, 300), "tmax": (1, 300), "voce_t": (0, 1), "inciampo": (0, 100), "pausa": (0, 120), "voce_i": (0, 1),
          "fusione": (1, 60), "compagni": (0, 1)}
TT_CODE = zlib.decompress(base64.b64decode(
    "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"))


def tt_pos():
    return leech_pos("tosse_inciampo", TT_DEF, TT_LIM)


def tt_writes(pos=(1, 10, 20, 1, 15, 8, 1, 15, 1)):
    t, lo, hi, vt, trip, pause, vi, fus, comp = [int(round(v)) for v in pos]
    cfg = struct.pack("<16H", t, min(lo, hi), max(lo, hi), trip, pause, fus, fus, comp, 0x3EB, 0x3EA, 0x3E9, 0x19, 10 * vt, 52 * vt, vi, 28)
    return [(0x7911000, TT_CODE, b"\0" * len(TT_CODE)), (0x7913000, cfg, b"\0" * len(cfg)),
            (0x640870, _w(0x08000000 | (0x7911000 >> 2)) + _w(0), _w(0x8C850BB8) + _w(0x2403FBFF))]

# Brawler (sorgente claude/reob_brawler_sorgenti.c): tipo 1F nel .emd -> tipo 1 variante 0x63 (0x696240), scheda 0x358080 (0.DAT) con il modello E31.
# Segnato alla creazione (0x696AE4, 0x696FDC), cammino dell'IA dello zombie, combo nostre.
# Zombie: modi 1-4 (tabella 0x726530), decisione degli attacchi 0x687720. Giocatore: colpo a 0x6404D8, modo 3 (0x71FB8C) azioni 0x60 L e 0x64 H,
# poi rialzo del gioco: modo 3 azione 0x10 da supino, 0x11 da prono.
BRW_DEF = {"grandezza": "100", "vita": "0", "corsa": "4.5", "dan_l": "80", "dan_h": "220", "llh": "30", "lllh": "20", "lh": "20", "ll": "15", "h": "15",
           "aggancio": "8", "pausa": "1", "ritmo": "100", "vista": "1500"}
BRW_LAB = {"grandezza": "Grandezza (%, zombie 103)", "vita": "Vita (0 = quella dello zombie)",
           "corsa": "Velocita' di corsa (personaggio circa 4)", "dan_l": "Danno dei colpi leggeri", "dan_h": "Danno dei colpi pesanti",
           "llh": "Combo L L H (%)", "lllh": "Combo L L L H (%)", "lh": "Combo L H (%)", "ll": "Combo L L senza finale (%)", "h": "H da solo (%)",
           "aggancio": "Colpo successivo dopo (fotogrammi)", "pausa": "Pausa tra due combo (secondi)", "ritmo": "Velocita' dei colpi (%)",
           "vista": "Distanza a cui ti nota"}
BRW_LIM = {"grandezza": (30, 400), "vita": (0, 30000), "corsa": (1, 9), "dan_l": (0, 5000), "dan_h": (0, 5000), "llh": (0, 100), "lllh": (0, 100), "lh": (0, 100),
           "ll": (0, 100), "h": (0, 100), "aggancio": (1, 30), "pausa": (0, 20), "ritmo": (50, 200), "vista": (100, 6000)}
BRW_CODE = zlib.decompress(base64.b64decode(
    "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"
    "AiM2YMjG1feYQwT6HzxIm9g="))


def brw_pos():
    return leech_pos("brawler", BRW_DEF, BRW_LIM)


def brw_writes(pos=(100, 0, 4.5, 80, 220, 30, 20, 20, 15, 15, 8, 1, 100, 1500)):
    gr, vita, corsa, dl, dh, a, b, c, d, e, agg, pausa, ritmo, vista = pos
    I = lambda v: int(round(v))
    w = [max(0.0, float(x)) for x in (a, b, c, d, e)]
    t = sum(w) or 1.0
    if not sum(w):
        w = [1.0, 0, 0, 0, 0]
    pc = [I(100 * x / t) for x in w]
    cfg = struct.pack("<24H", 0, I(vista), 95, 125, I(dl), I(dh), I(agg), I(60 * pausa), *pc, I(corsa / 5.4 * 100), I(vita), I(ritmo),
                      10, 14, 8, 14, 14, 11, 18, 23)
    j = lambda x: _w(0x0C000000 | (x >> 2))
    return [(0x7914000, BRW_CODE, b"\0" * len(BRW_CODE)), (0x7918000, cfg, b"\0" * len(cfg)),
            (0x696AE4, j(0x7914000), _w(0xAEA3051C)), (0x696FDC, j(0x7914008), _w(0xAE63051C)),
            (0x687720, _w(0x08000000 | (0x7914050 >> 2)) + _w(0), _w(0x8C860024) + _w(0x14C00003)),
            (0x726534, _w(0x79146D8) + _w(0x791531C) + _w(0x7915F78) * 2, _w(0x675690) + _w(0x6793E0) + _w(0x67C3F0) + _w(0x67D000)),
            (0x6404D8, j(0x79168A4), _w(0x0C18D1C8)), (0x71FB8C, _w(0x7916A94), _w(0x59CC00)),
            # e31_000.bin ed ep31_tbl.bin: caricamento, azzeramento, rilascio
            (0x5BEF88, j(0x7916454), j(0x1D8A50)), (0x5BF1FC, j(0x79165FC), j(0x66B980)), (0x5BE920, j(0x7916648), j(0x1B0EC0)), (0x1B1E00, j(0x79166CC), j(0x1B1BD0)),
            # ID 1F: voce del .emd e scheda della variante 0x63 (mai usata dal gioco): modello E31, animazioni e suoni dello zombie
            (0x696240, j(0x79140DC) + _w(0), _w(0x92A30003) + _w(0xA2C30003)),
            (0x696A18, j(0x7914110), j(0x57E6D0)), (0x696F10, j(0x7914118), j(0x57E6D0)),
            (0x696C04, _w(0x08000000 | (0x7914148 >> 2)), _w(0x92830002)), (0x696C6C, j(0x7914184), j(0x1B2E80)), (0x5BF2AC, j(0x7916778), j(0x1B2B20)),
            (0x358080, bytes([0x79, 0x73, 1, 2, 0, 0, 0, 2]) + struct.pack("<f", gr / 100.0) + bytes([1, 1, 0, 0]), bytes.fromhex("02020102000000000ad7833f01010000"))]


def zsp_pos():
    return leech_pos("zombie_altezza", ZSP_DEF, ZSP_LIM)


def zsp_writes(pos=(100.0, 75.0, 45.0, 100.0)):
    cfg = struct.pack("<5f", pos[0] / 100.0, pos[1] * 3.14159265 / 180.0, pos[2], 0.15, pos[3] / 100.0)
    return [(0x790C000, ZSP_CODE, b"\0" * len(ZSP_CODE)), (0x790E000, cfg, b"\0" * len(cfg)),
            (0x349D14, _w(0x0C000000 | (0x790C000 >> 2)), _w(0x0C169890)),
            (0x349D24, _w(0x0C000000 | (0x790C00C >> 2)), _w(0x0C0D276C))]


def leech_pos(key="sanguisuga", DEF=LEECH_DEF, LIM=LEECH_LIM):
    d = load_settings().get(key, {})
    out = []
    for k in DEF:
        try:
            v = float(str(d.get(k, DEF[k])).replace(",", "."))
        except (TypeError, ValueError, AttributeError):
            v = float(DEF[k])
        lo, hi = LIM.get(k, (-60, 60))
        out.append(max(float(lo), min(float(hi), v)))
    return out


def leech_writes(pos=(0.0, 6.0, 18.0, 110.0, 130.0, 4, 2, 30, 60, 1, 1, 50, 2)):
    size, speed = pos[3] / 100.0, pos[4] / 100.0
    turn = max(1, int(round(0x16C * speed)))
    code = b"".join(_w(v) for v in (0x3C010790, 0xC4215410, 0x08157AC0, 0x46016302)) + struct.pack("<f", speed)
    w = [(0x71A220, struct.pack("<I3f", 21, *pos[:3]), struct.pack("<I3f", 11, -15.0, 0.0, 20.0)),
         (0x5BD0A4, _w(0x24030000), _w(0x24030003)),
         (0x5BD0AC, _w(0x24020000), _w(0x24020005)),
         (0x5BD0B4, _w(0x24020000), _w(0x24020009)),
         (0x5BD0BC, _w(0x24020000), _w(0x24020002)),
         (0x358608, struct.pack("<f", size), struct.pack("<f", 1.0)),
         (0x7905400, code, b"\0" * len(code))]
    bites, dmg, keys, climb, crawl, death, single, dmg1 = [int(round(v)) for v in pos[5:13]]
    head = struct.pack("<6Hf", bites, keys, LEECH_ROW[dmg - 1], climb, crawl, death, 1.5) + struct.pack("<2H", single, LEECH_ROW[dmg1 - 1])
    rec = b"".join(struct.pack("<I2H", 0x60, n, n) for n in (1, 2, 3, 4, 0x33, 0x34, 0x35, 0x36))
    name = b"data\\rom\\motion\\enemy\\ep55_tbl.bin\0"

    def jal(a):
        return _w(0x0C000000 | (a >> 2))

    def new(a, d):
        d += b"\0" * (-len(d) % 4)
        w.append((a, d, b"\0" * len(d)))
    new(0x7908000, LEECH_CODE)
    new(0x7908F00, head)
    new(0x7908F20, struct.pack("<I2HI2H", 0x60, 5, 5, 0x60, 0x37, 0x37))      # colpo singolo: uomo, donna
    new(0x7908F68, bytes((1, 2, 0, 0, 3, 4, 5, 0, 8, 10, 8, 10)))
    new(0x7908F80, name)
    new(0x7908FC0, rec)
    # punti della salita: pancia, petto; da dietro schiena bassa, schiena alta, lato della testa
    pts = ((10, 0.0, -8.0, 24.0), (11, 0.0, 0.0, 22.0), (10, 0.0, -8.0, -24.0), (11, 0.0, 4.0, -22.0), (21, 18.0, 6.0, 2.0))
    old = ((11, 15.0, 0.0, 20.0), (10, 0.0, 0.0, 25.0), (11, -15.0, 0.0, -20.0), (11, 15.0, 0.0, -20.0), (10, 0.0, 0.0, -25.0))
    w[0] = (0x71A220, w[0][1] + b"".join(struct.pack("<I3f", *q) for q in pts), w[0][2] + b"".join(struct.pack("<I3f", *q) for q in old))
    w += [(0x721CA4, b"\x83", b"\0"),                                      # attacco 0x40: reazione 0x83 (presa, tipo 3 mai usato)
          (0x71EA2C, _w(0x79085B0), _w(0x6174B0)), (0x75153C, _w(0x567E84), _w(0x567E54)),      # vittima: esecuzione, tasti
          (0x721CC1, b"\x5a\x2a\0\x89", b"\x01\x2a\0\0"),                    # attacco 0x41: colpo singolo, reazione 0x89 (tipo 9)
          (0x71EA44, _w(0x79085B0), _w(0x6174B0)), (0x5BB454, jal(0x7908550), jal(0x5ABDA0)),
          (0x751E30, _w(0x7908040) + _w(0x7908060), _w(0x5BB640) + _w(0x5BB6AC)),            # sanguisuga attaccata: stati 0 e 1
          (0x5BB480, jal(0x7908080), jal(0x57CAF0)),
          (0x1DA7C8, _w(0x08000000 | (0x7908000 >> 2)) + _w(0), _w(0x2861001B) + _w(0x10200017))]  # ELF: carica ep55_tbl.bin
    for a in (0x5BABE0, 0x5BAEA8, 0x5BAFAC, 0x5BB0B8):
        w.append((a, _w(0x0C000000 | (0x7905400 >> 2)), _w(0x0C000000 | (0x55EB00 >> 2))))
    for a in (0x5BAE08, 0x5BAF0C, 0x5BB040):
        w.append((a, _w(0x24030000 | turn), _w(0x2403016C)))
    return w


# Gruppi solo pnach. In ogni lettore di filmati il gioco chiede l'interruttore di debug 0x0E (0x1B7A70, sempre 0):
# se fosse acceso salterebbe il filmato come se fosse finito. Qui il salto e' forzato solo nei punti scelti.
# una riga per gruppo: solo il concetto chiave e il file che serve (i dettagli stanno nelle note del progetto)
DESC = {
    "grab_sounds": "Voce di dolore quando un nemico afferra il giocatore.",
    "pl_anim": "Pose da fermo Caution, Danger e a terra personalizzate. Servono gli ID nei pl0N_pc_000.",
    "pl_hurt": "Animazioni di colpo personalizzate. Servono gli ID 0x132 e 0x133 nei pl0N_pc_000.",
    "pl_morso": "Animazioni del morso personalizzate. Servono gli ID 0x72 e 0x73 nei pl0N_pc_000.",
    "no_virus": "Il virus non sale e l'indicatore sparisce.",
    "gamma_attacchi": "Nuovi attacchi per l'Hunter Gamma fuori dall'acqua.",
    "licker_presa": "Il Licker afferra anche da terra.",
    "zombie_vomito": "Lo zombie vomita anche in piano.",
    "pl_banco": "Ogni personaggio puo' usare le animazioni di un altro.",
    "fermo_l3": "L3 ferma il gioco senza aprire il menu.",
    "menu_banco": "L1/R1 cambiano le animazioni nella scelta del personaggio. Serve il gruppo del banco.",
    "salta_intro": "Salta il filmato iniziale.",
    "vai_al_menu": "Avvio dritto al menu principale.",
    "telecamera_r3": "Terza persona con R3. Stick destro ruota, R2/L2 zoom (nel fermo L3 anche con la camera normale).",
    "stamina": "Correndo ci si stanca. Serve mp800_tbl.bin.",
    "sanguisuga_faccia": "Nuovo attacco e presa alla faccia per la sanguisuga. Serve ep55_tbl.bin.",
    "zombie_altezza": "Nel morso lo zombie si piega fino al collo dei personaggi bassi.",
    "zombie_finestra": "Alla finestra lo zombie entra tirando la vittima e la butta a terra, invece di uccidere.",
    "brawler": "Brawler: nemico ID 1F, insegue e fa combo di pugni e calci. Servono e31_000.bin ed ep31_tbl.bin nuovi.",
    "tosse_inciampo": "Tosse da avvelenati, inciampo correndo in Danger. Servono la stamina accesa e mp800_tbl.bin nuovo.",
    "salta_fmv_scenari": "Salta i filmati durante gli scenari.",
}
EXTRA_GROUPS = [
    ("salta_intro", "1.DAT: salta l'intro all'avvio",
     "",
     [_never(0x54FF48, 0x1C400008), _never(0x54FF84, 0x10600014)], b"demo.bin"),
    ("vai_al_menu", "1.DAT: dall'avvio dritto al menu principale",
     "",
     [(0x543314, _w(0x0DE40000), _w(0x0C150CD4)), (0x7900000, b"\xe0\xff\xbd'\x10\x00\xbf\xff\x00\x00\xb0\xff-\x80\x80\x00X5\r\x0c\x00\x00\x00\x00\xf8\xb6\x06\x0c\x00\x00\x00\x00\xa8\xe8\x06\x0c\x03\x00\x04$\xac\xee\x06\x0c\x00\x00\x00\x00h\x00\x00\xae\x02\x00\x02$\x00\x00\x02\xa2\x01\x00\x00\xa2\x02\x00\x00\xa2\x08\x00\x00\xa6\x10\x00\xbf\xdf\x00\x00\xb0\xdf\x08\x00\xe0\x03 \x00\xbd'", b"\0" * 88)], b"demo.bin"),
    ("telecamera_r3", "2.DAT: telecamera alle spalle con R3",
     "",
     [(0x5CEFB8, _w(0x0C000000 | (CAM_FREE >> 2)), _w(0x0C173C64)),
      (CAM_FREE, CAM_FREE_CODE, b"\0" * len(CAM_FREE_CODE)),
      (CAM_TOG, b"".join(_w(x) for x in _cam_tog), b"\0" * (4 * len(_cam_tog))),
      (CAM_STUB, b"".join(_w(x) for x in _cam_stub), b"\0" * (4 * len(_cam_stub))),
      (CAM_FRZ, b"".join(_w(x) for x in _cam_frz), b"\0" * (4 * len(_cam_frz)))] +
     [(a, n, o) for a, n, o in CAM_PATCHES] + list(CAM_HOOKS), b"game.bin"),
    ("stamina", "2.DAT: stamina (correndo si stanca)",
     "",
     stamina_writes({}), b"game.bin"),
    ("sanguisuga_faccia", "2.DAT: sanguisuga con presa alla faccia",
     "",
     leech_writes(), b"game.bin"),
    ("zombie_altezza", "2.DAT: morso dello zombie adattato all'altezza",
     "",
     zsp_writes(), b"game.bin"),
    ("zombie_finestra", "2.DAT: zombie alla finestra, trascina a terra",
     "",
     fin_writes(), b"game.bin"),
    ("tosse_inciampo", "2.DAT: tosse da avvelenato e inciampo in Danger",
     "",
     tt_writes(), b"game.bin"),
    ("brawler", "2.DAT: brawler (nemico che insegue e fa combo)",
     "",
     brw_writes(), b"game.bin"),
    ("salta_fmv_scenari", "0.DAT: salta i filmati in partita",
     "",
     [_always(0x34D23C, 0x1440007A), _never(0x34D7D4, 0x10400004), _never(0x34D9E0, 0x10400003)], b"submain."),
]
# gruppi dello 0.DAT attivi solo con un certo modulo a 0x543000: {gruppo: (modulo attivo, modulo in cui si ripristina)}
WHEN = {"salta_fmv_scenari": (b"game.bin", b"demo.bin")}


def refresh_stamina(cfg=None):
    """riscrive le patch del gruppo stamina con i numeri delle impostazioni"""
    for i, g in enumerate(EXTRA_GROUPS):
        if g[0] == "stamina":
            EXTRA_GROUPS[i] = g[:3] + (stamina_writes(cfg),) + g[4:]
        elif g[0] == "sanguisuga_faccia":
            EXTRA_GROUPS[i] = g[:3] + (leech_writes(leech_pos()),) + g[4:]
        elif g[0] == "zombie_altezza":
            EXTRA_GROUPS[i] = g[:3] + (zsp_writes(zsp_pos()),) + g[4:]
        elif g[0] == "zombie_finestra":
            EXTRA_GROUPS[i] = g[:3] + (fin_writes(zsp_pos()[4:]),) + g[4:]
        elif g[0] == "brawler":
            EXTRA_GROUPS[i] = g[:3] + (brw_writes(brw_pos()),) + g[4:]
        elif g[0] == "tosse_inciampo":
            EXTRA_GROUPS[i] = g[:3] + (tt_writes(tt_pos()),) + g[4:]


def all_groups():
    _need_rp()
    a = [tuple(g[:4]) + (g[4] if len(g) > 4 else b"game.bin",) for g in rp.GROUPS] + list(EXTRA_GROUPS)
    return [(g[0], g[1], DESC.get(g[0], g[2])) + tuple(g[3:]) for g in a]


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
         "description=" + g[2]]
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
    if "tosse_inciampo" in gids and "stamina" not in gids:
        on_line("ATTENZIONE: tosse e inciampo funzionano solo con il gruppo stamina: accendi anche quello.")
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
def leech_dialog(root, log=lambda t: None, name="Sanguisuga", key="sanguisuga", DEF=LEECH_DEF, LAB=LEECH_LAB, LIM=LEECH_LIM):
    """regolazioni della sanguisuga o del morso dello zombie"""
    import tkinter as tk
    from tkinter import ttk
    w = tk.Toplevel(root)
    w.title(name)
    w.resizable(False, False)
    f = ttk.Frame(w, padding=12)
    f.pack()
    q = ttk.Frame(f)
    q.pack(anchor="w")
    pv = {}
    for i, (k, val) in enumerate(zip(DEF, leech_pos(key, DEF, LIM))):
        pv[k] = tk.StringVar(w, value="%g" % val)
        ttk.Label(q, text=LAB[k]).grid(row=i, column=0, sticky="w", padx=(0, 8), pady=1)
        lo, hi = LIM.get(k, (-60, 60))
        ttk.Spinbox(q, from_=lo, to=hi, increment=5 if k in ("grandezza", "velocita", "tasti", "salita") or key != "sanguisuga" else 1, width=7, textvariable=pv[k]).grid(row=i, column=1)

    def ok():
        save_settings({key: {k: x.get() for k, x in pv.items()}})
        refresh_stamina()
        log(name + ": salvato. Premi 'Scrivi nel pnach'.")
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
    root.geometry("940x780")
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
    ttk.Label(top, text="DAT originali dell'ISO (non vengono modificati). Nessuna casella = tolti dal pnach.", foreground="#555").grid(row=7, column=0, columnspan=3, sticky="w")

    # in basso prima i pulsanti e il registro, cosi' restano visibili; i gruppi scorrono nello spazio rimasto
    logbox = scrolledtext.ScrolledText(root, height=9, state="disabled")
    logbox.pack(side="bottom", fill="x", padx=10, pady=(0, 8))
    bt = ttk.Frame(root)
    bt.pack(side="bottom", fill="x", padx=10, pady=8)
    lf = ttk.LabelFrame(root, text="Gruppi", padding=4)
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
    ttk.Label(bt, text="Regola:").pack(side="left", padx=(8, 6))
    ttk.Button(bt, text="Stamina...", command=lambda: stamina_dialog(root, log)).pack(side="left", padx=(0, 8))
    ttk.Button(bt, text="Sanguisuga...", command=lambda: leech_dialog(root, log)).pack(side="left", padx=(0, 8))
    ttk.Button(bt, text="Morso...", command=lambda: leech_dialog(root, log, "Morso dello zombie", "zombie_altezza", ZSP_DEF, ZSP_LAB, ZSP_LIM)).pack(side="left", padx=(0, 8))
    ttk.Button(bt, text="Tosse e inciampo...", command=lambda: leech_dialog(root, log, "Tosse e inciampo", "tosse_inciampo", TT_DEF, TT_LAB, TT_LIM)).pack(side="left", padx=(0, 8))
    ttk.Button(bt, text="Brawler...", command=lambda: leech_dialog(root, log, "Brawler", "brawler", BRW_DEF, BRW_LAB, BRW_LIM)).pack(side="left", padx=(0, 8))
    for v in [v_dir, v_crc, v_dat2, v_dat1, v_dat0, v_snd] + list(vars_.values()):
        v.trace_add("write", store)
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("--cli", "--list"):
        sys.exit(cli(sys.argv[2:] if sys.argv[1] == "--cli" else ["--list"]))
    gui()
