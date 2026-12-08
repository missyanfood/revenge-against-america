#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《向美国复仇》第 3 关：加拿大 1812-1814（简单难度）平衡模拟器。

规则口径与网页原型 prototype/index.html 保持一致（同一套行动表、事件表、
三张牌、绝境求生、尾声）。改数值时两边一起改，并重跑 run_all。

- T1 = 1812-06-18（美国宣战），10 天/回合，共 92 回合，
  T92 含 1814-12-24 根特条约。
- 开局：金钱 40 / 民心 60 / 军事 40 / 外交 45，约克防御 2/5，湖区控制 0/3。
- 每回合内政 + 军事 + 外交各选 1 个行动；卡牌不占行动点。
- 输：金钱 <0、民心 <=0、军事 <0、外交 <0、T32 约克被烧、
  战役事件中军事过低导致首都陷落、T2 接受吞并。
- 绝境求生：一局一次，T92 禁用，只救金钱/民心崩盘（同第 1/2 关口径）。
- 尾声 T93-T96「火烧华盛顿」：一次决断，军事定规模与缴获，
  外交定能否安全撤退保住成果，尾声分不计入主线评级。

用法：
    python3 sim.py --strategy balanced --games 5000 --seed 0
    python3 sim.py --all --games 5000 --seed 0 --json run_all.json
"""
import argparse
import json
import random
import statistics
from collections import Counter
from datetime import date, timedelta

NUM_TURNS = 92
START_DATE = date(1812, 6, 18)
INITIAL = {"money": 40, "people": 60, "army": 40, "diplo": 45}
YORK_START = 2
YORK_MAX = 5
LAKE_MAX = 3

# ---------------------------------------------------------------- 行动表
# fx 顺序：money, people, army, diplo
ACTIONS = {
    "internal": [
        {"id": "tax",            "name": "征收土地税",       "fx": (7, -2, 0, 0)},
        {"id": "relief",         "name": "赈济灾民",         "fx": (-6, 7, 0, 0)},
        {"id": "mobilize_upper", "name": "动员上加拿大民兵", "fx": (-3, -1, 4, 0)},
        {"id": "mobilize_lower", "name": "动员下加拿大民兵", "fx": (-4, 1, 3, 0)},
        {"id": "fur_trade",      "name": "毛皮与木材贸易",   "fx": (5, 0, 0, -1)},
    ],
    "military": [
        {"id": "drill",       "name": "操练正规军与民兵", "fx": (-3, 0, 4, 0)},
        {"id": "fortify_york", "name": "加固约克防线",     "fx": (-6, 1, 2, 0)},
        {"id": "patrol",      "name": "边境巡逻",         "fx": (-3, 2, 3, 0)},
        {"id": "raid_supply",  "name": "袭扰美军补给线",   "fx": (3, -1, 2, -2)},
        {"id": "lake_fleet",   "name": "建造湖区舰队",     "fx": (-7, 0, 5, 1)},
    ],
    "diplo": [
        {"id": "london",     "name": "争取伦敦增援",   "fx": (-2, 0, 1, 3)},
        {"id": "tecumseh",   "name": "联络特库姆塞",   "fx": (-3, 0, 2, 2)},
        {"id": "intel",      "name": "情报网与假情报", "fx": (-3, 0, 1, 2)},
        {"id": "negotiate",  "name": "与美方试探谈判", "fx": (2, -1, 0, 3)},
        {"id": "gifts",      "name": "土著礼物与给养", "fx": (-5, 1, 3, 1)},
    ],
}
ACTION_BY_ID = {a["id"]: a for cat in ACTIONS.values() for a in cat}
ACTION_CATEGORY = {a["id"]: cat for cat, acts in ACTIONS.items() for a in acts}

# 随机冲击（每回合掷一次）：(概率上限, id, fx)
SHOCKS = [
    (0.15, "supply_shortage", (-5, 0, 0, 0)),
    (0.25, "disease",         (0, -4, -3, 0)),
    (0.32, "good_harvest",    (4, 2, 0, 0)),
    (0.39, "volunteers",      (0, 1, 3, 0)),
    (0.47, "desertion",       (0, -2, -4, 0)),
]

CARD_NAMES = {
    "militia": "民兵动员（希望牌）",
    "alliance": "土著联盟",
    "bluff": "布洛克虚张声势（隐藏牌）",
}


def turn_date(turn):
    return START_DATE + timedelta(days=(turn - 1) * 10)


def is_winter(turn):
    return turn_date(turn).month in (12, 1, 2)


def upkeep(turn):
    """每回合战争消耗：军饷、民心磨损、军队损耗、外交维护。
    冬季民心掉得快；1814 年战役季（T62 起）全面加重。"""
    if is_winter(turn):
        return (-2, -2, -2, -1)
    if turn >= 66:
        return (-5, -2, -2, -1)
    if turn >= 62:
        return (-5, -1, -2, -1)
    return (-4, -1, -2, -1)


class Game:
    def __init__(self, rng):
        self.rng = rng
        self.turn = 1
        self.money, self.people, self.army, self.diplo = (
            INITIAL["money"], INITIAL["people"], INITIAL["army"], INITIAL["diplo"])
        self.york = YORK_START
        self.lake = 0
        self.mobilized_upper = False
        self.mobilized_lower = False
        self.refused_annex = False
        self.tecumseh_contacts = 0
        self.intel_count = 0
        self.gifts_given = 0
        self.cards = {"militia": False, "alliance": False, "bluff": False}
        self.card_turns = {}
        self.alliance_broken = False
        self.pause_turns = 0          # 布洛克牌：美军攻势暂停
        self.detroit = None           # 'bluff' / 'won' / 'stalemate' / 'lost'
        self.york_burned = False
        self.rescue_used = False
        self.rescue_turn = None
        self.alive = True
        self.death_turn = None
        self.death_cause = None
        self.action_counts = Counter()
        self.log = []

    # ------------------------------------------------------------ 工具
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

    def state(self):
        return {
            "turn": self.turn, "date": turn_date(self.turn).isoformat(),
            "money": self.money, "people": self.people,
            "army": self.army, "diplo": self.diplo,
            "york": self.york, "lake": self.lake,
            "mobilized_upper": self.mobilized_upper,
            "mobilized_lower": self.mobilized_lower,
            "refused_annex": self.refused_annex,
            "tecumseh_contacts": self.tecumseh_contacts,
            "intel_count": self.intel_count,
            "gifts_given": self.gifts_given,
            "cards": dict(self.cards),
            "rescue_used": self.rescue_used,
        }

    # ------------------------------------------------------------ 卡牌
    def card_ready(self, card):
        if self.cards[card]:
            return False
        if card == "militia":
            return (self.mobilized_upper and self.mobilized_lower
                    and self.people >= 55 and self.refused_annex)
        if card == "alliance":
            return (self.cards["militia"] and self.tecumseh_contacts >= 2
                    and self.gifts_given >= 1
                    and self.money >= 18 and self.people >= 58)
        if card == "bluff":
            # 隐藏牌：底特律事件（T6 结算）之前打出才有效，
            # 即最晚在 T6 行动阶段打出
            return (self.cards["militia"] and self.cards["alliance"]
                    and self.intel_count >= 2 and self.turn <= 6
                    and self.detroit is None)
        return False

    def play_card(self, card):
        if not self.card_ready(card):
            return False
        self.cards[card] = True
        self.card_turns[card] = self.turn
        if card == "militia":
            self.apply((0, 10, 15, 0))
        elif card == "alliance":
            # 礼物与给养的钱在这里扣（前置要求金钱 >=18）
            self.apply((-15, 0, 20, 2))
        elif card == "bluff":
            self.apply((8, 6, 5, 3))
            self.pause_turns = 3
            self.detroit = "bluff"
        self.clamp()
        return True

    # ------------------------------------------------------------ 事件
    def battle(self, name, need_good, need_ok, good_fx, ok_fx, bad_fx,
               capital_floor=None):
        """战役事件：按军事分三档。军事过低时首都陷落直接输。"""
        if capital_floor is not None and self.army < capital_floor:
            self.die("capital_fall")
            return "capital"
        if self.army >= need_good:
            self.apply(good_fx)
            return "good"
        if self.army >= need_ok:
            # 土著联盟在时，美军补给受威胁，苦战损失减轻
            fx = list(ok_fx)
            if self.cards["alliance"] and not self.alliance_broken:
                fx[2] += 2
            self.apply(tuple(fx))
            return "ok"
        self.apply(bad_fx)
        return "bad"

    def event(self, choice_refuse=True):
        """回合事件，在行动结算之后触发。返回事件 id 或 None。"""
        t = self.turn
        if t == 1:
            self.apply((0, 2, 0, -3))
            return "declaration"
        if t == 2:
            # 赫尔的吞并宣言：拒绝是民兵动员牌的前置
            if choice_refuse:
                self.refused_annex = True
                self.apply((0, 3, 0, -2))
                return "refuse_annex"
            self.die("annexed")
            return "annexed"
        if t == 4:
            if self.army >= 40:
                self.apply((0, 2, 2, 0))
            return "mackinac"
        if t == 6:
            if self.detroit == "bluff":
                return "detroit_bluff"
            r = self.battle("detroit", 50, 38, (4, 4, -2, 0),
                            (0, -2, -5, 0), (0, -6, -9, 0))
            self.detroit = {"good": "won", "ok": "stalemate", "bad": "lost"}[r]
            return "detroit_" + r
        if t == 12:
            # 昆斯顿高地：布洛克阵亡（叙事），入侵是否击退看军事
            r = self.battle("queenston", 55, 42, (0, 5, -4, 0),
                            (0, -2, -7, 0), (0, -7, -10, 0))
            if r == "bad":
                self.york = max(0, self.york - 1)
            self.apply((0, -2, 0, 0))  # 布洛克之死
            return "queenston_" + r
        if t == 16:
            self.apply((-4, -3, 0, 0))
            return "winter_supply"
        if t == 20:
            r = self.battle("frenchtown", 52, 40, (0, 3, -3, 0),
                            (0, -2, -5, 0), (0, -5, -7, 0))
            return "frenchtown_" + r
        if t == 26:
            self.apply((-3, 0, -2, 0))
            return "spring_campaign"
        if t == 32:
            # 约克之战（1813-04-27）：约克被烧即输
            score = self.army + self.york * 8 + self.lake * 5
            if self.york >= 4 and self.army >= 45:
                self.apply((0, 5, -4, 0))
                return "york_held"
            if score >= 90:
                self.apply((0, 3, -6, 0))
                self.york = max(0, self.york - 1)
                return "york_held_costly"
            self.york_burned = True
            self.die("york_burned")
            return "york_burned"
        if t == 36:
            r = self.battle("stoney_creek", 58, 44, (0, 4, -3, 0),
                            (0, -2, -6, 0), (0, -6, -9, 0), capital_floor=22)
            return "stoney_creek_" + r
        if t == 42:
            if self.lake >= 2:
                self.apply((0, 2, 0, 2))
                return "lake_erie_held"
            self.apply((0, -4, -5, -2))
            return "lake_erie_lost"
        if t == 44:
            # 泰晤士河：有土著联盟时特库姆塞的命运看军事
            if self.cards["alliance"] and not self.alliance_broken:
                if self.army >= 60:
                    self.apply((0, 3, -4, 0))
                    return "thames_tecumseh_lives"
                self.alliance_broken = True
                self.apply((0, -5, -8, 0))
                return "thames_tecumseh_dies"
            r = self.battle("thames", 56, 42, (0, 2, -4, 0),
                            (0, -2, -5, 0), (0, -4, -7, 0))
            return "thames_" + r
        if t == 50:
            self.apply((-5, -4, 0, 0))
            return "winter_1813"
        if t == 56:
            if self.diplo >= 55:
                self.apply((4, 0, 6, 0))
                return "london_reinforcements"
            self.apply((0, 0, 2, 0))
            return "london_small"
        if t == 62:
            r = self.battle("chippewa", 60, 46, (0, 3, -4, 0),
                            (0, -2, -7, 0), (0, -6, -10, 0), capital_floor=24)
            return "chippewa_" + r
        if t == 66:
            r = self.battle("lundys_lane", 64, 50, (0, 4, -5, 0),
                            (0, -3, -8, 0), (0, -7, -11, 0), capital_floor=26)
            if r == "bad":
                self.york = max(0, self.york - 1)
            return "lundys_lane_" + r
        if t == 74:
            if self.diplo >= 55:
                self.apply((0, 3, 0, 4))
                return "plattsburgh"
            self.apply((0, 0, 0, -4))
            return "plattsburgh_bad"
        if t == 80:
            # 历史上英军远征军火烧华盛顿的消息传来（尾声的可玩版本在 T93+）
            self.apply((0, 4, 0, -3))
            return "washington_news"
        if t == 86:
            if self.diplo >= 60:
                self.apply((5, 0, 0, 3))
                return "ghent_talks_good"
            self.apply((-3, 0, 0, 0))
            return "ghent_talks_hard"
        if t == 90:
            r = self.battle("final_push", 54, 42, (0, 3, -3, 0),
                            (0, -3, -6, 0), (0, -6, -9, 0), capital_floor=28)
            return "final_push_" + r
        return None

    def die(self, cause):
        self.alive = False
        self.death_turn = self.turn
        self.death_cause = cause

    def check_fail(self):
        if not self.alive:
            return
        money_dead = self.money < 0
        people_dead = self.people <= 0
        if (money_dead or people_dead) and not self.rescue_used \
                and self.turn < NUM_TURNS:
            # 绝境求生（同第 1/2 关口径）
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
        """picks: {'internal': id, 'military': id, 'diplo': id}"""
        assert self.alive and self.turn <= NUM_TURNS
        for cat in ("internal", "military", "diplo"):
            aid = picks[cat]
            if ACTION_CATEGORY.get(aid) != cat:
                raise ValueError(f"turn {self.turn}: {aid} is not a {cat} action")
            self.action_counts[aid] += 1
            fx = list(ACTION_BY_ID[aid]["fx"])
            # 毛皮贸易冬季收益减半
            if aid == "fur_trade" and is_winter(self.turn):
                fx[0] = 2
            self.apply(tuple(fx))
            if aid == "mobilize_upper":
                self.mobilized_upper = True
            elif aid == "mobilize_lower":
                self.mobilized_lower = True
            elif aid == "fortify_york":
                self.york = min(YORK_MAX, self.york + 1)
            elif aid == "lake_fleet":
                self.lake = min(LAKE_MAX, self.lake + 1)
            elif aid == "tecumseh":
                self.tecumseh_contacts += 1
            elif aid == "intel":
                self.intel_count += 1
            elif aid == "gifts":
                self.gifts_given += 1
            elif aid == "raid_supply":
                if self.rng.random() < 0.25:
                    self.apply((0, 0, -5, 0))  # 袭扰队被伏击
                elif self.cards["alliance"] and not self.alliance_broken:
                    self.apply((2, 0, 0, 0))   # 土著向导，缴获更多
            elif aid == "negotiate":
                if self.rng.random() < 0.20:
                    self.apply((0, 0, 0, -4))  # 谈判谈崩
        # 卡牌持续效果
        if self.cards["militia"] and self.turn % 4 == 0:
            if self.rng.random() < 0.7:
                self.apply((0, 1, 2, 0))       # 新民兵加入
        if self.cards["alliance"] and not self.alliance_broken \
                and self.turn % 6 == 0:
            self.apply((0, 0, 2, 0))           # 战士轮换补充
        # 战争消耗（布洛克牌暂停期免）
        if self.pause_turns > 0:
            self.pause_turns -= 1
        else:
            self.apply(upkeep(self.turn))
        # 随机冲击
        roll = self.rng.random()
        for cap, _sid, fx in SHOCKS:
            if roll < cap:
                self.apply(fx)
                break
        # 历史事件
        self.event(choice_refuse=choice_refuse)
        self.check_fail()
        self.clamp()
        if self.alive:
            self.turn += 1

    # ------------------------------------------------------------ 尾声
    def epilogue(self, choice="burn"):
        """T93-T96 火烧华盛顿：一次决断。返回 (评级, 尾声分)。"""
        if choice == "consolidate":
            return ("全身而退", 0)
        # 军事定规模与缴获
        if self.army >= 75:
            scale, loot = 3, 12
        elif self.army >= 55:
            scale, loot = 2, 8
        elif self.army >= 35:
            scale, loot = 1, 4
        else:
            scale, loot = 0, 0
        # 外交定能否安全撤退保住成果
        if scale == 0:
            return ("空手而归", 0)
        if self.diplo >= 55:
            kept = scale
        elif self.diplo >= 35:
            kept = max(1, scale - 1)
        else:
            return ("到手又丢了", 0)
        score = kept * 5
        grade = {3: "大仇得报", 2: "仇报了一半", 1: "留了个念想"}[kept]
        return (grade, score)


def grade(total, money, people, army, diplo, lines=(284, 234)):
    """评级线按系列方法定：低噪声近最优最高合计 334 的 85%/70%
    = 284/234（Kurt 已定，2026-12-08）。短板只降一档。"""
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
# 合理打法 = 带噪声的启发式（模拟真人合理但不完美的决策），
# 不同 persona 的权重与噪声不同。random 是对照组，不算合理打法。

PERSONAS = {
    #            money people army diplo 噪声  抢牌  约克目标
    "balanced":     dict(w=(1.0, 1.1, 1.0, 0.8), noise=2.0, cards=True,  york_target=4),
    "militia_first": dict(w=(0.95, 1.15, 1.05, 0.85), noise=1.7, cards=True,  york_target=4),
    "york_fortress": dict(w=(1.05, 1.0, 1.0, 0.75), noise=2.1, cards=True,  york_target=5),
    "trade_diplo":  dict(w=(1.15, 1.05, 0.85, 1.05), noise=2.2, cards=True,  york_target=4),
    "people_first": dict(w=(1.05, 1.2, 0.9, 0.8), noise=2.1, cards=True,  york_target=4),
    "army_rush":    dict(w=(1.0, 1.05, 1.2, 0.75), noise=2.2, cards=True,  york_target=4),
    "no_cards":     dict(w=(1.0, 1.1, 1.0, 0.8), noise=2.0, cards=False, york_target=4),
}
REASONABLE = ["balanced", "militia_first", "york_fortress",
              "trade_diplo", "people_first", "army_rush"]


def choose_actions(game, persona, rng):
    cfg = PERSONAS[persona]
    picks = {}
    # 动态权重：越缺越值钱
    deficit = {
        "money": 1.8 if game.money < 20 else (0.6 if game.money > 70 else 1.0),
        "people": 1.9 if game.people < 40 else (0.6 if game.people > 75 else 1.0),
        "army": 1.5 if game.army < 48 else (0.55 if game.army > 80 else 1.0),
        "diplo": 1.3 if game.diplo < 38 else (0.5 if game.diplo > 75 else 0.85),
    }
    weights = [cfg["w"][i] * deficit[k]
               for i, k in enumerate(("money", "people", "army", "diplo"))]
    for cat, acts in ACTIONS.items():
        best, best_score = None, None
        for a in acts:
            fx = list(a["fx"])
            if a["id"] == "fur_trade" and is_winter(game.turn):
                fx[0] = 2
            score = sum(weights[i] * fx[i] for i in range(4))
            # 战略加成：牌链、约克、湖区
            if cfg["cards"] and game.turn <= 8:
                if a["id"] == "mobilize_upper" and not game.mobilized_upper:
                    score += 12
                if a["id"] == "mobilize_lower" and not game.mobilized_lower:
                    score += 12
                if a["id"] == "tecumseh" and game.tecumseh_contacts < 2:
                    score += 12
                if a["id"] == "gifts" and game.gifts_given < 1 \
                        and game.turn >= 3:
                    score += 11
                if a["id"] == "intel" and game.intel_count < 2 \
                        and game.turn >= 4:
                    score += 12
            if a["id"] == "fortify_york":
                if game.york < cfg["york_target"] and game.turn < 32:
                    score += 10 if game.turn > 18 else 5
                elif game.york >= YORK_MAX:
                    score -= 8
            if a["id"] == "lake_fleet":
                if game.lake < 2 and 20 <= game.turn < 42:
                    score += 6
                elif game.lake >= LAKE_MAX:
                    score -= 6
            if a["id"] in ("mobilize_upper", "mobilize_lower") \
                    and game.turn > 40:
                score -= 3   # 后期民兵动员边际递减（打法习惯，非规则）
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
            picks = {cat: rng.choice(acts)["id"]
                     for cat, acts in ACTIONS.items()}
            for card in ("militia", "alliance", "bluff"):
                if game.card_ready(card) and rng.random() < 0.5:
                    game.play_card(card)
            refuse = rng.random() >= 0.1
        else:
            if PERSONAS[strategy]["cards"]:
                for card in ("militia", "alliance", "bluff"):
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
        "detroit": game.detroit, "york": game.york, "lake": game.lake,
        "rescue_used": game.rescue_used,
        "actions": dict(game.action_counts),
    }
    if survived:
        choice = "burn" if game.army >= 40 else "consolidate"
        g, score = game.epilogue(choice)
        result["epilogue"] = {"choice": choice, "grade": g, "score": score}
    return result


def summarize(strategy, games, seed0):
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
            for c in ("militia", "alliance", "bluff")},
        "card_rates_survivors": {
            c: (round(sum(1 for r in survivors if r["cards"][c])
                      / len(survivors), 4) if survivors else None)
            for c in ("militia", "alliance", "bluff")},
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
    ap = argparse.ArgumentParser(description="第 3 关加拿大模拟器")
    ap.add_argument("--strategy", default="balanced",
                    choices=list(PERSONAS) + ["random"])
    ap.add_argument("--all", action="store_true", help="跑全部打法")
    ap.add_argument("--games", type=int, default=5000)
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
                for c in ("militia", "alliance", "bluff")},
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
