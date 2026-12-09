#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第 14 关利比亚回归测试：日期锚点、牌链、装备、苏尔特关口、评级线、尾声。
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


check("T1 date", sim.turn_date(1) == date(2009, 1, 15))
check("T77 contains civil war 2011-02-15",
      sim.turn_date(77) <= date(2011, 2, 15) < sim.turn_date(78))
check("T80 contains NATO air 2011-03-19",
      sim.turn_date(80) <= date(2011, 3, 19) < sim.turn_date(81))
check("T95 contains Tripoli fall 2011-08-21",
      sim.turn_date(95) <= date(2011, 8, 21) < sim.turn_date(96))
check("T101 contains Sirte 2011-10-20",
      sim.turn_date(101) <= date(2011, 10, 20) < sim.turn_date(102))
check("T102 contains liberation 2011-10-23",
      sim.turn_date(102) <= date(2011, 10, 23) < sim.turn_date(103))

g = fresh()
check("opening resources", (g.money, g.people, g.army, g.diplo) == (55, 45, 40, 15))
check("front/tech start", g.front == 2 and g.tech == 0)

g = fresh(turn=4, mobilized_north=True, mobilized_south=True,
          refused_peace=True, people=55)
check("tripoli ready", g.card_ready("tripoli"))
g2 = fresh(turn=4, mobilized_north=True, mobilized_south=True,
           refused_peace=True, people=49)
check("tripoli blocked by people<50", not g2.card_ready("tripoli"))
before = (g.people, g.army)
check("tripoli plays", g.play_card("tripoli"))
check("tripoli fx", (g.people, g.army) == (before[0] + 8, before[1] + 8))

g = fresh(turn=8, money=22, people=60, au_contacts=2)
g.cards["tripoli"] = True
check("au ready", g.card_ready("au"))
before = (g.money, g.army, g.diplo)
check("au plays", g.play_card("au"))
check("au fx", (g.money, g.army, g.diplo)
      == (before[0] - 18, before[1] + 20, before[2] + 2))
g2 = fresh(turn=8, money=19, people=60, au_contacts=2)
g2.cards["tripoli"] = True
check("au blocked by money<20", not g2.card_ready("au"))

g = fresh(turn=100, ambush_prep=3, front=3)
g.cards["tripoli"] = True
check("sirte ready without au", g.card_ready("sirte"))
g2 = fresh(turn=100, ambush_prep=3, front=4)
g2.cards["tripoli"] = True
check("sirte blocked by front>=4", not g2.card_ready("sirte"))
g3 = fresh(turn=102, ambush_prep=3, front=3)
g3.cards["tripoli"] = True
check("sirte blocked after T101", not g3.card_ready("sirte"))

g = fresh()
for i in range(3):
    g.play_turn({"internal": "tax", "military": "upgrade", "diplo": "au_contact"},
                choice_refuse=True)
check("tech maxed", g.tech == 3)
check("effective army bonus", g.effective_army() == g.army + 6)
check("tech names", sim.TECH_NAMES == ["防空导弹", "多管火箭炮", "地下指挥所"])

g = fresh(turn=3)
check("refuse peace", g.event(True) == "refuse_peace" and g.refused_peace)
g = fresh(turn=3)
check("accept loses", g.event(False) == "surrendered" and not g.alive)

g = fresh(turn=85)
g.cards["au"] = True
check("au mediation", g.event(True) == "au_mediation")

g = fresh(turn=101, army=50)
g.cards["sirte"] = True
before = (g.money, g.people, g.diplo)
check("sirte trap", g.event(True) == "sirte_trap")
check("sirte fx", (g.money, g.people, g.diplo)
      == (before[0] + 6, before[1] + 8, before[2] + 6))
g = fresh(turn=101, army=62, front=4)
check("sirte held by fortress", g.event(True) == "sirte_held")
g = fresh(turn=101, army=40, front=2)
check("sirte rout", g.event(True) == "sirte_rout" and g.alive)

g = fresh(turn=10, money=-3, people=50)
g.check_fail()
check("rescue money", g.alive and g.money == 0 and g.rescue_used)
g = fresh(turn=102, money=-3, people=50)
g.check_fail()
check("rescue banned T102", not g.alive and g.death_cause == "bankrupt")
g = fresh(turn=10, army=-1)
g.check_fail()
check("rescue does not save army", not g.alive)

check("grade high", sim.grade(240, 50, 50, 50, 50) == "根基已固")
check("grade mid", sim.grade(197, 50, 50, 50, 50) == "勉强稳住")
check("grade low", sim.grade(196, 50, 50, 50, 50) == "根基不稳")
check("grade short-board", sim.grade(240, 50, 50, 50, 10) == "勉强稳住")

g = fresh(army=80, diplo=60)
check("epilogue best", g.epilogue("capture") == ("大仇得报", 15))
g = fresh(army=80, diplo=40)
check("epilogue mid", g.epilogue("capture") == ("反击主力", 10))
g = fresh(army=80, diplo=10)
check("epilogue lost", g.epilogue("capture") == ("到手又丢了", 0))
g = fresh(army=20, diplo=60)
check("epilogue empty", g.epilogue("capture") == ("空手而归", 0))
check("epilogue consolidate", g.epilogue("consolidate") == ("全身而退", 0))

g = fresh()
try:
    g.play_turn({"internal": "drill", "military": "drill", "diplo": "au_contact"})
    check("illegal action rejected", False)
except ValueError:
    check("illegal action rejected", True)

for strategy in sim.REASONABLE + ["no_cards", "random"]:
    r = sim.run_game(strategy, 7)
    check(f"smoke {strategy}", isinstance(r["survived"], bool))

print()
if FAILED:
    print(f"{len(FAILED)} FAILED: {FAILED}")
    sys.exit(1)
print("ALL PASS")
