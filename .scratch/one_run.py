"""Run one interview in this process and report its time and memory footprint.

Used by .scratch/make_latency.py. Output is one JSON object on stdout.
"""
import ctypes
import ctypes.wintypes
import json
import os
import sys
import time
import tracemalloc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, ".scratch"))

from make_scripts import load_candidate, natural  # noqa: E402

from app.copilot import Interviewer  # noqa: E402


def peak_rss_mb():
    if os.name == "nt":
        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.wintypes.DWORD),
                ("PageFaultCount", ctypes.wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.WinDLL("kernel32")
        psapi = ctypes.WinDLL("psapi")
        kernel32.GetCurrentProcess.restype = ctypes.wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            ctypes.wintypes.HANDLE,
            ctypes.POINTER(Counters),
            ctypes.wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = ctypes.wintypes.BOOL
        handle = kernel32.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return counters.PeakWorkingSetSize / (1024 * 1024)
        return 0.0
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


def main():
    candidate = sys.argv[1]
    args = load_candidate(candidate)
    interviewer = Interviewer()
    methods = {}
    tracemalloc.start()

    def timed(name, function, *call_args):
        begin = time.perf_counter()
        result = function(*call_args)
        methods.setdefault(name, []).append(time.perf_counter() - begin)
        return result

    timed(
        "start",
        interviewer.start,
        args["resume"],
        args["repos"],
        args["job_description"],
        args["build_results"],
        "ai_only",
    )
    for _ in range(10):
        suggestion = timed("suggest", interviewer.suggest)
        if not suggestion.get("question"):
            break
        answer = natural(interviewer.last_suggested, interviewer)
        timed("asked", interviewer.asked, suggestion["question"])
        timed("record", interviewer.record, answer)
        timed("notes", interviewer.notes)
    timed("report", interviewer.report)
    _current, python_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    gpu = sorted(name for name in ("torch", "cupy", "tensorrt", "onnxruntime") if name in sys.modules)
    print(
        json.dumps(
            {
                "candidate": candidate,
                "methods": methods,
                "peak_python_mb": python_peak / (1024 * 1024),
                "peak_rss_mb": peak_rss_mb(),
                "gpu_modules": gpu,
            }
        )
    )


if __name__ == "__main__":
    main()
