"""只读诊断：按 service 的实际流程取一次内存快照，打印身份、碎片与排行榜。

用法（仓库根目录，MuMu 中游戏已登录到所选角色）：
    .\\toolkit\\python.exe dev_tools\\scrolls_snapshot_probe.py [配置名]

与点击「一键查询」读的是同一份数据，但不写结果缓存、不登录、不点击游戏。
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from module.scrolls import service
from module.scrolls.activity import current_activity
from module.scrolls.device import ScrollDevice
from module.scrolls.live_objects import GuestObjects, guest_ranges, _resolve_bases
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
    account = record['account']
    activity = current_activity()
    device = ScrollDevice(settings, saved_instance=record)
    if not device.game_alive():
        print('[GAME] 当前实例中阴阳师未运行', flush=True)
        return 2
    pid = device.host_pid()
    runtime = device.game_runtime()
    print(f'[ROLE] {record["identity"].get("name")} {account["user_id"]}@{account["serverid"]}', flush=True)
    print(f'[ACTIVITY] issue={activity.issue} version={activity.version} paintings={activity.painting_ids}',
          flush=True)

    memory = WindowsMemory(pid)
    try:
        ranges = guest_ranges(memory)
        anchors = find_anchors(memory, GuestObjects.manager_name)
        if not anchors:
            print('[RESULT] 内存里没有 HuiJuanInfoMgr', flush=True)
            return 3
        guest, ranges = _resolve_bases(memory, anchors, ranges, time.monotonic() + 600)
        bases = {host: base for base, host, size in ranges}
        # 复用 service 的读取入口，保证与线上行为一致
        from module.scrolls.live_objects import read_live_snapshot
        targets = [(region, offset) for region, offset in anchors]
        snapshot = read_live_snapshot(memory, targets[:8], account, time.monotonic() + 600,
                                      (pid, runtime, 'probe'), fragment_ids=activity.fragment_ids,
                                      ranges=ranges)
        if snapshot is None:
            print('[RESULT] 未取得快照', flush=True)
            return 4
        print(f'[IDENTITY] {snapshot.get("_identity")}', flush=True)
        print(f'[CURRENCY] {snapshot.get("_currency")}', flush=True)
        print(f'[TOTAL] {snapshot.get("total_score")}', flush=True)
        for painting, rank in (snapshot.get('_rankings') or {}).items():
            print(f'[RANK] painting={painting} r20={rank.get("rank_20_score")} '
                  f'r100={rank.get("rank_100_score")} at={rank.get("rank_queried_at")}', flush=True)
        print(f'[BASES] {[(hex(base), hex(host)) for base, host, size in ranges]}', flush=True)
        return 0
    finally:
        memory.close()


if __name__ == '__main__':
    sys.exit(main())