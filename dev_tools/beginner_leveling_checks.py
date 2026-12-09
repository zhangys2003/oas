"""使用本机起号录屏离线验证截图识别和控制分支。

在仓库根目录运行：toolkit/python.exe dev_tools/beginner_leveling_checks.py <录屏目录>
"""

import argparse
from pathlib import Path
import sys
from types import SimpleNamespace

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from module.atom.image import RuleImage
from tasks.BorrowShikigami.assets import BorrowShikigamiAssets as A
from tasks.BorrowShikigami.tutorial import BeginnerSummonMixin
from tasks.Component.GeneralBattle.assets import GeneralBattleAssets


class RecordingTask(BeginnerSummonMixin, GeneralBattleAssets):
    def __init__(self, image):
        self.image = image
        self.actions = []
        self.device = self
        self.config = SimpleNamespace(script=SimpleNamespace(device=SimpleNamespace(
            control_method='window_message',
        )))
        self._matches = {}

    def appear(self, rule):
        if not isinstance(rule, RuleImage):
            return False
        if rule not in self._matches:
            self._matches[rule] = rule.template_match(self.image)
        return self._matches[rule]

    def _tutorial_action(self, name, action, interval=1.2):
        self.actions.append(name)
        action()

    def click(self, x, y, **kwargs):
        assert 0 <= x < 1280 and 0 <= y < 720

    def swipe(self, start, end, **kwargs):
        self.click(*start)
        self.click(*end)

    def press_and_drag(self, start, end, **kwargs):
        self.swipe(start, end)


def capture(directory, clip, seconds):
    video = cv2.VideoCapture(str(directory / f'{clip:02}.mp4'))
    try:
        assert video.isOpened(), f'无法打开录屏 {clip:02}.mp4'
        assert (video.get(cv2.CAP_PROP_FRAME_WIDTH), video.get(cv2.CAP_PROP_FRAME_HEIGHT)) == (928, 522)
        video.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
        ok, image = video.read()
        assert ok, (clip, seconds)
        return cv2.cvtColor(cv2.resize(image, (1280, 720)), cv2.COLOR_BGR2RGB)
    finally:
        video.release()


def main(directory):
    def check(clip, seconds, method, expected):
        task = RecordingTask(capture(directory, clip, seconds))
        getattr(task, method)()
        assert task.actions == expected, (clip, seconds, task.actions, expected)
        return task

    manual = '_handle_manual_tutorial'
    check(1, 0, manual, ['基础术式'])
    check(1, 1.5, manual, ['基础术式目标'])
    check(1, 11.4, manual, ['言灵守'])
    check(1, 12.56, manual, ['言灵守'])
    check(1, 14, manual, ['言灵守目标（晴明）'])
    check(1, 14.24, manual, ['言灵守目标（晴明）'])
    check(1, 14.65, manual, ['言灵守目标（晴明）'])
    check(1, 22, manual, ['手操选择敌方目标'])
    check(1, 26.8, manual, ['手操选择敌方目标'])
    check(3, 0, manual, ['手操选择敌方目标'])
    check(3, 5.7, manual, ['继续鬼火说明'])
    check(3, 6, manual, ['继续鬼火补充说明'])
    check(3, 9.4, manual, ['继续鬼火消耗说明'])
    check(3, 14.9, manual, ['雪女暴风雪'])
    check(3, 18.7, manual, ['手操选择敌方目标'])
    check(3, 18.45, manual, ['手操选择敌方目标'])
    check(3, 22, manual, ['手操选择敌方目标'])
    check(3, 24.5, manual, ['手操选择敌方目标'])
    check(4, 0, manual, ['犬神第三技能'])
    check(4, 7, manual, [])
    check(4, 8.1, manual, ['言灵缚'])
    check(4, 9.2, manual, ['手操选择敌方目标'])
    check(4, 12.6, manual, ['手操选择敌方目标'])
    auto = check(5, 0, manual, [])
    assert auto._tutorial_manual() and auto.appear(A.I_TUTORIAL_AUTO_UNLOCK)
    context = object()
    assert auto._handle_tutorial_auto_speed(context)
    assert auto.actions == ['解锁后切换自动战斗']
    for seconds, expected in ((3.25, ['切换自动战斗二倍速']), (5.5, [])):
        auto.image = capture(directory, 5, seconds)
        auto._matches.clear()
        auto.actions.clear()
        assert auto._tutorial_auto()
        auto._handle_tutorial_auto_speed(context)
        assert auto.actions == expected
    assert auto._double_speed_context is context

    summon = '_handle_first_summon'
    for seconds, action in (
        (0, '进入强制召唤'), (6.3, '引导神秘召唤'), (8.9, '引导画符'), (9.5, '引导画符'),
        (19.7, '确认首次召唤结果'), (24.9, '引导勾玉召唤'), (25.5, '引导勾玉召唤'),
        (27.65, '引导画符'), (28.3, '引导画符'), (37, '确认首次召唤结果'),
        (40, '引导普通召唤'), (42, '确认首次召唤结果'),
        (46.2, '退出首次召唤'), (48, '召唤后继续森林调查'),
    ):
        check(2, seconds, summon, [action])
    for seconds in (12, 13, 22.5, 30.3, 45):
        check(2, seconds, summon, [])
    drawing = capture(directory, 2, 8.9)
    drawing[:52, 803:1036] = 0
    task = RecordingTask(drawing)
    assert task.appear(A.I_SUMMON_DRAW_BRACKET) and not task._summon_drawing()
    normal_result = capture(directory, 2, 42)
    # 第三次召唤结果可能是不同式神，遮住整块式神卡片后仍应确认。
    normal_result[65:300, 213:426] = 0
    task = RecordingTask(normal_result)
    task._handle_first_summon()
    assert task.actions == ['确认首次召唤结果']
    popup = RecordingTask(capture(directory, 2, 24))
    assert popup.appear(A.I_BEGINNER_GUIDE_CHARACTER) and popup.appear(A.I_SUMMON_CONTINUE)

    prepare = '_handle_ubume_prepare'
    check(6, 0, prepare, ['进入出战式神配置'])
    check(6, 1.95, prepare, ['待宵姑获鸟替换场上骨女'])
    check(6, 4.55, prepare, [])
    active = check(6, 6.8, prepare, [])
    assert active._ubume_on_field()
    active._handle_ubume_prepare()
    assert active.actions == ['确认待宵姑获鸟上阵后准备']
    battle = RecordingTask(capture(directory, 6, 7.3))
    assert battle._ubume_on_battle_roster()
    print('起号素材关键帧及动作分支检查通过')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('video_dir', type=Path)
    main(parser.parse_args().video_dir)
