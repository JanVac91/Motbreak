#!/usr/bin/env python3
"""
SND Voice Builder - RE Outbreak character voice banks (.snd)

Takes up to 12 audio files (slots 8..19), converts them to mono, resamples,
compresses/normalizes, encodes them to PS-ADPCM (VAG data, no MFAudio needed)
and writes a new .snd built on a template (e.g. ready_to_use.snd).
Slots left empty keep the template audio.

Pure Python 3 + tkinter, no extra packages.
Non-WAV inputs (mp3, ogg, flac...) need ffmpeg on PATH.
"""
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading

APP_NAME = "SND Voice Builder"
VERSION = "1.2"

SLOTS = [
    (8, "death"), (9, "hurt1"), (10, "hurt2"), (11, "hurtBad"),
    (12, "climbEffort"), (13, "runTired"), (14, "tired"), (15, "strangle"),
    (16, "cough"), (17, "attack1"), (18, "attack2"), (19, "effort"),
]
AUDIO_EXT = (".wav", ".mp3", ".ogg", ".flac", ".aif", ".aiff", ".m4a", ".wma")

COMPRESSION = {           # name: (threshold dB, ratio)
    "Off": None,
    "Light": (-12.0, 2.0),
    "Medium": (-18.0, 3.0),
    "Strong": (-24.0, 4.0),
}


# --------------------------------------------------------------------------
# Audio input
# --------------------------------------------------------------------------
def read_wav(path):
    """Return (mono float samples in -1..1, sample rate). Handles PCM 8/16/24/32,
    float 32/64 and WAVE_FORMAT_EXTENSIBLE."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a RIFF/WAVE file")
    pos, fmt, pcm = 12, None, None
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        size = struct.unpack_from("<I", data, pos + 4)[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt ":
            fmt = body
        elif cid == b"data":
            pcm = body
        pos += 8 + size + (size & 1)
    if fmt is None or pcm is None:
        raise ValueError("missing fmt or data chunk")
    tag, ch, rate, _, align, bits = struct.unpack_from("<HHIIHH", fmt, 0)
    if tag == 0xFFFE and len(fmt) >= 26:
        tag = struct.unpack_from("<H", fmt, 24)[0]
    width = bits // 8
    n = len(pcm) // (width * ch)
    if tag == 3:                                  # IEEE float
        code = "f" if width == 4 else "d"
        vals = struct.unpack("<%d%s" % (n * ch, code), pcm[:n * ch * width])
    elif tag == 1:
        if width == 1:
            vals = [(b - 128) / 128.0 for b in pcm[:n * ch]]
        elif width == 2:
            vals = [v / 32768.0 for v in struct.unpack("<%dh" % (n * ch), pcm[:n * ch * 2])]
        elif width == 3:
            vals = []
            for i in range(0, n * ch * 3, 3):
                v = pcm[i] | (pcm[i + 1] << 8) | (pcm[i + 2] << 16)
                if v & 0x800000:
                    v -= 0x1000000
                vals.append(v / 8388608.0)
        elif width == 4:
            vals = [v / 2147483648.0 for v in struct.unpack("<%di" % (n * ch), pcm[:n * ch * 4])]
        else:
            raise ValueError("unsupported bit depth %d" % bits)
    else:
        raise ValueError("unsupported WAV format tag 0x%X" % tag)
    if ch == 1:
        return list(vals), rate
    mono = [sum(vals[i:i + ch]) / ch for i in range(0, n * ch, ch)]
    return mono, rate


FFMPEG_PATH = ""        # optional, set from the GUI


def _read_soundfile(path):
    import soundfile                              # pip install soundfile
    data, rate = soundfile.read(path, dtype="float32", always_2d=True)
    if data.shape[1] > 1:
        data = data.mean(axis=1)
    else:
        data = data[:, 0]
    return [float(v) for v in data], int(rate)


def _find_ffmpeg():
    if FFMPEG_PATH and os.path.isfile(FFMPEG_PATH):
        return FFMPEG_PATH
    return shutil.which("ffmpeg")


def read_audio(path, target_rate):
    """Return (float samples, rate). WAV is read natively; OGG/FLAC/MP3... through
    the 'soundfile' package, or ffmpeg as a last resort."""
    name = os.path.basename(path)
    errors = []
    if path.lower().endswith(".wav"):
        try:
            return read_wav(path)
        except ValueError as ex:
            errors.append("WAV reader: %s" % ex)
    try:
        return _read_soundfile(path)
    except ImportError:
        errors.append("soundfile: not installed")
    except Exception as ex:
        errors.append("soundfile: %s" % ex)
    ff = _find_ffmpeg()
    if not ff:
        errors.append("ffmpeg: not found")
        raise RuntimeError(
            "cannot read '%s'.\n%s\n\nFix: run  pip install soundfile  (reads OGG, FLAC, MP3), "
            "or set the path to ffmpeg.exe in the settings, or convert the file to WAV."
            % (name, "\n".join(errors)))
    flags = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
    out = subprocess.run([ff, "-v", "error", "-i", path, "-f", "s16le", "-ac", "1",
                          "-ar", str(target_rate), "-"],
                         capture_output=True, creationflags=flags)
    if out.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + out.stderr.decode(errors="replace").strip())
    raw = out.stdout[:len(out.stdout) // 2 * 2]
    return [v / 32768.0 for v in struct.unpack("<%dh" % (len(raw) // 2), raw)], target_rate


# --------------------------------------------------------------------------
# Processing
# --------------------------------------------------------------------------
_PHASES, _HALF = 256, 16


def resample(x, src, dst):
    """Windowed-sinc resampler (32 taps, 256 phases)."""
    if src == dst or not x:
        return list(x)
    ratio = dst / float(src)
    cut = min(1.0, ratio) * 0.95
    table = []
    for p in range(_PHASES):
        frac = p / float(_PHASES)
        row = []
        for k in range(-_HALF + 1, _HALF + 1):
            t = k - frac
            s = cut if t == 0 else math.sin(math.pi * cut * t) / (math.pi * t)
            w = 0.5 + 0.5 * math.cos(math.pi * t / _HALF)    # Hann
            row.append(s * w)
        table.append(row)
    n_out = int(len(x) * ratio)
    pad = [0.0] * _HALF
    xp = pad + list(x) + pad
    out = []
    step = 1.0 / ratio
    for i in range(n_out):
        t = i * step
        base = int(t)
        row = table[int((t - base) * _PHASES)]
        j = base + 1                               # xp index of x[base - HALF + 1]
        acc = 0.0
        for k in range(2 * _HALF):
            acc += xp[j + k] * row[k]
        out.append(acc)
    return out


def trim_silence(x, rate, rel_db=-40.0, pad_ms=10.0):
    if not x:
        return x
    peak = max(abs(v) for v in x)
    if peak <= 0:
        return x
    thr = peak * 10 ** (rel_db / 20.0)
    first = next(i for i, v in enumerate(x) if abs(v) >= thr)
    last = len(x) - 1 - next(i for i, v in enumerate(reversed(x)) if abs(v) >= thr)
    pad = int(rate * pad_ms / 1000.0)
    return x[max(0, first - pad):min(len(x), last + pad + 1)]


def compress(x, rate, thr_db, ratio, attack_ms=3.0, release_ms=60.0):
    """Feed-forward compressor with look-ahead (no overshoot on sharp attacks)."""
    from collections import deque
    a = math.exp(-1.0 / (rate * attack_ms / 1000.0))
    r = math.exp(-1.0 / (rate * release_ms / 1000.0))
    env, gains = 0.0, []
    for v in x:
        lv = abs(v)
        env = a * env + (1 - a) * lv if lv > env else r * env + (1 - r) * lv
        g = 1.0
        if env > 1e-6:
            db = 20.0 * math.log10(env)
            if db > thr_db:
                g = 10 ** (-(db - thr_db) * (1 - 1 / ratio) / 20.0)
        gains.append(g)
    # each sample uses the lowest gain of the next `look` samples
    look = max(1, int(rate * attack_ms * 2 / 1000.0))
    n, out, dq = len(x), [], deque()
    for i in range(n + look):
        if i < n:
            while dq and gains[dq[-1]] >= gains[i]:
                dq.pop()
            dq.append(i)
        j = i - look
        if j >= 0:
            while dq[0] < j:
                dq.popleft()
            out.append(x[j] * gains[dq[0]])
    return out


def normalize(x, peak_db):
    peak = max((abs(v) for v in x), default=0.0)
    if peak <= 0:
        return x
    g = 10 ** (peak_db / 20.0) / peak
    return [v * g for v in x]


def fade(x, rate, ms=3.0):
    n = min(len(x) // 2, int(rate * ms / 1000.0))
    x = list(x)
    for i in range(n):
        g = i / float(n)
        x[i] *= g
        x[-1 - i] *= g
    return x


def to_int16(x):
    return [max(-32768, min(32767, int(round(v * 32767.0)))) for v in x]


def process(path, rate, comp, peak_db, trim):
    x, src = read_audio(path, rate)
    if not x:
        raise RuntimeError("empty audio")
    x = resample(x, src, rate)
    if trim:
        x = trim_silence(x, rate)
    x = fade(x, rate)
    if COMPRESSION.get(comp):
        x = normalize(x, 0.0)                      # fixed level before the compressor
        x = compress(x, rate, *COMPRESSION[comp])
    x = normalize(x, peak_db)
    return to_int16(x)


# --------------------------------------------------------------------------
# PS-ADPCM (SPU2 VAG)
# --------------------------------------------------------------------------
COEF = [(0, 0), (60, 0), (115, -52), (98, -55), (122, -60)]
END_BLOCK = bytes([0x00, 0x07]) + b"\x77" * 14


def _clamp16(v):
    return -32768 if v < -32768 else (32767 if v > 32767 else v)


def _encode_try(block, h1, h2, c0, c1, e):
    step = 1 << e
    nib, err = [], 0
    for x in block:
        pred = (h1 * c0 + h2 * c1 + 32) >> 6
        n = int(math.floor((x - pred) / step + 0.5))
        n = -8 if n < -8 else (7 if n > 7 else n)
        y = _clamp16((n << e) + pred)
        err += (x - y) * (x - y)
        nib.append(n)
        h2, h1 = h1, y
    return err, nib, h1, h2


def encode_adpcm(samples):
    """int16 samples -> SND sample data: zero block, data blocks
    (last one flagged 0x01), end block 00 07 77..."""
    s = list(samples)
    if len(s) % 28:
        s += [0] * (28 - len(s) % 28)
    if not s:
        s = [0] * 28
    out = bytearray(16)                           # leading silent block
    h1 = h2 = 0
    nblocks = len(s) // 28
    for b in range(nblocks):
        blk = s[b * 28:(b + 1) * 28]
        best = None
        for f, (c0, c1) in enumerate(COEF):
            # rough residual estimate to choose the step
            p1, p2, mx = h1, h2, 0
            for x in blk:
                r = abs(x - ((p1 * c0 + p2 * c1 + 32) >> 6))
                mx = r if r > mx else mx
                p2, p1 = p1, x
            e = 0
            while e < 12 and (7 << e) < mx:
                e += 1
            for ee in (e, e + 1) if e < 12 else (e,):
                err, nib, n1, n2 = _encode_try(blk, h1, h2, c0, c1, ee)
                if best is None or err < best[0]:
                    best = (err, f, ee, nib, n1, n2)
        _, f, e, nib, h1, h2 = best
        flag = 0x01 if b == nblocks - 1 else 0x00
        out += bytes([(f << 4) | (12 - e), flag])
        out += bytes(((nib[i] & 0xF) | ((nib[i + 1] & 0xF) << 4)) for i in range(0, 28, 2))
    out += END_BLOCK
    return bytes(out)


def decode_adpcm(data):
    """SND sample data -> int16 samples (stops at flag 0x01/0x07)."""
    out, h1, h2 = [], 0, 0
    for p in range(0, len(data) - 15, 16):
        hdr, flag = data[p], data[p + 1]
        if flag == 0x07:
            break
        f, sh = min(hdr >> 4, 4), hdr & 0xF
        c0, c1 = COEF[f]
        for byte in data[p + 2:p + 16]:
            for n in (byte & 0xF, byte >> 4):
                n = n - 16 if n & 8 else n
                y = _clamp16(((n << 12) >> sh) + ((h1 * c0 + h2 * c1 + 32) >> 6))
                out.append(y)
                h2, h1 = h1, y
        if flag & 0x01:
            break
    return out


def wav_bytes(samples, rate):
    pcm = struct.pack("<%dh" % len(samples), *samples)
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " +
            struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) +
            b"data" + struct.pack("<I", len(pcm)) + pcm)


# --------------------------------------------------------------------------
# .snd container (MOMO + SCEI)
# --------------------------------------------------------------------------
class SndFile:
    def __init__(self, data):
        if data[:4] != b"MOMO":
            raise ValueError("not a MOMO .snd file")
        self.data = bytes(data)
        self.pairs = [list(struct.unpack_from("<II", data, 8 + 8 * i)) for i in range(4)]
        self.hd_off = self.pairs[0][0]
        self.bd_off, self.bd_size = self.pairs[1]
        vers = self.hd_off
        if data[vers:vers + 8] != b"IECSsreV":
            raise ValueError("SCEI Vers chunk not found")
        self.head = vers + struct.unpack_from("<I", data, vers + 8)[0]
        if data[self.head:self.head + 8] != b"IECSdaeH":
            raise ValueError("SCEI Head chunk not found")
        self.vagi = self.hd_off + struct.unpack_from("<I", data, self.head + 0x20)[0]
        if data[self.vagi:self.vagi + 8] != b"IECSigaV":
            raise ValueError("SCEI Vagi chunk not found")
        count = struct.unpack_from("<I", data, self.vagi + 0x0C)[0] + 1
        self.entry_pos = [self.vagi + struct.unpack_from("<I", data, self.vagi + 0x10 + 4 * i)[0]
                          for i in range(count)]
        self.entries = [list(struct.unpack_from("<IHBB", data, p)) for p in self.entry_pos]

    def count(self):
        return len(self.entries)

    def sample_bytes(self, i):
        off = self.entries[i][0]
        nxt = sorted({e[0] for e in self.entries if e[0] > off} | {self.bd_size})[0]
        return self.data[self.bd_off + off:self.bd_off + nxt]

    def rate(self, i):
        return self.entries[i][1]

    def build(self, replace):
        """replace: {index: (adpcm bytes, rate)} -> new .snd bytes."""
        d = bytearray(self.data)
        bd = bytearray()
        new_entries = []
        for i, (_, rate, loop, ff) in enumerate(self.entries):
            if i in replace:
                blob, rate = replace[i]
                loop = 0
            else:
                blob = self.sample_bytes(i)
            if len(bd) % 16:
                bd += bytes(16 - len(bd) % 16)
            new_entries.append((len(bd), rate, loop, ff))
            bd += blob
        if len(bd) % 0x40:
            bd += bytes(0x40 - len(bd) % 0x40)
        delta = len(bd) - self.bd_size
        for p, e in zip(self.entry_pos, new_entries):
            struct.pack_into("<IHBB", d, p, *e)
        struct.pack_into("<I", d, self.head + 0x10, len(bd))       # Head: body size
        tail = d[self.bd_off + self.bd_size:]
        out = d[:self.bd_off] + bd + tail
        for i, (off, size) in enumerate(self.pairs):
            if i == 1:
                size = len(bd)
            elif off >= self.bd_off + self.bd_size:
                off += delta
            struct.pack_into("<II", out, 8 + 8 * i, off, size)
        return bytes(out)


# --------------------------------------------------------------------------
# Playback
# --------------------------------------------------------------------------
def play_wav(data):
    if os.name == "nt":
        import winsound
        threading.Thread(target=winsound.PlaySound, args=(data, winsound.SND_MEMORY),
                         daemon=True).start()
    else:
        tmp = os.path.join(tempfile.gettempdir(), "snd_voice_preview.wav")
        with open(tmp, "wb") as f:
            f.write(data)
        for player in ("aplay", "afplay", "paplay"):
            if shutil.which(player):
                subprocess.Popen([player, tmp])
                return
        raise RuntimeError("no audio player found (preview saved to %s)" % tmp)


def stop_wav():
    if os.name == "nt":
        import winsound
        winsound.PlaySound(None, 0)


# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------
def run_gui():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    here = os.path.dirname(os.path.abspath(sys.argv[0]))
    cfg_path = os.path.join(here, "snd_voice_builder.json")
    try:
        with open(cfg_path) as f:
            cfg = json.load(f)
    except Exception:
        cfg = {}

    root = tk.Tk()
    root.title("%s v%s" % (APP_NAME, VERSION))
    root.resizable(True, False)

    tpl_var = tk.StringVar(value=cfg.get("template") or
                           (os.path.join(here, "ready_to_use.snd")
                            if os.path.exists(os.path.join(here, "ready_to_use.snd")) else ""))
    rate_var = tk.StringVar(value=str(cfg.get("rate", 22050)))
    comp_var = tk.StringVar(value=cfg.get("compression", "Medium"))
    peak_var = tk.StringVar(value=str(cfg.get("peak_db", -1.0)))
    trim_var = tk.BooleanVar(value=cfg.get("trim", True))
    ff_var = tk.StringVar(value=cfg.get("ffmpeg", ""))
    path_vars = {s: tk.StringVar() for s, _ in SLOTS}
    info_vars = {s: tk.StringVar(value="") for s, _ in SLOTS}
    last_dir = [cfg.get("last_dir", here)]
    busy = [False]

    def save_cfg():
        try:
            with open(cfg_path, "w") as f:
                json.dump({"template": tpl_var.get(), "rate": int(rate_var.get()),
                           "compression": comp_var.get(), "peak_db": float(peak_var.get()),
                           "trim": trim_var.get(), "ffmpeg": ff_var.get(),
                           "last_dir": last_dir[0]}, f, indent=1)
        except Exception:
            pass

    def log(msg):
        logbox.configure(state="normal")
        logbox.insert("end", msg + "\n")
        logbox.see("end")
        logbox.configure(state="disabled")

    # Worker threads never touch tkinter: they queue calls for the main loop.
    import queue
    ui_queue = queue.Queue()

    def ui(fn, *a, **k):
        ui_queue.put((fn, a, k))

    def pump():
        try:
            while True:
                fn, a, k = ui_queue.get_nowait()
                try:
                    fn(*a, **k)
                except Exception as ex:
                    print("UI error:", ex, file=sys.stderr)
        except queue.Empty:
            pass
        root.after(50, pump)

    def settings():
        global FFMPEG_PATH
        FFMPEG_PATH = ff_var.get().strip()
        rate = int(rate_var.get())
        peak = float(peak_var.get())
        if not -20.0 <= peak <= 0.0:
            raise ValueError("peak must be between -20 and 0 dB")
        return rate, comp_var.get(), peak, trim_var.get()

    def finish():
        busy[0] = False
        build_btn.configure(state="normal")

    def run_bg(fn):
        """Read the settings here (main thread), then run fn(settings) in a thread."""
        if busy[0]:
            return
        try:
            st = settings()
        except Exception as ex:
            messagebox.showerror(APP_NAME, "Invalid settings: %s" % ex)
            return
        busy[0] = True
        build_btn.configure(state="disabled")

        def wrap():
            try:
                fn(st)
            except Exception as ex:
                ui(log, "ERROR: %s" % ex)
                ui(messagebox.showerror, APP_NAME, str(ex))
            finally:
                ui(finish)
        threading.Thread(target=wrap, daemon=True).start()

    # --- template / settings
    top = ttk.Frame(root, padding=8)
    top.pack(fill="x")
    ttk.Label(top, text="Template .snd:").grid(row=0, column=0, sticky="w")
    ttk.Entry(top, textvariable=tpl_var, width=60).grid(row=0, column=1, columnspan=5,
                                                         sticky="we", padx=4)

    def browse_tpl():
        p = filedialog.askopenfilename(title="Template .snd", initialdir=last_dir[0],
                                       filetypes=[("SND", "*.snd"), ("All", "*.*")])
        if p:
            tpl_var.set(p)
    ttk.Button(top, text="Browse...", command=browse_tpl).grid(row=0, column=6)

    ttk.Label(top, text="Sample rate:").grid(row=1, column=0, sticky="w", pady=(6, 0))
    ttk.Combobox(top, textvariable=rate_var, values=["22050", "16000"], width=8,
                 state="readonly").grid(row=1, column=1, sticky="w", pady=(6, 0))
    ttk.Label(top, text="Compression:").grid(row=1, column=2, sticky="e", pady=(6, 0))
    ttk.Combobox(top, textvariable=comp_var, values=list(COMPRESSION), width=8,
                 state="readonly").grid(row=1, column=3, sticky="w", pady=(6, 0))
    ttk.Label(top, text="Peak (dB):").grid(row=1, column=4, sticky="e", pady=(6, 0))
    ttk.Entry(top, textvariable=peak_var, width=6).grid(row=1, column=5, sticky="w", pady=(6, 0))
    ttk.Checkbutton(top, text="Trim silence", variable=trim_var).grid(row=1, column=6,
                                                                     sticky="w", pady=(6, 0))
    ttk.Label(top, text="ffmpeg.exe (optional):").grid(row=2, column=0, sticky="w", pady=(6, 0))
    ttk.Entry(top, textvariable=ff_var, width=60).grid(row=2, column=1, columnspan=5,
                                                        sticky="we", padx=4, pady=(6, 0))

    def browse_ff():
        p = filedialog.askopenfilename(title="ffmpeg executable", initialdir=last_dir[0],
                                       filetypes=[("ffmpeg", "ffmpeg*"), ("All", "*.*")])
        if p:
            ff_var.set(p)
    ttk.Button(top, text="Browse...", command=browse_ff).grid(row=2, column=6, pady=(6, 0))
    top.columnconfigure(1, weight=1)

    # --- slots
    box = ttk.LabelFrame(root, text="Voice slots", padding=8)
    box.pack(fill="x", padx=8)

    def browse_slot(s):
        p = filedialog.askopenfilename(title="Audio for slot %d" % s, initialdir=last_dir[0],
                                       filetypes=[("Audio", " ".join("*" + e for e in AUDIO_EXT)),
                                                  ("All", "*.*")])
        if p:
            path_vars[s].set(p)
            last_dir[0] = os.path.dirname(p)
            info_vars[s].set("")

    def preview_slot(s):
        p = path_vars[s].get().strip()
        if not p:
            # play the template sample instead
            try:
                snd = SndFile(open(tpl_var.get(), "rb").read())
                play_wav(wav_bytes(decode_adpcm(snd.sample_bytes(s)), snd.rate(s)))
            except Exception as ex:
                messagebox.showerror(APP_NAME, str(ex))
            return

        def job(st):
            rate, comp, peak, trim = st
            pcm = process(p, rate, comp, peak, trim)
            dec = decode_adpcm(encode_adpcm(pcm))
            ui(info_vars[s].set, "%.2f s" % (len(pcm) / float(rate)))
            play_wav(wav_bytes(dec, rate))
        run_bg(job)

    for r, (s, name) in enumerate(SLOTS):
        ttk.Label(box, text="%2d" % s, width=3).grid(row=r, column=0, sticky="w")
        ttk.Label(box, text=name, width=12).grid(row=r, column=1, sticky="w")
        ttk.Entry(box, textvariable=path_vars[s], width=52).grid(row=r, column=2, sticky="we", padx=4)
        ttk.Button(box, text="...", width=3, command=lambda s=s: browse_slot(s)).grid(row=r, column=3)
        ttk.Button(box, text="▶", width=3, command=lambda s=s: preview_slot(s)).grid(row=r, column=4)
        ttk.Button(box, text="✕", width=3,
                   command=lambda s=s: (path_vars[s].set(""), info_vars[s].set(""))
                   ).grid(row=r, column=5)
        ttk.Label(box, textvariable=info_vars[s], width=8).grid(row=r, column=6, sticky="w")
    box.columnconfigure(2, weight=1)

    # --- buttons
    btns = ttk.Frame(root, padding=8)
    btns.pack(fill="x")

    def load_folder():
        d = filedialog.askdirectory(title="Folder with voice files", initialdir=last_dir[0])
        if not d:
            return
        last_dir[0] = d
        files = [f for f in os.listdir(d) if f.lower().endswith(AUDIO_EXT)]
        found = 0
        for s, name in SLOTS:
            match = None
            for f in files:        # exact name first, then "<slot>" or "<slot>_..." prefix
                stem = os.path.splitext(f)[0].lower()
                if stem == name.lower():
                    match = f
                    break
            if not match:
                for f in files:
                    stem = os.path.splitext(f)[0].lower()
                    if stem == str(s) or stem.startswith(str(s) + "_") or \
                            stem.startswith(str(s) + "-") or stem.startswith(str(s) + " "):
                        match = f
                        break
            if match:
                path_vars[s].set(os.path.join(d, match))
                info_vars[s].set("")
                found += 1
        log("Folder: %d of %d slots matched (by name, e.g. 'death.wav', or slot number, "
            "e.g. '8.wav' / '8_death.wav')." % (found, len(SLOTS)))

    def clear_all():
        for s, _ in SLOTS:
            path_vars[s].set("")
            info_vars[s].set("")

    def build():
        tpl = tpl_var.get().strip()
        if not tpl or not os.path.isfile(tpl):
            messagebox.showerror(APP_NAME, "Choose a template .snd first.")
            return
        jobs = [(s, path_vars[s].get().strip()) for s, _ in SLOTS if path_vars[s].get().strip()]
        if not jobs:
            messagebox.showerror(APP_NAME, "No audio files assigned.")
            return
        out = filedialog.asksaveasfilename(title="Save .snd", initialdir=last_dir[0],
                                           defaultextension=".snd",
                                           filetypes=[("SND", "*.snd")])
        if not out:
            return
        save_cfg()

        def job(st):
            rate, comp, peak, trim = st
            snd = SndFile(open(tpl, "rb").read())
            if snd.count() < 20:
                raise RuntimeError("template has only %d samples (need 20)" % snd.count())
            ui(log, "Template: %s (%d samples)" % (os.path.basename(tpl), snd.count()))
            rep = {}
            for s, p in jobs:
                pcm = process(p, rate, comp, peak, trim)
                rep[s] = (encode_adpcm(pcm), rate)
                dur = len(pcm) / float(rate)
                ui(info_vars[s].set, "%.2f s" % dur)
                ui(log, "  slot %2d %-11s %.2f s  %6d bytes  <- %s"
                   % (s, dict(SLOTS)[s], dur, len(rep[s][0]), os.path.basename(p)))
            data = snd.build(rep)
            SndFile(data)                          # sanity re-parse
            with open(out, "wb") as f:
                f.write(data)
            ui(log, "Saved %s: %d bytes (template %d bytes, %+d)"
               % (os.path.basename(out), len(data), len(snd.data), len(data) - len(snd.data)))
        run_bg(job)

    ttk.Button(btns, text="Load folder...", command=load_folder).pack(side="left")
    ttk.Button(btns, text="Clear all", command=clear_all).pack(side="left", padx=4)
    ttk.Button(btns, text="Stop", command=stop_wav).pack(side="left")
    build_btn = ttk.Button(btns, text="Build .snd", command=build)
    build_btn.pack(side="right")

    logbox = tk.Text(root, height=9, state="disabled", wrap="none")
    logbox.pack(fill="both", padx=8, pady=(0, 8))
    log("%s v%s - empty slots keep the template audio. ▶ = preview the final "
        "(encoded) sound; on an empty slot it plays the template sample." % (APP_NAME, VERSION))

    root.protocol("WM_DELETE_WINDOW", lambda: (save_cfg(), root.destroy()))
    pump()
    root.mainloop()


if __name__ == "__main__":
    run_gui()
