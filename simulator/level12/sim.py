#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《向美国复仇》第 12 关：伊拉克 1988-1991（噩梦难度）平衡模拟器。

规则口径与网页原型 prototype/level12-iraq/index.html 保持一致
（同一套行动表、事件表、三张牌、装备升级、绝境求生、尾声）。
改数值时两边一起改，并重跑 run_all。

- 外交开局 20 是全游戏最低；金钱开局 60、军事 55。
- T1 = 1988-08-20（两伊战争结束），10 天/回合，共 97 回合，
  T72 入侵科威特、T89 多国部队空袭、T92 地面战，
  活到 T97（1991-04-11 正式停火）通关。丢科威特不算输。
- 开局：金钱 60 / 民心 50 / 军事 55 / 外交 20，正面防线 2/5，装备 0/3。
- 装备升级：依次解锁 防空导弹 → 飞毛腿导弹 → 地下掩体，
  每级战役有效军事 +2。
- 每回合内政 + 军事 + 外交各选 1 个行动；卡牌不占行动点。
- 赢：政权活到 1991-04-11 停火，巴格达与统治者 intact。
- 输：金钱 <0、民心 <=0、军事 <0、外交 <0、事件中有效军事过低
  导致政府崩溃/首都陷落、T3 接受美国投降/和约提议。
- 绝境求生：一局一次，T97 禁用，只救金钱/民心崩盘。
- 不拿牌存活 0% 接受，牌链是入场券（任务书已定）。
- 尾声 T98-T101「俘获联军飞行员」：一次决断，军事定俘获规模，
  外交定能否保住成果，尾声分不计入主线评级。
- 评级线按系列方法：低噪声近最优最高合计的 85%/70%（见 balance-report）。

用法：
    python3 sim.py --strategy balanced --games 3000 --seed 0
    python3 sim.py --all --games 3000 --seed 0 --json run_all_3k.json
"""
import argparse
import json
import random
import statistics
from collections import Counter
from datetime import date, timedelta

NUM_TURNS = 97
START_DATE = date(1988, 8, 20)
INITIAL = {"money": 60, "people": 50, "army": 55, "diplo": 20}
FRONT_START = 2
FRONT_MAX = 5
TECH_NAMES = ["防空导弹", "飞毛腿导弹", "地下掩体"]
TECH_MAX = 3

# ---------------------------------------------------------------- 行动表
# fx 顺序：money, people, army, diplo
ACTIONS = {
    "internal": [
        {"id": "tax",            "name": "石油税收与征粮",   "fx": (7, -2, 0, 0)},
        {"id": "relief",         "name": "战后重建与补贴",   "fx": (-6, 7, 0, 0)},
        {"id": "mobilize_north", "name": "动员巴格达与中部",     "fx": (-3, -1, 4, 0)},
        {"id": "mobilize_south", "name": "动员南方各省",   "fx": (-4, 1, 3, 0)},
        {"id": "industry",       "name": "石油出口",   "fx": (6, 0, 0, -1)},
        {"id": "oil_smuggling", "name": "石油走私", "fx": (1, -3, 0, -3)},  # 新增 T20 解锁
    ],
    "military": [
        {"id": "drill",       "name": "整训正规军",       "fx": (-3, 0, 4, 0)},
        {"id": "fortify",     "name": "加固正面防线",     "fx": (-6, 1, 2, 0)},
        {"id": "raid_supply", "name": "边境袭扰",   "fx": (3, -1, 2, -2)},
        {"id": "oil_prep", "name": "油井爆破准备",   "fx": (-5, 0, 1, 0)},
        {"id": "upgrade",     "name": "军事升级（装备）", "fx": (-6, 0, 4, 0)},
    ],
    "diplo": [
        {"id": "arab",     "name": "联络阿拉伯国家",         "fx": (-3, 0, 1, 3)},
        {"id": "soviet",      "name": "争取苏联军援",     "fx": (-3, 0, 1, 3)},
        {"id": "negotiate",  "name": "与华盛顿交涉",     "fx": (2, -1, 0, 3)},
        {"id": "un",         "name": "阿拉伯舆论与媒体",     "fx": (-3, 1, 0, 2)},
        {"id": "intel",      "name": "情报网",           "fx": (-3, 0, 1, 2)},
        {"id": "gulf_merchants", "name": "联络海湾商人", "fx": (-4, 0, 0, 1)},  # 新增 T40 解锁
    ],
}
ACTION_BY_ID = {a["id"]: a for cat in ACTIONS.values() for a in cat}
ACTION_CATEGORY = {a["id"]: cat for cat, acts in ACTIONS.items() for a in acts}

SHOCKS = [
    (0.15, "supply_shortage", (-5, 0, 0, 0)),
    (0.25, "disease",         (0, -4, -3, 0)),
    (0.32, "harvest",         (5, 2, 0, 0)),
    (0.39, "volunteers",      (0, 1, 3, 0)),
    (0.47, "desertion",       (0, -2, -4, 0)),
]

CARD_NAMES = {
    "guard": "共和国卫队（希望牌）",
    "scud": "飞毛腿袭击以色列",
    "oil": "点燃油井（隐藏牌）",
}

# ------------------------------------------------- 行动随回合变化（复制第 1 关 v2.8）
CHAPTERS = [
    (1, 19, "两伊战后与准备"),
    (20, 39, "油价下跌与欧佩克"),
    (40, 71, "配额谈判与债务危机"),
    (72, 97, "入侵、制裁、空袭与停火"),
]
ACTION_UNLOCK_TURN = {
    "oil_smuggling": 20,  # 油价下跌与配额压力下，石油走私兴起
    "gulf_merchants": 40,  # 配额谈判期海湾商人成为外交后备
}
ACTION_LOCK_WINDOWS = {
    "industry": (80, 83),  # 联合国最后通牒后制裁封锁，石油出口中断
}
ACTION_FX_WINDOWS = {
    "drill": (72, 81, 0, -1),  # 制裁阶段装备维护困难，整训成本上升,
}
ACTION_RENAME_WINDOWS = {
    "drill": (72, 81, "制裁下整训"),
}


def chapter_of(turn):
    for lo, hi, name in CHAPTERS:
        if lo <= turn <= hi:
            return name
    return ""


def action_unlocked(action_id, turn, state=None):
    unlock = ACTION_UNLOCK_TURN.get(action_id)
    if unlock is not None and turn < unlock:
        return False
    lock = ACTION_LOCK_WINDOWS.get(action_id)
    if lock is not None and lock[0] <= turn <= lock[1]:
        return False
    return True


def action_display_name(action_id, turn):
    rename = ACTION_RENAME_WINDOWS.get(action_id)
    if rename is not None and rename[0] <= turn <= rename[1]:
        return rename[2]
    return ACTION_BY_ID[action_id]["name"]


def effective_fx(action_id, turn):
    """返回基础 fx 的副本再改窗口差额（一个数字）。"""
    fx = list(ACTION_BY_ID[action_id]["fx"])
    if action_id == "industry" and turn >= 72:
        fx[0] = 3  # 基线规则（非本次改动）
    window = ACTION_FX_WINDOWS.get(action_id)
    if window is not None and window[0] <= turn <= window[1]:
        fx[window[2]] += window[3]
    return fx



def turn_date(turn):
    return START_DATE + timedelta(days=(turn - 1) * 10)


def is_winter(turn):
    """雨季（5-10 月）：小道泥泞，民心与补给更吃紧。"""
    return turn_date(turn).month in (5, 6, 7, 8, 9, 10)


def upkeep(turn):
    """每回合消耗。噩梦难度：外交开局 20 全游戏最低；
    T72 入侵科威特后制裁阶段消耗加重，T89 空袭后最重。"""
    if turn >= 89:
        return (-6, -1, -4, -1)
    if turn >= 72:
        return (-7, -1, -2, -1)
    if is_winter(turn):
        return (-4, -1, -2, 0)
    return (-4, -1, -2, 0)


class Game:
    def __init__(self, rng):
        self.rng = rng
        self.turn = 1
        self.money, self.people, self.army, self.diplo = (
            INITIAL["money"], INITIAL["people"], INITIAL["army"], INITIAL["diplo"])
        self.front = FRONT_START
        self.tech = 0
        self.mobilized_north = False
        self.mobilized_south = False
        self.refused_peace = False
        self.arab_contacts = 0
        self.oil_prep = 0
        self.cards = {"guard": False, "scud": False, "oil": False}
        self.card_turns = {}
        self.captured = False
        self.rescue_used = False
        self.rescue_turn = None
        self.alive = True
        self.death_turn = None
        self.death_cause = None
        self.action_counts = Counter()
        self.log = []

    def apply(self, fx):
        self.money += fx[0]
        self.people += fx[1]
        self.army += fx[2]
        self.diplo += fx[3]

    def clamp(self):
        self.money = min(100, self.money)
        self.people = min(100, self.people)
        self.army = min(100, self.army)
        self.diplo = min(100, self.diplo)

    def total(self):
        return self.money + self.people + self.army + self.diplo

    def effective_army(self):
        return self.army + self.tech * 2

    def state(self):
        return {
            "turn": self.turn, "date": turn_date(self.turn).isoformat(),
            "money": self.money, "people": self.people,
            "army": self.army, "diplo": self.diplo,
            "front": self.front, "tech": self.tech,
            "effective_army": self.effective_army(),
            "mobilized_north": self.mobilized_north,
            "mobilized_south": self.mobilized_south,
            "refused_peace": self.refused_peace,
            "arab_contacts": self.arab_contacts,
            "oil_prep": self.oil_prep,
            "cards": dict(self.cards),
            "rescue_used": self.rescue_used,
        }

    # ------------------------------------------------------------ 卡牌
    def card_ready(self, card):
        if self.cards[card]:
            return False
        if card == "guard":
            return (self.mobilized_north and self.mobilized_south
                    and self.people >= 50 and self.refused_peace)
        if card == "scud":
            return (self.cards["guard"] and self.arab_contacts >= 2
                    and self.money >= 20 and self.people >= 50)
        if card == "oil":
            return (self.cards["guard"] and self.oil_prep >= 3
                    and self.front <= 3 and self.turn <= 92
                    and not self.captured)
        return False

    def play_card(self, card):
        if not self.card_ready(card):
            return False
        self.cards[card] = True
        if card == "guard":
            self.apply((0, 8, 8, 0))
        elif card == "scud":
            self.apply((-18, 0, 20, 2))
        elif card == "oil":
            self.apply((0, 5, 5, 0))
        self.clamp()
        return True

    def battle(self, name, need_good, need_ok, good_fx, ok_fx, bad_fx,
               capital_floor=None):
        eff = self.effective_army()
        if capital_floor is not None and eff < capital_floor:
            self.captured = True
            self.die("government_collapse")
            return "capital"
        if eff >= need_good:
            self.apply(good_fx)
            return "good"
        if eff >= need_ok:
            fx = list(ok_fx)
            if self.cards["guard"] or self.cards["scud"]:
                fx[2] += 2   # 军事压力减轻，苦战损失更小
            self.apply(tuple(fx))
            return "ok"
        self.apply(bad_fx)
        return "bad"

    def event(self, choice_refuse=True):
        t = self.turn
        if t == 3:
            if choice_refuse:
                self.refused_peace = True
                self.apply((0, 3, 0, -2))
                return "refuse_peace"
            self.die("surrendered")
            return "surrendered"
        if t == 20:
            self.apply((-6, -2, 0, 0))
            return "oil_price_drop"
        if t == 40:
            if self.diplo >= 30:
                self.apply((4, 2, 0, 2))
                return "opec_good"
            self.apply((-4, -2, 0, -2))
            return "opec_weak"
        if t == 60:
            self.apply((-8, -3, 0, -2))
            return "debt_crisis"
        if t == 72:
            self.apply((10, 5, 0, -8))
            return "invade_kuwait"
        if t == 80:
            if self.diplo >= 35:
                self.apply((0, 3, 0, 4))
                return "un_deadline_good"
            self.apply((0, -3, 0, -4))
            return "un_deadline_weak"
        if t == 89:
            r = self.battle("air_war", 58, 46, (0, 3, -4, 0), (0, -3, -7, 0),
                            (0, -7, -10, 0), capital_floor=24)
            return f"air_war_{r}"
        if t == 90:
            if self.cards["scud"]:
                self.apply((0, 4, -2, 5))
                return "scud_strike"
            r = self.battle("khafji", 58, 46, (0, 3, -4, 0), (0, -3, -7, 0),
                            (0, -6, -10, 0), capital_floor=26)
            return f"khafji_{r}"
        if t == 92:
            if self.cards["oil"]:
                if self.effective_army() < 20:
                    self.captured = True
                    self.die("government_collapse")
                    return "collapse"
                self.apply((6, 8, -6, 6))
                return "oil_fires"
            score = self.effective_army() + self.front * 8
            if self.front >= 4 and self.effective_army() >= 60:
                self.apply((0, 5, -6, 0))
                return "ground_held"
            if score >= 100:
                self.apply((0, 3, -9, 0))
                self.front = max(0, self.front - 1)
                return "ground_costly"
            self.apply((0, -8, -11, 0))
            self.front = max(0, self.front - 1)
            return "ground_rout"
        if t == 93:
            if self.diplo >= 30:
                self.apply((0, 4, 0, 4))
                return "ceasefire_good"
            self.apply((0, -3, 0, -3))
            return "ceasefire_weak"
        return None

    def die(self, cause):
        self.alive = False
        self.death_cause = cause
        self.death_turn = self.turn

    def check_fail(self):
        if not self.alive:
            return
        money_dead = self.money < 0
        people_dead = self.people <= 0
        if (money_dead or people_dead) and not self.rescue_used \
                and self.turn < NUM_TURNS:
            self.rescue_used = True
            self.rescue_turn = self.turn
            if money_dead and people_dead:
                self.money = 0
                self.people = 1
            elif money_dead:
                self.money = 0
                self.people = max(1, self.people - 2)
            else:
                self.people = 1
                self.money = max(0, self.money - 2)
            money_dead = self.money < 0
            people_dead = self.people <= 0
        if money_dead:
            self.die("bankrupt")
        elif people_dead:
            self.die("people_collapse")
        elif self.army < 0:
            self.die("army_collapse")
        elif self.diplo < 0:
            self.die("diplo_collapse")

    # ------------------------------------------------------------ 回合
    def play_turn(self, picks, choice_refuse=True):
        assert self.alive and self.turn <= NUM_TURNS
        for cat in ("internal", "military", "diplo"):
            aid = picks[cat]
            if ACTION_CATEGORY.get(aid) != cat:
                raise ValueError(f"turn {self.turn}: {aid} is not a {cat} action")
            if not action_unlocked(aid, self.turn, self):
                raise ValueError(f"turn {self.turn}: {aid} is locked")
            self.action_counts[aid] += 1
            fx = effective_fx(aid, self.turn)
            if aid == "upgrade" and self.tech >= TECH_MAX:
                fx = [-3, 0, 3, 0]
            self.apply(tuple(fx))
            if aid == "mobilize_north":
                self.mobilized_north = True
            elif aid == "mobilize_south":
                self.mobilized_south = True
            elif aid == "fortify":
                self.front = min(FRONT_MAX, self.front + 1)
            elif aid == "oil_prep":
                self.oil_prep += 1
            elif aid == "upgrade":
                if self.tech < TECH_MAX:
                    self.tech += 1
            elif aid == "arab":
                self.arab_contacts += 1
            elif aid == "raid_supply":
                if self.rng.random() < 0.25:
                    self.apply((0, 0, -5, 0))
                elif self.cards["guard"]:
                    self.apply((2, 0, 0, 0))   # 小道掩护下缴获更多
            elif aid == "negotiate":
                if self.rng.random() < 0.20:
                    self.apply((0, 0, 0, -4))
        # 卡牌持续效果
        if self.cards["guard"] and self.turn % 4 == 0:
            if self.rng.random() < 0.7:
                self.apply((0, 1, 2, 0))       # 小道补给与新部队加入
        if self.cards["scud"] and self.turn % 6 == 0:
            # 依赖苏联的代价：防空维护持续支出
            self.apply((-2, 0, 2, 0))
        self.apply(upkeep(self.turn))
        roll = self.rng.random()
        for cap, _sid, fx in SHOCKS:
            if roll < cap:
                self.apply(fx)
                break
        self.event(choice_refuse=choice_refuse)
        self.check_fail()
        self.clamp()
        if self.alive:
            self.turn += 1

    # ------------------------------------------------------------ 尾声
    def epilogue(self, choice="capture"):
        """T113-T116 俘获美国飞行员：一次决断。返回 (评级, 尾声分)。"""
        if choice == "consolidate":
            return ("全身而退", 0)
        if self.army >= 75:
            scale = 3
        elif self.army >= 55:
            scale = 2
        elif self.army >= 35:
            scale = 1
        else:
            scale = 0
        if scale == 0:
            return ("空手而归", 0)
        if self.diplo >= 48:
            kept = scale
        elif self.diplo >= 32:
            kept = max(1, scale - 1)
        else:
            return ("到手又丢了", 0)
        score = kept * 5
        grade = {3: "大仇得报", 2: "俘获主力", 1: "留了个念想"}[kept]
        return (grade, score)


def grade(total, money, people, army, diplo, lines=(327, 269)):
    """评级线按系列方法定：低噪声近最优最高合计的 85%/70%。
    lines 在平衡验证后填入。短板只降一档。"""
    hi, lo = lines
    if total >= hi:
        g = 2
    elif total >= lo:
        g = 1
    else:
        g = 0
    if money < 1 or people < 20 or army < 20 or diplo < 20:
        g = max(0, g - 1)
    return ("根基不稳", "勉强稳住", "根基已固")[g]


# ---------------------------------------------------------------- 打法
PERSONAS = {
    "balanced":       dict(w=(1.0, 1.1, 1.0, 0.9), noise=2.0, cards=True,  front_target=3, trap=True),
    "guard_first": dict(w=(0.95, 1.15, 1.05, 0.9), noise=1.7, cards=True, front_target=3, trap=True),
    "front_fortress": dict(w=(1.05, 1.0, 1.0, 0.8), noise=2.1, cards=True,  front_target=5, trap=False),
    "tech_rush":      dict(w=(1.05, 1.0, 1.1, 0.85), noise=2.0, cards=True, front_target=4, trap=False),
    "people_first":   dict(w=(1.05, 1.2, 0.9, 0.85), noise=2.1, cards=True,  front_target=3, trap=True),
    "army_rush":      dict(w=(1.0, 1.05, 1.2, 0.8), noise=2.2, cards=True,  front_target=4, trap=False),
    "no_cards":       dict(w=(1.0, 1.1, 1.0, 0.9), noise=2.0, cards=False, front_target=4, trap=False),
}
REASONABLE = ["balanced", "guard_first", "front_fortress",
              "tech_rush", "people_first", "army_rush"]


def choose_actions(game, persona, rng):
    cfg = PERSONAS[persona]
    picks = {}
    deficit = {
        "money": 1.8 if game.money < 20 else (0.6 if game.money > 70 else 1.0),
        "people": 1.9 if game.people < 40 else (0.6 if game.people > 75 else 1.0),
        "army": 1.5 if game.army < 50 else (0.55 if game.army > 85 else 1.0),
        "diplo": 1.4 if game.diplo < 35 else (0.5 if game.diplo > 75 else 0.9),
    }
    weights = [cfg["w"][i] * deficit[k]
               for i, k in enumerate(("money", "people", "army", "diplo"))]
    for cat, acts in ACTIONS.items():
        best, best_score = None, None
        for a in acts:
            if not action_unlocked(a["id"], game.turn, game):
                continue
            fx = effective_fx(a["id"], game.turn)
            if a["id"] == "upgrade" and game.tech >= TECH_MAX:
                fx = [-3, 0, 3, 0]
            score = sum(weights[i] * fx[i] for i in range(4))
            if cfg["cards"] and game.turn <= 20:
                if a["id"] == "mobilize_north" and not game.mobilized_north:
                    score += 16
                if a["id"] == "mobilize_south" and not game.mobilized_south:
                    score += 16
                if a["id"] == "arab" and game.arab_contacts < 2:
                    score += 16
            if cfg["cards"] and not game.cards["guard"] and game.people < 60:
                if a["id"] == "relief":
                    score += 10
                if a["id"] == "tax":
                    score -= 6
            if a["id"] == "fortify":
                if game.front < cfg["front_target"] and game.turn < 92:
                    score += 8
                elif game.front >= FRONT_MAX:
                    score -= 8
                if cfg["trap"] and game.front >= 3:
                    score -= 12
            if a["id"] == "oil_prep":
                if cfg["trap"] and game.oil_prep < 3 and 40 <= game.turn < 92:
                    score += 22
                elif game.oil_prep >= 3:
                    score -= 6
            if a["id"] == "upgrade":
                if game.tech < TECH_MAX:
                    score += 6 if persona == "tech_rush" else 3
                else:
                    score -= 4
            score += rng.gauss(0, cfg["noise"])
            if best_score is None or score > best_score:
                best, best_score = a["id"], score
        picks[cat] = best
    return picks


def run_game(strategy, seed):
    rng = random.Random(seed)
    game = Game(rng)
    while game.alive and game.turn <= NUM_TURNS:
        if strategy == "random":
            picks = {cat: rng.choice(
                [a for a in acts if action_unlocked(a["id"], game.turn, game)])["id"]
                for cat, acts in ACTIONS.items()}
            for card in ("guard", "scud", "oil"):
                if game.card_ready(card) and rng.random() < 0.5:
                    game.play_card(card)
            refuse = rng.random() >= 0.1
        else:
            if PERSONAS[strategy]["cards"]:
                for card in ("guard", "scud", "oil"):
                    if game.card_ready(card):
                        game.play_card(card)
            picks = choose_actions(game, strategy, rng)
            refuse = True
        game.play_turn(picks, choice_refuse=refuse)
    survived = game.alive and game.turn > NUM_TURNS
    result = {
        "strategy": strategy, "seed": seed, "survived": survived,
        "death_turn": game.death_turn, "death_cause": game.death_cause,
        "final": {"money": game.money, "people": game.people,
                  "army": game.army, "diplo": game.diplo},
        "total": game.total(),
        "cards": dict(game.cards), "card_turns": dict(game.card_turns),
        "front": game.front, "tech": game.tech,
        "oil_prep": game.oil_prep,
        "rescue_used": game.rescue_used,
        "actions": dict(game.action_counts),
    }
    if survived:
        choice = "capture" if game.army >= 40 else "consolidate"
        g, score = game.epilogue(choice)
        result["epilogue"] = {"choice": choice, "grade": g, "score": score}
    return result


def summarize(strategy, games, seed0, results=None):
    if results is None:
        results = [run_game(strategy, seed0 + i) for i in range(games)]
    survivors = [r for r in results if r["survived"]]
    deaths = [r for r in results if not r["survived"]]
    surv_actions = Counter()
    for r in survivors:
        surv_actions.update(r["actions"].keys())
    summary = {
        "strategy": strategy, "games": games,
        "survived": len(survivors),
        "survival_rate": round(len(survivors) / games, 4) if games else 0,
        "death_causes": dict(Counter(r["death_cause"] for r in deaths)),
        "median_death_turn": (statistics.median(
            [r["death_turn"] for r in deaths]) if deaths else None),
        "card_rates": {
            c: round(sum(1 for r in results if r["cards"][c]) / games, 4)
            for c in ("guard", "scud", "oil")},
        "card_rates_survivors": {
            c: (round(sum(1 for r in survivors if r["cards"][c])
                      / len(survivors), 4) if survivors else None)
            for c in ("guard", "scud", "oil")},
        "actions_in_survivors": sorted(surv_actions.keys()),
        "action_count_in_survivors": len(surv_actions),
        "survivor_total_mean": (round(statistics.mean(
            [r["total"] for r in survivors]), 1) if survivors else None),
        "survivor_total_max": (max(r["total"] for r in survivors)
                               if survivors else None),
        "survivor_final_mean": (
            {k: round(statistics.mean([r["final"][k] for r in survivors]), 1)
             for k in ("money", "people", "army", "diplo")}
            if survivors else None),
        "rescue_rate": round(
            sum(1 for r in results if r["rescue_used"]) / games, 4),
        "epilogue_grades": dict(Counter(
            r["epilogue"]["grade"] for r in survivors)),
    }
    return summary


def main():
    ap = argparse.ArgumentParser(description="第 10 关越南模拟器")
    ap.add_argument("--strategy", default="balanced",
                    choices=list(PERSONAS) + ["random"])
    ap.add_argument("--all", action="store_true", help="跑全部打法")
    ap.add_argument("--games", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--json", default=None, help="把汇总写入该 JSON 文件")
    args = ap.parse_args()

    strategies = (REASONABLE + ["no_cards", "random"]) if args.all \
        else [args.strategy]
    summaries = [summarize(s, args.games, args.seed) for s in strategies]
    reasonable = [s for s in summaries if s["strategy"] in REASONABLE]
    report = {"games_per_strategy": args.games, "seed": args.seed,
              "strategies": summaries}
    if reasonable:
        tot_games = sum(s["games"] for s in reasonable)
        tot_surv = sum(s["survived"] for s in reasonable)
        report["reasonable_aggregate"] = {
            "strategies": REASONABLE, "games": tot_games,
            "survived": tot_surv,
            "survival_rate": round(tot_surv / tot_games, 4),
            "card_rates": {
                c: round(sum(s["card_rates"][c] * s["games"]
                             for s in reasonable) / tot_games, 4)
                for c in ("guard", "scud", "oil")},
            "actions_in_survivors": sorted(set().union(
                *[set(s["actions_in_survivors"]) for s in reasonable])),
        }
        report["reasonable_aggregate"]["action_count_in_survivors"] = len(
            report["reasonable_aggregate"]["actions_in_survivors"])
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
