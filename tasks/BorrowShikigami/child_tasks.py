from module.base.timer import Timer
from module.logger import logger
from tasks.AutoStory.assets import AutoStoryAssets
from tasks.AutoStory.script_task import handle_startup_popup
from tasks.BorrowShikigami.assets import BorrowShikigamiAssets
from tasks.BorrowShikigami.tutorial import BeginnerTutorialMixin, LevelingBattleFailed, LineupUnverified
from tasks.ExperienceYoukai.script_task import ScriptTask as ExperienceYoukaiTask
from tasks.GameUi.page import all_of, any_of, page_battle, page_battle_prepare, page_main, page_team
from tasks.Restart.assets import RestartAssets


def register_beginner_battle(task):
    """为起号任务的页面副本补充新手手动、自动和准备页识别。"""
    page = task.navigator.resolve_page(page_battle)
    page.recognizer = any_of(page.recognizer, task._tutorial_manual, task._tutorial_auto,
                             task.O_BATTLE_AUTO, task.O_BATTLE_HAND)
    prepare = task.navigator.resolve_page(page_battle_prepare)
    prepare.recognizer = any_of(prepare.recognizer, task._lineup_visible)


def register_leveling_courtyard(task):
    page = task.navigator.resolve_page(page_main)
    page.recognizer = any_of(page.recognizer, all_of(
        task.I_MAIN_GOTO_TEAM, task.I_MAIN_GOTO_COLLECTION, task.I_MAIN_GOTO_ONMYODO,
    ))


def handle_leveling_popup(task) -> bool:
    """处理起号途中的手机提示、小白引导和功能解锁弹窗。"""
    if task.appear(BorrowShikigamiAssets.I_BEGINNER_WELCOME):
        task.appear_then_click(
            BorrowShikigamiAssets.I_BEGINNER_WELCOME,
            action=BorrowShikigamiAssets.C_BEGINNER_WELCOME_CLOSE, interval=1,
        )
        return True
    for target in (
        RestartAssets.I_LOGIN_LOGIN_CANCEL_BIND_PHONE,
        RestartAssets.I_LOGIN_LOGIN_GOTO_BIND_PHONE,
    ):
        if task.appear(target):
            task.appear_then_click(target, interval=1)
            return True
    if task.appear(BorrowShikigamiAssets.I_BEGINNER_GUIDE_CHARACTER):
        # 新手提示可能叠在剧情对话上，先用可见的跳过按钮结束对话。
        if task.appear(AutoStoryAssets.I_STORY_CHAT_SKIP):
            task.appear_then_click(AutoStoryAssets.I_STORY_CHAT_SKIP, interval=0.8)
            return True
        for target in (BorrowShikigamiAssets.I_BEGINNER_GUIDE_CONTINUE,
                       BorrowShikigamiAssets.I_SUMMON_CONTINUE):
            if task.appear(target):
                task.appear_then_click(target, interval=1)
                return True
    return handle_startup_popup(task)


class LevelingBattleMixin(BeginnerTutorialMixin):
    def __init__(self, config, device):
        super().__init__(config, device)
        register_beginner_battle(self)
        register_leveling_courtyard(self)
        self.successful_battles = 0

    def screenshot(self):
        while True:
            image = super().screenshot()
            if not handle_leveling_popup(self):
                return image

    def run_general_battle(self, *args, **kwargs):
        self._ubume_verified = False
        won = super().run_general_battle(*args, **kwargs)
        if not won:
            raise LevelingBattleFailed('战斗未获胜，本轮暂停等待重试')
        if self._require_ubume and not self._ubume_verified:
            raise LineupUnverified('本场战斗未确认待宵姑获鸟出战')
        self.successful_battles += 1
        return won

    def is_in_battle(self, is_screenshot=True):
        if is_screenshot:
            self.screenshot()
        return (self._tutorial_manual() or self._tutorial_auto() or self._lineup_visible()
                or self.appear(self.O_BATTLE_AUTO)
                or super().is_in_battle(False))


class LevelingExperienceTask(LevelingBattleMixin, ExperienceYoukaiTask):
    _require_ubume = True

    def _infer_task_category(self) -> str:
        return 'experience_youkai'

    def before_run(self):
        super().before_run()
        team_page = self.navigator.resolve_page(page_team)
        team_page.recognizer = any_of(team_page.recognizer, self._team_entry_battle)

    def _team_entry_battle(self) -> bool:
        return getattr(self, '_entering_team', False) and self.is_in_battle(False)

    def goto_page(self, destination, *args, **kwargs):
        if destination != page_team:
            return super().goto_page(destination, *args, **kwargs)
        self._entering_team = True
        try:
            return super().goto_page(destination, *args, **kwargs)
        finally:
            self._entering_team = False

    def create_room(self, create_room_rule=None) -> bool:
        create_room_rule = self.I_CREATE_ROOM if create_room_rule is None else create_room_rule
        clicks = 0
        timeout = Timer(15).start()
        while not timeout.reached():
            self.screenshot()
            if (self.is_in_battle(False)
                    or self.appear(self.I_CREATE_ENSURE)
                    or self.appear(self.I_CREATE_ENSURE_2)):
                self._first_team_create_pending = False
                return True
            if clicks >= 4:
                break
            if self.appear_then_click(create_room_rule, interval=2):
                clicks += 1
        logger.warning('15级起号：经验妖怪建房后未确认建房弹窗或战斗页面')
        return False

    def enter_experience_battle(self) -> bool:
        self.screenshot()
        if self.is_in_battle(False):
            return True
        self.goto_page(page_team)
        if self.is_in_battle(False):
            return True
        if not self.check_zones('经验妖怪') or not self.create_room():
            return False
        if not self.is_in_battle(False):
            self.ensure_public()
            if not self.is_in_battle(False):
                self.create_ensure()
        wait_timer = Timer(50).start()
        while True:
            self.screenshot()
            if self.is_in_battle(False):
                return True
            if self.is_in_room(False):
                if wait_timer.reached() or not self.appear(self.I_ADD_5_1):
                    return self.click_fire() is not False
            elif wait_timer.reached():
                logger.warning('15级起号：等待经验妖怪队伍或战斗页面超时')
                return False

    def run(self):
        self.before_run()
        for _ in range(2):
            if not self.enter_experience_battle():
                break
            logger.info('15级起号：接管经验妖怪准备和战斗流程')
            self.run_general_battle()
        self.experience_exit(self.config.experience_youkai.experience_youkai)
