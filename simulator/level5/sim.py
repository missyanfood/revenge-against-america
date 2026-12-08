#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《向美国复仇》第 5 关：墨西哥 1846-1848（正常难度）平衡模拟器。

规则口径与网页原型 prototype/level5-mexico/index.html 保持一致（同一套行动表、
事件表、三张牌、绝境求生、尾声）。改数值时两边一起改，并重跑 run_all。

- T1 = 1846-04-25（桑顿事件，美军越过格兰德河），10 天/回合，共 65 回合，
  T65 含 1848-02-02 瓜达卢佩-伊达尔戈条约。
- 开局：金钱 30 / 民心 60 / 军事 40 / 外交 25，首都防线 2/5。
- 每回合内政 + 军事 + 外交各选 1 个行动；卡牌不占行动点。
- 赢：活到 T65 条约，首都未陷落、统治者 intact。
- 输：金钱 <0、民心 <=0、军事 <0、外交 <0、T51 首都陷落、
  战役事件中军事过低导致首都陷落、T3 接受美国割地提议。
- 绝境求生：一局一次，T65 禁用，只救金钱/民心崩盘（同前几关口径）。
- 尾声 T66-T69「俘获斯科特远征军」：一次决断，军事定俘获规模，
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

NUM_TURNS = 65
START_DATE = date(1846, 4, 25)
INITIAL = {"money": 30, "people": 60, "army": 40, "diplo": 25}
CAPITAL_START = 2
CAPITAL_MAX = 5

# ---------------------------------------------------------------- 行动表
# fx 顺序：money, people, army, diplo
ACTIONS = {
    "internal": [
        {"id": "tax",              "name": "征收战争税",       "fx": (7, -2, 0, 0)},
        {"id": "relief",           "name": "赈济难民",         "fx": (-6, 7, 0, 0)},
        {"id": "mobilize_north",   "name": "动员北部各州",     "fx": (-3, -1, 4, 0)},
        {"id": "mobilize_central", "name": "动员中部与首都民兵", "fx": (-4, 1, 3, 0)},
        {"id": "silver_trade",     "name": "白银出口与关税",   "fx": (6, 0, 0, -1)},
    ],
    "military": [
        {"id": "drill",           "name": "操练新军",           "fx": (-3, 0, 4, 0)},
        {"id": "fortify_capital", "name": "加固墨西哥城外防线", "fx": (-6, 1, 2, 0)},
        {"id": "patrol",          "name": "山地巡逻与护送",     "fx": (-3, 2, 3, 0)},
        {"id": "raid_supply",     "name": "袭扰美军补给线",     "fx": (3, -1, 2, -2)},
        {"id": "trap_prep",       "name": "巷战布防与藏粮",     "fx": (-5, 0, 1, 0)},
    ],
    "diplo": [
        {"id": "europe",       "name": "联络欧洲列强",       "fx": (-3, 0, 1, 3)},
        {"id": "arms_dealers", "name": "欧洲军火商谈判",     "fx": (-4, 0, 2, 2)},
        {"id": "negotiate",    "name": "与美方试探谈判",     "fx": (2, -1, 0, 3)},
        {"id": "church",       "name": "争取教会与地方实力派", "fx": (-2, 3, 0, 2)},
        {"id": "intel",        "name": "情报网与假情报",     "fx": (-3, 0, 1, 2)},
    ],
}
ACTION_BY_ID = {a["id"]: a for cat in ACTIONS.values() for a in cat}
ACTION_CATEGORY = {a["id"]: cat for cat, acts in ACTIONS.items() for a in acts}

# 随机冲击（每回合掷一次）：(概率上限, id, fx)
SHOCKS = [
    (0.15, "supply_shortage", (-5, 0, 0, 0)),
    (0.25, "disease",         (0, -4, -3, 0)),
    (0.32, "silver_fleet",    (5, 1, 0, 0)),
    (0.39, "volunteers",      (0, 1, 3, 0)),
    (0.47, "desertion",       (0, -2, -4, 0)),
]

CARD_NAMES = {
    "guerrilla": "游击战·切断补给线（希望牌）",
    "europe_arms": "欧洲军火",
    "city_trap": "墨西哥城巷战陷阱（隐藏牌）",
}


def turn_date(turn):
    return START_DATE + timedelta(days=(turn - 1) * 10)


def is_rainy(turn):
    """雨季（6-9 月）：道路泥泞，民心与补给更吃紧。"""
    return turn_date(turn).month in (6, 7, 8, 9)


def upkeep(turn):
    """每回合战争消耗：军饷、民心磨损、军队损耗、外交维护。
    正常难度：开局外交只有 25，消耗不比简单关低。
    T32 起斯科特从韦拉克鲁斯登陆向首都推进，T49 起首都决战阶段全面加重。"""
    if turn >= 49:
        return (-5, -2, -2, -1)
    if turn >= 32:
        return (-5, -1, -2, -1)
    if is_rainy(turn):
        return (-4, -2, -2, -1)
    return (-4, -1, -2, -1)


class Game:
    def __init__(self, rng):
        self.rng = rng
        self.turn = 1
        self.money, self.people, self.army, self.diplo = (
            INITIAL["money"], INITIAL["people"], INITIAL["army"], INITIAL["diplo"])
        self.capital = CAPITAL_START
        self.mobilized_north = False
        self.mobilized_central = False
        self.refused_cession = False
        self.europe_contacts = 0
        self.trap_prep = 0
        self.cards = {"guerrilla": False, "europe_arms": False, "city_trap": False}
        self.card_turns = {}
        self.capital_fallen = False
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
            "capital": self.capital,
            "mobilized_north": self.mobilized_north,
            "mobilized_central": self.mobilized_central,
            "refused_cession": self.refused_cession,
            "europe_contacts": self.europe_contacts,
            "trap_prep": self.trap_prep,
            "cards": dict(self.cards),
            "rescue_used": self.rescue_used,
        }

    # ------------------------------------------------------------ 卡牌
    def card_ready(self, card):
        if self.cards[card]:
            return False
        if card == "guerrilla":
            # 内政动员成功（北部+中部各一次）+ 民心>=50 + 拒绝过割地提议
            return (self.mobilized_north and self.mobilized_central
                    and self.people >= 50 and self.refused_cession)
        if card == "europe_arms":
            # 已有游击战 + 成功联系欧洲两次 + 有足够金钱买枪 + 民心>=50
            return (self.cards["guerrilla"] and self.europe_contacts >= 2
                    and self.money >= 20 and self.people >= 50)
        if card == "city_trap":
            # 隐藏牌：已有游击战 + 提前布好巷战伏击与给养（巷战布防>=3，
            # 该行动无即时回报）+ 故意不死守城外防线（首都防线<=3）
            # + 最晚在 T51 首都决战结算前的行动阶段打出
            return (self.cards["guerrilla"] and self.trap_prep >= 3
                    and self.capital <= 3 and self.turn <= 51
                    and not self.capital_fallen)
        return False

    def play_card(self, card):
        if not self.card_ready(card):
            return False
        self.cards[card] = True
        self.card_turns[card] = self.turn
        if card == "guerrilla":
            # 美军补给线受威胁，军事压力减轻，民心上升
            self.apply((0, 8, 10, 0))
        elif card == "europe_arms":
            # 代价大笔金钱、依赖欧洲；军事 +25
            self.apply((-18, 0, 25, 3))
        elif card == "city_trap":
            # 伏击与给养就位，守军与市民士气上升；真正的杀招在 T51
            self.apply((0, 5, 5, 0))
        self.clamp()
        return True

    # ------------------------------------------------------------ 事件
    def battle(self, name, need_good, need_ok, good_fx, ok_fx, bad_fx,
               capital_floor=None):
        """战役事件：按军事分三档。军事过低时首都陷落直接输。"""
        if capital_floor is not None and self.army < capital_floor:
            self.capital_fallen = True
            self.die("capital_fall")
            return "capital"
        if self.army >= need_good:
            self.apply(good_fx)
            return "good"
        if self.army >= need_ok:
            # 游击战在时，美军补给受威胁，苦战损失减轻
            fx = list(ok_fx)
            if self.cards["guerrilla"]:
                fx[2] += 2
            self.apply(tuple(fx))
            return "ok"
        self.apply(bad_fx)
        return "bad"

    def event(self, choice_refuse=True):
        """回合事件，在行动结算之后触发。返回事件 id 或 None。"""
        t = self.turn
        if t == 1:
            # 桑顿事件：美军越过格兰德河，边境开火
            self.apply((0, 2, 0, -3))
            return "thornton"
        if t == 2:
            # 帕洛阿尔托与雷萨卡 + 美国宣战（1846-05）
            r = self.battle("palo_alto", 48, 38, (0, 4, -2, 0),
                            (0, -2, -5, 0), (0, -6, -8, 0))
            return "palo_alto_" + r
        if t == 3:
            # 美方提议：割让北部领土换和平。拒绝是游击战牌的前置。
            if choice_refuse:
                self.refused_cession = True
                self.apply((0, 3, 0, -2))
                return "refuse_cession"
            self.die("ceded")
            return "ceded"
        if t == 8:
            self.apply((-4, -2, 0, 0))
            return "blockade"
        if t == 15:
            # 蒙特雷之战（1846-09）
            r = self.battle("monterrey", 54, 42, (0, 4, -3, 0),
                            (0, -2, -6, 0), (0, -6, -9, 0))
            return "monterrey_" + r
        if t == 21:
            # 圣安纳回国掌军，国内政局动荡
            self.apply((0, -3, 2, -2))
            return "santa_anna"
        if t == 26:
            self.apply((-4, -3, 0, 0))
            return "winter_supply"
        if t == 31:
            # 布埃纳维斯塔之战（1847-02）
            r = self.battle("buena_vista", 58, 44, (0, 5, -4, 0),
                            (0, -2, -7, 0), (0, -7, -10, 0), capital_floor=22)
            return "buena_vista_" + r
        if t == 32:
            # 斯科特在韦拉克鲁斯登陆（1847-03），直扑首都
            self.apply((0, -3, 0, -2))
            return "veracruz"
        if t == 36:
            # 塞罗戈尔多之战（1847-04）
            r = self.battle("cerro_gordo", 60, 46, (0, 4, -4, 0),
                            (0, -3, -7, 0), (0, -7, -10, 0), capital_floor=24)
            return "cerro_gordo_" + r
        if t == 42:
            # 普埃布拉停战与谈判破裂
            if self.diplo >= 45:
                self.apply((3, 2, 0, 2))
                return "puebla_armistice"
            self.apply((0, -2, 0, -3))
            return "puebla_failed"
        if t == 49:
            # 孔特雷拉斯与丘鲁布斯科之战（1847-08）
            r = self.battle("churubusco", 64, 50, (0, 4, -5, 0),
                            (0, -3, -8, 0), (0, -7, -11, 0), capital_floor=26)
            return "churubusco_" + r
        if t == 51:
            # 查普尔特佩克与墨西哥城决战（1847-09）：首都陷落即输
            if self.cards["city_trap"]:
                if self.army < 20:
                    self.capital_fallen = True
                    self.die("capital_fall")
                    return "capital_fall"
                # 美军进城变陷阱：巷战伏击 + 切断给养，损失惨重，被迫后撤谈判
                self.apply((6, 8, -4, 5))
                return "capital_trap"
            score = self.army + self.capital * 8
            if self.capital >= 4 and self.army >= 55:
                self.apply((0, 5, -5, 0))
                return "capital_held"
            if score >= 95:
                self.apply((0, 3, -8, 0))
                self.capital = max(0, self.capital - 1)
                return "capital_held_costly"
            self.capital_fallen = True
            self.die("capital_fall")
            return "capital_fall"
        if t == 56:
            # 美军占领区压力与游击袭扰
            if self.cards["guerrilla"]:
                self.apply((2, 3, 0, 0))
                return "guerrilla_harass"
            self.apply((-3, -4, -3, 0))
            return "occupation_pressure"
        if t == 60:
            # 特里斯特的和平试探
            if self.diplo >= 50:
                self.apply((4, 0, 0, 3))
                return "trist_talks_good"
            self.apply((-3, 0, 0, 0))
            return "trist_talks_hard"
        if t == 63:
            # 美方最后通牒式推进：割地要价
            r = self.battle("final_push", 56, 44, (0, 3, -3, 0),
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
            # 绝境求生（同前几关口径）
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
            # 韦拉克鲁斯陷落后（T32 起）白银出口受封锁，收益减半
            if aid == "silver_trade" and self.turn >= 32:
                fx[0] = 3
            self.apply(tuple(fx))
            if aid == "mobilize_north":
                self.mobilized_north = True
            elif aid == "mobilize_central":
                self.mobilized_central = True
            elif aid == "fortify_capital":
                self.capital = min(CAPITAL_MAX, self.capital + 1)
            elif aid == "trap_prep":
                self.trap_prep += 1
            elif aid == "europe":
                self.europe_contacts += 1
            elif aid == "raid_supply":
                if self.rng.random() < 0.25:
                    self.apply((0, 0, -5, 0))  # 袭扰队被伏击
                elif self.cards["guerrilla"]:
                    self.apply((2, 0, 0, 0))   # 游击向导，缴获更多
            elif aid == "negotiate":
                if self.rng.random() < 0.20:
                    self.apply((0, 0, 0, -4))  # 谈判谈崩
        # 卡牌持续效果
        if self.cards["guerrilla"] and self.turn % 4 == 0:
            if self.rng.random() < 0.7:
                self.apply((0, 1, 2, 0))       # 游击队扩编
        if self.cards["europe_arms"] and self.turn % 6 == 0:
            self.apply((-1, 0, 2, 0))          # 欧洲军火续供（依赖欧洲，要付钱）
        # 战争消耗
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
    def epilogue(self, choice="capture"):
        """T66-T69 俘获斯科特远征军：一次决断。返回 (评级, 尾声分)。"""
        if choice == "consolidate":
            return ("全身而退", 0)
        # 军事定俘获规模
        if self.army >= 75:
            scale = 3
        elif self.army >= 55:
            scale = 2
        elif self.army >= 35:
            scale = 1
        else:
            scale = 0
        # 外交定能不能保住成果
        if scale == 0:
            return ("空手而归", 0)
        if self.diplo >= 28:
            kept = scale
        elif self.diplo >= 16:
            kept = max(1, scale - 1)
        else:
            return ("到手又丢了", 0)
        score = kept * 5
        grade = {3: "全军俘获", 2: "俘获主力", 1: "抓到后卫"}[kept]
        return (grade, score)


def grade(total, money, people, army, diplo, lines=(234, 193)):
    """评级线按系列方法定：低噪声近最优最高合计 275 的 85%/70%
    = 234/193（四舍五入）。短板只降一档。"""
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
    #               money people army diplo 噪声  抢牌  首都目标 布陷阱
    "balanced":       dict(w=(1.0, 1.1, 1.0, 0.9), noise=2.0, cards=True,  capital_target=4, trap=True),
    "guerrilla_first": dict(w=(0.95, 1.15, 1.05, 0.9), noise=1.7, cards=True, capital_target=3, trap=True),
    "capital_fortress": dict(w=(1.05, 1.0, 1.0, 0.8), noise=2.1, cards=True, capital_target=5, trap=False),
    "trade_diplo":    dict(w=(1.15, 1.05, 0.85, 1.1), noise=2.2, cards=True,  capital_target=4, trap=False),
    "people_first":   dict(w=(1.05, 1.2, 0.9, 0.85), noise=2.1, cards=True,  capital_target=4, trap=True),
    "army_rush":      dict(w=(1.0, 1.05, 1.2, 0.8), noise=2.2, cards=True,  capital_target=4, trap=False),
    "no_cards":       dict(w=(1.0, 1.1, 1.0, 0.9), noise=2.0, cards=False, capital_target=4, trap=False),
}
REASONABLE = ["balanced", "guerrilla_first", "capital_fortress",
              "trade_diplo", "people_first", "army_rush"]


def choose_actions(game, persona, rng):
    cfg = PERSONAS[persona]
    picks = {}
    deficit = {
        "money": 1.8 if game.money < 20 else (0.6 if game.money > 70 else 1.0),
        "people": 1.9 if game.people < 40 else (0.6 if game.people > 75 else 1.0),
        "army": 1.5 if game.army < 48 else (0.55 if game.army > 80 else 1.0),
        "diplo": 1.4 if game.diplo < 30 else (0.5 if game.diplo > 75 else 0.9),
    }
    weights = [cfg["w"][i] * deficit[k]
               for i, k in enumerate(("money", "people", "army", "diplo"))]
    for cat, acts in ACTIONS.items():
        best, best_score = None, None
        for a in acts:
            fx = list(a["fx"])
            if a["id"] == "silver_trade" and game.turn >= 32:
                fx[0] = 3
            score = sum(weights[i] * fx[i] for i in range(4))
            # 战略加成：牌链、首都防线、巷战陷阱
            if cfg["cards"] and game.turn <= 10:
                if a["id"] == "mobilize_north" and not game.mobilized_north:
                    score += 12
                if a["id"] == "mobilize_central" and not game.mobilized_central:
                    score += 12
                if a["id"] == "europe" and game.europe_contacts < 2:
                    score += 12
            if a["id"] == "fortify_capital":
                if game.capital < cfg["capital_target"] and game.turn < 51:
                    score += 10 if game.turn > 30 else 5
                elif game.capital >= CAPITAL_MAX:
                    score -= 8
            if a["id"] == "trap_prep":
                if cfg["trap"] and game.trap_prep < 3 and 10 <= game.turn < 51:
                    score += 9
                elif game.trap_prep >= 3:
                    score -= 6
            if a["id"] in ("mobilize_north", "mobilize_central") \
                    and game.turn > 35:
                score -= 3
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
            for card in ("guerrilla", "europe_arms", "city_trap"):
                if game.card_ready(card) and rng.random() < 0.5:
                    game.play_card(card)
            refuse = rng.random() >= 0.1
        else:
            if PERSONAS[strategy]["cards"]:
                for card in ("guerrilla", "europe_arms", "city_trap"):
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
        "capital": game.capital, "trap_prep": game.trap_prep,
        "rescue_used": game.rescue_used,
        "actions": dict(game.action_counts),
    }
    if survived:
        choice = "capture" if game.army >= 40 else "consolidate"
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
            for c in ("guerrilla", "europe_arms", "city_trap")},
        "card_rates_survivors": {
            c: (round(sum(1 for r in survivors if r["cards"][c])
                      / len(survivors), 4) if survivors else None)
            for c in ("guerrilla", "europe_arms", "city_trap")},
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
    ap = argparse.ArgumentParser(description="第 5 关墨西哥模拟器")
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
                for c in ("guerrilla", "europe_arms", "city_trap")},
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
