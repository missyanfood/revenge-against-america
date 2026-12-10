#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第 10 关越南回归测试：日期锚点、牌链、科技树、春节攻势关口、评级线、尾声。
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


check("T1 date", sim.turn_date(1) == date(1965, 2, 1))
check("T3 contains Rolling Thunder start 1965-03-02",
      sim.turn_date(3) <= date(1965, 3, 2) < sim.turn_date(4))
check("T29 contains Ia Drang 1965-11-14",
      sim.turn_date(29) <= date(1965, 11, 14) < sim.turn_date(30))
check("T110 contains Tet 1968-01-30",
      sim.turn_date(110) <= date(1968, 1, 30) < sim.turn_date(111))
check("T112 after Tet", sim.turn_date(112) > date(1968, 1, 30))

g = fresh()
check("opening resources", (g.money, g.people, g.army, g.diplo) == (40, 70, 45, 50))
check("front/tech start", g.front == 2 and g.tech == 0)

# 希望牌
g = fresh(turn=4, mobilized_north=True, mobilized_south=True,
          refused_peace=True)
check("trail ready", g.card_ready("trail"))
g2 = fresh(turn=4, mobilized_north=True, mobilized_south=True,
           refused_peace=True, people=49)
check("trail blocked by people<50", not g2.card_ready("trail"))
before = (g.people, g.army)
check("trail plays", g.play_card("trail"))
check("trail fx", (g.people, g.army) == (before[0] + 8, before[1] + 8))

# 苏联防空网
g = fresh(turn=8, money=22, people=60, soviet_contacts=2)
g.cards["trail"] = True
check("airdef ready", g.card_ready("airdef"))
before = (g.money, g.army, g.diplo)
check("airdef plays", g.play_card("airdef"))
check("airdef fx", (g.money, g.army, g.diplo)
      == (before[0] - 18, before[1] + 25, before[2] + 2))
g2 = fresh(turn=8, money=19, people=60, soviet_contacts=2)
g2.cards["trail"] = True
check("airdef blocked by money<20", not g2.card_ready("airdef"))

# 隐藏牌：任务书口径只需胡志明小道（不要求防空网）
g = fresh(turn=100, offensive_prep=3, front=3)
g.cards["trail"] = True
check("tet ready without airdef", g.card_ready("tet"))
g2 = fresh(turn=100, offensive_prep=3, front=4)
g2.cards["trail"] = True
check("tet blocked by front>=4", not g2.card_ready("tet"))
g3 = fresh(turn=111, offensive_prep=3, front=3)
g3.cards["trail"] = True
check("tet blocked after T110", not g3.card_ready("tet"))

# 科技树
g = fresh()
for i in range(3):
    g.play_turn({"internal": "tax", "military": "upgrade", "diplo": "soviet"},
                choice_refuse=True)
check("tech maxed", g.tech == 3)
check("effective army bonus", g.effective_army() == g.army + 6)
check("tech names", sim.TECH_NAMES == ["地空导弹", "米格-21", "小道后勤"])

# T3
g = fresh(turn=3)
check("refuse peace", g.event(True) == "refuse_peace" and g.refused_peace)
g = fresh(turn=3)
check("accept loses", g.event(False) == "surrendered" and not g.alive)

# T45 轰炸与防空网
g = fresh(turn=45)
g.cards["airdef"] = True
check("bombing blunted by airdef", g.event(True) == "bombing_airdef")
g = fresh(turn=45)
check("bombing hard without airdef", g.event(True) == "bombing_hard")

# T110 春节攻势
g = fresh(turn=110, army=50)
g.cards["tet"] = True
before = (g.money, g.people, g.diplo)
check("tet offensive", g.event(True) == "tet_offensive")
check("tet fx", (g.money, g.people, g.diplo)
      == (before[0] + 6, before[1] + 8, before[2] + 6))
g = fresh(turn=110, army=62, front=4)
check("tet held by fortress", g.event(True) == "tet_held")
g = fresh(turn=110, army=40, front=2)
check("tet rout", g.event(True) == "tet_rout" and g.alive)

# 绝境求生
g = fresh(turn=10, money=-3, people=50)
g.check_fail()
check("rescue money", g.alive and g.money == 0 and g.rescue_used)
g = fresh(turn=112, money=-3, people=50)
g.check_fail()
check("rescue banned T112", not g.alive and g.death_cause == "bankrupt")
g = fresh(turn=10, army=-1)
g.check_fail()
check("rescue does not save army", not g.alive)

# 评级线 258/212（最优 303 x 85%/70%）
check("grade high", sim.grade(327, 50, 50, 50, 50) == "根基已固")
check("grade high-1", sim.grade(326, 50, 50, 50, 50) == "勉强稳住")
check("grade mid", sim.grade(269, 50, 50, 50, 50) == "勉强稳住")
check("grade low", sim.grade(268, 50, 50, 50, 50) == "根基不稳")
check("grade short-board", sim.grade(327, 50, 50, 50, 10) == "勉强稳住")

# 尾声：外交 >=38 全保，>=24 少一档，<24 到手又丢了
g = fresh(army=80, diplo=50)
check("epilogue best", g.epilogue("capture") == ("大仇得报", 15))
g = fresh(army=80, diplo=30)
check("epilogue mid", g.epilogue("capture") == ("俘获主力", 10))
g = fresh(army=80, diplo=10)
check("epilogue lost", g.epilogue("capture") == ("到手又丢了", 0))
g = fresh(army=20, diplo=50)
check("epilogue empty", g.epilogue("capture") == ("空手而归", 0))
check("epilogue consolidate", g.epilogue("consolidate") == ("全身而退", 0))

g = fresh()
try:
    g.play_turn({"internal": "drill", "military": "drill", "diplo": "soviet"})
    check("illegal action rejected", False)
except ValueError:
    check("illegal action rejected", True)

for strategy in sim.REASONABLE + ["no_cards", "random"]:
    r = sim.run_game(strategy, 7)
    check(f"smoke {strategy}", isinstance(r["survived"], bool))


# ---- 行动随回合变化（复制第 1 关 v2.8）test_v25_turn_varying_actions
check("mekong_smuggling locked before unlock", not sim.action_unlocked("mekong_smuggling", 44))
check("mekong_smuggling unlock boundary", sim.action_unlocked("mekong_smuggling", 45))
check("mekong_smuggling unlocked later", sim.action_unlocked("mekong_smuggling", 112))
check("antiwar_congress locked before unlock", not sim.action_unlocked("antiwar_congress", 74))
check("antiwar_congress unlock boundary", sim.action_unlocked("antiwar_congress", 75))
check("antiwar_congress unlocked later", sim.action_unlocked("antiwar_congress", 112))
check("un open before lock", sim.action_unlocked("un", 89))
check("un lock boundary", not sim.action_unlocked("un", 90))
check("un locked end", not sim.action_unlocked("un", 91))
check("un reopen boundary", sim.action_unlocked("un", 92))
check("raid_supply fx before window", sim.effective_fx("raid_supply", 44) == [3, -1, 2, -2])
check("raid_supply fx boundary", sim.effective_fx("raid_supply", 45) == [3, -1, 2, -3])
check("raid_supply fx after window", sim.effective_fx("raid_supply", 55) == [3, -1, 2, -2])
check("raid_supply name before", sim.action_display_name("raid_supply", 44) == "袭扰美军补给线")
check("raid_supply name in window", sim.action_display_name("raid_supply", 45) == "袭扰美军护航队")
check("raid_supply name after", sim.action_display_name("raid_supply", 55) == "袭扰美军补给线")
frozen = all(
    sim.action_unlocked(a["id"], t) == (a["id"] not in sim.ACTION_UNLOCK_TURN)
    and sim.effective_fx(a["id"], t) == list(a["fx"]) or a["id"] in ['industry']
    for t in (1, 10) for cat in sim.ACTIONS.values() for a in cat
    if a["id"] not in ['industry'])
check("chapter1 frozen", frozen)
check("card prereq never locked", all(
    sim.action_unlocked(aid, t)
    for aid in ['mobilize_north', 'mobilize_south', 'soviet', 'offensive_prep']
    for t in range(1, 113)))
check("each column >=3 options", all(
    sum(1 for a in acts if sim.action_unlocked(a["id"], t)) >= 3
    for t in range(1, 113) for acts in sim.ACTIONS.values()))
check("mekong_smuggling weaker than industry", all(
    x <= y for x, y in zip(sim.effective_fx("mekong_smuggling", 45),
                           sim.effective_fx("industry", 45))))
check("antiwar_congress weaker than intel", all(
    x <= y for x, y in zip(sim.effective_fx("antiwar_congress", 75),
                           sim.effective_fx("intel", 75))))
g = fresh(21); g.turn = 90
try:
    g.play_turn({'internal': 'tax', 'military': 'drill', 'diplo': 'un'})
    check("locked action raises", False)
except ValueError:
    check("locked action raises", True)
check("chapter names", sim.chapter_of(1) == "开局与增兵" and sim.chapter_of(112) == "春节前清剿与春节攻势")

print()
if FAILED:
    print(f"{len(FAILED)} FAILED: {FAILED}")
    sys.exit(1)
print("ALL PASS")
