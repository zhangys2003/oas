"""只读诊断：复现绘卷内存读取的四级页表反查，定位到类别名的虚拟地址。

用法（仓库根目录，MuMu 中游戏已登录到所选角色）：
    .\\toolkit\\python.exe dev_tools\\scrolls_pagewalk_probe.py [配置名]

用于排查「游戏正在运行，但无法确认在线角色」这类错误：先看锚点落在那块宿主内存，
再看每个 guest 基址候选能反查到几级、能否读回 b'HuiJuanInfoMgr\\0'。
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from module.scrolls import service
from module.scrolls.device import ScrollDevice
from module.scrolls.live_objects import GuestObjects, guest_ranges, _anchor_matches, _resolve_bases
from module.scrolls.mumu import WindowsMemory
from module.scrolls.storage import CredentialCatalog, ScrollStore


def find_anchors(memory, needle):
    found = []
    for base, size in memory.regions:
        for offset in range(0, size, 16 * 1024 ** 2):
            try:
                data = memory.read(base + offset, min(16 * 1024 ** 2, size - offset))
            except ValueError:
                continue
            at = data.find(needle)
            while at >= 0:
                found.append(((base, size), offset + at))
                at = data.find(needle, at + 1)
    return found


def main():
    config_name = sys.argv[1] if len(sys.argv) > 1 else '绘卷'
    _, settings = service.configuration(config_name)
    record = CredentialCatalog().read()[ScrollStore(config_name).selection()]
    device = ScrollDevice(settings, saved_instance=record)
    if not device.game_alive():
        print('[GAME] 当前实例中阴阳师未运行', flush=True)
        return 2
    print(f'[DEVICE] {device.instance.name} host_pid={device.host_pid()} runtime={device.game_runtime()}',
          flush=True)

    memory = WindowsMemory(device.host_pid())
    try:
        ranges = guest_ranges(memory)
        anchors = find_anchors(memory, GuestObjects.manager_name)
        print(f'[REGIONS] {[(hex(base), hex(size)) for base, size in sorted(memory.regions)]}', flush=True)
        print(f'[ANCHORS] {[(hex(region[0]), hex(offset)) for region, offset in anchors]}', flush=True)
        if not anchors:
            print('[RESULT] 内存里没有 HuiJuanInfoMgr，游戏可能还没加载绘卷模块', flush=True)
            return 3

        guest, ranges = _resolve_bases(memory, anchors, ranges, time.monotonic() + 600)
        bases = {host: base for base, host, size in ranges}
        print(f'[RESOLVED] {[(hex(base), hex(host), hex(size)) for base, host, size in ranges]}', flush=True)

        for region, offset in anchors:
            address = bases[region[0]] + offset
            print(f'[TRACE] host=0x{region[0] + offset:x} guest_physical=0x{address:x}', flush=True)
            frame = address & ~4095
            locations = guest.reference_locations[guest.reference_pages == frame]
            print(f'  level1(PTE)={len(locations)}', flush=True)
            for root, name_address in guest.roots(address):
                guest.root = root
                guest.data_pages.clear()
                guest.table_pages.clear()
                try:
                    value = guest.read(name_address, len(guest.manager_name))
                except (ValueError, UnicodeError):
                    value = None
                print(f'  root=0x{root:x} name@0x{name_address:x} 读取={value!r} 匹配={value == guest.manager_name}',
                      flush=True)
        return 0
    finally:
        memory.close()


if __name__ == '__main__':
    sys.exit(main())