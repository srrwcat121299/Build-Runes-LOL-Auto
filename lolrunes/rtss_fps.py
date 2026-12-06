from __future__ import annotations

import ctypes
import ntpath
import struct
import time
from collections import deque
from ctypes import wintypes

from .http import HttpClient
from .phonebox_build import AGENT


MAPPING = "RTSSSharedMemoryV2"
FPS_PATH = f"{AGENT}/api/push/lol-fps"
HEADER = struct.Struct("<5I")
# SDK application entry: DWORD PID, MAX_PATH name, DWORD flags, then times, frame count and frametime.
TIMING_OFFSET = 4 + 260 + 4
TIMING = struct.Struct("<4I")
# RTSS SDK app-entry fields, decoded as in OverlayDataProviderInternal (tenths of an FPS).
STAT_COUNT_OFFSET = 300
STAT_VALUES = struct.Struct("<4I")
REALTIME_OFFSET = 5024  # dwStatFrameTimeBufFramerate (v2.5)
LOW01_OFFSET = 9180     # dwStatFramerate0Dot1PercentLow (v2.13)


def map_layout(header):
    if len(header) < HEADER.size:
        return None
    signature, version, stride, start, count = HEADER.unpack_from(header)
    end = start + stride * count
    if (signature != 0x52545353 or version >> 16 != 2 or start < HEADER.size
            or stride < TIMING_OFFSET + TIMING.size or not 0 < count <= 1024 or end > 64 * 1024 ** 2):
        return None
    return version, stride, start, end


def read_game_sample(data, now: int) -> tuple[int, dict[str, float]] | None:
    layout = map_layout(data)
    if not layout:
        return None
    version, stride, start, end = layout
    if end > len(data):
        return None
    for slot in range(start, end, stride):
        pid, = struct.unpack_from("<I", data, slot)
        if not pid:
            continue
        name = bytes(data[slot + 4:slot + 264]).split(b"\0", 1)[0]
        if ntpath.basename(name).lower() != b"league of legends.exe":
            continue
        _, updated, _, frame_us = TIMING.unpack_from(data, slot + TIMING_OFFSET)
        age = (now - updated) & 0xffffffff
        if not updated or age > 2000:
            continue
        sample = {}
        if 0 < frame_us <= 2_000_000:
            sample["frametime"] = round(frame_us / 1000, 2)
        if version >= 0x20005 and stride >= REALTIME_OFFSET + 4:
            realtime, = struct.unpack_from("<I", data, slot + REALTIME_OFFSET)
            if realtime:
                sample["realtime"] = realtime / 10
        if stride >= STAT_COUNT_OFFSET + STAT_VALUES.size:
            count, minimum, average, maximum = STAT_VALUES.unpack_from(data, slot + STAT_COUNT_OFFSET)
            if count:
                for key, value in zip(("minimum", "average", "maximum"), (minimum, average, maximum)):
                    if value:
                        sample[key] = value / 10
                if version >= 0x2000d and stride >= LOW01_OFFSET + 4:
                    low, = struct.unpack_from("<I", data, slot + LOW01_OFFSET)
                    if low:
                        sample["low01"] = low / 10
        return pid, sample
    return None


class RtssReader:
    def __init__(self) -> None:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.open = kernel.OpenFileMappingW
        self.open.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        self.open.restype = wintypes.HANDLE
        self.map = kernel.MapViewOfFile
        self.map.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
        self.map.restype = ctypes.c_void_p
        self.unmap = kernel.UnmapViewOfFile
        self.unmap.argtypes = [ctypes.c_void_p]
        self.close = kernel.CloseHandle
        self.close.argtypes = [wintypes.HANDLE]
        self.tick = kernel.GetTickCount
        self.tick.restype = wintypes.DWORD

    def sample(self) -> tuple[int, dict[str, float]] | None:
        read_access = 4  # FILE_MAP_READ
        handle = self.open(read_access, False, MAPPING)
        if not handle:
            return None
        try:
            address = self.map(handle, read_access, 0, 0, HEADER.size)
            if not address:
                return None
            try:
                layout = map_layout(ctypes.string_at(address, HEADER.size))
            finally:
                self.unmap(address)
            if not layout:
                return None
            end = layout[-1]
            address = self.map(handle, read_access, 0, 0, end)
            if not address:
                return None
            try:
                data = (ctypes.c_char * end).from_address(address)
                return read_game_sample(data, self.tick())
            finally:
                self.unmap(address)
        finally:
            self.close(handle)


def publish_rtss_fps(stop) -> None:
    reader = RtssReader()
    agent = HttpClient(timeout=1)
    history: deque[float] = deque(maxlen=60)
    pid = None
    next_push = 0.0
    while not stop.is_set():
        sample = reader.sample()
        if sample is None:
            if pid is not None:
                try:
                    agent.request("DELETE", FPS_PATH)
                except OSError:
                    pass  # TTL also clears the value if the agent is unreachable.
                pid = None
                history.clear()
            stop.wait(1.0)
            continue
        active_pid, metrics = sample
        if active_pid != pid:
            pid = active_pid
            history.clear()
            next_push = 0.0
        if "frametime" in metrics:
            history.append(metrics["frametime"])
        now = time.monotonic()
        if now >= next_push:
            next_push = now + 1
            try:
                agent.request("POST", f"{FPS_PATH}?ttl=4", body={
                    **metrics, "history": list(history),
                })
            except OSError:
                pass
        stop.wait(0.25)
