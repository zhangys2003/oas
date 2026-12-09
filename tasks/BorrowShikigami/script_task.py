from functools import partial
from types import SimpleNamespace

from module.base.timer import Timer
from module.exception import TaskEnd
from module.logger import logger
from tasks.AutoStory.script_task import ScriptTask as AutoStoryTask
from tasks.BorrowShikigami.assets import BorrowShikigamiAssets
from tasks.BorrowShikigami.child_tasks import (
    LevelingBattleMixin, LevelingExperienceTask, handle_leveling_popup, register_beginner_battle,
    register_leveling_courtyard,
)
from tasks.BorrowShikigami.tutorial import BeginnerSummonMixin, LevelingBattleFailed, LineupUnverified
from tasks.Component.config_base import Time
from tasks.Component.GeneralBattle.general_battle import BattleAction
from tasks.Component.GeneralBattle.config_general_battle import GeneralBattleConfig
from tasks.CustomTask.script_task import EntryConfig
import tasks.Exploration.page as exploration_pages
from tasks.Exploration.config import ExplorationLevel
from tasks.ExplorationFight.config import ExplorationFight, ExplorationFightConfig, ExplorationDifficulty
from tasks.ExplorationFight.script_task import ScriptTask as ExplorationFightTask
from tasks.ExperienceYoukai.config import ExperienceYoukai
from tasks.GameUi.page import all_of, any_of, page_battle, page_battle_prepare, page_battle_result, page_main


def register_beginner_exploration(task):
    page = task.navigator.resolve_page(exploration_pages.page_exp_main)
    page.recognizer = any_of(page.recognizer, all_of(
        BorrowShikigamiAssets.I_BEGINNER_EXP_FIXED_TEAM,
        BorrowShikigamiAssets.I_BEGINNER_EXP_COST,
    ))


class FirstChapterTask(LevelingBattleMixin, ExplorationFightTask):
    def __init__(self, config, device, target_level: int | None = None):
        self.target_level = target_level
        self._require_ubume = target_level is not None and target_level > 7
        self._result_level_candidate = None
        self._target_level_reached = False
        super().__init__(config, device)
        register_beginner_exploration(self)

    def ensure_exploration_team_locked(self) -> bool:
        if self._require_ubume:
            # 每次进准备页都确认待宵姑获鸟，已有锁定时先解除。
            if self.appear(self.I_EXP_LOCK):
                self.appear_then_click(self.I_EXP_LOCK, interval=1)
                return True
            return False
        return super().ensure_exploration_team_locked()

    def _handle_result(self, context, config):
        if self.target_level is not None and not self._target_level_reached:
            text = BorrowShikigamiAssets.O_ACCOUNT_RESULT_LEVEL.ocr(self.device.image).strip()
            level = int(text) if text.isascii() and text.isdigit() and len(text) <= 2 else None
            if level is not None and self.target_level <= level <= 60:
                if level != self._result_level_candidate:
                    self._result_level_candidate = level
                    return BattleAction.CONTINUE
                self._target_level_reached = True
                logger.info(f'15级起号：结算页确认阴阳师等级 {level}，完成本阶段探索刷级')
            else:
                self._result_level_candidate = None
        return super()._handle_result(context, config)

    def run_general_battle(self, *args, **kwargs):
        self._result_level_candidate = None
        won = super().run_general_battle(*args, **kwargs)
        if self._target_level_reached:
            self.need_exit = True
            self.goto_page(exploration_pages.page_exploration, skip_first_screenshot=False)
            self.set_next_run('ExplorationFight', finish=True, success=True)
            raise TaskEnd
        return won


class ScriptTask(BeginnerSummonMixin, AutoStoryTask, BorrowShikigamiAssets):
    def __init__(self, config, device):
        super().__init__(config, device)
        register_beginner_battle(self)
        register_beginner_exploration(self)
        register_leveling_courtyard(self)

    def screenshot(self):
        while True:
            result = super().screenshot()
            if not handle_leveling_popup(self):
                return result

    def _infer_task_category(self) -> str:
        return exploration_pages.page_exp_main.category

    def run(self) -> bool:
        try:
            success = self.run_leveling()
        except LevelingBattleFailed as error:
            logger.warning(f'15级起号：{error}')
            success = False
        self.set_next_run('BorrowShikigami', finish=True, success=success)
        if success:
            logger.info('15级起号完成：已确认阴阳师等级达到15级')
            raise TaskEnd
        logger.warning('15级起号尚未完成，等待重试')
        return False

    def run_leveling(self) -> bool:
        self.screenshot()
        level = self.read_account_level() if self._on_courtyard_main() else None
        if level is not None and level >= 15:
            return True
        if self.appear(self.I_BORROW_PAGE):
            if not self.borrow_ubume():
                return False
            return self.finish_leveling()
        if self._lineup_visible():
            self._inspect_resumed_lineup()
            self._require_ubume = (
                self._ubume_on_field()
                or self._any_visible(self.I_LINEUP_UBUME_CARD, self.I_LINEUP_UBUME_ACTIVE_CARD)
            )
            self._ubume_verified = False
            try:
                if not self.run_general_battle():
                    return False
                if self._require_ubume and not self._ubume_verified:
                    raise LineupUnverified('重跑的战斗未确认待宵姑获鸟出战')
            finally:
                self._require_ubume = False
            self.goto_page(page_main, skip_first_screenshot=False)
            level = self.read_account_level()
        elif ((self._tutorial_auto() or self.appear(self.O_BATTLE_AUTO))
              and not self._forced_battle_scene()):
            # 重跑时已经处于自动探索战斗，完成本场后重新从庭院确认等级。
            if not self.run_general_battle():
                return False
        if ((level is None or level < 7)
                and not self.appear(self.I_BEGINNER_EVENT_PAGE)
                and (self._story_entry_visible()
                     or self.appear(self.I_SUMMON_DRAW_BRACKET)
                     or (level is not None and not self._courtyard_exploration_available()))):
            logger.info('15级起号：推进新号剧情')
            if not self.run_story(entry_timeout=2) and not self._courtyard_exploration_available():
                return False
        if not self.ensure_level_seven():
            return False
        logger.info('15级起号：进入新手特权借用待宵姑获鸟')
        if not self.borrow_ubume():
            return False
        return self.finish_leveling()

    def _inspect_resumed_lineup(self):
        # 从准备页重跑时先看候选栏，避免把7级前的普通探索误判为已借用。
        timeout = Timer(12).start()
        while not timeout.reached():
            if self._lineup_list() or self._ubume_on_field():
                return
            if self._lineup_visible():
                self._handle_ubume_prepare()
            self.screenshot()
        raise LineupUnverified('重跑时无法打开出战式神配置')

    def _story_entry_visible(self):
        return (self._summon_pending() or self._tutorial_manual()
                or self.detect_page_in(page_battle_prepare, page_battle_result,
                                       include_global=False) is not None
                or self.appear(self.I_STORY_VIDEO_SKIP)
                or super()._story_entry_visible())

    def _check_story_finished(self):
        if self._summon_pending() or not self._courtyard_exploration_available():
            self._story_courtyard_frames = 0
            return
        return super()._check_story_finished()

    def _on_courtyard_main(self):
        return (not self.appear(self.I_CHECK_MAIN_SET)
                and self.match_page_once(self.navigator.resolve_page(page_main)))

    def _courtyard_exploration_available(self):
        return (self._on_courtyard_main() and self.appear(self.I_MAIN_GOTO_EXPLORATION)
                and not self.appear(self.I_STORY_BACK))

    def _handle_story_frame(self):
        if self._handle_first_summon():
            self._reset_story_entry()
            self._reset_story_idle()
            return
        if self.appear(self.I_SUMMON_DRAW_BRACKET):
            # 纸符转动时引导和资源数量可能短暂识别不到，继续等下一帧。
            return
        if self.appear(self.I_SUMMON_LOBBY_TITLE):
            # 普通召唤页留给原有导航，禁用剧情的未知页点击。
            self.goto_page(page_main, skip_first_screenshot=False)
            return
        if self._post_summon_story():
            self.device.click_record_clear()
            self._tutorial_click_rule('继续新手对话', self.I_STORY_CHAT_1)
            self._reset_story_idle()
            return
        if self.detect_page_in(page_battle, page_battle_result, include_global=False) is not None:
            self._run_story_battle()
            return
        return super()._handle_story_frame()

    def _run_story_battle(self):
        self._reset_story_entry()
        if not self.run_general_battle(
            config=GeneralBattleConfig(), battle_key='autostory',
            exit_matcher=self.I_STORY_BACK,
        ):
            raise LevelingBattleFailed('剧情战斗未获胜，本轮暂停等待重试')
        self._reset_story_idle()

    def read_account_level(self):
        previous = None
        for _ in range(3):
            self.screenshot()
            if self.appear(self.I_ACCOUNT_LEVEL_SEVEN):
                level = 7
            else:
                text = self.O_ACCOUNT_LEVEL.ocr(self.device.image).strip()
                level = int(text) if text.isascii() and text.isdigit() and len(text) <= 2 else None
            if level is not None and 1 <= level <= 60:
                if level == previous:
                    logger.info(f'15级起号：确认阴阳师等级 {level}')
                    return level
                previous = level
            else:
                previous = None
        logger.warning('无法连续确认阴阳师等级，本轮暂停起号流程')
        return None

    def ensure_level_seven(self) -> bool:
        return self.ensure_account_level(7)

    def ensure_account_level(self, target_level: int) -> bool:
        self.screenshot()
        return_timeout = Timer(10).start()
        while self.appear(self.I_BEGINNER_EVENT_PAGE):
            if return_timeout.reached():
                logger.warning('无法从新手活动返回庭院确认等级，本轮暂停起号流程')
                return False
            self.click(self.C_BORROW_BACK, interval=1)
            self.screenshot()
        self.goto_page(page_main, skip_first_screenshot=False)
        level = self.read_account_level()
        if level is None:
            return False
        if level < 7 and not self._courtyard_exploration_available():
            # 新手庭院可提前读出等级，探索入口需要完成当前引导才可用。
            if not self.run_story(entry_timeout=2):
                logger.warning('新手剧情未结束，庭院探索入口尚不可用')
                return False
            level = self.read_account_level()
            if level is None:
                return False
        settings = ExplorationFight(exploration_fight_config=ExplorationFightConfig(
            difficulty=ExplorationDifficulty.SIMPLE,
            start_chapter=ExplorationLevel.EXPLORATION_1,
            end_chapter=ExplorationLevel.EXPLORATION_1,
        ))
        limit = settings.exploration_fight_config.limit_time
        timeout = Timer(limit.hour * 3600 + limit.minute * 60 + limit.second).start()
        while level < target_level and not timeout.reached():
            remaining = max(1, int(timeout.limit - timeout.current()))
            settings.exploration_fight_config.limit_time = Time(
                hour=remaining // 3600, minute=remaining // 60 % 60, second=remaining % 60,
            )
            logger.info(f'15级起号：当前 {level} 级，挑战普通第一章探索，目标 {target_level} 级')
            runner_type = partial(FirstChapterTask, target_level=target_level)
            if not self.run_child_task('ExplorationFight', settings, runner_type):
                logger.warning('第一章探索未完成，本轮暂停起号流程')
                return False
            self.goto_page(page_main, skip_first_screenshot=False)
            level = self.read_account_level()
            if level is None:
                return False
        if level < target_level:
            logger.warning(f'探索达到运行时间上限，尚未确认 {target_level} 级，本轮暂停起号流程')
            return False
        return True

    def run_child_task(self, task_type, settings, runner_type, required_wins=1) -> bool:
        config = EntryConfig(self.config, SimpleNamespace(type=task_type), settings)
        runner = runner_type(config, self.device)
        try:
            runner.run()
        except TaskEnd:
            pass
        except LineupUnverified:
            raise
        except LevelingBattleFailed as error:
            logger.warning(f'15级起号：{error}')
            return False
        completed = config.success is True and runner.successful_battles >= required_wins
        if not completed:
            logger.warning(f'15级起号：{task_type} 本轮确认获胜 {runner.successful_battles}/{required_wins} 场')
        return completed

    def finish_leveling(self) -> bool:
        self.goto_page(page_main, skip_first_screenshot=False)
        level = self.read_account_level()
        if level is None:
            return False
        if level >= 15:
            return True
        if not self.ensure_account_level(10):
            return False
        logger.info('15级起号：执行现有经验妖怪任务')
        if not self.run_child_task('ExperienceYoukai', ExperienceYoukai(), LevelingExperienceTask, required_wins=2):
            logger.warning('经验妖怪未完成两场挑战，将通过普通探索补足等级')
        return self.ensure_account_level(15)

    def borrow_ubume(self) -> bool:
        self.screenshot()
        if not (self.appear(self.I_BORROW_PAGE)
                or self.appear(self.I_BEGINNER_EVENT_PAGE)
                or self._any_visible(self.I_BEGINNER_ENTRANCE, self.I_BEGINNER_ENTRANCE_ALT)):
            self.goto_page(page_main, skip_first_screenshot=False)

        timeout = Timer(60).start()
        borrowed = False
        confirmed_frames = 0
        while not timeout.reached():
            self.screenshot()
            if self.appear(self.I_BORROW_PAGE):
                if borrowed:
                    self.click(self.C_BORROW_BACK, interval=1)
                    continue
                if self.appear(self.I_UBUME_BORROWED) or self.appear(self.I_UBUME_USING):
                    confirmed_frames += 1
                    if confirmed_frames >= 2:
                        logger.info('确认已借用待宵姑获鸟，返回庭院')
                        borrowed = True
                    continue
                confirmed_frames = 0
                self.appear_then_click(self.I_UBUME_CARD, interval=3)
                continue

            confirmed_frames = 0
            if self.appear(self.I_BEGINNER_EVENT_PAGE):
                if borrowed:
                    self.click(self.C_BORROW_BACK, interval=1)
                elif self.appear(self.I_BEGINNER_BORROW_ENTRY):
                    self.appear_then_click(self.I_BEGINNER_BORROW_ENTRY, interval=2)
                else:
                    self.appear_then_click(self.I_BEGINNER_PRIVILEGE, interval=2)
                continue
            if self._on_courtyard_main():
                if borrowed:
                    return True
                if not self.appear_then_click(self.I_BEGINNER_ENTRANCE, interval=2):
                    self.appear_then_click(self.I_BEGINNER_ENTRANCE_ALT, interval=2)

        logger.warning('借用待宵姑获鸟超时，请检查新手特权入口、借用名额和当前页面')
        return False
