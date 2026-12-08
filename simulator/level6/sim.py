#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《向美国复仇》第 6 关：菲律宾 1899-1902（困难难度）平衡模拟器。

规则口径与网页原型 prototype/level6-philippines/index.html 保持一致
（同一套行动表、事件表、三张牌、小科技分支、绝境求生、尾声）。
改数值时两边一起改，并重跑 run_all。

- T1 = 1899-02-14（马尼拉战役爆发后第十天），10 天/回合，共 124 回合，
  T124 含 1902-07-04 美国宣布战争结束。
- 开局：金钱 35 / 民心 70 / 军事 35 / 外交 25，正面防线 2/5。
- 每回合内政 + 军事 + 外交各选 1 个行动；卡牌不占行动点。
- 小科技分支：军事升级行动依次解锁毛瑟步枪 -> 火炮 -> 通讯（共 3 级），
  每级战役判定有效军事 +2，不单独做科技树。
- 赢：活到 T124 战争结束，共和国政府与阿奎纳多 intact。
- 输：金钱 <0、民心 <=0、军事 <0、外交 <0、T77 阿奎纳多被俘、
  战役事件中军事过低导致政府崩溃、T3 接受美国和约提议。
- 绝境求生：一局一次，T124 禁用，只救金钱/民心崩盘（同前几关口径）。
- 不拿牌存活 0% 接受，牌链是入场券（任务书已定）。
- 尾声 T125-T128「巴朗吉加伏击」：一次决断，军事定伏击规模，
  外交定能否保住成果，尾声分不计入主线评级。历史原型 1901-09-28
  巴朗吉加伏击在主线 T96 以消息事件出现，尾声是通关后的可玩决断。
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

NUM_TURNS = 124
START_DATE = date(1899, 2, 14)
INITIAL = {"money": 35, "people": 70, "army": 35, "diplo": 25}
FRONT_START = 2
FRONT_MAX = 5
TECH_MAX = 3
TECH_NAMES = ["毛瑟步枪", "火炮", "通讯"]

# ---------------------------------------------------------------- 行动表
# fx 顺序：money, people, army, diplo
ACTIONS = {
    "internal": [
        {"id": "tax",              "name": "征收战争税",         "fx": (7, -2, 0, 0)},
        {"id": "relief",           "name": "赈济难民",           "fx": (-6, 7, 0, 0)},
        {"id": "mobilize_luzon",   "name": "动员吕宋各省",       "fx": (-3, -1, 4, 0)},
        {"id": "mobilize_visayas", "name": "动员米沙鄢与棉兰老", "fx": (-4, 1, 3, 0)},
        {"id": "trade",            "name": "椰干与烟草贸易",     "fx": (6, 0, 0, -1)},
    ],
    "military": [
        {"id": "drill",         "name": "操练共和国军",       "fx": (-3, 0, 4, 0)},
        {"id": "fortify_front", "name": "加固正面防线",       "fx": (-6, 1, 2, 0)},
        {"id": "raid_supply",   "name": "袭扰美军补给线",     "fx": (3, -1, 2, -2)},
        {"id": "pass_prep",     "name": "关口布防与藏粮",     "fx": (-5, 0, 1, 0)},
        {"id": "upgrade",       "name": "军事升级",           "fx": (-6, 0, 4, 0)},
    ],
    "diplo": [
        {"id": "local_forces", "name": "联络地方部队",       "fx": (-3, 0, 2, 2)},
        {"id": "recognition",  "name": "争取国际承认",       "fx": (-3, 0, 1, 3)},
        {"id": "negotiate",    "name": "与美方试探谈判",     "fx": (2, -1, 0, 3)},
        {"id": "church",       "name": "争取教会与地方精英", "fx": (-2, 3, 0, 2)},
        {"id": "intel",        "name": "情报网与电报线",     "fx": (-3, 0, 1, 2)},
    ],
}
ACTION_BY_ID = {a["id"]: a for cat in ACTIONS.values() for a in cat}
ACTION_CATEGORY = {a["id"]: cat for cat, acts in ACTIONS.items() for a in acts}

# 随机冲击（每回合掷一次）：(概率上限, id, fx)
SHOCKS = [
    (0.15, "supply_shortage", (-5, 0, 0, 0)),
    (0.25, "disease",         (0, -4, -3, 0)),
    (0.32, "good_harvest",    (5, 2, 0, 0)),
    (0.39, "volunteers",      (0, 1, 3, 0)),
    (0.47, "desertion",       (0, -2, -4, 0)),
]

CARD_NAMES = {
    "siege": "马尼拉围攻（希望牌）",
    "guerrilla": "游击战",
    "tirad": "蒂拉德关后卫（隐藏牌）",
}


def turn_date(turn):
    return START_DATE + timedelta(days=(turn - 1) * 10)


def is_rainy(turn):
    """雨季（6-10 月）：道路与补给更吃紧。"""
    return turn_date(turn).month in (6, 7, 8, 9, 10)


def upkeep(turn):
    """每回合战争消耗。124 回合的长局：游击战阶段消耗略降，
    困难难度下外交维护始终 -1，开局外交只有 25，124 回合长局外交压力最大。"""
    if turn >= 77:
        return (-4, -1, -2, -1)   # 阿奎纳多被俘危机后，美军清剿加码
    if turn >= 30:
        return (-3, -1, -2, -1)   # 转入游击战：消耗下降
    if is_rainy(turn):
        return (-4, -2, -2, -1)
    return (-4, -1, -2, -1)       # 正规战阶段


class Game:
    def __init__(self, rng):
        self.rng = rng
        self.turn = 1
        self.money, self.people, self.army, self.diplo = (
            INITIAL["money"], INITIAL["people"], INITIAL["army"], INITIAL["diplo"])
        self.front = FRONT_START
        self.tech = 0
        self.mobilized_luzon = False
        self.mobilized_visayas = False
        self.refused_peace = False
        self.local_contacts = 0
        self.pass_prep = 0
        self.cards = {"siege": False, "guerrilla": False, "tirad": False}
        self.card_turns = {}
        self.captured = False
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

    def effective_army(self):
        """小科技分支：每级科技战役判定有效军事 +2。"""
        return self.army + self.tech * 2

    def state(self):
        return {
            "turn": self.turn, "date": turn_date(self.turn).isoformat(),
            "money": self.money, "people": self.people,
            "army": self.army, "diplo": self.diplo,
            "front": self.front, "tech": self.tech,
            "mobilized_luzon": self.mobilized_luzon,
            "mobilized_visayas": self.mobilized_visayas,
            "refused_peace": self.refused_peace,
            "local_contacts": self.local_contacts,
            "pass_prep": self.pass_prep,
            "cards": dict(self.cards),
            "rescue_used": self.rescue_used,
        }

    # ------------------------------------------------------------ 卡牌
    def card_ready(self, card):
        if self.cards[card]:
            return False
        if card == "siege":
            # 内政动员成功（吕宋+米沙鄢各一次）+ 民心>=50 + 拒绝过和约提议
            return (self.mobilized_luzon and self.mobilized_visayas
                    and self.people >= 50 and self.refused_peace)
        if card == "guerrilla":
            # 已有马尼拉围攻 + 成功联络地方部队两次 + 有足够金钱买给养 + 民心>=50
            return (self.cards["siege"] and self.local_contacts >= 2
                    and self.money >= 18 and self.people >= 50)
        if card == "tirad":
            # 隐藏牌：已有游击战 + 提前布好关口伏击与给养（关口布防>=3，
            # 该行动无即时回报）+ 故意不死守正面防线（正面防线<=3）
            # + 最晚在 T30 美军追击结算前的行动阶段打出
            return (self.cards["guerrilla"] and self.pass_prep >= 3
                    and self.front <= 3 and self.turn <= 30
                    and not self.captured)
        return False

    def play_card(self, card):
        if not self.card_ready(card):
            return False
        self.cards[card] = True
        self.card_turns[card] = self.turn
        if card == "siege":
            self.apply((0, 8, 12, 0))
        elif card == "guerrilla":
            # 买给养的钱在这里扣（前置要求金钱 >=18）；
            # 美军补给线受威胁，军事压力减轻
            self.apply((-15, 0, 15, 2))
        elif card == "tirad":
            self.apply((0, 5, 5, 0))
        self.clamp()
        return True

    # ------------------------------------------------------------ 事件
    def battle(self, name, need_good, need_ok, good_fx, ok_fx, bad_fx,
               capital_floor=None):
        """战役事件：按有效军事（含科技加成）分三档。"""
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
            if self.cards["guerrilla"]:
                fx[2] += 2   # 游击战在时苦战损失减轻
            self.apply(tuple(fx))
            return "ok"
        self.apply(bad_fx)
        return "bad"

    def event(self, choice_refuse=True):
        """回合事件，在行动结算之后触发。返回事件 id 或 None。"""
        t = self.turn
        if t == 1:
            # 马尼拉战役余波：共和国军围攻马尼拉
            r = self.battle("manila", 46, 36, (0, 4, -2, 0),
                            (0, -2, -5, 0), (0, -6, -8, 0))
            return "manila_" + r
        if t == 3:
            # 美方提议：承认美国主权换自治。拒绝是马尼拉围攻牌的前置。
            if choice_refuse:
                self.refused_peace = True
                self.apply((0, 3, 0, -2))
                return "refuse_peace"
            self.die("surrendered")
            return "surrendered"
        if t == 5:
            # 马洛洛（首都）保卫战：失守则政府北撤，不直接输；
            # 军事崩溃才输
            if self.effective_army() < 20:
                self.captured = True
                self.die("government_collapse")
                return "malolos_collapse"
            score = self.effective_army() + self.front * 8
            if self.front >= 4 and self.effective_army() >= 50:
                self.apply((0, 5, -4, 0))
                return "malolos_held"
            if score >= 72:
                self.apply((0, 2, -6, 0))
                self.front = max(0, self.front - 1)
                return "malolos_costly"
            self.apply((0, -7, -7, 0))
            self.front = max(0, self.front - 1)
            return "malolos_falls"
        if t == 8:
            r = self.battle("calumpit", 52, 40, (0, 4, -3, 0),
                            (0, -2, -6, 0), (0, -6, -9, 0))
            return "calumpit_" + r
        if t == 12:
            r = self.battle("zapote", 54, 42, (0, 4, -3, 0),
                            (0, -2, -6, 0), (0, -6, -9, 0))
            return "zapote_" + r
        if t == 20:
            # 卢纳将军遇刺（1899-06），共和国军内耗
            self.apply((0, -4, -3, 0))
            return "luna"
        if t == 28:
            # 奥蒂斯秋季攻势：政府被迫北撤，美军紧追
            r = self.battle("otis", 58, 44, (0, 3, -4, 0),
                            (0, -3, -7, 0), (0, -7, -10, 0), capital_floor=24)
            return "otis_" + r
        if t == 30:
            # 蒂拉德关：美军追击共和国政府的决战点
            if self.cards["tirad"]:
                if self.effective_army() < 20:
                    self.captured = True
                    self.die("captured")
                    return "captured"
                # 追击变陷阱：关口伏击 + 切断给养，美军损失惨重被迫谈判
                self.apply((6, 8, -4, 5))
                return "tirad_trap"
            score = self.effective_army() + self.front * 8
            if self.front >= 4 and self.effective_army() >= 55:
                self.apply((0, 5, -5, 0))
                return "tirad_held"
            if score >= 95:
                self.apply((0, 3, -8, 0))
                self.front = max(0, self.front - 1)
                return "tirad_costly"
            self.apply((0, -8, -10, 0))
            self.front = max(0, self.front - 1)
            return "tirad_rout"
        if t == 40:
            if self.cards["guerrilla"]:
                self.apply((2, 3, 0, 0))
                return "guerrilla_harass"
            self.apply((-3, -4, -3, 0))
            return "occupation_pressure"
        if t == 50:
            # 麦克阿瑟大赦令：分化抵抗
            if self.people >= 55:
                self.apply((0, 2, 0, 2))
                return "amnesty_resisted"
            self.apply((0, -5, -4, 0))
            return "amnesty_bites"
        if t == 57:
            # 塔夫脱委员会：美国文官政府登场
            if self.diplo >= 45:
                self.apply((3, 2, 0, 2))
                return "taft_talks"
            self.apply((0, -2, 0, -3))
            return "taft_pressure"
        if t == 66:
            # 麦金莱连任，反战派落败
            self.apply((0, -3, 0, -3))
            return "mckinley_reelected"
        if t == 77:
            # 帕拉南突袭：美军直扑阿奎纳多藏身处（1901-03）
            eff = self.effective_army()
            if eff >= 42 or (self.cards["guerrilla"] and eff >= 32
                             and self.people >= 30):
                self.apply((0, 4, -6, 0))
                return "capture_evaded"
            self.captured = True
            self.die("captured")
            return "captured"
        if t == 85:
            r = self.battle("samar", 56, 44, (0, 3, -3, 0),
                            (0, -3, -6, 0), (0, -6, -9, 0), capital_floor=26)
            return "samar_" + r
        if t == 96:
            # 巴朗吉加伏击消息传来（1901-09-28，尾声的可玩版本在 T125+）
            self.apply((0, 4, 0, -3))
            return "balangiga_news"
        if t == 105:
            # 萨马岛报复性清剿
            self.apply((-3, -5, -3, 0))
            return "samar_retaliation"
        if t == 116:
            # 马尔瓦尔投降压力：最后的正规抵抗
            r = self.battle("malvar", 54, 42, (0, 3, -3, 0),
                            (0, -3, -6, 0), (0, -6, -9, 0), capital_floor=28)
            return "malvar_" + r
        if t == 120:
            r = self.battle("final_push", 52, 42, (0, 3, -3, 0),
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
            # 美军封锁加码后（T30 起）贸易收益减半
            if aid == "trade" and self.turn >= 30:
                fx[0] = 3
            # 科技满级后再升级只有操练收益
            if aid == "upgrade" and self.tech >= TECH_MAX:
                fx = [-3, 0, 3, 0]
            self.apply(tuple(fx))
            if aid == "mobilize_luzon":
                self.mobilized_luzon = True
            elif aid == "mobilize_visayas":
                self.mobilized_visayas = True
            elif aid == "fortify_front":
                self.front = min(FRONT_MAX, self.front + 1)
            elif aid == "pass_prep":
                self.pass_prep += 1
            elif aid == "upgrade":
                if self.tech < TECH_MAX:
                    self.tech += 1
            elif aid == "local_forces":
                self.local_contacts += 1
            elif aid == "raid_supply":
                if self.rng.random() < 0.25:
                    self.apply((0, 0, -5, 0))
                elif self.cards["guerrilla"]:
                    self.apply((2, 0, 0, 0))
            elif aid == "negotiate":
                if self.rng.random() < 0.20:
                    self.apply((0, 0, 0, -4))
        # 卡牌持续效果
        if self.cards["siege"] and self.turn % 4 == 0:
            if self.rng.random() < 0.7:
                self.apply((0, 1, 2, 0))       # 新部队加入围攻
        if self.cards["guerrilla"] and self.turn % 6 == 0:
            self.apply((0, 0, 2, 0))           # 游击队扩编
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
    def epilogue(self, choice="ambush"):
        """T125-T128 巴朗吉加伏击：一次决断。返回 (评级, 尾声分)。"""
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
        if self.diplo >= 28:
            kept = scale
        elif self.diplo >= 16:
            kept = max(1, scale - 1)
        else:
            return ("到手又丢了", 0)
        score = kept * 5
        grade = {3: "大仇得报", 2: "重创美军", 1: "留了个念想"}[kept]
        return (grade, score)


def grade(total, money, people, army, diplo, lines=(267, 220)):
    """评级线按系列方法定：低噪声近最优最高合计 314 的 85%/70%
    = 267/220（四舍五入）。短板只降一档。"""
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
    #               money people army diplo 噪声  抢牌  防线目标 布陷阱
    "balanced":       dict(w=(1.0, 1.1, 1.0, 0.9), noise=2.0, cards=True,  front_target=4, trap=True),
    "siege_first":    dict(w=(0.95, 1.15, 1.05, 0.9), noise=1.7, cards=True, front_target=3, trap=True),
    "front_fortress": dict(w=(1.05, 1.0, 1.0, 0.8), noise=2.1, cards=True,  front_target=5, trap=False),
    "trade_diplo":    dict(w=(1.15, 1.05, 0.85, 1.1), noise=2.2, cards=True,  front_target=4, trap=False),
    "people_first":   dict(w=(1.05, 1.2, 0.9, 0.85), noise=2.1, cards=True,  front_target=4, trap=True),
    "army_rush":      dict(w=(1.0, 1.05, 1.2, 0.8), noise=2.2, cards=True,  front_target=4, trap=False),
    "no_cards":       dict(w=(1.0, 1.1, 1.0, 0.9), noise=2.0, cards=False, front_target=4, trap=False),
}
REASONABLE = ["balanced", "siege_first", "front_fortress",
              "trade_diplo", "people_first", "army_rush"]


def choose_actions(game, persona, rng):
    cfg = PERSONAS[persona]
    picks = {}
    deficit = {
        "money": 1.8 if game.money < 20 else (0.6 if game.money > 70 else 1.0),
        "people": 1.9 if game.people < 40 else (0.6 if game.people > 75 else 1.0),
        "army": 1.5 if game.army < 48 else (0.55 if game.army > 80 else 1.0),
        "diplo": 1.5 if game.diplo < 35 else (0.5 if game.diplo > 75 else 0.9),
    }
    weights = [cfg["w"][i] * deficit[k]
               for i, k in enumerate(("money", "people", "army", "diplo"))]
    for cat, acts in ACTIONS.items():
        best, best_score = None, None
        for a in acts:
            fx = list(a["fx"])
            if a["id"] == "trade" and game.turn >= 30:
                fx[0] = 3
            if a["id"] == "upgrade" and game.tech >= TECH_MAX:
                fx = [-3, 0, 3, 0]
            score = sum(weights[i] * fx[i] for i in range(4))
            if cfg["cards"] and game.turn <= 12:
                if a["id"] == "mobilize_luzon" and not game.mobilized_luzon:
                    score += 12
                if a["id"] == "mobilize_visayas" and not game.mobilized_visayas:
                    score += 12
                if a["id"] == "local_forces" and game.local_contacts < 2:
                    score += 12
            if a["id"] == "fortify_front":
                if game.front < cfg["front_target"] and game.turn < 30:
                    score += 10 if game.turn > 15 else 5
                elif game.front >= FRONT_MAX:
                    score -= 8
            if a["id"] == "pass_prep":
                if cfg["trap"] and game.pass_prep < 3 and 8 <= game.turn < 30:
                    score += 9
                elif game.pass_prep >= 3:
                    score -= 6
            if a["id"] == "upgrade" and game.tech < TECH_MAX:
                score += 4   # 小科技分支的长期价值
            if a["id"] in ("mobilize_luzon", "mobilize_visayas") \
                    and game.turn > 60:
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
            for card in ("siege", "guerrilla", "tirad"):
                if game.card_ready(card) and rng.random() < 0.5:
                    game.play_card(card)
            refuse = rng.random() >= 0.1
        else:
            if PERSONAS[strategy]["cards"]:
                for card in ("siege", "guerrilla", "tirad"):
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
        "front": game.front, "tech": game.tech, "pass_prep": game.pass_prep,
        "rescue_used": game.rescue_used,
        "actions": dict(game.action_counts),
    }
    if survived:
        choice = "ambush" if game.army >= 40 else "consolidate"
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
            for c in ("siege", "guerrilla", "tirad")},
        "card_rates_survivors": {
            c: (round(sum(1 for r in survivors if r["cards"][c])
                      / len(survivors), 4) if survivors else None)
            for c in ("siege", "guerrilla", "tirad")},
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
    ap = argparse.ArgumentParser(description="第 6 关菲律宾模拟器")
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
                for c in ("siege", "guerrilla", "tirad")},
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
