"""只读诊断：用 guest 自己的 pagemap 校准「宿主内存块 -> guest 物理地址」的映射。

用法（仓库根目录，需要模拟器内 root）：
    .\\toolkit\\python.exe dev_tools\\scrolls_pagemap_probe.py [帧地址]

不带参数时抽查几个样本页：读 guest /proc/<pid>/mem 的一页，再按候选基址读宿主
MuMuVMMHeadless 进程的对应地址，内容一致的那个基址就是真实布局。带参数时反查某个
guest 物理帧被哪些虚拟地址映射，用于确认锚点页是否真的在线。
"""
import os
import re
import struct
import subprocess
import sys

import psutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from module.scrolls.mumu import WindowsMemory

SERIAL = os.environ.get('OAS_SCROLLS_SERIAL', '127.0.0.1:16384')
INSTANCE = os.environ.get('OAS_SCROLLS_INSTANCE', 'MuMuPlayer-12.0-0')
PACKAGE = os.environ.get('OAS_SCROLLS_PACKAGE', 'com.netease.onmyoji.wyzymnqsd_cps')
TMP = '/data/local/tmp'
LOCAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_guest_probe.bin')


def adb_binary():
    try:
        from adbutils import adb_path
        return adb_path()
    except ImportError:
        return 'adb'


ADB = adb_binary()


def shell(command, timeout=300):
    result = subprocess.run([ADB, '-s', SERIAL, 'shell', command], capture_output=True, text=True, timeout=timeout)
    return result.stdout


def pull(remote):
    subprocess.run([ADB, '-s', SERIAL, 'pull', remote, LOCAL], capture_output=True, text=True, timeout=180)
    with open(LOCAL, 'rb') as stream:
        return stream.read()


def read_page(pid, address):
    shell(f"su -c 'dd if=/proc/{pid}/mem bs=4096 skip={address >> 12} count=1 of={TMP}/page.bin 2>/dev/null'")
    return pull(f'{TMP}/page.bin')


def read_pagemap(pid, address):
    shell(f"su -c 'dd if=/proc/{pid}/pagemap bs=8 skip={address >> 12} count=1 of={TMP}/pm.bin 2>/dev/null'")
    raw = pull(f'{TMP}/pm.bin')
    return struct.unpack('<Q', raw[:8])[0] if len(raw) >= 8 else 0


def host_memory():
    for process in psutil.process_iter(['name']):
        if process.info['name'] != 'MuMuVMMHeadless.exe':
            continue
        try:
            arguments = process.cmdline()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if '--comment' in arguments and arguments[arguments.index('--comment') + 1] == INSTANCE:
            return WindowsMemory(process.pid), process.pid
    return None, None


def sample(memory):
    pid = shell(f"pidof {PACKAGE}").strip().split()[0]
    print(f'[GAME PID] {pid}', flush=True)
    maps = shell(f"su -c 'cat /proc/{pid}/maps'")
    rows = []
    for line in maps.splitlines():
        match = re.match(r'^([0-9a-f]+)-([0-9a-f]+) (\S+)\s+\S+\s+\S+\s+\S+\s*(.*)$', line)
        if match and match[3].startswith('rw'):
            rows.append((int(match[1], 16), int(match[2], 16), match[4].strip()))
    rows.sort(key=lambda row: -(row[1] - row[0]))
    regions = sorted(memory.regions, key=lambda item: -item[1])
    defaults = [(0x200000, regions[0][0], regions[0][1])]
    high = 1 << 32
    for host, size in regions[1:]:
        defaults.append((high, host, size))
        high += size
    print(f'[DEFAULT RANGES] {[(hex(a), hex(b), hex(c)) for a, b, c in defaults]}', flush=True)

    for start, end, name in rows[:4]:
        address = start + 0x1000
        content = read_page(pid, address)
        entry = read_pagemap(pid, address)
        present = entry >> 63 & 1
        pfn = entry & ((1 << 55) - 1)
        print(f'[SAMPLE] va=0x{address:x} {name or "(anon)"} present={present} pfn=0x{pfn:x}', flush=True)
        if not present or not pfn:
            continue
        physical = pfn << 12
        for base, host, size in defaults:
            if not base <= physical < base + size:
                continue
            try:
                data = memory.read(host + physical - base, 4096)
            except ValueError:
                print(f'    base=0x{base:x} 读取越界', flush=True)
                continue
            print(f'    base=0x{base:x} host=0x{host:x} 内容一致={data == content}', flush=True)


def locate(memory, frame):
    pid = shell(f"pidof {PACKAGE}").strip().split()[0]
    print(f'[GAME PID] {pid} frame=0x{frame:x} pfn=0x{frame >> 12:x}', flush=True)
    maps = shell(f"su -c 'cat /proc/{pid}/maps'")
    spans = []
    for line in maps.splitlines():
        match = re.match(r'^([0-9a-f]+)-([0-9a-f]+) (\S+)\s+\S+\s+\S+\s+\S+\s*(.*)$', line)
        if not match or match[3][0] != 'r':
            continue
        start, end = int(match[1], 16), int(match[2], 16)
        if spans and start - spans[-1][1] <= 0x4000000:
            spans[-1][1] = max(spans[-1][1], end)
        else:
            spans.append([start, end])
    import numpy as np
    for start, end in spans:
        first = start & ~0x1FFFFF
        blocks = ((end - first) + 0x1FFFFF) // 0x200000
        if blocks > 8192:
            continue
        shell(f"su -c 'dd if=/proc/{pid}/pagemap bs=4096 skip={first >> 21} count={blocks} "
              f"2>/dev/null > {TMP}/pm.bin'")
        raw = pull(f'{TMP}/pm.bin')
        count = len(raw) // 8
        if not count:
            continue
        words = np.frombuffer(raw[:count * 8], dtype='<u8')
        hits = np.flatnonzero(((words >> 63) & 1 == 1) & ((words & ((1 << 55) - 1)) == (frame >> 12)))
        for index in hits[:4]:
            print(f'[VA] 0x{first + int(index) * 4096:x} 命中（区域内={start <= first + int(index) * 4096 < end}）',
                  flush=True)


def main():
    memory, pid = host_memory()
    if memory is None:
        print(f'[FAIL] 没找到实例 {INSTANCE} 的 MuMuVMMHeadless.exe', flush=True)
        return 2
    print(f'[HOST PID] {pid}', flush=True)
    try:
        if len(sys.argv) > 1:
            locate(memory, int(sys.argv[1], 16))
        else:
            sample(memory)
    finally:
        memory.close()
        try:
            os.unlink(LOCAL)
        except OSError:
            pass
    return 0


if __name__ == '__main__':
    sys.exit(main())