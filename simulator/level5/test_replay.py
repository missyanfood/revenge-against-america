#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第 5 关墨西哥回归测试：python3 test_replay.py"""
import random
import sys
from datetime import date, timedelta

import sim

FAILED = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILED.append(name)


def fresh(seed=0):
    return sim.Game(random.Random(seed))


def main():
    # 时间锚点
    check("T1 date", sim.turn_date(1) == date(1846, 4, 25))
    t65 = sim.turn_date(65)
    check("T65 contains treaty", t65 <= date(1848, 2, 2) < t65 + timedelta(days=10))
    check("Monterrey in T15", sim.turn_date(15) <= date(1846, 9, 21)
          < sim.turn_date(15) + timedelta(days=10))
    check("Buena Vista in T31", sim.turn_date(31) <= date(1847, 2, 22)
          < sim.turn_date(31) + timedelta(days=10))
    check("Chapultepec in T51", sim.turn_date(51) <= date(1847, 9, 13)
          < sim.turn_date(51) + timedelta(days=10))

    # 开局数值（任务书给定）
    g = fresh()
    check("initial", (g.money, g.people, g.army, g.diplo) == (30, 60, 40, 25))

    # 牌链：动员北部+中部、联络欧洲两次、T3 拒绝割地后游击战可打
    g = fresh(1)
    g.play_turn({"internal": "mobilize_north", "military": "drill",
                 "diplo": "europe"})
    g.play_turn({"internal": "mobilize_central", "military": "drill",
                 "diplo": "europe"})
    g.play_turn({"internal": "tax", "military": "drill", "diplo": "church"},
                choice_refuse=True)
    check("refused cession", g.refused_cession)
    check("guerrilla ready T4", g.card_ready("guerrilla"))
    check("play guerrilla", g.play_card("guerrilla"))
    g.money = max(g.money, 25)
    g.people = max(g.people, 55)
    check("europe arms ready", g.card_ready("europe_arms"))
    army_before, money_before = g.army, g.money
    check("play europe arms", g.play_card("europe_arms"))
    check("europe arms fx", g.army == min(100, army_before + 25)
          and g.money == money_before - 18)

    # 接受割地即输
    g = fresh(2)
    g.turn = 3
    g.event(choice_refuse=False)
    check("ceded loses", not g.alive and g.death_cause == "ceded")

    # 隐藏牌：游击战 + 巷战布防>=3 + 首都防线<=3，T51 陷阱触发
    g = fresh(3)
    g.cards["guerrilla"] = True
    g.trap_prep = 3
    g.capital = 3
    g.turn = 51
    check("city trap ready", g.card_ready("city_trap"))
    check("play city trap", g.play_card("city_trap"))
    check("capital trap holds", g.event() == "capital_trap" and g.alive)

    # 死守城外防线（防线 4）则隐藏牌不可打
    g = fresh(4)
    g.cards["guerrilla"] = True
    g.trap_prep = 3
    g.capital = 4
    g.turn = 40
    check("trap blocked by fortress", not g.card_ready("city_trap"))

    # 无陷阱且防线/军事不足：首都陷落
    g = fresh(5)
    g.turn = 51
    g.army = 40
    g.capital = 2
    check("capital falls", g.event() == "capital_fall" and not g.alive)

    # 无陷阱但防线+军事足够：苦守
    g = fresh(6)
    g.turn = 51
    g.army = 60
    g.capital = 4
    check("capital held", g.event() in ("capital_held", "capital_held_costly")
          and g.alive)

    # 绝境求生：救金钱崩盘，T65 禁用
    g = fresh(7)
    g.money = -3
    g.check_fail()
    check("rescue saves money", g.alive and g.rescue_used and g.money == 0)
    g = fresh(8)
    g.turn = sim.NUM_TURNS
    g.money = -3
    g.check_fail()
    check("rescue banned T65", not g.alive and g.death_cause == "bankrupt")

    # 非法行动报错
    g = fresh(9)
    try:
        g.play_turn({"internal": "drill", "military": "drill", "diplo": "europe"})
        check("illegal action raises", False)
    except ValueError:
        check("illegal action raises", True)

    # 尾声：军事定规模，外交定保住
    g = fresh(10)
    g.army, g.diplo = 80, 30
    check("epilogue best", g.epilogue("capture") == ("全军俘获", 15))
    g.army, g.diplo = 80, 10
    check("epilogue lost loot", g.epilogue("capture") == ("到手又丢了", 0))
    g.army, g.diplo = 20, 60
    check("epilogue empty", g.epilogue("capture") == ("空手而归", 0))
    check("epilogue consolidate", g.epilogue("consolidate") == ("全身而退", 0))

    # 评级线 234/193（最优 275 的 85%/70%），短板只降一档
    check("grade hi", sim.grade(234, 50, 50, 90, 44) == "根基已固")
    check("grade mid", sim.grade(193, 50, 50, 90, 3) == "根基不稳")
    check("grade mid clean", sim.grade(193, 40, 50, 80, 23) == "勉强稳住")
    check("grade low", sim.grade(192, 40, 50, 80, 22) == "根基不稳")
    check("grade shortboard", sim.grade(260, 0, 70, 100, 90) == "勉强稳住")

    # 整局冒烟
    ok = True
    for strategy in sim.REASONABLE + ["no_cards", "random"]:
        for seed in range(20):
            r = sim.run_game(strategy, seed)
            if r["survived"] and "epilogue" not in r:
                ok = False
    check("full-game smoke 160 games", ok)

    if FAILED:
        print("FAILED:", FAILED)
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()
