"""仅供15级起号使用的实机新手引导处理。"""

import time

from module.logger import logger
from tasks.BorrowShikigami.assets import BorrowShikigamiAssets as A
from tasks.Component.GeneralBattle.general_battle import BattleAction


class LevelingBattleFailed(Exception):
    pass


class LineupUnverified(LevelingBattleFailed):
    pass


def center(rule):
    x, y, w, h = rule.roi_front
    return x + w // 2, y + h // 2


class BeginnerTutorialMixin:
    _require_ubume = False

    def _any_visible(self, *rules):
        return any(self.appear(rule) for rule in rules)

    def _tutorial_action(self, name, action, interval=1.2):
        """一帧只执行一项操作。再次识别到同一状态才允许重试。"""
        now = time.monotonic()
        if getattr(self, '_tutorial_last_action', None) == name:
            if now - self._tutorial_last_time < interval:
                return
        self._tutorial_last_action = name
        self._tutorial_last_time = now
        logger.info(f'15级起号：{name}')
        action()

    def _tutorial_click(self, name, point, interval=1.2):
        self._tutorial_action(
            name, lambda: self.device.click(*point, control_name=name), interval,
        )

    def _tutorial_click_rule(self, name, rule, interval=1.2):
        self._tutorial_click(name, center(rule), interval)

    def _tutorial_manual(self):
        return self.appear(A.I_TUTORIAL_MANUAL)

    def _tutorial_auto(self):
        return self.appear(A.I_TUTORIAL_AUTO)

    def _forced_battle_scene(self):
        return self._any_visible(
            A.I_TUTORIAL_FIRST_SCENE, A.I_TUTORIAL_FOREST_SCENE, A.I_TUTORIAL_DOG_SCENE,
        )

    def _battle_screenshot_interval(self):
        if not self._require_ubume and self._tutorial_manual() and self._forced_battle_scene():
            return 0.2
        return super()._battle_screenshot_interval()

    def _handle_manual_tutorial(self):
        if self._require_ubume or not self._tutorial_manual() or not self._forced_battle_scene():
            return False
        if self.appear(A.I_BEGINNER_GUIDE_CHARACTER):
            return True

        for prompt, description in (
            (A.I_TUTORIAL_FIRE_INTRO, '继续鬼火说明'),
            (A.I_TUTORIAL_FIRE_REFILL, '继续鬼火补充说明'),
            (A.I_TUTORIAL_FIRE_COST, '继续鬼火消耗说明'),
        ):
            if self.appear(prompt):
                self._tutorial_click_rule(description, prompt)
                return True
        if self.appear(A.I_TUTORIAL_ROTATE):
            # 录屏中此提示消失前后场景角度一致，按原镜头继续战斗。
            return True
        if self.appear(A.I_TUTORIAL_BASIC_PROMPT):
            self._tutorial_click('基础术式', (1026, 665))
            return True
        if self.appear(A.I_TUTORIAL_TARGET_PROMPT):
            if self.appear(A.I_TUTORIAL_ENEMY_TARGET):
                self._tutorial_click_rule('基础术式目标', A.I_TUTORIAL_ENEMY_TARGET)
            return True
        if self.appear(A.I_TUTORIAL_FIRST_SCENE):
            for target in (A.I_TUTORIAL_SELF_TARGET, A.I_TUTORIAL_SELF_TARGET_ALT):
                if self.appear(target):
                    # 以晴明身上的蓝色目标为落点，跳过本帧的敌方目标分支。
                    self._tutorial_click_rule('言灵守目标（晴明）', target)
                    return True
        if self._any_visible(A.I_TUTORIAL_GUARD_GUIDE, A.I_TUTORIAL_GUARD_GUIDE_ALT,
                             A.I_TUTORIAL_GUARD_ICON):
            self._tutorial_click('言灵守', (1128, 665))
            return True
        if self._any_visible(A.I_TUTORIAL_SNOW_GUIDE, A.I_TUTORIAL_SNOW_GUIDE_ALT):
            self._tutorial_click('雪女暴风雪', (1125, 665))
            return True
        if self.appear(A.I_TUTORIAL_DOG_SCENE) and not self.appear(A.I_TUTORIAL_FIRST_SCENE):
            skill = A.I_TUTORIAL_DOG_SKILL
            if self.appear(skill):
                # 归一化匹配也会识别到鬼火不足时灰暗的技能图标。
                x, y = center(skill)
                icon = self.device.image[y - 18:y + 18, x - 18:x + 18]
                if icon.mean() >= 80:
                    self._tutorial_click_rule('犬神第三技能', skill)
                    return True
            if (self.appear(A.I_TUTORIAL_BIND_BASIC_SELECTED)
                    and self.appear(A.I_TUTORIAL_BIND_AVAILABLE)):
                self._tutorial_click('言灵缚', (1125, 665))
                return True
            for target in (A.I_TUTORIAL_TARGET_RING_DOG_LIVE, A.I_TUTORIAL_TARGET_RING_DOG_ALT_LIVE):
                if self.appear(target):
                    self._tutorial_click_rule('手操选择敌方目标', target)
                    return True
        # 默认攻击已选中时，游戏在可选目标身上显示橙色圆环。
        for target in (A.I_TUTORIAL_ENEMY_TARGET_FROZEN, A.I_TUTORIAL_ENEMY_TARGET_DOG,
                       A.I_TUTORIAL_TARGET_RING_FROZEN, A.I_TUTORIAL_TARGET_RING_BOSS,
                       A.I_TUTORIAL_ENEMY_TARGET_DOG_ALT, A.I_TUTORIAL_ENEMY_TARGET_LAST,
                       A.I_TUTORIAL_ENEMY_TARGET_LAST_ALT, A.I_TUTORIAL_ENEMY_TARGET_ALT,
                       A.I_TUTORIAL_ENEMY_TARGET, A.I_TUTORIAL_ENEMY_TARGET_FIRST_ALT,
                       A.I_TUTORIAL_TARGET_RING):
            if self.appear(target):
                self._tutorial_click_rule('手操选择敌方目标', target)
                return True
        if self.appear(A.I_TUTORIAL_FOREST_SCENE) and self.appear(A.I_TUTORIAL_TARGET_RING_FOREST_LIVE):
            self._tutorial_click_rule('手操选择敌方目标', A.I_TUTORIAL_TARGET_RING_FOREST_LIVE)
        return True

    def _inspection_recover_auto_mode(self, context):
        if not self._require_ubume and self._forced_battle_scene():
            return
        if self._tutorial_manual():
            # 通用 ui_click 会等待自动标志，未解锁时会堵住战斗循环。
            self._tutorial_click_rule('切换自动战斗', A.I_TUTORIAL_MANUAL)
            return
        return super()._inspection_recover_auto_mode(context)

    def _handle_tutorial_auto_speed(self, context):
        if self._tutorial_manual() and self.appear(A.I_TUTORIAL_AUTO_UNLOCK):
            self._tutorial_click_rule('解锁后切换自动战斗', A.I_TUTORIAL_MANUAL)
            return True
        if not self._tutorial_auto() or getattr(self, '_double_speed_context', None) is context:
            return False
        if self.appear(A.I_TUTORIAL_SPEED_2):
            self._double_speed_context = context
            logger.info('15级起号：确认自动战斗已开启二倍速')
        elif self.appear(A.I_TUTORIAL_SPEED_1):
            self._tutorial_click_rule('切换自动战斗二倍速', A.I_TUTORIAL_SPEED_1)
        return False

    def _handle_in_battle(self, context, config):
        if self._require_ubume and self._ubume_on_battle_roster():
            if getattr(self, '_ubume_battle_context', None) is not context:
                self._ubume_battle_context = context
                self._ubume_verified = True
                logger.info('15级起号：开战阵容确认待宵姑获鸟出战')
        if self._handle_tutorial_auto_speed(context):
            return BattleAction.CONTINUE
        if self._handle_manual_tutorial():
            return BattleAction.CONTINUE
        return super()._handle_in_battle(context, config)

    def _lineup_ready(self):
        return self._any_visible(A.I_LINEUP_READY, A.I_LINEUP_READY_ALT, self.I_PREPARE_HIGHLIGHT)

    def _lineup_list(self):
        return self.appear(A.I_LINEUP_LIST) or (
            self._any_visible(A.I_LINEUP_UBUME_CARD, A.I_LINEUP_UBUME_ACTIVE_CARD)
            and self._lineup_ready()
        )

    def _lineup_visible(self):
        return self._lineup_ready() and (
            self._any_visible(A.I_LINEUP_ENTRY_GUIDE, A.I_LINEUP_ENTRY)
            or self._lineup_list() or self._ubume_on_field()
        )

    def _ubume_on_field(self):
        return self._any_visible(A.I_LINEUP_UBUME_ACTIVE, A.I_LINEUP_UBUME_MODEL_ALT,
                                 A.I_LINEUP_UBUME_HAT, A.I_LINEUP_UBUME_EXP_FIELD)

    def _ubume_on_battle_roster(self):
        return self._any_visible(A.I_LINEUP_UBUME_BATTLE_PORTRAIT,
                                 A.I_LINEUP_UBUME_BATTLE_PORTRAIT_ALT,
                                 A.I_LINEUP_UBUME_BATTLE_PORTRAIT_EXP)

    def _drag_ubume(self, source, target):
        if self.device.config.script.device.control_method == 'window_message':
            # Windows后台拖动已有完整的按下、移动、释放事件。
            self.device.swipe(source, target, duration=0.6, control_name='tutorial_ubume_lineup')
        else:
            self.device.press_and_drag(source, target, hold_duration=0.15, swipe_duration=0.6,
                                       name='tutorial_ubume_lineup')

    def _handle_ubume_prepare(self):
        """对每个副本的准备画面独立确认出战阵容。"""
        if self._ubume_on_field() or self.appear(A.I_LINEUP_UBUME_ACTIVE_CARD):
            if getattr(self, '_ubume_seen', False):
                if self._lineup_ready():
                    if self.appear(self.I_PREPARE_HIGHLIGHT):
                        self._tutorial_click_rule('确认待宵姑获鸟上阵后准备', self.I_PREPARE_HIGHLIGHT)
                    else:
                        self._tutorial_click('确认待宵姑获鸟上阵后准备', (1177, 590))
                return
            self._ubume_seen = True
            return
        self._ubume_seen = False
        if self._lineup_list():
            if self.appear(A.I_LINEUP_UBUME_CARD):
                for model in (A.I_LINEUP_BONE_MODEL, A.I_LINEUP_BONE_MODEL_RIGHT):
                    if self.appear(model):
                        source = center(A.I_LINEUP_UBUME_CARD)
                        target = center(model)
                        self._tutorial_action('待宵姑获鸟替换场上骨女',
                                              lambda: self._drag_ubume(source, target), interval=3)
                        break
            return
        if self._any_visible(A.I_LINEUP_ENTRY_GUIDE, A.I_LINEUP_ENTRY):
            # 素材中点击场上的骨女区域进入配置视图。
            self._tutorial_click('进入出战式神配置', (471, 388))

    def _handle_prepare(self, context, config):
        if not self._require_ubume:
            if (self._lineup_visible()
                    and self._any_visible(A.I_LINEUP_READY, A.I_LINEUP_READY_ALT)
                    and not self.appear(self.I_PREPARE_HIGHLIGHT)):
                self._tutorial_click('新手战斗准备', (1177, 590))
                return BattleAction.CONTINUE
            return super()._handle_prepare(context, config)
        if getattr(self, '_ubume_context', None) is not context:
            self._ubume_context = context
            self._ubume_deadline = time.monotonic() + 35
            self._ubume_seen = False
        for confirmation in (self.I_DISABLE_7DAYS_DIFF_SOUL, self.I_CONFIRM_CLOSE_DIFF_SOUL):
            if self.appear(confirmation):
                self._tutorial_click_rule('关闭准备页御魂提示', confirmation)
                return BattleAction.CONTINUE
        if time.monotonic() >= self._ubume_deadline:
            raise LineupUnverified('准备页未能确认待宵姑获鸟实际出战')
        self._handle_ubume_prepare()
        return BattleAction.CONTINUE


class BeginnerSummonMixin(BeginnerTutorialMixin):
    _summon_started = False

    def _summon_guide_visible(self):
        return self._any_visible(
            A.I_SUMMON_ENTRY_GUIDE, A.I_SUMMON_ENTRY_GUIDE_ALT,
            A.I_SUMMON_BLUE_GUIDE, A.I_SUMMON_JADE_GUIDE,
            A.I_SUMMON_NORMAL_GUIDE, A.I_SUMMON_NORMAL_GUIDE_ALT,
            A.I_SUMMON_EXIT_GUIDE, A.I_SUMMON_EXIT_GUIDE_ALT,
            A.I_SUMMON_STORY_GUIDE, A.I_SUMMON_STORY_GUIDE_ALT,
        )

    def _summon_drawing(self):
        if not self.appear(A.I_SUMMON_DRAW_BRACKET):
            return False
        if self._any_visible(A.I_SUMMON_DRAW_GLOVE, A.I_SUMMON_DRAW_GLOVE_ALT,
                             A.I_SUMMON_DRAW_GUIDE, A.I_SUMMON_DRAW_GUIDE_ALT):
            return True
        # 一次划线未生效时手势可能已消失，符纸与初始资源数量仍在。
        return (self.appear(A.I_SUMMON_DRAW_NORMAL_TICKET_ONE)
                and self.appear(A.I_SUMMON_DRAW_JADE_ONE_HUNDRED)
                and self._any_visible(A.I_SUMMON_DRAW_BLUE_TICKET_ONE, A.I_SUMMON_DRAW_BLUE_TICKET_ZERO))

    def _summon_result(self):
        if self.appear(A.I_SUMMON_RESULT_CONFIRM) and (
                (self.appear(A.I_SUMMON_RESULT_BONE) and self.appear(A.I_SUMMON_RESULT_BLUE_SPENT))
                or (self.appear(A.I_SUMMON_RESULT_SNOW) and self.appear(A.I_SUMMON_RESULT_JADE_SPENT))):
            return A.I_SUMMON_RESULT_CONFIRM
        if (self.appear(A.I_SUMMON_RESULT_NORMAL_CONFIRM)
                and self.appear(A.I_SUMMON_RESULT_NORMAL)):
            return A.I_SUMMON_RESULT_NORMAL_CONFIRM
        return None

    def _post_summon_story(self):
        return self.appear(self.I_STORY_BACK) and self.appear(self.I_STORY_CHAT_1)

    def _summon_pending(self):
        return (self._summon_started or self._summon_guide_visible()
                or self._summon_drawing() or self._summon_result() is not None)

    def _summon_step(self, name):
        if getattr(self, '_summon_stage', None) != name:
            self._summon_stage = name
            self._summon_deadline = time.monotonic() + 45
        if time.monotonic() >= self._summon_deadline:
            raise LevelingBattleFailed(f'首次召唤步骤未通过：{name}')

    def _handle_first_summon(self):
        if self._any_visible(A.I_SUMMON_STORY_GUIDE, A.I_SUMMON_STORY_GUIDE_ALT):
            self._summon_started = False
            self._tutorial_click('召唤后继续森林调查', (386, 359))
            return True
        if self._summon_started and self._post_summon_story():
            self._summon_started = False
            return False
        for rules, point, description in (
            ((A.I_SUMMON_ENTRY_GUIDE, A.I_SUMMON_ENTRY_GUIDE_ALT), (999, 239), '进入强制召唤'),
            ((A.I_SUMMON_BLUE_GUIDE,), (625, 630), '引导神秘召唤'),
            ((A.I_SUMMON_JADE_GUIDE,), (800, 630), '引导勾玉召唤'),
            ((A.I_SUMMON_NORMAL_GUIDE, A.I_SUMMON_NORMAL_GUIDE_ALT), (469, 630), '引导普通召唤'),
            ((A.I_SUMMON_EXIT_GUIDE, A.I_SUMMON_EXIT_GUIDE_ALT), (50, 29), '退出首次召唤'),
        ):
            if self._any_visible(*rules):
                self._summon_started = True
                self._summon_step(description)
                self._tutorial_click(description, point)
                return True
        if self._summon_drawing():
            self._summon_started = True
            self._summon_step('引导画符')
            # 录屏可用一笔完成召唤。拉长笔画，并确保触点保持按下。
            self._tutorial_action('引导画符', lambda: self.device.press_and_drag(
                (631, 218), (654, 475), hold_duration=0.08, swipe_duration=0.55,
                name='tutorial_draw',
            ), interval=4)
            return True
        result = self._summon_result()
        if result is not None:
            self._summon_started = True
            self._summon_step('确认首次召唤结果')
            self._tutorial_click_rule('确认首次召唤结果', result)
            return True
        if (getattr(self, '_summon_stage', None) == '退出首次召唤'
                and self._on_courtyard_main() and self.appear(self.I_MAIN_GOTO_EXPLORATION)):
            self._summon_started = False
        if self._summon_started:
            if time.monotonic() >= self._summon_deadline:
                raise LevelingBattleFailed('首次召唤未识别下一步引导，暂停等待重试')
            return True
        return False
