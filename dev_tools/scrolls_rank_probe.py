"""只读诊断：转储在线 HuiJuanInfoMgr 的字段，确认排行榜数据缓存在哪里。

用法（在仓库根目录）：
    .\toolkit\python.exe dev_tools\scrolls_rank_probe.py [配置名]

前置条件：MuMu 12 中游戏已登录到所选角色；本脚本只读取宿主进程内存，不登录、不点击游戏。
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from module.scrolls import service
from module.scrolls.device import ScrollDevice
from module.scrolls.live_objects import GuestObjects, guest_ranges, _resolve_bases
from module.scrolls.mumu import WindowsMemory
from module.scrolls.storage import CredentialCatalog, ScrollStore


def anchors_of(memory, needle):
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


def short(value):
    text = repr(value)
    return text if len(text) <= 120 else text[:117] + '...'


def main():
    config_name = sys.argv[1] if len(sys.argv) > 1 else '绘卷'
    _, settings = service.configuration(config_name)
    record = CredentialCatalog().read()[ScrollStore(config_name).selection()]
    account = record['account']
    device = ScrollDevice(settings, saved_instance=record)
    if not device.game_alive():
        print('[GAME] 当前实例中阴阳师未运行，请先登录角色', flush=True)
        return 2
    pid = device.host_pid()
    runtime = device.game_runtime()
    print(f'[DEVICE] {device.instance.name} host_pid={pid} game_runtime={runtime}', flush=True)
    print(f'[ROLE] {record["identity"].get("name")} {account["user_id"]}@{account["serverid"]}', flush=True)

    memory = WindowsMemory(pid)
    try:
        ranges = guest_ranges(memory)
        anchors = anchors_of(memory, GuestObjects.manager_name)
        print(f'[ANCHORS] {[(hex(region[0]), hex(offset)) for region, offset in anchors]}', flush=True)
        if not anchors:
            return 1
        deadline = time.monotonic() + 600
        guest, ranges = _resolve_bases(memory, anchors, ranges, deadline)
        print(f'[RANGES] {[(hex(base), hex(host), hex(size)) for base, host, size in ranges]}', flush=True)
        bases = {host: base for base, host, size in ranges}

        for region, offset in anchors:
            address = bases[region[0]] + offset
            for root, name_address in guest.roots(address):
                guest.root = root
                guest.data_pages.clear()
                guest.table_pages.clear()
                try:
                    if guest.read(name_address, len(guest.manager_name)) != guest.manager_name:
                        continue
                except (ValueError, UnicodeError):
                    continue
                print(f'[ROOT] root=0x{root:x} name@0x{name_address:x}', flush=True)
                mapping = guest.page_mapping()
                needle = (name_address).to_bytes(8, 'little')
                for physical in sorted(guest.scan([needle])[needle]):
                    if physical % 8:
                        continue
                    for page in mapping.get(physical & ~4095, []):
                        candidate = page + (physical & 4095) - 24
                        try:
                            if guest.typename(candidate) != 'type':
                                continue
                            identity = guest.live_identity(candidate)
                        except (ValueError, KeyError, TypeError, UnicodeError):
                            continue
                        print(f'[TYPE] 0x{candidate:x} identity={identity}', flush=True)
                        if identity.get('role_id') != account['user_id']:
                            continue
                        manager, _, game_globals, player, player_fields = guest.player_context(candidate)
                        fields = guest.instance_fields(manager, candidate)
                        print(f'[FIELDS] {len(fields)} 个', flush=True)
                        for name in sorted(fields):
                            print(f'  {name} = 0x{fields[name]:x}', flush=True)
                        print('[VALUES]', flush=True)
                        for name in sorted(fields):
                            if name in ('currency', 'serverInfo', 'selfInfo'):
                                print(f'  {name}: 跳过（体积大）', flush=True)
                                continue
                            try:
                                value = guest.object(fields[name])
                            except (ValueError, KeyError, TypeError, UnicodeError, OverflowError) as error:
                                print(f'  {name}: 读取失败 {type(error).__name__}: {error}', flush=True)
                                continue
                            if isinstance(value, dict) and len(value) > 24:
                                print(f'  {name}: dict({len(value)}) 示例键 {list(value)[:6]}', flush=True)
                            elif isinstance(value, list) and len(value) > 24:
                                print(f'  {name}: list({len(value)}) 示例 {short(value[:2])}', flush=True)
                            else:
                                print(f'  {name}: {short(value)}', flush=True)

                        globals_dict = guest.pointer(game_globals + 16)
                        names = guest.dictionary(globals_dict)
                        interesting = [name for name in names if 'rank' in name.lower()]
                        print(f'[GLOBALS] 共 {len(names)} 项，含 rank 的：{interesting}', flush=True)
                        for name in interesting:
                            try:
                                print(f'  {name}: {short(guest.object(names[name]))}', flush=True)
                            except (ValueError, KeyError, TypeError, UnicodeError, OverflowError) as error:
                                print(f'  {name}: 读取失败 {type(error).__name__}: {error}', flush=True)

                        # 排行榜的三字段：客户端只保留最近打开的绘卷。
                        service_name = guest.object(fields['oldRankListParam'])
                        captured = guest.object(fields['refreshRankTime'])
                        address = fields['rankInfo']
                        print(f'[RANK] service={service_name!r} captured={captured} rankInfo=0x{address:x} '
                              f'typename={guest.typename(address)}', flush=True)
                        print(f'[RANK] list_len={guest.pointer(address + 16)} items=0x{guest.pointer(address + 24):x}',
                              flush=True)
                        items = guest.pointer(address + 24)
                        for index in (0, 1, 19, 99):
                            try:
                                entry = guest.dictionary(guest.pointer(items + index * 8))
                                print(f'  entry[{index}]: rank={guest.object(entry["rank"])} '
                                      f'score={guest.object(entry["score"])} keys={sorted(entry)}', flush=True)
                            except (ValueError, KeyError, TypeError, UnicodeError, OverflowError) as error:
                                print(f'  entry[{index}]: {type(error).__name__}: {error}', flush=True)
                        try:
                            snapshot = guest.rank_snapshot(manager, candidate, fields)
                        except (ValueError, KeyError, TypeError, UnicodeError, OverflowError) as error:
                            snapshot = f'{type(error).__name__}: {error}'
                        print(f'[RANK SNAPSHOT] {snapshot}', flush=True)
                        return 0
    finally:
        memory.close()
    print('[RESULT] 未找到在线绘卷管理器', flush=True)
    return 2


if __name__ == '__main__':
    sys.exit(main())