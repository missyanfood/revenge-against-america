#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
第 7 关束搜索（beam search）：zero 模式下求近最优合计。
zero 模式：随机冲击不触发、袭扰不被伏击、谈判不谈崩、希望牌持续招募不触发。
A1 束对束：改动后宽 5,000/10,000 均须 ≤ 改动前同宽度基线。
评级线 = ⌊新最优×85%⌋ / ⌊新最优×70%⌋（math.floor 下取整，不用 round）。
状态位与 sim.py 对齐；self_check() 把最优路径回放到 sim.Game 核对。
"""
import itertools
import math
import random
from collections import Counter

import sim

CARDS = ['lay_down', 'mediation', 'ledger']
FIELDS = {'mob1': 'mobilized_oriente', 'mob2': 'mobilized_havana', 'refused': 'refused_annex', 'contacts': 'latin_contacts', 'prep': 'evidence_prep', 'captured': 'arrested', 'tech': None}
PERIODIC = [('mediation', 6, (0, 0, 2, 0))]
RAID_LOOT_CARD = 'mediation'
EVENT_TURNS = {2, 3, 66, 6, 8, 72, 42, 12, 20, 84, 54, 88, 90, 30}
MOB_IDS = ['mobilize_oriente', 'mobilize_havana']
FORTIFY_ID = 'fortify_camp'
PREP_ID = 'evidence_prep'
CONTACT_ID = 'latin'
# state: (money, people, army, diplo, front, tech, mob1, mob2, refused,
#         contacts, prep, cards_mask, rescue_used, captured)


def rating_lines(best_total):
    return (math.floor(best_total * 0.85), math.floor(best_total * 0.70))


def _combos(turn):
    cats = []
    for cat in ("internal", "military", "diplo"):
        cats.append([a["id"] for a in sim.ACTIONS[cat]
                     if sim.action_unlocked(a["id"], turn)])
    raw = []
    for picks in itertools.product(*cats):
        fx = [0, 0, 0, 0]
        for aid in picks:
            f = sim.effective_fx(aid, turn)
            for i in range(4):
                fx[i] += f[i]
        flags = tuple(aid in picks for aid in
                      (MOB_IDS[0], MOB_IDS[1], PREP_ID, "upgrade",
                       CONTACT_ID, "raid_supply"))
        raw.append((picks, tuple(fx), flags, FORTIFY_ID in picks))
    combos = []
    for i, (picks, fx, flags, fort) in enumerate(raw):
        dominated = False
        for j, (_p2, fx2, flags2, fort2) in enumerate(raw):
            if i == j or fort != fort2:
                continue
            if all(fx2[k] >= fx[k] for k in range(4)) and \
                    all(flags2[k] >= flags[k] for k in range(6)) and \
                    (fx2 != fx or flags2 != flags):
                dominated = True
                break
        if not dominated:
            combos.append((picks, fx))
    return combos


class _StubRng(random.Random):
    def random(self):
        return 0.99


def _to_game(st, turn, game):
    (money, people, army, diplo, front, tech, mob1, mob2, refused,
     contacts, prep, mask, rescue, captured) = st
    game.turn = turn
    game.money, game.people, game.army, game.diplo = money, people, army, diplo
    game.front = front
    if FIELDS["tech"]:
        game.tech = tech
    setattr(game, FIELDS["mob1"], mob1)
    setattr(game, FIELDS["mob2"], mob2)
    setattr(game, FIELDS["refused"], refused)
    setattr(game, FIELDS["contacts"], contacts)
    setattr(game, FIELDS["prep"], prep)
    game.cards = {c: bool(mask & (1 << i)) for i, c in enumerate(CARDS)}
    game.rescue_used = rescue
    setattr(game, FIELDS["captured"], captured)
    game.alive = True
    game.death_turn = None
    game.death_cause = None
    game.log = []
    return game


def _from_game(game):
    mask = sum((1 << i) for i, c in enumerate(CARDS) if game.cards[c])
    return (game.money, game.people, game.army, game.diplo, game.front,
            game.tech if FIELDS["tech"] else 0,
            getattr(game, FIELDS["mob1"]), getattr(game, FIELDS["mob2"]),
            getattr(game, FIELDS["refused"]),
            getattr(game, FIELDS["contacts"]),
            getattr(game, FIELDS["prep"]), mask, game.rescue_used,
            getattr(game, FIELDS["captured"]))


def beam_search(width=5000):
    init = (sim.INITIAL["money"], sim.INITIAL["people"], sim.INITIAL["army"],
            sim.INITIAL["diplo"], sim.FRONT_START, 0, False, False, False,
            0, 0, 0, False, False)
    layers = [[(init, -1, None, ())]]
    game = sim.Game(_StubRng(0))
    for turn in range(1, sim.NUM_TURNS + 1):
        combos = []
        for picks, fx in _combos(turn):
            flags = 0
            if MOB_IDS[0] in picks: flags |= 1
            if MOB_IDS[1] in picks: flags |= 2
            if FORTIFY_ID in picks: flags |= 4
            if PREP_ID in picks: flags |= 8
            if "upgrade" in picks: flags |= 16
            if CONTACT_ID in picks: flags |= 32
            if "raid_supply" in picks: flags |= 64
            combos.append((picks, fx[0], fx[1], fx[2], fx[3], flags))
        up = sim.upkeep(turn)
        cand = {}
        for idx, (st, _p, _picks, _cards) in enumerate(layers[-1]):
            # 卡牌分支：希望牌/隐藏牌纯正收益自动打；第二张牌分支打/不打
            _to_game(st, turn, game)
            played = []
            if game.card_ready(CARDS[0]):
                game.play_card(CARDS[0]); played.append(CARDS[0])
            base = _from_game(game)
            variants = [(base, tuple(played))]
            _to_game(base, turn, game)
            if game.card_ready(CARDS[1]):
                game.play_card(CARDS[1])
                variants.append((_from_game(game),
                                 tuple(played + [CARDS[1]])))
            ready_variants = []
            for vst, cards_played in variants:
                _to_game(vst, turn, game)
                if game.card_ready(CARDS[2]):
                    game.play_card(CARDS[2])
                    ready_variants.append((_from_game(game),
                                           cards_played + (CARDS[2],)))
                else:
                    ready_variants.append((vst, cards_played))
            for vst, cards_played in ready_variants:
                (money0, people0, army0, diplo0, front0, tech0, mob10, mob20,
                 refused0, contacts0, prep0, mask0, rescue0, captured0) = vst
                for picks, fx0, fx1, fx2, fx3, flags in combos:
                    money = money0 + fx0; people = people0 + fx1
                    army = army0 + fx2; diplo = diplo0 + fx3
                    front, tech, mob1, mob2 = front0, tech0, mob10, mob20
                    contacts, prep = contacts0, prep0
                    if flags & 1: mob1 = True
                    if flags & 2: mob2 = True
                    if flags & 4 and front < sim.FRONT_MAX: front += 1
                    if flags & 8: prep += 1
                    if flags & 16:
                        if tech >= sim.TECH_MAX:
                            money += 3; army -= 1
                        else:
                            tech += 1
                    if flags & 32: contacts += 1
                    if flags & 64 and mask0 & (1 << CARDS.index(RAID_LOOT_CARD)):
                        money += 2
                    for card, period, pfx in PERIODIC:
                        if mask0 & (1 << CARDS.index(card)) and turn % period == 0:
                            money += pfx[0]; people += pfx[1]
                            army += pfx[2]; diplo += pfx[3]
                    money += up[0]; people += up[1]
                    army += up[2]; diplo += up[3]
                    nst = (money, people, army, diplo, front, tech, mob1, mob2,
                           refused0, contacts, prep, mask0, rescue0, captured0)
                    if turn in EVENT_TURNS:
                        _to_game(nst, turn, game)
                        game.event(choice_refuse=True)
                        game.check_fail()
                        game.clamp()
                        if not game.alive:
                            continue
                        nst = _from_game(game)
                    else:
                        rescue = rescue0
                        if (money < 0 or people <= 0) and not rescue                                 and turn < sim.NUM_TURNS:
                            rescue = True
                            if money < 0 and people <= 0:
                                money, people = 0, 1
                            elif money < 0:
                                money, people = 0, max(1, people - 2)
                            else:
                                people, money = 1, max(0, money - 2)
                        if money < 0 or people <= 0 or army < 0 or diplo < 0:
                            continue
                        nst = (min(100, money), min(100, people),
                               min(100, army), min(100, diplo), front, tech,
                               mob1, mob2, refused0, contacts, prep, mask0,
                               rescue, captured0)
                    (money, people, army, diplo, front, tech, mob1, mob2,
                     refused, contacts, prep, mask, rescue, captured) = nst
                    key = (((((((((((front * 4 + tech) * 2 + mob1) * 2 + mob2)
                            * 2 + refused) * 3
                           + (contacts if contacts < 2 else 2)) * 4
                           + (prep if prep < 3 else 3)) * 8 + mask) * 2
                           + rescue) * 17 + money // 6) * 17
                           + people // 6) * 17 + army // 6) * 17 + diplo // 6
                    sc = money + people + army + diplo \
                        + bin(mask).count("1") * 12 + tech * 4 + front * 2
                    if not mask & 1:
                        sc += (6 if mob1 else 0) + (6 if mob2 else 0) \
                            + (6 if refused else 0)
                    elif not mask & 2:
                        sc += (contacts if contacts < 2 else 2) * 5
                    if not mask & 4:
                        sc += (prep if prep < 3 else 3) * 5 \
                            - (10 if front > 3 else 0)
                    if money < 25: sc -= (25 - money) * 0.7
                    if people < 25: sc -= (25 - people) * 0.7
                    if army < 25: sc -= (25 - army) * 0.7
                    if diplo < 25: sc -= (25 - diplo) * 0.7
                    old = cand.get(key)
                    if old is None or sc > old[0]:
                        cand[key] = (sc, nst, idx, picks, cards_played)
        if not cand:
            return {"width": width, "best_total": None, "survived": False}
        ranked = sorted(cand.values(), key=lambda x: -x[0])[:width]
        layers.append([(nst, idx, picks, cards)
                       for _sc, nst, idx, picks, cards in ranked])
    final = layers[-1]
    best_i = max(range(len(final)), key=lambda i: sum(final[i][0][:4]))
    best = final[best_i][0]
    path = []
    i = best_i
    for turn in range(sim.NUM_TURNS, 0, -1):
        st, parent, picks, cards = layers[turn][i]
        path.append((turn, picks, cards))
        i = parent
    path.reverse()
    return {"width": width, "best_total": sum(best[:4]),
            "final": {"money": best[0], "people": best[1],
                      "army": best[2], "diplo": best[3]},
            "cards_mask": best[11], "tech": best[5], "path": path,
            "survived": True}


def self_check(width=200):
    result = beam_search(width)
    if not result["survived"]:
        return False
    game = sim.Game(_StubRng(0))
    for turn, picks, cards in result["path"]:
        for card in cards:
            if not game.play_card(card):
                return False
        game.play_turn({"internal": picks[0], "military": picks[1],
                        "diplo": picks[2]}, choice_refuse=True)
        if not game.alive:
            return False
    return game.total() == result["best_total"]


if __name__ == "__main__":
    import argparse, json
    ap = argparse.ArgumentParser(description="第 7 关束搜索")
    ap.add_argument("--width", type=int, default=5000)
    args = ap.parse_args()
    r = beam_search(args.width)
    r.pop("path", None)
    if r["best_total"] is not None:
        r["rating_lines"] = rating_lines(r["best_total"])
    print(json.dumps(r, ensure_ascii=False, indent=2))
