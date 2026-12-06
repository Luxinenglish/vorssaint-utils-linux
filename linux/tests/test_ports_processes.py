# SPDX-License-Identifier: GPL-3.0-or-later
import os
import signal

import pytest

from traykit.services import ports, processes

SS = """\
tcp LISTEN 0 4096 127.0.0.53%lo:53 0.0.0.0:* users:(("systemd-resolve",pid=600,fd=14))
tcp LISTEN 0 511 0.0.0.0:3000 0.0.0.0:* users:(("node",pid=1234,fd=20))
tcp LISTEN 0 511 [::]:3000 [::]:* users:(("node",pid=1234,fd=21))
tcp LISTEN 0 128 [::1]:631 [::]:*
udp UNCONN 0 0 0.0.0.0:5353 0.0.0.0:* users:(("avahi",pid=7,fd=12))
garbage
"""


def test_parse_ss():
    result = ports.parse_ss(SS)
    assert [(x.protocol, x.address, x.port, x.pid) for x in result] == [
        ("tcp", "127.0.0.53", 53, 600),
        ("tcp", "::1", 631, None),
        ("tcp", "0.0.0.0", 3000, 1234),
        ("tcp", "::", 3000, 1234),
        ("udp", "0.0.0.0", 5353, 7),
    ]
    assert result[1].is_local_only and not result[2].is_local_only


def test_parse_ss_without_netid_column():
    text = 'LISTEN 0 511 127.0.0.1:41757 0.0.0.0:* users:(("node",pid=9,fd=43))\n'
    assert ports.parse_ss(text) == [ports.Listener("tcp", "127.0.0.1", 41757, "node", 9)]


def test_listeners_flags():
    seen = []
    ports.listeners(run=lambda a: seen.append(a) or "")
    assert seen == [["ss", "-ltnpH"]]


def write_proc(root, pid, stat, statm="100 10 0 0 0 0 0", cmd=b"python3\0-m\0x\0"):
    d = root / str(pid)
    d.mkdir(parents=True)
    (d / "stat").write_text(stat)
    (d / "statm").write_text(statm)
    (d / "cmdline").write_bytes(cmd)


def test_read_process_with_tricky_name(tmp_path):
    fields = " ".join(["S"] + ["0"] * 10 + ["30", "20"] + ["0"] * 10)
    write_proc(tmp_path, 42, f"42 (we (ird) name) {fields}")
    write_proc(tmp_path, 43, f"43 (kworker) {fields}", cmd=b"")
    (tmp_path / "self").mkdir()
    procs = {p.pid: p for p in processes.list_processes(tmp_path)}
    assert procs[42].name == "we (ird) name" and procs[42].cpu_ticks == 50
    assert procs[42].command == "python3 -m x" and procs[42].rss == 10 * processes.PAGE
    assert procs[43].command == "[kworker]"


def test_sampler_and_top(tmp_path):
    fields = lambda u: " ".join(["S"] + ["0"] * 10 + [str(u), "0"] + ["0"] * 10)  # noqa: E731
    write_proc(tmp_path, 5, f"5 (a) {fields(0)}")
    t = [0.0]
    sampler = processes.ProcessSampler(tmp_path, clock=lambda: t[0])
    sampler.sample()
    (tmp_path / "5" / "stat").write_text(f"5 (a) {fields(processes.TICKS)}")
    t[0] = 2.0
    [p] = sampler.sample()
    assert p.cpu_percent == pytest.approx(50.0)
    assert processes.top([p], by="cpu") == [p]


def test_terminate_refuses_dangerous_pids():
    sent = []
    with pytest.raises(PermissionError):
        processes.terminate(1, kill=lambda *a: sent.append(a))
    with pytest.raises(PermissionError):
        processes.terminate(os.getpid(), kill=lambda *a: sent.append(a))
    processes.terminate(999999, force=True, kill=lambda *a: sent.append(a))
    assert sent == [(999999, signal.SIGKILL)]


def test_real_proc_smoke():
    assert any(p.pid == os.getpid() for p in processes.list_processes())
