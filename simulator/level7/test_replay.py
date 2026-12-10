#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第 7 关古巴回归测试：日期锚点、牌链、被捕关口、账本摊牌、评级线、尾声。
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


# 日期锚点：T1=1906-08-01，T92 含 1909-01-28 就任
check("T1 date", sim.turn_date(1) == date(1906, 8, 1))
check("T6 contains Palma resignation 1906-09-28",
      sim.turn_date(6) <= date(1906, 9, 28) < sim.turn_date(7))
check("T8 contains Magoon 1906-10-13",
      sim.turn_date(8) <= date(1906, 10, 13) < sim.turn_date(9))
check("T84 contains 1908 election 1908-11-14",
      sim.turn_date(84) <= date(1908, 11, 14) < sim.turn_date(85))
check("T92 contains inauguration 1909-01-28",
      sim.turn_date(92) <= date(1909, 1, 28) < sim.turn_date(93))

# 开局
g = fresh()
check("opening resources", (g.money, g.people, g.army, g.diplo) == (45, 55, 30, 30))
check("front start", g.front == 2)

# 希望牌：东方省+哈瓦那动员、民心>=50、拒绝吞并
g = fresh(turn=4, mobilized_oriente=True, mobilized_havana=True,
          refused_annex=True)
check("lay_down ready", g.card_ready("lay_down"))
g2 = fresh(turn=4, mobilized_oriente=True, mobilized_havana=True,
           refused_annex=True, people=49)
check("lay_down blocked by people<50", not g2.card_ready("lay_down"))
before = (g.people, g.army)
check("lay_down plays", g.play_card("lay_down"))
check("lay_down fx people+8 army+8",
      (g.people, g.army) == (before[0] + 8, before[1] + 8))

# 拉美调解：联络两次、金钱>=18、民心>=50，扣钱 15、军事 +20
g = fresh(turn=6, money=20, people=55, latin_contacts=2)
g.cards["lay_down"] = True
check("mediation ready", g.card_ready("mediation"))
before = (g.money, g.army, g.diplo)
check("mediation plays", g.play_card("mediation"))
check("mediation fx", (g.money, g.army, g.diplo)
      == (before[0] - 15, before[1] + 20, before[2] + 3))
g2 = fresh(turn=6, money=17, people=55, latin_contacts=2)
g2.cards["lay_down"] = True
check("mediation blocked by money<18", not g2.card_ready("mediation"))

# 隐藏牌：证据>=3、正面<=3、T72 前
g = fresh(turn=70, evidence_prep=3, front=3)
g.cards["mediation"] = True
check("ledger ready", g.card_ready("ledger"))
g2 = fresh(turn=70, evidence_prep=3, front=4)
g2.cards["mediation"] = True
check("ledger blocked by front>=4", not g2.card_ready("ledger"))
g3 = fresh(turn=73, evidence_prep=3, front=3)
g3.cards["mediation"] = True
check("ledger blocked after T72", not g3.card_ready("ledger"))

# T3 拒绝/接受吞并
g = fresh(turn=3)
check("refuse annex", g.event(True) == "refuse_annex" and g.refused_annex)
g = fresh(turn=3)
check("accept annex loses", g.event(False) == "annexed" and not g.alive)

# T12 被捕关口
g = fresh(turn=12, army=20, people=35)
check("arrested at T12", g.event(True) == "arrested" and not g.alive)
g = fresh(turn=12, army=55, people=55)
check("survive T12", g.event(True).startswith("disarm") and g.alive)

# T72 账本摊牌
g = fresh(turn=72, army=40)
g.cards["ledger"] = True
before = (g.money, g.people, g.diplo)
check("ledger exposed", g.event(True) == "ledger_exposed")
check("ledger fx", (g.money, g.people, g.diplo)
      == (before[0] + 8, before[1] + 8, before[2] + 6))
g = fresh(turn=72, army=55, front=4)
check("audit held by fortress", g.event(True) == "audit_held")
g = fresh(turn=72, army=30, front=2)
check("audit rout", g.event(True) == "audit_rout" and g.alive)

# T84 大选
g = fresh(turn=84, people=50)
check("election won", g.event(True) == "election_won")
g = fresh(turn=84, people=30, diplo=40)
check("election lost branch", g.event(True) == "election_lost" and g.alive)

# 绝境求生：救金钱/民心，一局一次，T92 禁用
g = fresh(turn=10, money=-3, people=50)
g.check_fail()
check("rescue money", g.alive and g.money == 0 and g.rescue_used)
g = fresh(turn=92, money=-3, people=50)
g.check_fail()
check("rescue banned T92", not g.alive and g.death_cause == "bankrupt")
g = fresh(turn=10, army=-1)
g.check_fail()
check("rescue does not save army", not g.alive)

# 评级线 295/243（最优 347 x 85%/70%），短板降一档
check("grade high", sim.grade(334, 50, 50, 50, 50) == "根基已固")
check("grade high-1", sim.grade(333, 50, 50, 50, 50) == "勉强稳住")
check("grade mid", sim.grade(275, 50, 50, 50, 50) == "勉强稳住")
check("grade low", sim.grade(274, 50, 50, 50, 50) == "根基不稳")
check("grade short-board", sim.grade(334, 50, 50, 50, 10) == "勉强稳住")

# 尾声：军事定规模，外交定保住（>=30 全保，>=18 少一档，<18 到手又丢了）
g = fresh(army=80, diplo=40)
check("epilogue best", g.epilogue("expel") == ("大仇得报", 15))
g = fresh(army=80, diplo=20)
check("epilogue mid", g.epilogue("expel") == ("驱逐主力", 10))
g = fresh(army=80, diplo=10)
check("epilogue lost", g.epilogue("expel") == ("到手又丢了", 0))
g = fresh(army=20, diplo=40)
check("epilogue empty", g.epilogue("expel") == ("空手而归", 0))
check("epilogue consolidate", g.epilogue("consolidate") == ("全身而退", 0))

# 非法行动类别
g = fresh()
try:
    g.play_turn({"internal": "drill", "military": "drill", "diplo": "latin"})
    check("illegal action rejected", False)
except ValueError:
    check("illegal action rejected", True)

# 完整对局冒烟
for strategy in sim.REASONABLE + ["no_cards", "random"]:
    r = sim.run_game(strategy, 7)
    check(f"smoke {strategy}", isinstance(r["survived"], bool))


# ---- 行动随回合变化（复制第 1 关 v2.8）test_v25_turn_varying_actions
check("tobacco_smuggling locked before unlock", not sim.action_unlocked("tobacco_smuggling", 29))
check("tobacco_smuggling unlock boundary", sim.action_unlocked("tobacco_smuggling", 30))
check("tobacco_smuggling unlocked later", sim.action_unlocked("tobacco_smuggling", 92))
check("spanish_exiles locked before unlock", not sim.action_unlocked("spanish_exiles", 53))
check("spanish_exiles unlock boundary", sim.action_unlocked("spanish_exiles", 54))
check("spanish_exiles unlocked later", sim.action_unlocked("spanish_exiles", 92))
check("patrol open before lock", sim.action_unlocked("patrol", 41))
check("patrol lock boundary", not sim.action_unlocked("patrol", 42))
check("patrol locked end", not sim.action_unlocked("patrol", 45))
check("patrol reopen boundary", sim.action_unlocked("patrol", 46))
check("raid_supply fx before window", sim.effective_fx("raid_supply", 53) == [3, -1, 2, -2])
check("raid_supply fx boundary", sim.effective_fx("raid_supply", 54) == [2, -1, 2, -2])
check("raid_supply fx after window", sim.effective_fx("raid_supply", 68) == [3, -1, 2, -2])
check("drill fx before window", sim.effective_fx("drill", 65) == [-3, 0, 4, 0])
check("drill fx boundary", sim.effective_fx("drill", 66) == [-3, 0, 3, 0])
check("drill fx after window", sim.effective_fx("drill", 78) == [-3, 0, 4, 0])
check("arms_cache fx before window", sim.effective_fx("arms_cache", 71) == [-6, 0, 5, 0])
check("arms_cache fx boundary", sim.effective_fx("arms_cache", 72) == [-7, 0, 5, 0])
check("arms_cache fx after window", sim.effective_fx("arms_cache", 84) == [-6, 0, 5, 0])
check("raid_supply name before", sim.action_display_name("raid_supply", 53) == "袭扰占领军补给线")
check("raid_supply name in window", sim.action_display_name("raid_supply", 54) == "袭扰换防车队")
check("raid_supply name after", sim.action_display_name("raid_supply", 68) == "袭扰占领军补给线")
check("drill name before", sim.action_display_name("drill", 65) == "操练自由派民兵")
check("drill name in window", sim.action_display_name("drill", 66) == "大选民兵整训")
check("drill name after", sim.action_display_name("drill", 78) == "操练自由派民兵")
check("arms_cache name before", sim.action_display_name("arms_cache", 71) == "秘密军火储备")
check("arms_cache name in window", sim.action_display_name("arms_cache", 72) == "审计后军火储备")
check("arms_cache name after", sim.action_display_name("arms_cache", 84) == "秘密军火储备")
frozen = all(
    sim.action_unlocked(a["id"], t) == (a["id"] not in sim.ACTION_UNLOCK_TURN)
    and sim.effective_fx(a["id"], t) == list(a["fx"]) or a["id"] in ['sugar_trade']
    for t in (1, 12) for cat in sim.ACTIONS.values() for a in cat
    if a["id"] not in ['sugar_trade'])
check("chapter1 frozen", frozen)
check("card prereq never locked", all(
    sim.action_unlocked(aid, t)
    for aid in ['mobilize_oriente', 'mobilize_havana', 'latin', 'evidence_prep']
    for t in range(1, 93)))
check("each column >=3 options", all(
    sum(1 for a in acts if sim.action_unlocked(a["id"], t)) >= 3
    for t in range(1, 93) for acts in sim.ACTIONS.values()))
check("tobacco_smuggling weaker than sugar_trade", all(
    x <= y for x, y in zip(sim.effective_fx("tobacco_smuggling", 30),
                           sim.effective_fx("sugar_trade", 30))))
check("spanish_exiles weaker than press", all(
    x <= y for x, y in zip(sim.effective_fx("spanish_exiles", 54),
                           sim.effective_fx("press", 54))))
g = fresh(21); g.turn = 42
try:
    g.play_turn({'internal': 'relief', 'military': 'patrol', 'diplo': 'negotiate'})
    check("locked action raises", False)
except ValueError:
    check("locked action raises", True)
check("chapter names", sim.chapter_of(1) == "起义与占领" and sim.chapter_of(92) == "审计摊牌与就职")

print()
if FAILED:
    print(f"{len(FAILED)} FAILED: {FAILED}")
    sys.exit(1)
print("ALL PASS")
