#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第 8 关朝鲜回归测试：日期锚点、牌链、科技树、平壤/长津湖关口、评级线、尾声。
用法：python3 test_replay.py
"""
import random
import sys
from datetime import date

import sim

FAILED = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILED.append(name)


def fresh(turn=1, **kw):
    g = sim.Game(random.Random(0))
    g.turn = turn
    for k, v in kw.items():
        setattr(g, k, v)
    return g


# 日期锚点：T1=1950-06-24，T113 含 1953-07-27 停战
check("T1 date", sim.turn_date(1) == date(1950, 6, 24))
check("T1 contains invasion 1950-06-25",
      sim.turn_date(1) <= date(1950, 6, 25) < sim.turn_date(2))
check("T9 contains Incheon 1950-09-15",
      sim.turn_date(9) <= date(1950, 9, 15) < sim.turn_date(10))
check("T16 contains Chosin 1950-11-27",
      sim.turn_date(16) <= date(1950, 11, 27) < sim.turn_date(17))
check("T30 contains MacArthur fired 1951-04-11",
      sim.turn_date(30) <= date(1951, 4, 11) < sim.turn_date(31))
check("T113 contains armistice 1953-07-27",
      sim.turn_date(113) <= date(1953, 7, 27) < sim.turn_date(114))

# 开局：军事 55 全游戏最高
g = fresh()
check("opening resources", (g.money, g.people, g.army, g.diplo) == (40, 55, 55, 45))
check("front/tech start", g.front == 2 and g.tech == 0)

# 希望牌
g = fresh(turn=4, mobilized_north=True, mobilized_south=True,
          refused_peace=True)
check("guerrilla ready", g.card_ready("guerrilla"))
g2 = fresh(turn=4, mobilized_north=True, mobilized_south=True,
           refused_peace=True, people=49)
check("guerrilla blocked by people<50", not g2.card_ready("guerrilla"))
before = (g.people, g.army)
check("guerrilla plays", g.play_card("guerrilla"))
check("guerrilla fx", (g.people, g.army) == (before[0] + 8, before[1] + 8))

# 志愿军：联络中国两次、金钱>=20、民心>=50，扣 18、军事 +25
g = fresh(turn=8, money=22, people=55, china_contacts=2)
g.cards["guerrilla"] = True
check("cpv ready", g.card_ready("cpv"))
before = (g.money, g.army, g.diplo)
check("cpv plays", g.play_card("cpv"))
check("cpv fx", (g.money, g.army, g.diplo)
      == (before[0] - 18, before[1] + 25, before[2] + 2))
g2 = fresh(turn=8, money=19, people=55, china_contacts=2)
g2.cards["guerrilla"] = True
check("cpv blocked by money<20", not g2.card_ready("cpv"))

# 隐藏牌：伏击准备>=3、正面<=3、T16 前
g = fresh(turn=15, ambush_prep=3, front=3)
g.cards["cpv"] = True
check("chosin ready", g.card_ready("chosin"))
g2 = fresh(turn=15, ambush_prep=3, front=4)
g2.cards["cpv"] = True
check("chosin blocked by front>=4", not g2.card_ready("chosin"))
g3 = fresh(turn=17, ambush_prep=3, front=3)
g3.cards["cpv"] = True
check("chosin blocked after T16", not g3.card_ready("chosin"))

# 科技树：T-34 -> 米格-15 -> 空防，每级有效军事 +2，满级后升级变弱
g = fresh()
for i in range(3):
    g.play_turn({"internal": "tax", "military": "upgrade", "diplo": "china"},
                choice_refuse=True)
check("tech maxed", g.tech == 3)
check("effective army bonus", g.effective_army() == g.army + 6)
check("tech names", sim.TECH_NAMES == ["T-34 坦克", "米格-15", "空防体系"])

# T3 拒绝/接受
g = fresh(turn=3)
check("refuse peace", g.event(True) == "refuse_peace" and g.refused_peace)
g = fresh(turn=3)
check("accept loses", g.event(False) == "surrendered" and not g.alive)

# T12 平壤关口
g = fresh(turn=12, army=15)
check("pyongyang collapse", g.event(True) == "pyongyang_collapse"
      and not g.alive)
g = fresh(turn=12, army=60, front=4)
check("pyongyang held", g.event(True) == "pyongyang_held")
g = fresh(turn=12, army=40, front=2)
check("pyongyang falls not lose", g.event(True) == "pyongyang_falls"
      and g.alive)

# T16 长津湖
g = fresh(turn=16, army=50)
g.cards["chosin"] = True
before = (g.money, g.people, g.diplo)
check("chosin trap", g.event(True) == "chosin_trap")
check("chosin fx", (g.money, g.people, g.diplo)
      == (before[0] + 6, before[1] + 8, before[2] + 5))
g = fresh(turn=16, army=62, front=4)
check("chosin held by fortress", g.event(True) == "chosin_held")
g = fresh(turn=16, army=40, front=2)
check("chosin rout", g.event(True) == "chosin_rout" and g.alive)

# 绝境求生
g = fresh(turn=10, money=-3, people=50)
g.check_fail()
check("rescue money", g.alive and g.money == 0 and g.rescue_used)
g = fresh(turn=113, money=-3, people=50)
g.check_fail()
check("rescue banned T113", not g.alive and g.death_cause == "bankrupt")
g = fresh(turn=10, army=-1)
g.check_fail()
check("rescue does not save army", not g.alive)

# 评级线 288/237（最优 339 x 85%/70%）
check("grade high", sim.grade(337, 50, 50, 50, 50) == "根基已固")
check("grade high-1", sim.grade(336, 50, 50, 50, 50) == "勉强稳住")
check("grade mid", sim.grade(277, 50, 50, 50, 50) == "勉强稳住")
check("grade low", sim.grade(276, 50, 50, 50, 50) == "根基不稳")
check("grade short-board", sim.grade(337, 50, 50, 50, 10) == "勉强稳住")

# 尾声：外交 >=32 全保，>=20 少一档，<20 到手又丢了
g = fresh(army=80, diplo=40)
check("epilogue best", g.epilogue("retake") == ("大仇得报", 15))
g = fresh(army=80, diplo=25)
check("epilogue mid", g.epilogue("retake") == ("收复主力", 10))
g = fresh(army=80, diplo=10)
check("epilogue lost", g.epilogue("retake") == ("到手又丢了", 0))
g = fresh(army=20, diplo=40)
check("epilogue empty", g.epilogue("retake") == ("空手而归", 0))
check("epilogue consolidate", g.epilogue("consolidate") == ("全身而退", 0))

# 非法行动
g = fresh()
try:
    g.play_turn({"internal": "drill", "military": "drill", "diplo": "china"})
    check("illegal action rejected", False)
except ValueError:
    check("illegal action rejected", True)

# 冒烟
for strategy in sim.REASONABLE + ["no_cards", "random"]:
    r = sim.run_game(strategy, 7)
    check(f"smoke {strategy}", isinstance(r["survived"], bool))


# ---- 行动随回合变化（复制第 1 关 v2.8）test_v25_turn_varying_actions
check("mineral_smuggling locked before unlock", not sim.action_unlocked("mineral_smuggling", 38))
check("mineral_smuggling unlock boundary", sim.action_unlocked("mineral_smuggling", 39))
check("mineral_smuggling unlocked later", sim.action_unlocked("mineral_smuggling", 113))
check("neutral_observers locked before unlock", not sim.action_unlocked("neutral_observers", 69))
check("neutral_observers unlock boundary", sim.action_unlocked("neutral_observers", 70))
check("neutral_observers unlocked later", sim.action_unlocked("neutral_observers", 113))
check("un open before lock", sim.action_unlocked("un", 84))
check("un lock boundary", not sim.action_unlocked("un", 85))
check("un locked end", not sim.action_unlocked("un", 88))
check("un reopen boundary", sim.action_unlocked("un", 89))
check("raid_supply fx before window", sim.effective_fx("raid_supply", 99) == [3, -1, 2, -2])
check("raid_supply fx boundary", sim.effective_fx("raid_supply", 100) == [2, -1, 2, -2])
check("raid_supply fx after window", sim.effective_fx("raid_supply", 110) == [3, -1, 2, -2])
check("raid_supply name before", sim.action_display_name("raid_supply", 99) == "袭扰美军补给线")
check("raid_supply name in window", sim.action_display_name("raid_supply", 100) == "停战前袭扰")
check("raid_supply name after", sim.action_display_name("raid_supply", 110) == "袭扰美军补给线")
frozen = all(
    sim.action_unlocked(a["id"], t) == (a["id"] not in sim.ACTION_UNLOCK_TURN)
    and sim.effective_fx(a["id"], t) == list(a["fx"]) or a["id"] in ['industry']
    for t in (1, 16) for cat in sim.ACTIONS.values() for a in cat
    if a["id"] not in ['industry'])
check("chapter1 frozen", frozen)
check("card prereq never locked", all(
    sim.action_unlocked(aid, t)
    for aid in ['mobilize_north', 'mobilize_south', 'china', 'ambush_prep']
    for t in range(1, 114)))
check("each column >=3 options", all(
    sum(1 for a in acts if sim.action_unlocked(a["id"], t)) >= 3
    for t in range(1, 114) for acts in sim.ACTIONS.values()))
check("mineral_smuggling weaker than industry", all(
    x <= y for x, y in zip(sim.effective_fx("mineral_smuggling", 39),
                           sim.effective_fx("industry", 39))))
check("neutral_observers weaker than intel", all(
    x <= y for x, y in zip(sim.effective_fx("neutral_observers", 70),
                           sim.effective_fx("intel", 70))))
g = fresh(21); g.turn = 85
try:
    g.play_turn({'internal': 'tax', 'military': 'drill', 'diplo': 'un'})
    check("locked action raises", False)
except ValueError:
    check("locked action raises", True)
check("chapter names", sim.chapter_of(1) == "开战与长津湖" and sim.chapter_of(113) == "破裂危机与停战")

print()
if FAILED:
    print(f"{len(FAILED)} FAILED: {FAILED}")
    sys.exit(1)
print("ALL PASS")
