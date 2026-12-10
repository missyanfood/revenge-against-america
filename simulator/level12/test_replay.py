#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第 12 关伊拉克回归测试：日期锚点、牌链、装备、地面战关口、评级线、尾声。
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


check("T1 date", sim.turn_date(1) == date(1988, 8, 20))
check("T72 contains Kuwait invasion 1990-08-02",
      sim.turn_date(72) <= date(1990, 8, 2) < sim.turn_date(73))
check("T89 contains air war 1991-01-17",
      sim.turn_date(89) <= date(1991, 1, 17) < sim.turn_date(90))
check("T92 contains ground war 1991-02-24",
      sim.turn_date(92) <= date(1991, 2, 24) < sim.turn_date(93))
check("T97 contains ceasefire 1991-04-11",
      sim.turn_date(97) <= date(1991, 4, 11) < sim.turn_date(98))

g = fresh()
check("opening resources", (g.money, g.people, g.army, g.diplo) == (60, 50, 55, 20))
check("front/tech start", g.front == 2 and g.tech == 0)

g = fresh(turn=4, mobilized_north=True, mobilized_south=True,
          refused_peace=True, people=55)
check("guard ready", g.card_ready("guard"))
g2 = fresh(turn=4, mobilized_north=True, mobilized_south=True,
           refused_peace=True, people=49)
check("guard blocked by people<50", not g2.card_ready("guard"))
before = (g.people, g.army)
check("guard plays", g.play_card("guard"))
check("guard fx", (g.people, g.army) == (before[0] + 8, before[1] + 8))

g = fresh(turn=8, money=22, people=60, arab_contacts=2)
g.cards["guard"] = True
check("scud ready", g.card_ready("scud"))
before = (g.money, g.army, g.diplo)
check("scud plays", g.play_card("scud"))
check("scud fx", (g.money, g.army, g.diplo)
      == (before[0] - 18, before[1] + 20, before[2] + 2))
g2 = fresh(turn=8, money=19, people=60, arab_contacts=2)
g2.cards["guard"] = True
check("scud blocked by money<20", not g2.card_ready("scud"))

g = fresh(turn=90, oil_prep=3, front=3)
g.cards["guard"] = True
check("oil ready without scud", g.card_ready("oil"))
g2 = fresh(turn=90, oil_prep=3, front=4)
g2.cards["guard"] = True
check("oil blocked by front>=4", not g2.card_ready("oil"))
g3 = fresh(turn=93, oil_prep=3, front=3)
g3.cards["guard"] = True
check("oil blocked after T92", not g3.card_ready("oil"))

g = fresh()
for i in range(3):
    g.play_turn({"internal": "tax", "military": "upgrade", "diplo": "arab"},
                choice_refuse=True)
check("tech maxed", g.tech == 3)
check("effective army bonus", g.effective_army() == g.army + 6)
check("tech names", sim.TECH_NAMES == ["防空导弹", "飞毛腿导弹", "地下掩体"])

g = fresh(turn=3)
check("refuse peace", g.event(True) == "refuse_peace" and g.refused_peace)
g = fresh(turn=3)
check("accept loses", g.event(False) == "surrendered" and not g.alive)

g = fresh(turn=72)
before = (g.money, g.diplo)
check("invade kuwait", g.event(True) == "invade_kuwait")
check("kuwait fx", (g.money, g.diplo) == (before[0] + 10, before[1] - 8))

g = fresh(turn=90)
g.cards["scud"] = True
check("scud strike", g.event(True) == "scud_strike")

g = fresh(turn=92, army=50)
g.cards["oil"] = True
before = (g.money, g.people, g.diplo)
check("oil fires", g.event(True) == "oil_fires")
check("oil fx", (g.money, g.people, g.diplo)
      == (before[0] + 6, before[1] + 8, before[2] + 6))
g = fresh(turn=92, army=62, front=4)
check("ground held by fortress", g.event(True) == "ground_held")
g = fresh(turn=92, army=40, front=2)
check("ground rout", g.event(True) == "ground_rout" and g.alive)

g = fresh(turn=10, money=-3, people=50)
g.check_fail()
check("rescue money", g.alive and g.money == 0 and g.rescue_used)
g = fresh(turn=97, money=-3, people=50)
g.check_fail()
check("rescue banned T97", not g.alive and g.death_cause == "bankrupt")
g = fresh(turn=10, army=-1)
g.check_fail()
check("rescue does not save army", not g.alive)

check("grade high", sim.grade(327, 50, 50, 50, 50) == "根基已固")
check("grade high-1", sim.grade(326, 50, 50, 50, 50) == "勉强稳住")
check("grade mid", sim.grade(269, 50, 50, 50, 50) == "勉强稳住")
check("grade low", sim.grade(268, 50, 50, 50, 50) == "根基不稳")
check("grade short-board", sim.grade(327, 50, 50, 50, 10) == "勉强稳住")

g = fresh(army=80, diplo=60)
check("epilogue best", g.epilogue("capture") == ("大仇得报", 15))
g = fresh(army=80, diplo=40)
check("epilogue mid", g.epilogue("capture") == ("俘获主力", 10))
g = fresh(army=80, diplo=10)
check("epilogue lost", g.epilogue("capture") == ("到手又丢了", 0))
g = fresh(army=20, diplo=60)
check("epilogue empty", g.epilogue("capture") == ("空手而归", 0))
check("epilogue consolidate", g.epilogue("consolidate") == ("全身而退", 0))

g = fresh()
try:
    g.play_turn({"internal": "drill", "military": "drill", "diplo": "arab"})
    check("illegal action rejected", False)
except ValueError:
    check("illegal action rejected", True)

for strategy in sim.REASONABLE + ["no_cards", "random"]:
    r = sim.run_game(strategy, 7)
    check(f"smoke {strategy}", isinstance(r["survived"], bool))


# ---- 行动随回合变化（复制第 1 关 v2.8）test_v25_turn_varying_actions
check("oil_smuggling locked before unlock", not sim.action_unlocked("oil_smuggling", 19))
check("oil_smuggling unlock boundary", sim.action_unlocked("oil_smuggling", 20))
check("oil_smuggling unlocked later", sim.action_unlocked("oil_smuggling", 97))
check("gulf_merchants locked before unlock", not sim.action_unlocked("gulf_merchants", 39))
check("gulf_merchants unlock boundary", sim.action_unlocked("gulf_merchants", 40))
check("gulf_merchants unlocked later", sim.action_unlocked("gulf_merchants", 97))
check("industry open before lock", sim.action_unlocked("industry", 79))
check("industry lock boundary", not sim.action_unlocked("industry", 80))
check("industry locked end", not sim.action_unlocked("industry", 83))
check("industry reopen boundary", sim.action_unlocked("industry", 84))
check("drill fx before window", sim.effective_fx("drill", 71) == [-3, 0, 4, 0])
check("drill fx boundary", sim.effective_fx("drill", 72) == [-4, 0, 4, 0])
check("drill fx after window", sim.effective_fx("drill", 82) == [-3, 0, 4, 0])
check("drill name before", sim.action_display_name("drill", 71) == "整训正规军")
check("drill name in window", sim.action_display_name("drill", 72) == "制裁下整训")
check("drill name after", sim.action_display_name("drill", 82) == "整训正规军")
frozen = all(
    sim.action_unlocked(a["id"], t) == (a["id"] not in sim.ACTION_UNLOCK_TURN)
    and sim.effective_fx(a["id"], t) == list(a["fx"]) or a["id"] in ['industry']
    for t in (1, 19) for cat in sim.ACTIONS.values() for a in cat
    if a["id"] not in ['industry'])
check("chapter1 frozen", frozen)
check("card prereq never locked", all(
    sim.action_unlocked(aid, t)
    for aid in ['mobilize_north', 'mobilize_south', 'arab', 'oil_prep']
    for t in range(1, 98)))
check("each column >=3 options", all(
    sum(1 for a in acts if sim.action_unlocked(a["id"], t)) >= 3
    for t in range(1, 98) for acts in sim.ACTIONS.values()))
check("oil_smuggling weaker than industry", all(
    x <= y for x, y in zip(sim.effective_fx("oil_smuggling", 20),
                           sim.effective_fx("industry", 20))))
check("gulf_merchants weaker than intel", all(
    x <= y for x, y in zip(sim.effective_fx("gulf_merchants", 40),
                           sim.effective_fx("intel", 40))))
g = fresh(21); g.turn = 80
try:
    g.play_turn({'internal': 'industry', 'military': 'drill', 'diplo': 'negotiate'})
    check("locked action raises", False)
except ValueError:
    check("locked action raises", True)
check("chapter names", sim.chapter_of(1) == "两伊战后与准备" and sim.chapter_of(97) == "入侵、制裁、空袭与停火")

print()
if FAILED:
    print(f"{len(FAILED)} FAILED: {FAILED}")
    sys.exit(1)
print("ALL PASS")
