# SPDX-License-Identifier: GPL-3.0-or-later
"""System metrics read straight from /proc and /sys.

Every reader takes the root it reads from, so tests run against fixture trees.
Rates (CPU, network, disk I/O) come from the difference between two samples,
which `Monitor` keeps.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path

PROC = Path("/proc")
SYS = Path("/sys")

PSEUDO_FS = {
    "proc", "sysfs", "devtmpfs", "devpts", "tmpfs", "cgroup", "cgroup2", "pstore", "bpf",
    "securityfs", "debugfs", "tracefs", "configfs", "fusectl", "mqueue", "hugetlbfs",
    "autofs", "binfmt_misc", "efivarfs", "squashfs", "overlay", "nsfs", "ramfs", "rpc_pipefs",
    "fuse.portal", "fuse.gvfsd-fuse", "fuse.snapfuse",
}


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# CPU ---------------------------------------------------------------------
@dataclass(frozen=True)
class CpuTimes:
    busy: int
    total: int


def cpu_times(proc: Path = PROC) -> dict[str, CpuTimes]:
    result = {}
    for line in _read(proc / "stat").splitlines():
        if not line.startswith("cpu"):
            continue
        name, *values = line.split()
        nums = [int(v) for v in values[:8]] + [0] * max(0, 8 - len(values))
        idle = nums[3] + nums[4]  # idle + iowait
        total = sum(nums[:8])
        result[name] = CpuTimes(total - idle, total)
    return result


def cpu_usage(before: dict[str, CpuTimes], after: dict[str, CpuTimes]) -> dict[str, float]:
    usage = {}
    for name, now in after.items():
        prev = before.get(name)
        if prev is None:
            continue
        dt = now.total - prev.total
        usage[name] = 0.0 if dt <= 0 else max(0.0, min(100.0, 100.0 * (now.busy - prev.busy) / dt))
    return usage


def load_average(proc: Path = PROC) -> tuple[float, float, float]:
    parts = _read(proc / "loadavg").split()
    try:
        return float(parts[0]), float(parts[1]), float(parts[2])
    except (IndexError, ValueError):
        return 0.0, 0.0, 0.0


# Memory ------------------------------------------------------------------
@dataclass(frozen=True)
class Memory:
    total: int
    available: int
    swap_total: int
    swap_free: int

    @property
    def used(self) -> int:
        return self.total - self.available

    @property
    def percent(self) -> float:
        return 0.0 if not self.total else 100.0 * self.used / self.total

    @property
    def swap_used(self) -> int:
        return self.swap_total - self.swap_free


def memory(proc: Path = PROC) -> Memory:
    info = {}
    for line in _read(proc / "meminfo").splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if parts:
            info[key] = int(parts[0]) * 1024
    available = info.get("MemAvailable", info.get("MemFree", 0) + info.get("Cached", 0))
    return Memory(info.get("MemTotal", 0), available, info.get("SwapTotal", 0), info.get("SwapFree", 0))


# Temperatures ------------------------------------------------------------
@dataclass(frozen=True)
class Sensor:
    chip: str
    label: str
    celsius: float


def temperatures(sys: Path = SYS) -> list[Sensor]:
    sensors = []
    hwmon = sys / "class" / "hwmon"
    for chip_dir in sorted(hwmon.glob("hwmon*")):
        chip = _read(chip_dir / "name").strip() or chip_dir.name
        for temp_input in sorted(chip_dir.glob("temp*_input")):
            raw = _read(temp_input).strip()
            if not raw.lstrip("-").isdigit():
                continue
            prefix = temp_input.name[: -len("_input")]
            label = _read(chip_dir / f"{prefix}_label").strip() or prefix
            sensors.append(Sensor(chip, label, int(raw) / 1000.0))
    return sensors


# Disks -------------------------------------------------------------------
@dataclass(frozen=True)
class Disk:
    device: str
    mountpoint: str
    fstype: str
    total: int
    free: int

    @property
    def used(self) -> int:
        return self.total - self.free

    @property
    def percent(self) -> float:
        return 0.0 if not self.total else 100.0 * self.used / self.total


def _unescape_mount(text: str) -> str:
    return text.replace("\\040", " ").replace("\\011", "\t").replace("\\012", "\n").replace("\\134", "\\")


def mounts(proc: Path = PROC) -> list[tuple[str, str, str]]:
    seen = set()
    result = []
    for line in _read(proc / "mounts").splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        device, mountpoint, fstype = parts[0], _unescape_mount(parts[1]), parts[2]
        if fstype in PSEUDO_FS or not device.startswith("/") or device in seen:
            continue
        if mountpoint.startswith(("/snap/", "/var/snap/", "/boot/efi")):
            continue
        seen.add(device)
        result.append((device, mountpoint, fstype))
    return result


def disks(proc: Path = PROC, statvfs=os.statvfs) -> list[Disk]:
    result = []
    for device, mountpoint, fstype in mounts(proc):
        try:
            st = statvfs(mountpoint)
        except OSError:
            continue
        total = st.f_blocks * st.f_frsize
        if total:
            result.append(Disk(device, mountpoint, fstype, total, st.f_bavail * st.f_frsize))
    return result


# Network -----------------------------------------------------------------
def net_counters(proc: Path = PROC) -> dict[str, tuple[int, int]]:
    """Bytes (received, sent) per interface, loopback excluded."""
    result = {}
    for line in _read(proc / "net" / "dev").splitlines()[2:]:
        name, _, rest = line.partition(":")
        name = name.strip()
        fields = rest.split()
        if name == "lo" or len(fields) < 9:
            continue
        result[name] = (int(fields[0]), int(fields[8]))
    return result


# Battery -----------------------------------------------------------------
@dataclass(frozen=True)
class Battery:
    name: str
    percent: float
    status: str
    power_watts: float | None


def batteries(sys: Path = SYS) -> list[Battery]:
    result = []
    for supply in sorted((sys / "class" / "power_supply").glob("*")):
        if _read(supply / "type").strip() != "Battery":
            continue
        capacity = _read(supply / "capacity").strip()
        if not capacity.isdigit():
            continue
        power = _read(supply / "power_now").strip()
        watts = int(power) / 1_000_000 if power.isdigit() else None
        result.append(Battery(supply.name, float(capacity), _read(supply / "status").strip() or "Unknown",
                              watts))
    return result


def uptime_seconds(proc: Path = PROC) -> float:
    try:
        return float(_read(proc / "uptime").split()[0])
    except (IndexError, ValueError):
        return 0.0


# Snapshot ----------------------------------------------------------------
@dataclass
class Snapshot:
    cpu: dict[str, float]
    load: tuple[float, float, float]
    memory: Memory
    temperatures: list[Sensor]
    disks: list[Disk]
    net_rates: dict[str, tuple[float, float]]
    batteries: list[Battery]
    uptime: float
    history: dict[str, list[float]] = field(default_factory=dict)


class Monitor:
    """Keeps the previous sample so each call reports rates since the last one."""

    HISTORY = 60

    def __init__(self, proc: Path = PROC, sys: Path = SYS, clock=time.monotonic):
        self.proc, self.sys, self.clock = proc, sys, clock
        self._cpu = cpu_times(proc)
        self._net = net_counters(proc)
        self._at = clock()
        self.history: dict[str, list[float]] = {"cpu": [], "memory": [], "rx": [], "tx": []}

    def _push(self, key: str, value: float) -> None:
        series = self.history[key]
        series.append(value)
        del series[: -self.HISTORY]

    def sample(self) -> Snapshot:
        now = self.clock()
        elapsed = max(now - self._at, 1e-6)
        cpu_now = cpu_times(self.proc)
        net_now = net_counters(self.proc)
        cpu = cpu_usage(self._cpu, cpu_now)
        rates = {}
        for name, (rx, tx) in net_now.items():
            prx, ptx = self._net.get(name, (rx, tx))
            rates[name] = (max(0, rx - prx) / elapsed, max(0, tx - ptx) / elapsed)
        self._cpu, self._net, self._at = cpu_now, net_now, now
        mem = memory(self.proc)
        self._push("cpu", cpu.get("cpu", 0.0))
        self._push("memory", mem.percent)
        self._push("rx", sum(r for r, _ in rates.values()))
        self._push("tx", sum(t for _, t in rates.values()))
        return Snapshot(cpu, load_average(self.proc), mem, temperatures(self.sys), disks(self.proc),
                        rates, batteries(self.sys), uptime_seconds(self.proc),
                        {k: list(v) for k, v in self.history.items()})


def human_bytes(n: float, suffix: str = "") -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}{suffix}" if unit == "B" else f"{n:.1f} {unit}{suffix}"
        n /= 1024
    return f"{n:.1f} PB{suffix}"
