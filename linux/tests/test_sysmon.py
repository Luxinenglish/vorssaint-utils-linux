# SPDX-License-Identifier: GPL-3.0-or-later
from types import SimpleNamespace

from traykit.services import sysmon


def write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def make_proc(root, user=100, idle=900, rx=1000, tx=500):
    write(root, "stat", f"cpu  {user} 0 0 {idle} 0 0 0 0 0 0\ncpu0 {user} 0 0 {idle} 0 0 0 0\nintr 1\n")
    write(root, "meminfo", "MemTotal: 1000 kB\nMemFree: 100 kB\nMemAvailable: 400 kB\n"
          "SwapTotal: 200 kB\nSwapFree: 50 kB\n")
    write(root, "loadavg", "0.50 0.25 0.10 1/100 42\n")
    write(root, "uptime", "123.4 456.7\n")
    write(root, "mounts", "/dev/sda1 / ext4 rw 0 0\nproc /proc proc rw 0 0\n"
          "/dev/sdb1 /media/My\\040Disk vfat rw 0 0\n/dev/sda1 /bind ext4 rw 0 0\n")
    write(root, "net/dev", "Inter-|\n face |\n    lo: 9 0 0 0 0 0 0 0 9 0 0 0 0 0 0 0\n"
          f"  eth0: {rx} 0 0 0 0 0 0 0 {tx} 0 0 0 0 0 0 0\n")


def test_cpu_and_memory(tmp_path):
    proc = tmp_path / "proc"
    make_proc(proc)
    before = sysmon.cpu_times(proc)
    make_proc(proc, user=150, idle=950)
    usage = sysmon.cpu_usage(before, sysmon.cpu_times(proc))
    assert usage["cpu"] == 50.0 and set(usage) == {"cpu", "cpu0"}
    mem = sysmon.memory(proc)
    assert mem.total == 1024000 and mem.used == 600 * 1024 and round(mem.percent) == 60
    assert mem.swap_used == 150 * 1024
    assert sysmon.load_average(proc) == (0.5, 0.25, 0.1)


def test_mounts_skip_pseudo_and_duplicates(tmp_path):
    proc = tmp_path / "proc"
    make_proc(proc)
    assert sysmon.mounts(proc) == [("/dev/sda1", "/", "ext4"), ("/dev/sdb1", "/media/My Disk", "vfat")]
    fake = SimpleNamespace(f_blocks=100, f_frsize=4096, f_bavail=25)
    d = sysmon.disks(proc, statvfs=lambda _: fake)
    assert d[0].total == 409600 and d[0].percent == 75.0


def test_sensors_and_battery(tmp_path):
    sys = tmp_path / "sys"
    write(sys, "class/hwmon/hwmon0/name", "coretemp\n")
    write(sys, "class/hwmon/hwmon0/temp1_input", "45500\n")
    write(sys, "class/hwmon/hwmon0/temp1_label", "Package id 0\n")
    write(sys, "class/hwmon/hwmon0/temp2_input", "garbage\n")
    write(sys, "class/power_supply/BAT0/type", "Battery\n")
    write(sys, "class/power_supply/BAT0/capacity", "81\n")
    write(sys, "class/power_supply/BAT0/status", "Discharging\n")
    write(sys, "class/power_supply/BAT0/power_now", "7500000\n")
    write(sys, "class/power_supply/AC/type", "Mains\n")
    assert sysmon.temperatures(sys) == [sysmon.Sensor("coretemp", "Package id 0", 45.5)]
    assert sysmon.batteries(sys) == [sysmon.Battery("BAT0", 81.0, "Discharging", 7.5)]


def test_monitor_rates(tmp_path):
    proc, sys = tmp_path / "proc", tmp_path / "sys"
    make_proc(proc)
    t = [0.0]
    mon = sysmon.Monitor(proc, sys, clock=lambda: t[0])
    make_proc(proc, user=200, idle=1000, rx=3000, tx=1500)
    t[0] = 2.0
    snap = mon.sample()
    assert snap.net_rates == {"eth0": (1000.0, 500.0)}
    assert snap.cpu["cpu"] == 50.0
    assert snap.history["cpu"] == [50.0] and snap.uptime == 123.4


def test_real_system_smoke():
    snap = sysmon.Monitor().sample()
    assert snap.memory.total > 0


def test_human_bytes():
    assert sysmon.human_bytes(512) == "512 B"
    assert sysmon.human_bytes(1536, "/s") == "1.5 KB/s"
