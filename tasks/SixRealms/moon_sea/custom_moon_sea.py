from functools import cached_property
from time import monotonic
from typing import NamedTuple

from module.atom.image import RuleImage
from module.base.timer import Timer
from module.logger import logger
from tasks.SixRealms.moon_sea import page as pages
from tasks.SixRealms.moon_sea.moon_sea import MoonSea


class SkillTarget(NamedTuple):
    name: str
    level: int
    battle: RuleImage
    store: RuleImage
    imitate: RuleImage


class CustomMoonSea(MoonSea):
    """月之海椒图的自定义路线。"""

    use_double_reward = False

    @property
    def island_priority(self):
        return [self.I_MS_LAND_CHAOS, self.I_MS_LAND_FIRE, self.I_MS_LAND_MYSTERY,
                self.I_MS_LAND_STAR, self.I_MS_LAND_SHOP]

    @property
    def star_enemy(self):
        return self.C_STAR_BOSS

    @cached_property
    def skill_targets(self):
        return (
            SkillTarget('柔风', 5, self.I_SKILL101, self.I_STORE_SKILL_101, self.I_MISTERY_IMITATE_SKILL_101),
            SkillTarget('洞察之力', 1, self.I_SKILL105, self.I_STORE_INSIGHT, self.I_IMITATE_INSIGHT),
            SkillTarget('六道·暴虐', 4, self.I_SKILL_RAMPAGE, self.I_STORE_RAMPAGE, self.I_IMITATE_RAMPAGE),
            SkillTarget('妖力化身', 2, self.I_SKILL_AVATAR, self.I_STORE_AVATAR, self.I_IMITATE_AVATAR),
        )

    def before_run(self):
        super().before_run()
        self.extra_skill_levels = {}
        self.pending_refresh = None
        self.reward_refresh_used = False
        self.reward_origin = None
        self.star_reward_round = 0

    def run_general_battle(self, *args, **kwargs):
        self.pending_refresh = None
        self.reward_refresh_used = False
        return super().run_general_battle(*args, **kwargs)

    def run_on_ms_chaos(self):
        self.reward_origin = 'chaos'
        try:
            return super().run_on_ms_chaos()
        finally:
            self.reward_origin = None

    def run_on_ms_star(self):
        self.reward_origin = 'star'
        self.star_reward_round = 0
        try:
            return super().run_on_ms_star()
        finally:
            self.reward_origin = None

    def _skill_level(self, skill: SkillTarget) -> int:
        if skill.battle == self.I_SKILL101:
            return self.cnt_skill101
        return self.extra_skill_levels.get(skill.name, 0)

    def _record_skill(self, skill: SkillTarget):
        level = self._skill_level(skill) + 1
        if skill.battle == self.I_SKILL101:
            self.cnt_skill101 = level
        else:
            self.extra_skill_levels[skill.name] = level
        logger.info(f'{skill.name} Lv.{level}')

    def _needed_skills(self):
        return [skill for skill in self.skill_targets if self._skill_level(skill) < skill.level]

    def needs_shop(self):
        return bool(self._needed_skills()) or self.coin_num >= 600

    def _finish_reward_round(self):
        if self.reward_origin == 'star':
            self.star_reward_round += 1
        self.pending_refresh = None
        self.reward_refresh_used = False

    def choose_battle_skill(self):
        self.coin_num = self.get_coin_num(self.O_COIN_NUM)
        # 星之子第一轮固定领取最右侧的生命值奖励，不刷新奖励卡。
        if self.reward_origin == 'star' and self.star_reward_round == 0:
            if self.appear_then_click(self.I_SELECT_3, interval=1):
                self._finish_reward_round()
                logger.info('First star-child reward: claim the life reward without refreshing')
            return

        if self.pending_refresh is not None:
            if monotonic() < self.pending_refresh:
                return
            self.pending_refresh = None
            self.reward_refresh_used = True

        candidates = self._needed_skills()
        if not candidates:
            candidates = self.skill_targets
        self.prepare_appear_cache([skill.battle for skill in candidates])
        buttons = (self.I_SELECT_0, self.I_SELECT_1, self.I_SELECT_2)
        for skill in candidates:
            if not self.appear(skill.battle):
                continue
            x, _ = skill.battle.front_center()
            button = min(buttons, key=lambda rule: abs(rule.front_center()[0] - x))
            if self.appear_then_click(button, interval=1):
                self.wait_until_disappear(self.I_SELECT_3, timeout=3)
                if not self.appear(self.I_SELECT_3):
                    self._record_skill(skill)
                self._finish_reward_round()
            return

        if not self.reward_refresh_used and self.coin_num > 500 and self.appear(self.I_SKILL_REFRESH):
            if self.appear_then_click(self.I_SKILL_REFRESH, interval=1):
                self.pending_refresh = monotonic() + 3
            return
        if self.appear_then_click(self.I_SELECT_3, interval=1):
            self._finish_reward_round()

    def run_on_ms_store(self):
        logger.hr('shop land')
        timeout = Timer(15).start()
        while not timeout.reached():
            candidates = self._needed_skills()
            if not candidates:
                candidates = self.skill_targets
            self.screenshot()
            self.coin_num = self.get_coin_num(self.O_COIN_NUM)
            if self.coin_num < 300:
                break
            self.prepare_appear_cache([skill.store for skill in candidates])
            skill = next((skill for skill in candidates if self.appear(skill.store)), None)
            if skill is None:
                if self.coin_num < 400 or not self.refresh_store(self.I_STORE_REFRESH, self.O_STORE_REFRESH_TIME):
                    break
                continue
            x, y = skill.store.front_center()
            self.device.click(x=x - 45, y=y, control_name=skill.store.name)
            if not self._confirm_purchase():
                break
            self._record_skill(skill)
        self.goto_page(pages.page_ms_main)

    def _confirm_purchase(self) -> bool:
        balance = self.coin_num
        timeout = Timer(3).start()
        while not timeout.reached():
            self.screenshot()
            if self.click_ui_confirm(interval=0.7):
                continue
            coins = self.get_coin_num(self.O_COIN_NUM)
            if coins == balance - 300:
                self.coin_num = coins
                return True
        return False

    def run_on_ms_mistery(self):
        logger.hr('mistery land')
        if self.appear(self.I_MISTERY_IMITATE):
            candidates = self._needed_skills()
            if not candidates:
                candidates = self.skill_targets
            self.prepare_appear_cache([skill.imitate for skill in candidates])
            for skill in candidates:
                if self.appear_then_click(skill.imitate):
                    if self._imitate_skill():
                        self._record_skill(skill)
                    break
        self.goto_page(pages.page_ms_main)

    def _imitate_skill(self) -> bool:
        timeout = Timer(8).start()
        while not timeout.reached():
            self.screenshot()
            if self.appear(self.I_MISTERY_IMITATE_SUCCESS):
                self.click(pages.random_click(), interval=1.5)
                return True
            if self.match_page_once(pages.page_ms_main):
                break
            if not self.click_ui_confirm(interval=1.5):
                self.appear_then_click(self.I_MISTERY_IMITATE, interval=2.5)
        return False
