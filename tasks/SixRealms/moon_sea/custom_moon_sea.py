from functools import cached_property
from time import monotonic
from typing import NamedTuple

import numpy as np

from module.atom.image import RuleImage
from module.base.timer import Timer
from module.exception import GameTooManyClickError
from module.logger import logger
from tasks.Component.GeneralBattle.general_battle import BattleAction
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
            SkillTarget('洞察之力', 2, self.I_SKILL105, self.I_STORE_INSIGHT, self.I_IMITATE_INSIGHT),
            SkillTarget('六道·暴虐', 4, self.I_SKILL_RAMPAGE, self.I_STORE_RAMPAGE, self.I_IMITATE_RAMPAGE),
            SkillTarget('妖力化身', 2, self.I_SKILL_AVATAR, self.I_STORE_AVATAR, self.I_IMITATE_AVATAR),
        )

    def before_run(self):
        super().before_run()
        self.extra_skill_levels = {}
        self.final_turn_shop_requested = False
        self.pending_refresh = None
        self.reward_refresh_used = False
        self.reward_origin = None
        self.star_reward_round = 0
        self.reward_action_pending = False
        self.reward_action_skill = None
        self.reward_action_until = 0
        self.reward_action_snapshot = None
        self.reward_action_changed_frames = 0
        self.reward_action_missing_since = None
        self.reward_action_round = None

    def _register_custom_pages(self):
        super()._register_custom_pages()
        # Generic settlement hooks click immediately on page entry. This route needs
        # to confirm each reward stage before another click is allowed.
        for page in (pages.page_battle_result, pages.page_reward):
            session_page = self.navigator.resolve_page(page)
            if session_page is not None:
                session_page.on_enter_success.clear()

    def run_general_battle(self, *args, **kwargs):
        self.pending_refresh = None
        self.reward_refresh_used = False
        self.reward_action_pending = False
        self.reward_action_skill = None
        self.reward_action_snapshot = None
        self.reward_action_changed_frames = 0
        self.reward_action_missing_since = None
        self.reward_action_round = None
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
        return bool(self._needed_skills())

    def _filter_island(self, appeared_islands):
        remain_turns = self.get_remain_turns(self.O_REMAIN_TURNS)
        appeared_shop = self.appear(self.I_MS_LAND_SHOP)
        if appeared_shop and (remain_turns <= 1 or self.final_turn_shop_requested):
            self.final_turn_shop_requested = False
            logger.info('Final turn: prioritize Ningxi shop')
            return [self.I_MS_LAND_SHOP] + [
                land for land in appeared_islands if land != self.I_MS_LAND_SHOP
            ]
        if self.final_turn_shop_requested:
            logger.info('Waiting for summoned Ningxi shop to appear')
            return []
        # 最后一个回合前仍缺技能且未出现商店时，至少有 500 金币才主动开启商店。
        if remain_turns <= 1 and not appeared_shop and self.coin_num >= 500 and self.needs_shop():
            self.final_turn_shop_requested = True
            self.open_shop(self.I_M_STORE_ACTIVITY, pages.page_ms_shop_land)
            return []
        # 商店已出现但金币不足且还有其他岛屿时，先跳过商店攒钱。
        if appeared_shop and len(appeared_islands) >= 2 and self.coin_num < 300 and remain_turns > 1:
            logger.info('Money is not enough, choose other land')
            appeared_islands.remove(self.I_MS_LAND_SHOP)
        return appeared_islands

    def _finish_reward_round(self):
        if self.reward_origin == 'star':
            self.star_reward_round += 1
        self.pending_refresh = None
        self.reward_refresh_used = False

    def _start_reward_action(self, button, skill: SkillTarget = None) -> bool:
        snapshot = self._reward_stage_header()
        if not self.appear_then_click(button, interval=0.8):
            return False
        self.reward_action_pending = True
        self.reward_action_skill = skill
        # Keep a short guard against the main loop clicking the next reward
        # while the previous tap is still being animated.
        self.reward_action_until = monotonic() + 0.8
        self.reward_action_snapshot = snapshot
        self.reward_action_changed_frames = 0
        self.reward_action_missing_since = None
        self.reward_action_round = self.star_reward_round if self.reward_origin == 'star' else None
        return True

    def _reward_stage_header(self):
        image = self.device.image
        # Compare only the changing round digit; the rest of the title is identical.
        height, width = image.shape[:2]
        return image[int(height * 0.015):int(height * 0.075),
                     int(width * 0.49):int(width * 0.515)].copy()

    def _reward_stage_changed(self) -> bool:
        if self.reward_action_snapshot is None:
            return False
        current = self._reward_stage_header()
        if current.shape != self.reward_action_snapshot.shape:
            return True
        difference = np.abs(current.astype(np.int16) - self.reward_action_snapshot.astype(np.int16))
        changed_ratio = np.mean(np.max(difference, axis=2) > 40)
        self.reward_action_changed_frames = (
            self.reward_action_changed_frames + 1 if changed_ratio >= 0.02 else 0
        )
        return self.reward_action_changed_frames >= 2

    def _advance_reward_action(self) -> bool:
        if not self.reward_action_pending:
            return False
        if monotonic() < self.reward_action_until:
            return True
        selector_visible = self.appear(self.I_SELECT_3)
        stage_changed = self._reward_stage_changed()
        is_first_star_round = self.reward_origin == 'star' and self.reward_action_round == 0
        if is_first_star_round:
            # The first star reward must advance to the second-round title before
            # another selection is allowed. Keep waiting through the transition.
            if not selector_visible or not stage_changed:
                return True
        elif selector_visible and not stage_changed:
            # Keep the click locked while the current selector is still on screen.
            # The star island's second reward uses the same buttons, so only a
            # stage change or a settled selector disappearance can release it.
            self.reward_action_missing_since = None
            return True
        else:
            now = monotonic()
            if self.reward_action_missing_since is None:
                self.reward_action_missing_since = now
                return True
            if now - self.reward_action_missing_since < 0.35:
                return True

        if self.reward_action_skill is not None:
            self._record_skill(self.reward_action_skill)
        self._finish_reward_round()
        self.reward_action_pending = False
        self.reward_action_skill = None
        self.reward_action_snapshot = None
        self.reward_action_changed_frames = 0
        self.reward_action_missing_since = None
        self.reward_action_round = None
        return True

    def _handle_result(self, context, config):
        if self.reward_action_pending:
            self._advance_reward_action()
            return BattleAction.CONTINUE

        context.reward_no_battle_ts = None
        context.is_win = not self.appear(self.I_FALSE, threshold=0.8)
        if self.appear(self.I_BOSS_BATTLE_GIVEUP):
            context.is_win = False
            self.click(self.I_BOSS_BATTLE_GIVEUP, interval=0.8)
            return BattleAction.CONTINUE
        if self.appear(self.I_UI_CONFIRM_SAMLL):
            self.click(self.I_UI_CONFIRM_SAMLL, interval=0.8)
            return BattleAction.CONTINUE
        if self.appear(self.I_SELECT_3, interval=0.2):
            context.is_win = True
            self.choose_battle_skill()
            return BattleAction.CONTINUE

        if context.last_page != pages.page_battle_result:
            self.device.click_record_clear()
        return BattleAction.CONTINUE

    def _handle_reward(self, context, config):
        if self.reward_action_pending:
            self._advance_reward_action()
            return BattleAction.CONTINUE
        return super()._handle_reward(context, config)

    def _handle_missing_battle_page(self, context, config, exit_matcher):
        if self.reward_action_pending:
            self._advance_reward_action()
            return BattleAction.CONTINUE
        return super()._handle_missing_battle_page(context, config, exit_matcher)

    def choose_battle_skill(self):
        if self.reward_action_pending:
            self._advance_reward_action()
            return
        self.coin_num = self.get_coin_num(self.O_COIN_NUM)
        # 星之子第一轮固定领取最右侧的生命值奖励，不刷新奖励卡。
        if self.reward_origin == 'star' and self.star_reward_round == 0:
            if self._start_reward_action(self.I_SELECT_3):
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
            self._start_reward_action(button, skill)
            return

        if not self.reward_refresh_used and self.coin_num > 500 and self.appear(self.I_SKILL_REFRESH):
            if self.appear_then_click(self.I_SKILL_REFRESH, interval=1):
                self.pending_refresh = monotonic() + 3
            return
        self._start_reward_action(self.I_SELECT_3)

    def run_on_ms_store(self):
        self.final_turn_shop_requested = False
        logger.hr('shop land')
        timeout = Timer(90).start()
        purchased_skills = set()
        self.wait_animate_stable(self.C_STORE_ANIMATE_KEEP, timeout=5)
        last_coin = self.coin_num if self.coin_num > 0 else None
        coin_read_failed_since = None
        scroll_direction = 'down'
        scroll_count = 0
        scroll_pending = False
        while not timeout.reached():
            if scroll_pending:
                swipe = (self.S_MS_STORE_SCROLL_UP if scroll_direction == 'down'
                         else self.S_MS_STORE_SCROLL_DOWN)
                if scroll_count == 0:
                    # Each scan pass is bounded to two swipes; don't let intentional
                    # repeated inventory scans trip the global alternating-click guard.
                    self.device.click_record_clear()
                # BaseTask.swipe performs the gesture but returns None on success.
                try:
                    self.swipe(swipe)
                except GameTooManyClickError:
                    logger.warning('Store scroll was stopped by click protection; leaving store')
                    break
                scroll_count += 1
                scroll_pending = False
                logger.info(f'Scroll store {scroll_direction} ({scroll_count}/2)')
                self.wait_animate_stable(self.C_STORE_ANIMATE_KEEP, timeout=3)
                self.screenshot()

            candidates = self._needed_skills()
            if not candidates:
                candidates = self.skill_targets
            candidates = [skill for skill in candidates if skill.name not in purchased_skills]
            self.screenshot()
            coin = self.get_coin_num(self.O_COIN_NUM)
            if coin > 0:
                last_coin = coin
                coin_read_failed_since = None
            elif last_coin is not None:
                coin = last_coin
            else:
                if coin_read_failed_since is None:
                    coin_read_failed_since = monotonic()
                if monotonic() - coin_read_failed_since < 8:
                    continue
                logger.warning('Store coin OCR unavailable; leave store safely')
                break
            self.coin_num = coin
            if self.coin_num < 300:
                break
            self.prepare_appear_cache([skill.store for skill in candidates])
            skill = next((skill for skill in candidates if self.appear(skill.store)), None)
            if skill is None:
                if scroll_count < 2:
                    scroll_pending = True
                    continue
                if scroll_direction == 'down':
                    scroll_direction = 'up'
                    scroll_count = 0
                    scroll_pending = True
                    continue
                logger.info('Finished scanning store; refresh available skills')
                scroll_direction = 'down'
                scroll_count = 0
                if self.coin_num < 400 or not self.refresh_store(self.I_STORE_REFRESH, self.O_STORE_REFRESH_TIME):
                    break
                purchased_skills.clear()
                self.wait_animate_stable(self.C_STORE_ANIMATE_KEEP, timeout=3)
                self.screenshot()
                continue
            x, y = skill.store.front_center()
            self.device.click(x=x - 45, y=y, control_name=skill.store.name)
            if not self._confirm_purchase():
                logger.warning(f'Purchase confirmation timed out: {skill.name}; rescan store')
                scroll_pending = True
                continue
            purchased_skills.add(skill.name)
            self._record_skill(skill)
            if scroll_count >= 2:
                scroll_direction = 'up' if scroll_direction == 'down' else 'down'
                scroll_count = 0
            scroll_pending = True
        if timeout.reached():
            logger.warning('Store scan timed out')
        # 商店的离开按钮固定在右下角，直接点击后再刷新页面识别，避免
        # 导航器在商店识别不稳定时误走到六道主界面左上角的退出动作。
        if self.appear_then_click(self.I_STORE_EXIT, interval=1.0):
            self.goto_page(pages.page_ms_main, skip_first_screenshot=False)
        else:
            self.goto_page(pages.page_ms_main)

    def _confirm_purchase(self) -> bool:
        balance = self.coin_num
        timeout = Timer(6).start()
        while not timeout.reached():
            self.screenshot()
            if self.click_ui_confirm(interval=0.7):
                continue
            coins = self.get_coin_num(self.O_COIN_NUM)
            # A valid 0 is possible after spending the last available coins; OCR
            # failures are handled by the timeout and never count as a purchase
            # when there was more balance available.
            if coins < balance and (coins > 0 or balance == 300):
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
                self.click(pages.random_click(ltrb=(False, False, True, True)), interval=2.5)
                return True
            if self.match_page_once(pages.page_ms_main):
                break
            if not self.click_ui_confirm(interval=1.5):
                self.appear_then_click(self.I_MISTERY_IMITATE, interval=2.5)
        return False
