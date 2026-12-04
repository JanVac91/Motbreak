#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
REOB AFS/ISO Tool  v0.1
Resident Evil Outbreak (File 1 / File 2)

Sostituto moderno di AFSExplorer:
  - apre un'ISO (2048 byte/settore), un .afs, o un file .DAT che e' un AFS
  - naviga ANNIDATO:  ISO -> NETBIO00.DAT -> r040.afs -> e040.emd
  - estrae / sostituisce file a qualsiasi livello (anche 2.DAT, SLPM_656.92, 0.DAT ...)
  - ricostruisce gli AFS e l'ISO da solo: se un file cresce, i settori dopo vengono
    spostati e directory / path table / PVD vengono aggiornati (nessun limite di spazio)
  - "Libera spazio ADX": sostituisce gli .adx di un AFS con segnaposto silenziosi minimi
    (la voce resta nell'AFS, cosi' gli indici degli altri file non cambiano)

Non modifica mai l'originale: scrive un file nuovo. Con "sovrascrivi" l'originale
diventa <file>.bak (creato la prima volta, mai sovrascritto dopo).

Uso:
  python reob_afs_tool.py                         -> interfaccia grafica
  python reob_afs_tool.py list  FILE [PERCORSO] [-d PROFONDITA]
  python reob_afs_tool.py extract FILE PERCORSO CARTELLA
  python reob_afs_tool.py replace FILE -o USCITA  PERCORSO=FILE_LOCALE [...]
  python reob_afs_tool.py free-adx FILE PERCORSO_AFS -o USCITA [--placeholder FILE] [--zero]
Il PERCORSO usa '/' e non distingue maiuscole: NETBIO00.DAT/r040.afs/e040.emd
Si possono combinare: replace con piu' coppie, oppure --free-adx ripetuto in replace.

NOTE
  - Le immagini con UDF/Joliet vengono segnalate: il gioco legge l'ISO9660, ma una
    ricostruzione che sposta i settori non aggiorna UDF/Joliet.
  - I segnaposto ADX sono generati dall'intestazione di ogni .adx originale (stessi canali
    e frequenza, 32 campioni di silenzio, nessun loop). NON provati in gioco: testare in PCSX2.
"""

import bisect
import os
import struct
import sys
import time

SECTOR = 2048
CHUNK = 4 * 1024 * 1024
AFS_ALIGN = 0x800


# =============================================================================
# BLOB: sequenze di byte "pigre" (non si carica mai un file da 4 GB in memoria)
# =============================================================================

_FH = {}


def _fh(path):
    f = _FH.get(path)
    if f is None or f.closed:
        f = open(path, "rb")
        _FH[path] = f
    return f


def close_all_files():
    for f in list(_FH.values()):
        try:
            f.close()
        except Exception:
            pass
    _FH.clear()


class Blob:
    size = 0

    def read(self, off, n):
        raise NotImplementedError

    def write_to(self, fp, progress=None):
        off = 0
        while off < self.size:
            n = min(CHUNK, self.size - off)
            fp.write(self.read(off, n))
            off += n
            if progress:
                progress(n)

    def slice(self, off, n):
        return SliceBlob(self, off, n)


class BytesBlob(Blob):
    def __init__(self, data):
        self.data = bytes(data)
        self.size = len(self.data)

    def read(self, off, n):
        return self.data[off:off + n]


class FileBlob(Blob):
    def __init__(self, path, off=0, size=None):
        self.path = os.path.abspath(path)
        self.off = off
        self.size = (os.path.getsize(self.path) - off) if size is None else size

    def read(self, off, n):
        n = max(0, min(n, self.size - off))
        f = _fh(self.path)
        f.seek(self.off + off)
        return f.read(n)


class SliceBlob(Blob):
    def __init__(self, parent, off, size):
        if off < 0 or size < 0 or off + size > parent.size:
            raise ValueError("slice fuori dai limiti (%d+%d > %d)" % (off, size, parent.size))
        self.parent, self.off, self.size = parent, off, size

    def read(self, off, n):
        n = max(0, min(n, self.size - off))
        return self.parent.read(self.off + off, n)


class ZeroBlob(Blob):
    def __init__(self, n):
        self.size = n

    def read(self, off, n):
        return bytes(max(0, min(n, self.size - off)))


class ConcatBlob(Blob):
    def __init__(self, parts):
        self.parts = [p for p in parts if p.size > 0]
        self.starts, t = [], 0
        for p in self.parts:
            self.starts.append(t)
            t += p.size
        self.size = t

    def read(self, off, n):
        out = []
        n = min(n, self.size - off)
        while n > 0:
            i = bisect.bisect_right(self.starts, off) - 1
            p = self.parts[i]
            o = off - self.starts[i]
            c = min(n, p.size - o)
            out.append(p.read(o, c))
            off += c
            n -= c
        return b"".join(out)

    def write_to(self, fp, progress=None):  # evita di ricomporre a pezzi
        for p in self.parts:
            p.write_to(fp, progress)


def overlay(base, patches):
    """base con zone sostituite. patches = [(offset, Blob)] senza sovrapposizioni.
    La dimensione risultante e' quella di base (le patch non la allungano)."""
    parts, pos = [], 0
    for off, b in sorted(patches, key=lambda x: x[0]):
        if off < pos:
            raise ValueError("patch sovrapposte")
        if off > pos:
            parts.append(base.slice(pos, off - pos))
        parts.append(b)
        pos = off + b.size
    if pos > base.size:
        raise ValueError("patch oltre la fine")
    if pos < base.size:
        parts.append(base.slice(pos, base.size - pos))
    return ConcatBlob(parts)


def align(n, a):
    return (n + a - 1) // a * a


def ceil_sectors(n):
    return (n + SECTOR - 1) // SECTOR


# =============================================================================
# AFS
# =============================================================================

def is_afs(blob):
    if blob.size < 16:
        return False
    h = blob.read(0, 8)
    if h[:3] != b"AFS" or h[3] not in (0, 0x20):
        return False
    n = struct.unpack_from("<I", h, 4)[0]
    if n == 0 or n > 200000 or 8 + 8 * n + 8 > blob.size:
        return False
    toc = blob.read(8, 8 * n)
    last = 8 + 8 * n + 8
    for i in range(n):
        o, s = struct.unpack_from("<II", toc, i * 8)
        if s and (o < last or o + s > blob.size):
            return False
    return True


def _decode_name(b):
    b = b.split(b"\0", 1)[0]
    for enc in ("cp932", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return ""


def sniff_ext(head):
    if head[:4] == b"AFS\0" or head[:4] == b"AFS ":
        return ".afs"
    if head[:2] == b"\x80\x00":
        return ".adx"
    if head[:4] == b"RIFF":
        return ".wav"
    if head[:4] == b"MWo3":
        return ".dat"
    return ".bin"


class AfsEntry:
    def __init__(self, index, name, blob, meta, orig_off, orig_size, cap):
        self.index, self.name, self.blob = index, name, blob
        self.meta = meta                  # 48 byte grezzi della tabella nomi (o None)
        self.orig_off, self.orig_size, self.cap = orig_off, orig_size, cap


class Afs:
    """Contenitore AFS. Si possono SOSTITUIRE le voci (stesso numero di voci)."""

    def __init__(self, blob):
        self.src = blob
        h = blob.read(0, 8)
        self.magic = h[:4]
        n = struct.unpack_from("<I", h, 4)[0]
        toc = blob.read(8, 8 * n)
        offs = [struct.unpack_from("<II", toc, i * 8) for i in range(n)]
        mo, ms = struct.unpack("<II", blob.read(8 + 8 * n, 8))
        self.meta_off, self.meta_size = 0, 0
        names = [None] * n
        metas = [None] * n
        if mo >= 8 + 8 * n + 8 and ms >= 48 * n and mo + ms <= blob.size:
            self.meta_off, self.meta_size = mo, ms
            raw = blob.read(mo, 48 * n)
            for i in range(n):
                rec = raw[i * 48:(i + 1) * 48]
                metas[i] = rec
                names[i] = _decode_name(rec[:32])
        # capacita' di ogni voce = distanza dalla voce/blocco successivo
        starts = sorted(set([o for o, s in offs] + ([mo] if self.meta_off else []) + [blob.size]))
        self.entries = []
        used = {}
        for i, (o, s) in enumerate(offs):
            nxt = starts[bisect.bisect_right(starts, o)] if o < blob.size else blob.size
            nm = names[i] or ("entry_%04d%s" % (i, sniff_ext(blob.read(o, 4))))
            if nm in used:
                used[nm] += 1
                nm = "%s#%d" % (nm, i)
            else:
                used[nm] = 1
            self.entries.append(AfsEntry(i, nm, blob.slice(o, s), metas[i], o, s, 0 if s == 0 else max(s, nxt - o)))

    # -- ricostruzione -------------------------------------------------------
    def changed(self):
        return [e for e in self.entries if not (isinstance(e.blob, SliceBlob) and e.blob.parent is self.src
                                                and e.blob.off == e.orig_off and e.blob.size == e.orig_size)]

    def _meta_patch(self, e, real_size, touched=True):
        """Record da 48 byte della tabella nomi. Come fa AFSExplorer, per una voce
        sostituita: campo extra (+44) = dimensione REALE del file nuovo, data (+32) = ora.
        (La dimensione nel TOC e' invece la dimensione dello SLOT.)"""
        if e.meta is None:
            return None
        m = bytearray(e.meta)
        if touched:
            struct.pack_into("<I", m, 44, real_size)
            t = time.localtime()
            struct.pack_into("<6H", m, 32, t.tm_year, t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec)
        return bytes(m)

    def build(self, compact=False):
        """Restituisce un Blob con l'AFS ricostruito.
        compact=False: tenta di mantenere gli offset originali (veloce, stessa dimensione);
                       se una voce non ci sta, passa da solo a compact.
        compact=True : riscrive tutto in modo compatto (recupera lo spazio)."""
        ch = self.changed()
        if not ch:
            return self.src
        n = len(self.entries)
        if not compact and all(e.blob.size <= e.cap for e in ch):
            return self._build_preserve(ch)
        return self._build_compact()

    def _build_preserve(self, ch):
        toc = bytearray(self.src.read(0, 8 + 8 * len(self.entries) + 8))
        patches = []
        meta = None
        if self.meta_off:
            meta = bytearray(self.src.read(self.meta_off, self.meta_size))
        for e in ch:
            # la dimensione nel TOC e' lo slot: resta quella originale se il file nuovo ci sta
            slot = max(e.blob.size, e.orig_size)
            struct.pack_into("<I", toc, 8 + e.index * 8 + 4, slot)
            patches.append((e.orig_off, ConcatBlob([e.blob, ZeroBlob(slot - e.blob.size)])))
            if meta is not None and e.meta is not None:
                m = self._meta_patch(e, e.blob.size)
                meta[e.index * 48:(e.index + 1) * 48] = m
        patches.append((0, BytesBlob(toc)))
        if meta is not None:
            patches.append((self.meta_off, BytesBlob(meta)))
        return overlay(self.src, patches)

    def _build_compact(self):
        n = len(self.entries)
        pos = align(8 + 8 * n + 8, AFS_ALIGN)
        toc = bytearray(b"AFS\0")
        toc[:4] = self.magic
        toc += struct.pack("<I", n)
        parts = []
        offs = []
        for e in self.entries:
            offs.append(pos)
            pos += align(e.blob.size, AFS_ALIGN)
        has_meta = self.meta_off != 0
        meta_off = pos if has_meta else 0
        for e, o in zip(self.entries, offs):
            toc += struct.pack("<II", o, e.blob.size)
        toc += struct.pack("<II", meta_off, 48 * n if has_meta else 0)
        parts.append(BytesBlob(bytes(toc)))
        parts.append(ZeroBlob(offs[0] - len(toc) if n else 0))
        for e in self.entries:
            parts.append(e.blob)
            parts.append(ZeroBlob(align(e.blob.size, AFS_ALIGN) - e.blob.size))
        if has_meta:
            m = bytearray()
            chg = set(id(x) for x in self.changed())
            for e in self.entries:
                if e.meta is None:
                    m += bytes(48)
                else:
                    m += self._meta_patch(e, e.blob.size, id(e) in chg)
            parts.append(BytesBlob(bytes(m)))
            parts.append(ZeroBlob(align(len(m), AFS_ALIGN) - len(m)))
        return ConcatBlob(parts)


# =============================================================================
# ADX segnaposto
# =============================================================================

def make_silent_adx(orig):
    """Genera un ADX minimo (32 campioni di silenzio) dall'intestazione di 'orig'.
    Restituisce None se non e' un ADX riconoscibile."""
    if len(orig) < 0x20 or orig[:2] != b"\x80\x00":
        return None
    hdr = struct.unpack(">H", orig[2:4])[0] + 4
    enc, bsz, bits, ch = orig[4], orig[5], orig[6], orig[7]
    if enc not in (2, 3, 4) or bsz == 0 or ch == 0 or hdr < 0x20 or hdr > len(orig):
        return None
    h = bytearray(orig[:hdr])
    struct.pack_into(">I", h, 12, 32)        # campioni totali
    h[0x13] = 0                              # niente cifratura
    for i in range(0x14, max(0x14, hdr - 6)):  # azzera loop e campi opzionali (prima di "(c)CRI")
        h[i] = 0
    data = bytes(bsz * ch)                   # un frame di silenzio per canale
    footer = b"\x80\x01\x00\x0e" + bytes(bsz - 4)
    out = bytes(h) + data + footer
    return out + bytes(align(len(out), AFS_ALIGN) - len(out))


# =============================================================================
# ISO9660
# =============================================================================

class IsoError(Exception):
    pass


class IsoRec:
    def __init__(self, dir_lba, pos, length, lba, size, flags, name):
        self.dir_lba, self.pos, self.length = dir_lba, pos, length
        self.lba, self.size, self.flags, self.name = lba, size, flags, name
        self.children = None
        self.parent = None

    @property
    def is_dir(self):
        return bool(self.flags & 2)

    @property
    def clean_name(self):
        n = self.name
        if ";" in n:
            n = n.rsplit(";", 1)[0]
        return n


class IsoImage:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.size = os.path.getsize(self.path)
        self.blob = FileBlob(self.path)
        if self.size < 18 * SECTOR:
            raise IsoError("file troppo piccolo per essere un'ISO")
        pvd = self.blob.read(16 * SECTOR, SECTOR)
        if pvd[0] != 1 or pvd[1:6] != b"CD001":
            raise IsoError("non e' un'ISO9660 a 2048 byte/settore (PVD assente)")
        self.pvd = pvd
        self.vol_sectors = struct.unpack_from("<I", pvd, 80)[0]
        self.total_sectors = self.size // SECTOR
        self.pt_size = struct.unpack_from("<I", pvd, 132)[0]
        self.pt_lba = {
            "L": struct.unpack_from("<I", pvd, 140)[0],
            "L2": struct.unpack_from("<I", pvd, 144)[0],
            "M": struct.unpack_from(">I", pvd, 148)[0],
            "M2": struct.unpack_from(">I", pvd, 152)[0],
        }
        # descrittori di volume
        self.joliet = False
        s = 16
        while True:
            d = self.blob.read(s * SECTOR, 8)
            if d[1:6] != b"CD001":
                raise IsoError("sequenza dei descrittori di volume non valida")
            if d[0] == 2:
                self.joliet = True
            if d[0] == 255:
                break
            s += 1
            if s > 64:
                raise IsoError("terminatore dei descrittori non trovato")
        self.prefix_end = s + 1
        a = self.blob.read(256 * SECTOR, 4) if self.size > 257 * SECTOR else b""
        self.udf = len(a) == 4 and struct.unpack_from("<H", a, 0)[0] == 2
        self.dir_bytes = {}   # lba -> bytes
        self.root = self._rec_from(pvd[156:190], 0, 0)
        self.root.name = ""
        self.all_recs = []
        self._read_dir(self.root, set())

    @staticmethod
    def _rec_from(b, dir_lba, pos):
        ln = b[0]
        lba = struct.unpack_from("<I", b, 2)[0]
        size = struct.unpack_from("<I", b, 10)[0]
        flags = b[25]
        nl = b[32]
        raw = b[33:33 + nl]
        name = "." if raw == b"\0" else (".." if raw == b"\1" else raw.decode("latin-1"))
        return IsoRec(dir_lba, pos, ln, lba, size, flags, name)

    def _read_dir(self, d, seen):
        if d.lba in seen:
            return
        seen.add(d.lba)
        data = self.blob.read(d.lba * SECTOR, d.size)
        self.dir_bytes[d.lba] = data
        d.children = []
        pos = 0
        while pos < len(data):
            ln = data[pos]
            if ln == 0:
                pos = (pos // SECTOR + 1) * SECTOR
                continue
            r = self._rec_from(data[pos:pos + ln], d.lba, pos)
            pos += ln
            r.parent = d
            self.all_recs.append(r)
            if r.name in (".", ".."):
                continue
            d.children.append(r)
            if r.is_dir:
                self._read_dir(r, seen)

    def file_blob(self, rec):
        return self.blob.slice(rec.lba * SECTOR, rec.size)

    def find(self, path):
        cur = self.root
        for part in [p for p in path.replace("\\", "/").split("/") if p]:
            nxt = None
            for c in cur.children or []:
                if c.clean_name.lower() == part.lower() or c.name.lower() == part.lower():
                    nxt = c
                    break
            if nxt is None:
                return None
            cur = nxt
        return cur

    def _old(self, lba, sec):
        """settori originali (se l'immagine e' troncata, completa con zeri)"""
        start = lba * SECTOR
        want = sec * SECTOR
        have = max(0, min(want, self.size - start))
        return ConcatBlob([self.blob.slice(start, have), ZeroBlob(want - have)])

    # -- pianificazione / scrittura -------------------------------------------
    def plan(self, repl):
        """repl = {IsoRec: Blob}. Calcola il nuovo layout senza scrivere.
        Restituisce dict con regioni e dimensione totale in settori."""
        # estensioni note: directory, file (non vuoti), path table
        ext = {}   # old_lba -> dict(kind, old_sec, new_sec, blob, bytes)

        def add(lba, sec, kind, **kw):
            e = ext.get(lba)
            if e:
                if e["old_sec"] != sec and kind == "file" and e["kind"] == "file":
                    raise IsoError("file con estensioni sovrapposte (LBA %d)" % lba)
                return e
            e = dict(kind=kind, old_lba=lba, old_sec=sec, new_sec=sec, blob=None)
            e.update(kw)
            ext[lba] = e
            return e

        add(self.root.lba, ceil_sectors(self.root.size), "dir")
        for r in self.all_recs:
            if r.name in (".", ".."):
                continue
            if r.is_dir:
                add(r.lba, ceil_sectors(r.size), "dir")
            elif r.size > 0:
                add(r.lba, ceil_sectors(r.size), "file")
        for k, lba in self.pt_lba.items():
            if lba:
                add(lba, ceil_sectors(self.pt_size), "pt", which=k)
        for r, b in repl.items():
            if r.is_dir:
                raise IsoError("non si possono sostituire cartelle: %s" % r.name)
            if r.size == 0:
                raise IsoError("%s e' vuoto nell'ISO (nessuna estensione): non sostituibile" % r.name)
            e = ext[r.lba]
            e["blob"] = b
            e["new_sec"] = ceil_sectors(b.size)
            e["new_size"] = b.size
        order = sorted(ext.values(), key=lambda e: e["old_lba"])
        regions = []
        old_pos = self.prefix_end
        new_pos = self.prefix_end
        for e in order:
            if e["old_lba"] < old_pos:
                raise IsoError("estensioni sovrapposte o dentro i descrittori (LBA %d)" % e["old_lba"])
            if e["old_lba"] > old_pos:
                gap = e["old_lba"] - old_pos
                regions.append(dict(kind="raw", old_lba=old_pos, old_sec=gap, new_sec=gap, new_lba=new_pos))
                new_pos += gap
            e["new_lba"] = new_pos
            regions.append(e)
            new_pos += e["new_sec"]
            old_pos = e["old_lba"] + e["old_sec"]
        if old_pos < self.total_sectors:
            gap = self.total_sectors - old_pos
            regions.append(dict(kind="raw", old_lba=old_pos, old_sec=gap, new_sec=gap, new_lba=new_pos))
            new_pos += gap
        shifted = any(e.get("new_lba", e["old_lba"]) != e["old_lba"] for e in regions if e["kind"] != "raw")
        return dict(regions=regions, ext=ext, total=new_pos, shifted=shifted)

    def build(self, out_path, repl, progress=None):
        pl = self.plan(repl)
        if pl["shifted"] and self.joliet:
            raise IsoError("l'ISO ha un volume Joliet: la ricostruzione con spostamento dei settori non e' supportata")
        ext, regions = pl["ext"], pl["regions"]
        newlba = {lba: e["new_lba"] for lba, e in ext.items()}
        # directory aggiornate
        new_dirs = {}
        for lba, data in self.dir_bytes.items():
            new_dirs[lba] = bytearray(data)
        for r in self.all_recs:
            d = new_dirs[r.dir_lba]
            if r.size == 0 and not r.is_dir:
                continue
            e = ext.get(r.lba)
            if e is None:
                continue
            nl = e["new_lba"]
            struct.pack_into("<I", d, r.pos + 2, nl)
            struct.pack_into(">I", d, r.pos + 6, nl)
            if e.get("blob") is not None and not r.is_dir:
                ns = e["new_size"]
                struct.pack_into("<I", d, r.pos + 10, ns)
                struct.pack_into(">I", d, r.pos + 14, ns)
        # path table
        new_pts = {}
        for k, lba in self.pt_lba.items():
            if not lba:
                continue
            raw = bytearray(self.blob.read(lba * SECTOR, self.pt_size))
            be = k.startswith("M")
            p = 0
            while p < self.pt_size:
                ln = raw[p]
                if ln == 0:
                    break
                old = struct.unpack_from(">I" if be else "<I", raw, p + 2)[0]
                if old in newlba:
                    struct.pack_into(">I" if be else "<I", raw, p + 2, newlba[old])
                p += 8 + ln + (ln & 1)
            new_pts[k] = raw
        # PVD
        pvd = bytearray(self.pvd)
        delta = pl["total"] - self.total_sectors
        nv = self.vol_sectors + delta
        struct.pack_into("<I", pvd, 80, nv)
        struct.pack_into(">I", pvd, 84, nv)
        for k, off, be in (("L", 140, False), ("L2", 144, False), ("M", 148, True), ("M2", 152, True)):
            if self.pt_lba[k]:
                struct.pack_into(">I" if be else "<I", pvd, off, newlba[self.pt_lba[k]])
        rl = newlba[self.root.lba]
        struct.pack_into("<I", pvd, 156 + 2, rl)
        struct.pack_into(">I", pvd, 156 + 6, rl)

        total_bytes = pl["total"] * SECTOR
        done = [0]

        def prog(n):
            done[0] += n
            if progress:
                progress(done[0], total_bytes)

        tmp = out_path
        with open(tmp, "wb") as fp:
            # prefisso (area di sistema + descrittori), PVD aggiornato
            for s in range(self.prefix_end):
                fp.write(bytes(pvd) if s == 16 else self.blob.read(s * SECTOR, SECTOR))
            prog(self.prefix_end * SECTOR)
            for e in regions:
                if fp.tell() != e["new_lba"] * SECTOR:
                    raise IsoError("errore interno di layout a LBA %d" % e["old_lba"])
                k = e["kind"]
                if k == "raw":
                    self._old(e["old_lba"], e["old_sec"]).write_to(fp, prog)
                elif k == "dir":
                    data = bytes(new_dirs[e["old_lba"]])
                    data += bytes(e["new_sec"] * SECTOR - len(data))
                    fp.write(data)
                    prog(len(data))
                elif k == "pt":
                    data = bytes(new_pts[e["which"]])
                    data += bytes(e["new_sec"] * SECTOR - len(data))
                    fp.write(data)
                    prog(len(data))
                else:  # file
                    if e["blob"] is not None:
                        b = e["blob"]
                        b.write_to(fp, prog)
                        pad = e["new_sec"] * SECTOR - b.size
                    else:
                        b = self._old(e["old_lba"], e["old_sec"])
                        b.write_to(fp, prog)
                        pad = 0
                    if pad:
                        fp.write(bytes(pad))
                        prog(pad)
            if fp.tell() != total_bytes:
                raise IsoError("dimensione finale inattesa (%d != %d)" % (fp.tell(), total_bytes))
        return pl["total"] - self.total_sectors


# =============================================================================
# ALBERO DI NODI (ISO -> file -> AFS -> file ...)
# =============================================================================

class Node:
    """Un elemento navigabile. kind: 'iso' | 'dir' | 'file' | 'afs'(file che e' un AFS)"""

    def __init__(self, name, kind, blob=None, parent=None, rec=None):
        self.name, self.kind, self.parent, self.rec = name, kind, parent, rec
        self.orig_blob = blob
        self.replaced = None
        self.children = None
        self.afs = None
        self.iso = None
        self.compact = False
        self.entry = None

    # -- stato ---------------------------------------------------------------
    @property
    def path(self):
        parts, n = [], self
        while n is not None and n.parent is not None:
            parts.append(n.name)
            n = n.parent
        return "/".join(reversed(parts))

    def expandable(self):
        if self.kind in ("iso", "dir", "afs"):
            return True
        if self.kind == "file" and self.orig_blob is not None and self.replaced is None:
            try:
                return is_afs(self.orig_blob)
            except Exception:
                return False
        if self.kind == "file" and self.replaced is not None:
            return is_afs(self.replaced)
        return False

    def load(self):
        if self.children is not None:
            return self.children
        self.children = []
        if self.kind == "iso":
            for r in self.iso.root.children:
                self._add_iso(r)
        elif self.kind == "dir":
            for r in self.rec.children:
                self._add_iso(r)
        else:  # file/afs -> apri come AFS
            b = self.current_blob_raw()
            self.afs = Afs(b)
            for e in self.afs.entries:
                n = Node(e.name, "file", e.blob, self)
                n.entry = e
                if is_afs(e.blob):
                    n.kind = "afs"
                self.children.append(n)
            self.kind = "afs"
        return self.children

    def _add_iso(self, r):
        if r.is_dir:
            n = Node(r.clean_name, "dir", None, self, r)
        else:
            blob = self.root().iso.file_blob(r)
            n = Node(r.clean_name, "file", blob, self, r)
            if r.size >= 16 and is_afs(blob):
                n.kind = "afs"
        self.children.append(n)

    def root(self):
        n = self
        while n.parent is not None:
            n = n.parent
        return n

    def current_blob_raw(self):
        return self.replaced if self.replaced is not None else self.orig_blob

    # -- blob effettivo -------------------------------------------------------
    def dirty(self):
        if self.replaced is not None:
            return True
        if self.children:
            if self.afs is not None and self.compact:
                return True
            return any(c.dirty() for c in self.children)
        return self.afs is not None and self.compact

    def get_blob(self):
        if self.afs is not None and self.children is not None and self.dirty():
            for c, e in zip(self.children, self.afs.entries):
                e.blob = c.get_blob()
            return self.afs.build(compact=self.compact)
        if self.replaced is not None:
            return self.replaced
        return self.orig_blob

    @property
    def size(self):
        if self.kind in ("dir", "iso"):
            return None
        return self.get_blob().size

    # -- azioni ----------------------------------------------------------------
    def replace_with(self, blob):
        if self.kind in ("dir", "iso"):
            raise ValueError("non si puo' sostituire una cartella")
        self.replaced = blob
        self.afs = None
        self.children = None
        self.compact = False
        self.kind = "afs" if is_afs(blob) else "file"

    def reset(self):
        self.replaced = None
        self.compact = False
        if self.kind not in ("dir", "iso") and self.orig_blob is not None:
            self.kind = "afs" if is_afs(self.orig_blob) else "file"
        if self.children:
            for c in self.children:
                c.reset()
        if self.entry is not None and self.entry.blob is not self.orig_blob:
            self.entry.blob = self.orig_blob

    def find(self, path):
        cur = self
        for part in [p for p in path.replace("\\", "/").split("/") if p]:
            cur.load() if cur.expandable() else None
            nxt = None
            for c in cur.children or []:
                if c.name.lower() == part.lower():
                    nxt = c
                    break
            if nxt is None:
                return None
            cur = nxt
        return cur

    def walk(self, depth=99, _lvl=0):
        yield _lvl, self
        if _lvl < depth and self.expandable():
            for c in self.load():
                for x in c.walk(depth, _lvl + 1):
                    yield x

    def free_adx(self, placeholder=None, zero=False):
        """Sostituisce gli .adx figli (solo un AFS aperto). Ritorna (n, byte_prima, byte_dopo, saltati)."""
        if self.kind not in ("afs",) and not self.expandable():
            raise ValueError("non e' un AFS")
        self.load()
        n = before = after = 0
        skipped = []
        for c in self.children:
            blob = c.get_blob()
            head = blob.read(0, 2)
            if not (c.name.lower().endswith(".adx") or head == b"\x80\x00"):
                continue
            data = blob.read(0, blob.size) if blob.size < 64 * 1024 * 1024 else None
            if data is None:
                skipped.append(c.name)
                continue
            if placeholder is not None:
                ph = placeholder
            elif zero:
                ph = bytes(4)
            else:
                ph = make_silent_adx(data)
            if ph is None:
                skipped.append(c.name)
                continue
            before += blob.size
            after += len(ph)
            c.replace_with(BytesBlob(ph))
            n += 1
        self.compact = True
        return n, before, after, skipped


def open_root(path):
    """Apre un file e restituisce il nodo radice (iso/afs/file)."""
    path = os.path.abspath(path)
    try:
        iso = IsoImage(path)
    except IsoError:
        iso = None
    if iso is not None:
        root = Node(os.path.basename(path), "iso", None, None)
        root.iso = iso
        root.src_path = path
        return root
    blob = FileBlob(path)
    if not is_afs(blob):
        raise IsoError("%s non e' ne' un'ISO9660 ne' un AFS" % os.path.basename(path))
    root = Node(os.path.basename(path), "afs", blob, None)
    root.src_path = path
    root.load()
    return root


def collect_iso_repl(root):
    """{IsoRec: Blob} per i file dell'ISO che hanno modifiche."""
    repl = {}

    def rec(n):
        if n.kind == "dir" or n.kind == "iso":
            for c in (n.children or []):
                rec(c)
        else:
            if n.rec is not None and n.dirty():
                repl[n.rec] = n.get_blob()
    rec(root)
    return repl


def save_root(root, out_path, overwrite_original=False, progress=None):
    """Scrive il risultato. Se overwrite_original: l'originale diventa .bak (una volta sola)."""
    src = root.src_path
    final = os.path.abspath(out_path)
    same = os.path.abspath(src) == final
    tmp = final + ".tmp"
    info = {}
    if root.kind == "iso":
        repl = collect_iso_repl(root)
        pl = root.iso.plan(repl)
        info["delta_sectors"] = pl["total"] - root.iso.total_sectors
        info["shifted"] = pl["shifted"]
        info["warn_udf"] = root.iso.udf and pl["shifted"]
        root.iso.build(tmp, repl, progress)
    else:
        b = root.get_blob()
        done = [0]

        def pr(n):
            done[0] += n
            if progress:
                progress(done[0], b.size)
        with open(tmp, "wb") as fp:
            b.write_to(fp, pr)
        info["delta_sectors"] = (b.size - os.path.getsize(src)) // SECTOR
    close_all_files()
    if same:
        bak = final + ".bak"
        if not os.path.exists(bak):
            os.replace(final, bak)
        else:
            os.remove(final)
    elif os.path.exists(final):
        os.remove(final)
    os.replace(tmp, final)
    return info


# =============================================================================
# CLI
# =============================================================================

def _fmt(n):
    if n is None:
        return ""
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return ("%d %s" % (n, u)) if u == "B" else ("%.1f %s" % (n, u))
        n /= 1024.0


def _blobs_diff(a, b):
    """Confronta due blob di pari dimensione. -> (byte diversi, primo offset, ultimo offset)"""
    n = a.size
    off = cnt = 0
    first = last = None
    while off < n:
        c = min(CHUNK, n - off)
        x, y = a.read(off, c), b.read(off, c)
        if x != y:
            for i in range(0, c, 4096):
                xs, ys = x[i:i + 4096], y[i:i + 4096]
                if xs != ys:
                    for j, (p, q) in enumerate(zip(xs, ys)):
                        if p != q:
                            cnt += 1
                            if first is None:
                                first = off + i + j
                            last = off + i + j
        off += c
    return cnt, first, last


class _Lines:
    def __init__(self, maxlines):
        self.n, self.max, self.cut = 0, maxlines, False

    def __call__(self, s):
        self.n += 1
        if self.n <= self.max:
            print(s)
        elif not self.cut:
            self.cut = True
            print("... (altre differenze omesse: usa --max per vederne di piu')")


def _afs_header_diff(na, nb, path, emit):
    A, B = na.afs, nb.afs
    if A.magic != B.magic:
        emit("%s: magic AFS diverso %r -> %r" % (path, A.magic, B.magic))
    if len(A.entries) != len(B.entries):
        emit("%s: numero di voci diverso %d -> %d" % (path, len(A.entries), len(B.entries)))
        return False
    if bool(A.meta_off) != bool(B.meta_off):
        emit("%s: tabella nomi presente solo in uno dei due (%s -> %s)" % (path, bool(A.meta_off), bool(B.meta_off)))
    shown = 0
    for ea, eb in zip(A.entries, B.entries):
        d = []
        if ea.orig_off != eb.orig_off:
            d.append("offset 0x%X -> 0x%X" % (ea.orig_off, eb.orig_off))
        if ea.orig_size != eb.orig_size:
            d.append("dimensione TOC %d -> %d" % (ea.orig_size, eb.orig_size))
        if ea.meta is not None and eb.meta is not None and ea.meta != eb.meta:
            ma, mb = ea.meta, eb.meta
            if ma[:32] != mb[:32]:
                d.append("nome nella tabella diverso")
            if ma[32:44] != mb[32:44]:
                d.append("data nella tabella diversa")
            if ma[44:48] != mb[44:48]:
                d.append("campo extra tabella nomi %d -> %d" % (struct.unpack("<I", ma[44:48])[0],
                                                              struct.unpack("<I", mb[44:48])[0]))
        if d:
            shown += 1
            if shown <= 40:
                emit("%s [%d] %s: %s" % (path, ea.index, ea.name, "; ".join(d)))
    if shown > 40:
        emit("%s: ... e altre %d voci con TOC diversa" % (path, shown - 40))
    return True


def _diff_node(a, b, path, emit):
    if a.kind in ("iso", "dir") or b.kind in ("iso", "dir"):
        ca = {c.name.lower(): c for c in a.load()}
        cb = {c.name.lower(): c for c in b.load()}
        for k in sorted(set(ca) | set(cb)):
            if k not in cb:
                emit("%s/%s: presente solo nel primo" % (path, ca[k].name))
                continue
            if k not in ca:
                emit("%s/%s: presente solo nel secondo" % (path, cb[k].name))
                continue
            x, y = ca[k], cb[k]
            p = path + "/" + x.name
            if x.rec is not None and y.rec is not None and x.kind != "dir":
                if x.rec.size != y.rec.size:
                    emit("%s: dimensione nella directory ISO %d -> %d" % (p, x.rec.size, y.rec.size))
            _diff_node(x, y, p, emit)
        return
    ba, bb = a.get_blob(), b.get_blob()
    same_size = ba.size == bb.size
    if same_size:
        cnt, first, last = _blobs_diff(ba, bb)
        if cnt == 0:
            return
    both_afs = a.expandable() and b.expandable() and is_afs(ba) and is_afs(bb)
    if both_afs:
        a.load()
        b.load()
        if not same_size:
            emit("%s: dimensione %d -> %d (%+d)" % (path, ba.size, bb.size, bb.size - ba.size))
        elif cnt:
            emit("%s: AFS con %d byte diversi (da 0x%X a 0x%X)" % (path, cnt, first, last))
        if _afs_header_diff(a, b, path, emit):
            for ca, cb in zip(a.children, b.children):
                _diff_node(ca, cb, path + "/" + ca.name, emit)
        return
    if not same_size:
        emit("%s: dimensione %d -> %d (%+d)" % (path, ba.size, bb.size, bb.size - ba.size))
    else:
        emit("%s: %d byte diversi (da 0x%X a 0x%X)" % (path, cnt, first, last))


def diff_images(pa, pb, maxlines=300):
    """Confronta due immagini/AFS a livello logico e stampa le differenze."""
    ra, rb = open_root(pa), open_root(pb)
    emit = _Lines(maxlines)
    if ra.kind == "iso" and rb.kind == "iso":
        ia, ib = ra.iso, rb.iso
        if ia.total_sectors != ib.total_sectors:
            emit("ISO: settori %d -> %d (%+d)" % (ia.total_sectors, ib.total_sectors,
                                                 ib.total_sectors - ia.total_sectors))
        if ia.vol_sectors != ib.vol_sectors:
            emit("PVD: dimensione del volume %d -> %d" % (ia.vol_sectors, ib.vol_sectors))
        if ia.blob.read(0, 16 * SECTOR) != ib.blob.read(0, 16 * SECTOR):
            emit("area di sistema (settori 0-15) diversa")
        # posizioni dei file nell'ISO
        la = {}
        lb = {}

        def walk(rec, pre, out):
            for c in rec.children or []:
                p = pre + "/" + c.clean_name
                out[p.lower()] = c
                if c.is_dir:
                    walk(c, p, out)
        walk(ia.root, "", la)
        walk(ib.root, "", lb)
        moved = [p for p in la if p in lb and not la[p].is_dir and la[p].lba != lb[p].lba]
        if moved:
            emit("file spostati nell'ISO (LBA diverso): %d, il primo e' %s (%d -> %d)" % (
                len(moved), moved[0], la[moved[0]].lba, lb[moved[0]].lba))
    _diff_node(ra, rb, "", emit)
    if emit.n == 0:
        print("Nessuna differenza logica: contenuto di tutti i file identico.")
    else:
        print("\n%d differenze trovate." % emit.n)
    close_all_files()


def _cli_progress(done, total):
    sys.stderr.write("\r  %5.1f%%  (%s / %s)" % (100.0 * done / max(1, total), _fmt(done), _fmt(total)))
    sys.stderr.flush()


def cli(argv):
    import argparse
    ap = argparse.ArgumentParser(description="REOB AFS/ISO Tool")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("list")
    p.add_argument("file")
    p.add_argument("path", nargs="?", default="")
    p.add_argument("-d", "--depth", type=int, default=2)
    p = sub.add_parser("extract")
    p.add_argument("file")
    p.add_argument("path")
    p.add_argument("outdir")
    p = sub.add_parser("replace")
    p.add_argument("file")
    p.add_argument("pairs", nargs="*", help="PERCORSO=FILE_LOCALE")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--free-adx", action="append", default=[], metavar="PERCORSO_AFS")
    p.add_argument("--zero", action="store_true", help="segnaposto = 4 byte a zero invece di ADX silenzioso")
    p = sub.add_parser("diff", help="confronta due ISO/AFS e mostra cosa cambia (file, TOC degli AFS)")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--max", type=int, default=300)
    p = sub.add_parser("free-adx")
    p.add_argument("file")
    p.add_argument("path")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--placeholder")
    p.add_argument("--zero", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd is None:
        return False

    if a.cmd == "diff":
        diff_images(a.a, a.b, a.max)
        return True
    root = open_root(a.file)
    if a.cmd == "list":
        start = root.find(a.path) if a.path else root
        if start is None:
            raise SystemExit("percorso non trovato: %s" % a.path)
        for lvl, n in start.walk(a.depth):
            tag = {"iso": "[ISO]", "dir": "[DIR]", "afs": "[AFS]", "file": ""}[n.kind]
            print("%s%s %s  %s" % ("  " * lvl, n.name, tag, _fmt(n.size)))
        return True
    if a.cmd == "extract":
        n = root.find(a.path)
        if n is None:
            raise SystemExit("percorso non trovato: %s" % a.path)
        os.makedirs(a.outdir, exist_ok=True)
        todo = [n] if n.kind not in ("dir", "iso", "afs") else None
        if todo is None:
            base = os.path.join(a.outdir, n.name)
            os.makedirs(base, exist_ok=True)
            for lvl, c in n.walk(1):
                if c is n:
                    continue
                if c.kind in ("dir",):
                    continue
                with open(os.path.join(base, c.name), "wb") as fp:
                    c.get_blob().write_to(fp)
        else:
            with open(os.path.join(a.outdir, n.name), "wb") as fp:
                n.get_blob().write_to(fp)
        print("estratto in", a.outdir)
        return True
    if a.cmd == "replace" or a.cmd == "free-adx":
        if a.cmd == "free-adx":
            frees, pairs, zero = [a.path], [], a.zero
            ph = open(a.placeholder, "rb").read() if a.placeholder else None
        else:
            frees, pairs, zero, ph = a.free_adx, a.pairs, a.zero, None
        for fpth in frees:
            n = root.find(fpth)
            if n is None:
                raise SystemExit("AFS non trovato: %s" % fpth)
            c, b, af, sk = n.free_adx(ph, zero)
            print("%s: %d .adx  %s -> %s%s" % (fpth, c, _fmt(b), _fmt(af),
                                                ("  (saltati: %s)" % ", ".join(sk)) if sk else ""))
        for pr in pairs:
            if "=" not in pr:
                raise SystemExit("formato: PERCORSO=FILE_LOCALE (ricevuto %r)" % pr)
            pth, loc = pr.split("=", 1)
            n = root.find(pth)
            if n is None:
                raise SystemExit("percorso non trovato: %s" % pth)
            n.replace_with(FileBlob(loc))
            print("sostituito %s <- %s (%s)" % (pth, loc, _fmt(os.path.getsize(loc))))
        info = save_root(root, a.out, False, _cli_progress)
        sys.stderr.write("\n")
        print("scritto %s   variazione: %+d settori (%s)" % (a.out, info["delta_sectors"],
                                                          _fmt(abs(info["delta_sectors"]) * SECTOR)))
        if info.get("warn_udf"):
            print("ATTENZIONE: l'immagine contiene UDF, che non e' stato aggiornato (il gioco usa l'ISO9660).")
        return True
    return False


# =============================================================================
# INTERFACCIA GRAFICA
# =============================================================================

def gui():
    import threading
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    class App:
        def __init__(self, master):
            self.m = master
            master.title("REOB AFS/ISO Tool v0.1")
            master.geometry("980x640")
            self.root_node = None
            self.items = {}
            bar = ttk.Frame(master)
            bar.pack(fill="x", padx=6, pady=4)
            for t, c in (("Apri ISO/AFS...", self.open), ("Estrai...", self.extract),
                         ("Sostituisci...", self.replace), ("Importa cartella...", self.import_dir),
                         ("Libera spazio ADX", self.free_adx), ("Annulla modifica", self.reset),
                         ("Salva...", self.save)):
                ttk.Button(bar, text=t, command=c).pack(side="left", padx=2)
            cols = ("size", "state")
            self.tree = ttk.Treeview(master, columns=cols, selectmode="extended")
            self.tree.heading("#0", text="Nome")
            self.tree.heading("size", text="Dimensione")
            self.tree.heading("state", text="Stato")
            self.tree.column("#0", width=520)
            self.tree.column("size", width=110, anchor="e")
            self.tree.column("state", width=140)
            sb = ttk.Scrollbar(master, command=self.tree.yview)
            self.tree.configure(yscrollcommand=sb.set)
            self.tree.pack(side="left", fill="both", expand=True)
            sb.pack(side="left", fill="y")
            self.tree.bind("<<TreeviewOpen>>", self.on_open)
            self.tree.bind("<Double-1>", lambda e: self.replace() if self._sel_file() else None)
            self.status = tk.StringVar(value="Apri un'ISO o un AFS.")
            ttk.Label(master, textvariable=self.status, anchor="w").pack(side="bottom", fill="x")
            self.pb = ttk.Progressbar(master, mode="determinate")
            self.pb.pack(side="bottom", fill="x")
            menu = tk.Menu(master, tearoff=0)
            for t, c in (("Estrai...", self.extract), ("Sostituisci...", self.replace),
                         ("Libera spazio ADX", self.free_adx), ("Annulla modifica", self.reset)):
                menu.add_command(label=t, command=c)
            self.menu = menu
            self.tree.bind("<Button-3>", self.popup)

        # -- albero -----------------------------------------------------------
        def popup(self, ev):
            i = self.tree.identify_row(ev.y)
            if i:
                self.tree.selection_set(i)
                self.menu.tk_popup(ev.x_root, ev.y_root)

        def node(self, iid):
            return self.items.get(iid)

        def sel(self):
            return [self.items[i] for i in self.tree.selection() if i in self.items]

        def _sel_file(self):
            s = self.sel()
            return len(s) == 1 and s[0].kind not in ("dir", "iso")

        def label(self, n):
            st = "MODIFICATO" if n.dirty() else ""
            if n.compact:
                st = "MODIFICATO (compatta)"
            return (_fmt(n.size), st)

        def insert(self, parent_iid, n):
            iid = self.tree.insert(parent_iid, "end", text=n.name, values=self.label(n), open=False)
            self.items[iid] = n
            if n.expandable():
                self.tree.insert(iid, "end", text="...")
            return iid

        def fill(self, iid):
            n = self.items[iid]
            for c in self.tree.get_children(iid):
                self.tree.delete(c)
                self.items.pop(c, None)
            try:
                kids = n.load()
            except Exception as ex:
                messagebox.showerror("Errore", "Non riesco ad aprire %s:\n%s" % (n.name, ex))
                return
            for k in kids:
                self.insert(iid, k)

        def on_open(self, ev):
            iid = self.tree.focus()
            kids = self.tree.get_children(iid)
            if len(kids) == 1 and self.tree.item(kids[0], "text") == "..." and kids[0] not in self.items:
                self.fill(iid)

        def refresh(self):
            for iid, n in list(self.items.items()):
                try:
                    self.tree.item(iid, values=self.label(n))
                except tk.TclError:
                    pass
            self.estimate()

        def estimate(self):
            r = self.root_node
            if r is None:
                return
            try:
                if r.kind == "iso":
                    repl = collect_iso_repl(r)
                    pl = r.iso.plan(repl)
                    d = (pl["total"] - r.iso.total_sectors) * SECTOR
                    self.status.set("%s   |   modifiche: %d file   |   dimensione ISO: %s (%s%s)%s%s" % (
                        r.name, len(repl), _fmt(pl["total"] * SECTOR), "+" if d >= 0 else "-", _fmt(abs(d)),
                        "   |   i settori verranno spostati" if pl["shifted"] else "",
                        "   |   UDF presente" if r.iso.udf and pl["shifted"] else ""))
                else:
                    b = r.get_blob()
                    self.status.set("%s   |   dimensione AFS: %s" % (r.name, _fmt(b.size)))
            except Exception as ex:
                self.status.set("Attenzione: %s" % ex)

        # -- azioni ------------------------------------------------------------
        def open(self):
            p = filedialog.askopenfilename(title="Apri ISO / AFS / DAT",
                                           filetypes=[("ISO / AFS / DAT", "*.iso *.afs *.dat *.DAT *.bin"),
                                                      ("Tutti", "*.*")])
            if not p:
                return
            try:
                close_all_files()
                self.root_node = open_root(p)
            except Exception as ex:
                messagebox.showerror("Errore", str(ex))
                return
            self.items.clear()
            for c in self.tree.get_children():
                self.tree.delete(c)
            r = self.root_node
            iid = self.insert("", r)
            self.tree.item(iid, open=True)
            self.fill(iid)
            if r.kind == "iso":
                notes = []
                if r.iso.udf:
                    notes.append("contiene UDF")
                if r.iso.joliet:
                    notes.append("contiene Joliet")
                if notes:
                    messagebox.showwarning("Nota", "L'immagine %s.\nIl gioco usa l'ISO9660; la ricostruzione con "
                                           "spostamento dei settori non aggiorna UDF/Joliet." % " e ".join(notes))
            self.estimate()

        def extract(self):
            s = self.sel()
            if not s:
                return
            if len(s) == 1 and s[0].kind not in ("dir", "iso", "afs"):
                p = filedialog.asksaveasfilename(initialfile=s[0].name)
                if p:
                    with open(p, "wb") as fp:
                        s[0].get_blob().write_to(fp)
                    self.status.set("estratto: %s" % p)
                return
            d = filedialog.askdirectory(title="Cartella di destinazione")
            if not d:
                return
            cnt = 0
            for n in s:
                if n.kind in ("file",) or (n.kind == "afs" and n.parent is not None and n.children is None):
                    with open(os.path.join(d, n.name), "wb") as fp:
                        n.get_blob().write_to(fp)
                    cnt += 1
                    continue
                base = os.path.join(d, n.name)
                os.makedirs(base, exist_ok=True)
                for lvl, c in n.walk(1):
                    if c is n or c.kind == "dir":
                        continue
                    with open(os.path.join(base, c.name), "wb") as fp:
                        c.get_blob().write_to(fp)
                    cnt += 1
            self.status.set("estratti %d file in %s" % (cnt, d))

        def replace(self):
            if not self._sel_file():
                return
            n = self.sel()[0]
            p = filedialog.askopenfilename(title="Sostituisci %s con..." % n.name)
            if not p:
                return
            n.replace_with(FileBlob(p))
            self._reload_node(n)

        def _reload_node(self, n):
            for iid, x in self.items.items():
                if x is n:
                    for c in self.tree.get_children(iid):
                        self.tree.delete(c)
                        self.items.pop(c, None)
                    if n.expandable():
                        self.tree.insert(iid, "end", text="...")
                    break
            self.refresh()

        def import_dir(self):
            s = self.sel()
            if len(s) != 1 or not s[0].expandable():
                messagebox.showinfo("Importa cartella", "Seleziona un AFS (o una cartella dell'ISO).")
                return
            d = filedialog.askdirectory(title="Cartella con i file da importare (stessi nomi)")
            if not d:
                return
            n = s[0]
            n.load()
            files = {f.lower(): os.path.join(d, f) for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))}
            cnt = 0
            for c in n.children:
                if c.kind == "dir":
                    continue
                if c.name.lower() in files:
                    c.replace_with(FileBlob(files[c.name.lower()]))
                    cnt += 1
            for iid, x in list(self.items.items()):
                if x is n:
                    self.fill(iid)
            self.refresh()
            self.status.set("importati %d file da %s" % (cnt, d))

        def free_adx(self):
            s = self.sel()
            if len(s) != 1 or s[0].kind not in ("afs",):
                messagebox.showinfo("Libera spazio ADX", "Seleziona un AFS (per esempio NETBIO01.DAT).")
                return
            n = s[0]
            n.load()
            tot = cnt = 0
            for c in n.children:
                if c.name.lower().endswith(".adx") or c.get_blob().read(0, 2) == b"\x80\x00":
                    cnt += 1
                    tot += c.get_blob().size
            if not cnt:
                messagebox.showinfo("Libera spazio ADX", "Nessun .adx in %s." % n.name)
                return
            mode = messagebox.askyesnocancel(
                "Libera spazio ADX",
                "%s contiene %d file .adx per %s.\n\n"
                "SI = sostituisci con un ADX silenzioso minimo generato da ognuno (consigliato)\n"
                "NO = sostituisci con 4 byte a zero (piu' piccolo, ma puo' dare problemi se il gioco li legge)\n"
                "ANNULLA = niente" % (n.name, cnt, _fmt(tot)))
            if mode is None:
                return
            c, b, a, sk = n.free_adx(zero=(mode is False))
            for iid, x in list(self.items.items()):
                if x is n:
                    self.fill(iid)
            self.refresh()
            messagebox.showinfo("Libera spazio ADX", "%d .adx: %s -> %s\nLiberati circa %s.%s" % (
                c, _fmt(b), _fmt(a), _fmt(b - a), ("\nSaltati: " + ", ".join(sk)) if sk else ""))

        def reset(self):
            for n in self.sel():
                n.reset()
                if n.expandable() and n.children is not None:
                    n.children = None
                    n.afs = None
                    self._reload_node(n)
            self.refresh()

        def save(self):
            r = self.root_node
            if r is None:
                return
            ow = messagebox.askyesnocancel(
                "Salva",
                "SI = sovrascrivi %s (l'originale diventa .bak, solo la prima volta)\n"
                "NO = salva come nuovo file\nANNULLA = niente" % r.name)
            if ow is None:
                return
            if ow:
                out = r.src_path
            else:
                ext = os.path.splitext(r.name)[1] or ".iso"
                out = filedialog.asksaveasfilename(initialfile=os.path.splitext(r.name)[0] + "_mod" + ext)
                if not out:
                    return
            self.pb["value"] = 0

            def prog(d, t):
                self.m.after(0, lambda: self.pb.configure(value=100.0 * d / max(1, t)))

            def work():
                try:
                    info = save_root(r, out, ow, prog)
                    msg = "Salvato: %s  (variazione %+d settori)" % (out, info["delta_sectors"])
                    self.m.after(0, lambda: (self.status.set(msg), messagebox.showinfo("Fatto", msg)))
                except Exception as ex:
                    err = str(ex)
                    self.m.after(0, lambda: messagebox.showerror("Errore", err))

            threading.Thread(target=work, daemon=True).start()

    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("list", "extract", "replace", "free-adx", "diff", "-h", "--help"):
        try:
            cli(sys.argv[1:])
        except (IsoError, ValueError) as ex:
            sys.exit("Errore: %s" % ex)
    else:
        gui()
