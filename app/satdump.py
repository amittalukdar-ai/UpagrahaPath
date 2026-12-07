"""UpagrahaPath and SatDump working together.

SatDump (https://www.satdump.org, GPL-3) is a separate program. UpagrahaPath never
copies its code: it finds satdump.exe, starts it with the right settings for a
Meteor pass, reads the messages SatDump prints, and collects the pictures.

Commands used (checked against the SatDump 1.2.2 source, src-cli/live.cpp and
src-cli/offline.cpp):

    satdump live <pipeline> <folder> --source rtlsdr --samplerate 1024000
            --frequency 137900000 --gain 30 [--bias true] --timeout <seconds>
            --http_server 127.0.0.1:<port> --finish_processing
    satdump <pipeline> cadu <file.cadu> <folder>      (make pictures later)

--finish_processing matters: without it a live Meteor recording stops at the
decoded data (.cadu) and no pictures are made.
SatDump 2.x keeps these commands behind the word "legacy" (satdump legacy live ...).
The --http_server option makes SatDump publish its live numbers (SNR, lock)
as JSON at http://127.0.0.1:<port>/api.
"""

import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from .config import documents_dir

IS_WIN = sys.platform.startswith("win")
NO_WINDOW = 0x08000000 if IS_WIN else 0  # CREATE_NO_WINDOW: no black console window

PIPELINES = {"72k": "meteor_m2-x_lrpt", "80k": "meteor_m2-x_lrpt_80k"}
FREQUENCIES = [137.9, 137.1]                    # MHz: SatDump's "Primary" and "Backup"
SAMPLE_RATES = [1024000, 2048000, 2400000]      # all supported by the RTL-SDR
RECOMMENDED = {"sd_freq": 137.9, "sd_pipeline": "72k", "sd_gain": 30.0,
               "sd_samplerate": 1024000, "sd_bias": False}
GAIN_MAX = 49.6
START_EARLY_S = 60      # start listening a minute before the satellite rises
STOP_LATE_S = 60        # ...and keep listening a minute after it sets
MIN_LEFT_S = 30         # don't start when less than this is left of a pass
TEST_SECONDS = 20

SATDUMP_DOWNLOAD = "https://github.com/SatDump/SatDump/releases"
ZADIG_URL = "https://zadig.akeo.ie/"

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
VERSION_RE = re.compile(r"This is SatDump v?([0-9][^\s]*)", re.I)
IMAGE_EXT = (".png", ".jpg", ".jpeg")

# Windows "missing file" crash codes: SatDump needs the Visual C++ runtime.
VCREDIST_CODES = {0xC0000135, 0xC0000139, 0xC000007B,
                  0xC0000135 - (1 << 32), 0xC0000139 - (1 << 32), 0xC000007B - (1 << 32)}

# SatDump message -> friendly explanation key (see translations: sd_err_*)
ERROR_PATTERNS = [
    (re.compile(r"Could not open RTL-SDR device", re.I), "sd_err_open"),
    (re.compile(r"usb_claim_interface|LIBUSB_ERROR_BUSY|resource busy", re.I), "sd_err_busy"),
    (re.compile(r"Could not find a handler for source type", re.I), "sd_err_source"),
    (re.compile(r"Pipeline .* does not exist", re.I), "sd_err_pipeline"),
    (re.compile(r"Unsupported samplerate", re.I), "sd_err_samplerate"),
    (re.compile(r"Error parsing arguments", re.I), "sd_err_args"),
    (re.compile(r"Fatal error running", re.I), "sd_err_fatal"),
]


def clean(raw) -> str:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    return ANSI.sub("", raw).rstrip()


def explain_line(line: str) -> str | None:
    for pattern, key in ERROR_PATTERNS:
        if pattern.search(line):
            return key
    return None


# ----------------------------------------------------------------- finding
def candidate_paths() -> list[str]:
    """Places where satdump.exe usually ends up."""
    found = []
    env = os.environ.get("UPAGRAHAPATH_SATDUMP")
    if env:
        found.append(env)
    w = shutil.which("satdump")
    if w:
        found.append(w)
    if IS_WIN:
        roots = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)"),
                 os.environ.get("LOCALAPPDATA"), (os.environ.get("SystemDrive", "C:") + "\\")]
        for root in filter(None, roots):
            for sub in (r"SatDump\bin", "SatDump", r"Programs\SatDump\bin", r"Programs\SatDump"):
                found.append(os.path.join(root, sub, "satdump.exe"))
        home = os.path.expanduser("~")
        for pattern in (r"Downloads\SatDump*\satdump.exe", r"Downloads\SatDump*\*\satdump.exe",
                        r"Desktop\SatDump*\satdump.exe", r"SatDump*\satdump.exe"):
            found.extend(glob.glob(os.path.join(home, pattern)))
        found.extend(glob.glob(os.path.join(os.environ.get("SystemDrive", "C:") + "\\", "SatDump*", "satdump.exe")))
    else:
        found += ["/usr/bin/satdump", "/usr/local/bin/satdump"]
    out = []
    for p in found:
        if p and os.path.isfile(p) and os.path.abspath(p) not in out:
            out.append(os.path.abspath(p))
    return out


@dataclass
class SatDumpInfo:
    path: str = ""
    version: str = ""
    legacy: bool = False   # SatDump 2.x: old commands need "legacy" in front
    ok: bool = False
    error: str = ""        # translation key when not ok
    detail: str = ""


def _run(args, cwd, timeout):
    return subprocess.run(args, cwd=cwd, capture_output=True, timeout=timeout,
                          stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)


def probe(path: str, timeout: float = 30) -> SatDumpInfo:
    """Ask SatDump for its version. Slow-ish (SatDump loads its plugins first)."""
    info = SatDumpInfo(path=path or "")
    if not path or not os.path.isfile(path):
        info.error = "sd_err_notfound"
        return info
    cwd = os.path.dirname(os.path.abspath(path))
    last = ""
    for extra in ([], ["legacy"]):
        try:
            r = _run([path] + extra + ["version"], cwd, timeout)
        except subprocess.TimeoutExpired:
            info.error = "sd_err_timeout"
            return info
        except OSError as e:
            info.error, info.detail = "sd_err_start", str(e)
            return info
        if r.returncode in VCREDIST_CODES:
            info.error = "sd_err_vcredist"
            return info
        out = clean(r.stdout or b"") + "\n" + clean(r.stderr or b"")
        last = out.strip()[-300:]
        m = VERSION_RE.search(out)
        if m:
            info.version = m.group(1)
            try:
                major = int(re.match(r"\d+", info.version).group(0))
            except (AttributeError, ValueError):
                major = 1
            info.legacy = major >= 2
            info.ok = True
            return info
    info.error, info.detail = "sd_err_version", last
    return info


def find_and_probe(saved: str = "") -> SatDumpInfo:
    tried = []
    for path in ([saved] if saved else []) + candidate_paths():
        if path in tried:
            continue
        tried.append(path)
        info = probe(path)
        if info.ok or info.error in ("sd_err_vcredist", "sd_err_timeout"):
            return info
    return probe(saved) if saved else SatDumpInfo(error="sd_err_notfound")


# ---------------------------------------------------------------- commands
def _base(info: SatDumpInfo) -> list[str]:
    return [info.path] + (["legacy"] if info.legacy else [])


def live_command(info: SatDumpInfo, out_dir: str, *, freq_mhz: float, pipeline_key: str, gain: float,
                 samplerate: int, bias: bool, timeout_s: int, http_port: int | None = None,
                 finish: bool = True) -> list[str]:
    args = _base(info) + ["live", PIPELINES.get(pipeline_key, PIPELINES["72k"]), out_dir,
                          "--source", "rtlsdr",
                          "--samplerate", str(int(samplerate)),
                          "--frequency", str(int(round(freq_mhz * 1e6))),
                          "--gain", f"{float(gain):g}",
                          "--timeout", str(int(timeout_s))]
    if bias:
        args += ["--bias", "true"]
    if http_port:
        args += ["--http_server", f"127.0.0.1:{http_port}"]
    if finish:
        args.append("--finish_processing")  # last on purpose: a bare switch
    return args


def offline_command(info: SatDumpInfo, pipeline_key: str, cadu_path: str, out_dir: str) -> list[str]:
    return _base(info) + [PIPELINES.get(pipeline_key, PIPELINES["72k"]), "cadu", cadu_path, out_dir]


def show_command(args: list[str]) -> str:
    """The command as a person would type it (for the technical log)."""
    return " ".join(f'"{a}"' if (" " in a or not a) else a for a in args)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def parse_stats(data) -> dict:
    """Pick the interesting numbers out of SatDump's /api JSON."""
    snr = peak = None
    locked = None
    if isinstance(data, dict):
        for mod in data.values():
            if not isinstance(mod, dict):
                continue
            if "snr" in mod:
                try:
                    snr = float(mod["snr"])
                    peak = float(mod.get("peak_snr", snr))
                except (TypeError, ValueError):
                    pass
            if "deframer_lock" in mod:
                locked = bool(locked) or bool(mod["deframer_lock"])
    return {"snr": snr, "peak": peak, "locked": locked}


# ------------------------------------------------------------------ folders
def _ascii_safe(path: str, *parts: str) -> str:
    """SatDump on Windows can stumble over non-English letters in folder names."""
    d = os.path.join(path, *parts)
    if IS_WIN and not d.isascii():
        d = os.path.join(os.environ.get("SystemDrive", "C:") + "\\", "UpagrahaPath", *parts)
    os.makedirs(d, exist_ok=True)
    return d


def passes_dir() -> str:
    return _ascii_safe(documents_dir(), "passes")


def test_dir() -> str:
    return _ascii_safe(documents_dir(), "test_runs")


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-") or "satellite"


META_FILE = "upagrahapath_pass.json"


def write_meta(folder: str, meta: dict) -> None:
    try:
        with open(os.path.join(folder, META_FILE), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def read_meta(folder: str) -> dict:
    try:
        with open(os.path.join(folder, META_FILE), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def find_images(folder: str) -> list[str]:
    out = []
    for root, _dirs, files in os.walk(folder):
        for name in files:
            if name.lower().endswith(IMAGE_EXT):
                out.append(os.path.join(root, name))
    return out


def find_cadu(folder: str) -> str | None:
    files = [p for p in glob.glob(os.path.join(folder, "**", "*.cadu"), recursive=True) if os.path.getsize(p) > 0]
    return max(files, key=os.path.getmtime) if files else None


def keep_awake(on: bool) -> None:
    """Stop Windows from going to sleep while UpagrahaPath waits for or records a pass.
    (Closing the laptop lid can still put it to sleep.)"""
    if not IS_WIN:
        return
    try:
        import ctypes
        es_continuous, es_system_required = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(es_continuous | (es_system_required if on else 0))
    except Exception:
        pass


# ----------------------------------------------------------------- running
class Recorder(QObject):
    """Runs one SatDump job in the background and reports what happens."""

    line = Signal(str)        # one cleaned message from SatDump
    stats = Signal(object)    # {"snr", "peak", "locked"}
    phase = Signal(str)       # recording / processing
    done = Signal(object)     # result dict

    def __init__(self) -> None:
        super().__init__()
        self.proc = None
        self.busy = False
        self.job = None
        self.started_at = 0.0
        self._stop = False
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never via a proxy

    def start(self, job: dict) -> None:
        """job: cmd, cwd, out_dir, timeout_s, http_port (optional), offline (callable cadu->cmd, optional),
        meta (dict, passed back), test (bool)."""
        if self.busy:
            return
        self.busy, self._stop, self.job = True, False, job
        self.started_at = time.time()
        threading.Thread(target=self._run, args=(job,), daemon=True).start()

    def stop(self) -> None:
        self._stop = True
        proc = self.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    def _spawn(self, cmd, cwd):
        return subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)

    def _pump(self, proc, errors: list, peak: list) -> None:
        for raw in iter(proc.stdout.readline, b""):
            text = clean(raw)
            if not text:
                continue
            self.line.emit(text)
            key = explain_line(text)
            if key and key not in errors:
                errors.append(key)
            if "Timeout is over" in text:
                self.phase.emit("processing")
        proc.stdout.close()

    def _poll(self, proc, port: int, peak: list) -> None:
        url = f"http://127.0.0.1:{port}/api"
        while proc.poll() is None:
            try:
                with self._opener.open(url, timeout=0.8) as r:
                    st = parse_stats(json.loads(r.read().decode("utf-8", errors="replace")))
                if st["snr"] is not None:
                    peak[0] = max(peak[0], st["peak"] if st["peak"] is not None else st["snr"])
                if st["locked"]:
                    peak[1] = True
                self.stats.emit(st)
            except Exception:
                pass
            time.sleep(1.0)

    def _run(self, job: dict) -> None:
        result = {"ok": False, "errors": [], "stopped": False, "code": None, "images": [],
                  "peak_snr": None, "locked": False, "meta": job.get("meta", {}), "test": job.get("test", False),
                  "out_dir": job["out_dir"], "elapsed": 0.0, "detail": ""}
        errors: list = []
        peak = [float("-inf"), False]
        self.line.emit("> " + show_command(job["cmd"]))
        try:
            self.proc = proc = self._spawn(job["cmd"], job["cwd"])
        except OSError as e:
            result["errors"], result["detail"] = ["sd_err_start"], str(e)
            self._finish(result)
            return
        self.phase.emit("recording")
        if job.get("http_port"):
            threading.Thread(target=self._poll, args=(proc, job["http_port"], peak), daemon=True).start()
        self._pump(proc, errors, peak)
        code = proc.wait()
        result["code"] = code
        result["elapsed"] = time.time() - self.started_at
        if code in VCREDIST_CODES and "sd_err_vcredist" not in errors:
            errors.append("sd_err_vcredist")

        # Stopped early (or SatDump crashed): make pictures from what was received so far.
        if self._stop:
            result["stopped"] = True
        crashed = code not in (0, None) and not find_images(job["out_dir"])
        if self._stop or crashed:
            cadu = find_cadu(job["out_dir"]) if job.get("offline") else None
            if cadu:
                self.phase.emit("processing")
                cmd = job["offline"](cadu)
                self.line.emit("> " + show_command(cmd))
                try:
                    self.proc = proc2 = self._spawn(cmd, job["cwd"])
                    self._pump(proc2, errors, peak)
                    proc2.wait()
                except OSError as e:
                    result["detail"] = str(e)

        result["errors"] = errors
        result["images"] = find_images(job["out_dir"])
        result["peak_snr"] = peak[0] if peak[0] > float("-inf") else None
        result["locked"] = peak[1]
        fatal = [e for e in errors if e != "sd_err_busy"] or (code not in (0, None) and not self._stop)
        if job.get("test"):
            result["ok"] = not fatal and result["elapsed"] >= TEST_SECONDS * 0.7
        else:
            result["ok"] = bool(result["images"]) or (not fatal and not self._stop)
        self._finish(result)

    def _finish(self, result: dict) -> None:
        self.proc = None
        self.busy = False
        self.done.emit(result)
