#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第 3 关加拿大模拟器回归测试：python3 test_replay.py"""
import random
from datetime import date, timedelta

import sim


class StubRng:
    """random() 恒为 0.99：无随机冲击、无袭扰伏击、无谈判谈崩。"""
    def random(self):
        return 0.99

    def gauss(self, mu, sigma):
        return mu

    def choice(self, seq):
        return seq[0]


def check(name, cond):
    print(("PASS" if cond else "FAIL"), name)
    assert cond, name


def main():
    # 日期锚点：T1=1812-06-18，T92 含 1814-12-24 根特条约
    check("T1 date", sim.turn_date(1) == date(1812, 6, 18))
    check("T92 contains Ghent", sim.turn_date(92) <= date(1814, 12, 24)
          <= sim.turn_date(92) + timedelta(days=9))
    check("Detroit in T6", sim.turn_date(6) <= date(1812, 8, 16)
          <= sim.turn_date(6) + timedelta(days=9))
    check("Queenston in T12", sim.turn_date(12) <= date(1812, 10, 13)
          <= sim.turn_date(12) + timedelta(days=9))
    check("York in T32", sim.turn_date(32) <= date(1813, 4, 27)
          <= sim.turn_date(32) + timedelta(days=9))

    # 三张牌速通链（确定性）：T3 民兵动员、T4 土著联盟、T6 布洛克虚张声势
    g = sim.Game(StubRng())
    g.play_turn({"internal": "mobilize_upper", "military": "raid_supply",
                 "diplo": "tecumseh"})
    g.play_turn({"internal": "mobilize_lower", "military": "raid_supply",
                 "diplo": "tecumseh"}, choice_refuse=True)
    check("militia ready T3", g.turn == 3 and g.card_ready("militia"))
    check("play militia", g.play_card("militia"))
    g.play_turn({"internal": "tax", "military": "raid_supply",
                 "diplo": "gifts"})
    check("alliance ready T4", g.turn == 4 and g.card_ready("alliance"))
    check("play alliance", g.play_card("alliance"))
    g.play_turn({"internal": "tax", "military": "raid_supply",
                 "diplo": "intel"})
    g.play_turn({"internal": "tax", "military": "raid_supply",
                 "diplo": "intel"})
    check("bluff ready T6", g.turn == 6 and g.card_ready("bluff"))
    check("play bluff", g.play_card("bluff"))
    g.play_turn({"internal": "tax", "military": "raid_supply",
                 "diplo": "london"})
    check("detroit bluff, alive", g.alive and g.detroit == "bluff")

    # 接受吞并立即输
    g = sim.Game(StubRng())
    g.play_turn({"internal": "tax", "military": "patrol", "diplo": "london"})
    g.play_turn({"internal": "tax", "military": "patrol", "diplo": "london"},
                choice_refuse=False)
    check("annexed loses", not g.alive and g.death_cause == "annexed")

    # 约克之战：防御 4 + 军事 50 守住；防御 2 + 军事 40 被烧即输
    g = sim.Game(StubRng())
    g.turn, g.york, g.army = 32, 4, 50
    g.play_turn({"internal": "tax", "military": "patrol", "diplo": "london"})
    check("york held", g.alive and not g.york_burned)
    g = sim.Game(StubRng())
    g.turn, g.york, g.army = 32, 2, 40
    g.play_turn({"internal": "tax", "military": "patrol", "diplo": "london"})
    check("york burned loses", not g.alive
          and g.death_cause == "york_burned")

    # 绝境求生：普通回合救金钱，T92 禁用
    g = sim.Game(StubRng())
    g.turn, g.money, g.people = 40, 1, 60
    g.play_turn({"internal": "relief", "military": "fortify_york",
                 "diplo": "gifts"})
    check("rescue saves money", g.alive and g.rescue_used and g.money == 0)
    g = sim.Game(StubRng())
    g.turn, g.money, g.people = 92, 1, 60
    g.play_turn({"internal": "relief", "military": "fortify_york",
                 "diplo": "gifts"})
    check("rescue banned T92", not g.alive
          and g.death_cause == "bankrupt" and not g.rescue_used)

    # 非法行动类别报错
    g = sim.Game(StubRng())
    try:
        g.play_turn({"internal": "drill", "military": "patrol",
                     "diplo": "london"})
        check("illegal action raises", False)
    except ValueError:
        check("illegal action raises", True)

    # 尾声：军事定规模，外交定留得住
    g = sim.Game(StubRng())
    g.army, g.diplo = 80, 60
    check("epilogue best", g.epilogue("burn") == ("大仇得报", 15))
    g.army, g.diplo = 80, 30
    check("epilogue lost loot", g.epilogue("burn") == ("到手又丢了", 0))
    g.army, g.diplo = 30, 60
    check("epilogue empty", g.epilogue("burn") == ("空手而归", 0))
    check("epilogue consolidate",
          g.epilogue("consolidate") == ("全身而退", 0))

    # 评级线 284/234（最优 334 的 85%/70%，Kurt 已定），短板只降一档
    check("grade hi", sim.grade(284, 50, 50, 90, 94) == "根基已固")
    check("grade mid", sim.grade(234, 50, 50, 90, 44) == "勉强稳住")
    check("grade low", sim.grade(233, 50, 50, 90, 43) == "根基不稳")
    check("grade shortboard", sim.grade(300, 0, 60, 100, 100) == "勉强稳住")

    # 整局冒烟：合理打法与随机打法都不崩
    for strategy in sim.REASONABLE + ["no_cards", "random"]:
        for seed in range(20):
            r = sim.run_game(strategy, seed)
            assert r["survived"] or r["death_cause"]
    check("full-game smoke 160 games", True)

    print("ALL PASS")


if __name__ == "__main__":
    main()
