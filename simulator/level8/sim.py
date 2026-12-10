#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《向美国复仇》第 8 关：朝鲜 1950-1953（困难难度）平衡模拟器。

规则口径与网页原型 prototype/level8-korea/index.html 保持一致
（同一套行动表、事件表、三张牌、科技树、绝境求生、尾声）。
改数值时两边一起改，并重跑 run_all。

- 朝鲜开局是进攻方，军事开局 55 是全游戏最高。
- T1 = 1950-06-24（战争爆发前夜），10 天/回合，共 113 回合，
  T113 含 1953-07-27 停战协定。
- 开局：金钱 40 / 民心 55 / 军事 55 / 外交 45，正面防线 2/5，科技 0/3。
- 正式科技树：军事升级依次解锁 T-34 坦克 → 米格-15 → 空防体系，
  每级战役有效军事 +2（单独科技树，界面有科技面板）。
- 每回合内政 + 军事 + 外交各选 1 个行动；卡牌不占行动点。
- 赢：活到 T113 停战，平壤与统治者 intact。
- 输：金钱 <0、民心 <=0、军事 <0、外交 <0、事件中有效军事过低
  导致政府崩溃/首都陷落、T3 接受美国投降/和约提议。
- 绝境求生：一局一次，T113 禁用，只救金钱/民心崩盘（同前几关口径）。
- 不拿牌存活 0% 接受，牌链是入场券（任务书已定）。
- 尾声 T114-T117「收复汉城」：一次决断，军事定收复规模，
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

NUM_TURNS = 113
START_DATE = date(1950, 6, 24)
INITIAL = {"money": 40, "people": 55, "army": 55, "diplo": 45}
FRONT_START = 2
FRONT_MAX = 5
TECH_NAMES = ["T-34 坦克", "米格-15", "空防体系"]
TECH_MAX = 3

# ---------------------------------------------------------------- 行动表
# fx 顺序：money, people, army, diplo
ACTIONS = {
    "internal": [
        {"id": "tax",            "name": "战时征粮与税收",   "fx": (7, -2, 0, 0)},
        {"id": "relief",         "name": "后方赈济与重建",   "fx": (-6, 7, 0, 0)},
        {"id": "mobilize_north", "name": "动员北方各道",     "fx": (-3, -1, 4, 0)},
        {"id": "mobilize_south", "name": "动员南方游击区",   "fx": (-4, 1, 3, 0)},
        {"id": "industry",       "name": "战时工业与矿产",   "fx": (6, 0, 0, -1)},
        {"id": "mineral_smuggling", "name": "矿产走私", "fx": (1, -3, 0, -3)},  # 新增 T39 解锁
    ],
    "military": [
        {"id": "drill",       "name": "整训人民军",       "fx": (-3, 0, 4, 0)},
        {"id": "fortify",     "name": "加固正面防线",     "fx": (-6, 1, 2, 0)},
        {"id": "raid_supply", "name": "袭扰美军补给线",   "fx": (3, -1, 2, -2)},
        {"id": "ambush_prep", "name": "山地伏击与藏粮",   "fx": (-5, 0, 1, 0)},
        {"id": "upgrade",     "name": "军事升级（科技树）", "fx": (-6, 0, 4, 0)},
    ],
    "diplo": [
        {"id": "china",      "name": "联络中国",         "fx": (-3, 0, 1, 3)},
        {"id": "soviet",     "name": "争取苏联援助",     "fx": (-3, 0, 1, 3)},
        {"id": "negotiate",  "name": "停战谈判试探",     "fx": (2, -1, 0, 3)},
        {"id": "un",         "name": "联合国舆论战",     "fx": (-3, 1, 0, 2)},
        {"id": "intel",      "name": "情报网",           "fx": (-3, 0, 1, 2)},
        {"id": "neutral_observers", "name": "联络中立国观察员", "fx": (-4, 0, 0, 1)},  # 新增 T70 解锁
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
    "guerrilla": "后方游击战（希望牌）",
    "cpv": "中国人民志愿军",
    "chosin": "长津湖陷阱（隐藏牌）",
}

# ------------------------------------------------- 行动随回合变化（复制第 1 关 v2.8）
CHAPTERS = [
    (1, 16, "开战与长津湖"),
    (17, 38, "反攻与谈判前"),
    (39, 69, "停战谈判与阵地拉锯"),
    (70, 99, "舆论战与战俘僵局"),
    (100, 113, "破裂危机与停战"),
]
ACTION_UNLOCK_TURN = {
    "mineral_smuggling": 39,  # 谈判拉锯期封锁常态化，矿产走私兴起
    "neutral_observers": 70,  # 细菌战指控舆论战中，中立国观察员成为外交后备
}
ACTION_LOCK_WINDOWS = {
    "un": (85, 88),  # 战俘僵局期联合国渠道冻结，舆论战停摆
}
ACTION_FX_WINDOWS = {
    "raid_supply": (100, 109, 0, -1),  # 谈判期美军护航制度化，袭扰引发外交抗议加剧,
}
ACTION_RENAME_WINDOWS = {
    "raid_supply": (100, 109, "停战前袭扰"),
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
    if action_id == "industry" and turn >= 9:
        fx[0] = 3  # 基线规则（非本次改动）
    window = ACTION_FX_WINDOWS.get(action_id)
    if window is not None and window[0] <= turn <= window[1]:
        fx[window[2]] += window[3]
    return fx



def turn_date(turn):
    return START_DATE + timedelta(days=(turn - 1) * 10)


def is_winter(turn):
    """严冬（12-2 月）：民心与补给更吃紧。"""
    return turn_date(turn).month in (12, 1, 2)


def upkeep(turn):
    """每回合战争消耗。困难难度：长局 + 全面战争消耗；
    谈判拉锯阶段（T39 起）消耗略降但外交维护加重。"""
    if turn >= 39:
        return (-5, 0, -2, -1)
    if is_winter(turn):
        return (-4, -1, -2, -1)
    return (-4, -1, -2, -1)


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
        self.china_contacts = 0
        self.ambush_prep = 0
        self.cards = {"guerrilla": False, "cpv": False, "chosin": False}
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
            "china_contacts": self.china_contacts,
            "ambush_prep": self.ambush_prep,
            "cards": dict(self.cards),
            "rescue_used": self.rescue_used,
        }

    # ------------------------------------------------------------ 卡牌
    def card_ready(self, card):
        if self.cards[card]:
            return False
        if card == "guerrilla":
            # 内政动员成功（北方+南方各一次）+ 民心>=50 + 拒绝过投降/和约提议
            return (self.mobilized_north and self.mobilized_south
                    and self.people >= 50 and self.refused_peace)
        if card == "cpv":
            # 已有后方游击战 + 成功联络中国两次 + 有足够金钱买给养 + 民心>=50
            return (self.cards["guerrilla"] and self.china_contacts >= 2
                    and self.money >= 20 and self.people >= 50)
        if card == "chosin":
            # 隐藏牌：已有志愿军 + 提前布好山地伏击与给养
            # （山地伏击与藏粮>=3，该行动无即时回报）
            # + 故意不死守正面防线（正面防线<=3）
            # + 最晚在 T16 长津湖结算前的行动阶段打出
            return (self.cards["cpv"] and self.ambush_prep >= 3
                    and self.front <= 3 and self.turn <= 16
                    and not self.captured)
        return False

    def play_card(self, card):
        if not self.card_ready(card):
            return False
        self.cards[card] = True
        self.card_turns[card] = self.turn
        if card == "guerrilla":
            # 美军补给线受威胁、军事压力减轻，民心上升
            self.apply((0, 8, 8, 0))
        elif card == "cpv":
            # 代价大笔金钱、依赖中国：给养的钱在这里扣（前置金钱>=20）
            self.apply((-18, 0, 25, 2))
        elif card == "chosin":
            self.apply((0, 5, 5, 0))
        self.clamp()
        return True

    # ------------------------------------------------------------ 事件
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
            if self.cards["guerrilla"] or self.cards["cpv"]:
                fx[2] += 2   # 军事压力减轻，苦战损失更小
            self.apply(tuple(fx))
            return "ok"
        self.apply(bad_fx)
        return "bad"

    def event(self, choice_refuse=True):
        t = self.turn
        if t == 1:
            # 战争爆发，南下进攻
            r = self.battle("invasion", 56, 46, (0, 4, -3, 0),
                            (0, -2, -6, 0), (0, -6, -9, 0))
            return "invasion_" + r
        if t == 3:
            # 美方提议：停火撤军/投降和约。拒绝是希望牌前置。
            if choice_refuse:
                self.refused_peace = True
                self.apply((0, 3, 0, -2))
                return "refuse_peace"
            self.die("surrendered")
            return "surrendered"
        if t == 5:
            # 釜山包围圈拉锯
            r = self.battle("pusan", 56, 46, (0, 4, -4, 0),
                            (0, -2, -7, 0), (0, -6, -10, 0))
            return "pusan_" + r
        if t == 9:
            # 仁川登陆，后方被切断
            r = self.battle("incheon", 56, 46, (0, 3, -5, 0),
                            (0, -3, -8, 0), (0, -7, -11, 0))
            return "incheon_" + r
        if t == 12:
            # 平壤保卫战：首都关口（失守北撤，不直接输；有效军事<20 政府崩溃）
            if self.effective_army() < 20:
                self.captured = True
                self.die("government_collapse")
                return "pyongyang_collapse"
            score = self.effective_army() + self.front * 8
            if self.front >= 4 and self.effective_army() >= 58:
                self.apply((0, 5, -5, 0))
                return "pyongyang_held"
            if score >= 92:
                self.apply((0, 2, -8, 0))
                self.front = max(0, self.front - 1)
                return "pyongyang_costly"
            self.apply((0, -7, -9, 0))
            self.front = max(0, self.front - 1)
            return "pyongyang_falls"
        if t == 14:
            # 云山战役（志愿军首战）
            if self.cards["cpv"]:
                self.apply((0, 4, -3, 0))
                return "unsan_cpv"
            r = self.battle("unsan", 56, 46, (0, 3, -4, 0),
                            (0, -3, -7, 0), (0, -7, -10, 0))
            return "unsan_" + r
        if t == 16:
            # 长津湖：隐藏牌结算点
            if self.cards["chosin"]:
                if self.effective_army() < 20:
                    self.captured = True
                    self.die("government_collapse")
                    return "collapse"
                # 美军进山变陷阱，损失惨重被迫谈判
                self.apply((6, 8, -4, 5))
                return "chosin_trap"
            score = self.effective_army() + self.front * 8
            if self.front >= 4 and self.effective_army() >= 60:
                self.apply((0, 5, -5, 0))
                return "chosin_held"
            if score >= 100:
                self.apply((0, 3, -8, 0))
                self.front = max(0, self.front - 1)
                return "chosin_costly"
            self.apply((0, -8, -10, 0))
            self.front = max(0, self.front - 1)
            return "chosin_rout"
        if t == 20:
            # 汉城争夺
            r = self.battle("seoul", 58, 48, (0, 4, -4, 0),
                            (0, -2, -7, 0), (0, -6, -10, 0), capital_floor=24)
            return "seoul_" + r
        if t == 30:
            # 麦克阿瑟被解职
            self.apply((0, 3, 0, 3))
            return "macarthur_fired"
        if t == 39:
            # 停战谈判开启
            if self.diplo >= 50:
                self.apply((3, 2, 0, 2))
                return "talks_good"
            self.apply((0, -2, 0, -3))
            return "talks_hard"
        if t == 55:
            # 上甘岭式阵地拉锯
            r = self.battle("triangle", 56, 46, (0, 3, -4, 0),
                            (0, -3, -7, 0), (0, -6, -10, 0), capital_floor=26)
            return "triangle_" + r
        if t == 70:
            # 美军细菌战指控与国际舆论
            if self.diplo >= 55:
                self.apply((0, 3, 0, 3))
                return "germ_war_good"
            self.apply((0, -3, 0, -3))
            return "germ_war_bad"
        if t == 85:
            # 战俘问题僵局
            if self.people >= 50:
                self.apply((0, 3, 0, 2))
                return "pow_good"
            self.apply((0, -4, 0, -2))
            return "pow_bad"
        if t == 100:
            # 李承晚释放战俘，谈判破裂危机
            r = self.battle("rhee", 56, 46, (0, 3, -3, 0),
                            (0, -3, -6, 0), (0, -6, -9, 0), capital_floor=28)
            return "rhee_" + r
        if t == 108:
            # 金城战役，最后攻势
            r = self.battle("kumsong", 56, 46, (0, 4, -4, 0),
                            (0, -2, -7, 0), (0, -6, -10, 0), capital_floor=28)
            return "kumsong_" + r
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
            elif aid == "ambush_prep":
                self.ambush_prep += 1
            elif aid == "upgrade":
                if self.tech < TECH_MAX:
                    self.tech += 1
            elif aid == "china":
                self.china_contacts += 1
            elif aid == "raid_supply":
                if self.rng.random() < 0.25:
                    self.apply((0, 0, -5, 0))
                elif self.cards["guerrilla"]:
                    self.apply((2, 0, 0, 0))   # 游击掩护下缴获更多
            elif aid == "negotiate":
                if self.rng.random() < 0.20:
                    self.apply((0, 0, 0, -4))
        # 卡牌持续效果
        if self.cards["guerrilla"] and self.turn % 4 == 0:
            if self.rng.random() < 0.7:
                self.apply((0, 1, 2, 0))       # 后方新游击队加入
        if self.cards["cpv"] and self.turn % 6 == 0:
            # 依赖中国的代价：给养持续支出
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
    def epilogue(self, choice="retake"):
        """T114-T117 收复汉城：一次决断。返回 (评级, 尾声分)。"""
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
        if self.diplo >= 32:
            kept = scale
        elif self.diplo >= 20:
            kept = max(1, scale - 1)
        else:
            return ("到手又丢了", 0)
        score = kept * 5
        grade = {3: "大仇得报", 2: "收复主力", 1: "留了个念想"}[kept]
        return (grade, score)


def grade(total, money, people, army, diplo, lines=(337, 277)):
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
    "guerrilla_first": dict(w=(0.95, 1.15, 1.05, 0.9), noise=1.7, cards=True, front_target=3, trap=True),
    "front_fortress": dict(w=(1.05, 1.0, 1.0, 0.8), noise=2.1, cards=True,  front_target=5, trap=False),
    "tech_rush":      dict(w=(1.05, 1.0, 1.1, 0.85), noise=2.0, cards=True, front_target=4, trap=False),
    "people_first":   dict(w=(1.05, 1.2, 0.9, 0.85), noise=2.1, cards=True,  front_target=3, trap=True),
    "army_rush":      dict(w=(1.0, 1.05, 1.2, 0.8), noise=2.2, cards=True,  front_target=4, trap=False),
    "no_cards":       dict(w=(1.0, 1.1, 1.0, 0.9), noise=2.0, cards=False, front_target=4, trap=False),
}
REASONABLE = ["balanced", "guerrilla_first", "front_fortress",
              "tech_rush", "people_first", "army_rush"]


def choose_actions(game, persona, rng):
    cfg = PERSONAS[persona]
    picks = {}
    deficit = {
        "money": 1.8 if game.money < 20 else (0.6 if game.money > 70 else 1.0),
        "people": 1.9 if game.people < 40 else (0.6 if game.people > 75 else 1.0),
        "army": 1.5 if game.army < 55 else (0.55 if game.army > 85 else 1.0),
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
            if cfg["cards"] and game.turn <= 16:
                if a["id"] == "mobilize_north" and not game.mobilized_north:
                    score += 16
                if a["id"] == "mobilize_south" and not game.mobilized_south:
                    score += 16
                if a["id"] == "china" and game.china_contacts < 2:
                    score += 16
            if a["id"] == "fortify":
                if game.front < cfg["front_target"] and game.turn < 16:
                    score += 8
                elif game.front >= FRONT_MAX:
                    score -= 8
            if a["id"] == "ambush_prep":
                if cfg["trap"] and game.ambush_prep < 3 and game.turn < 16:
                    score += 14
                elif game.ambush_prep >= 3:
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
            for card in ("guerrilla", "cpv", "chosin"):
                if game.card_ready(card) and rng.random() < 0.5:
                    game.play_card(card)
            refuse = rng.random() >= 0.1
        else:
            if PERSONAS[strategy]["cards"]:
                for card in ("guerrilla", "cpv", "chosin"):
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
        "ambush_prep": game.ambush_prep,
        "rescue_used": game.rescue_used,
        "actions": dict(game.action_counts),
    }
    if survived:
        choice = "retake" if game.army >= 40 else "consolidate"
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
            for c in ("guerrilla", "cpv", "chosin")},
        "card_rates_survivors": {
            c: (round(sum(1 for r in survivors if r["cards"][c])
                      / len(survivors), 4) if survivors else None)
            for c in ("guerrilla", "cpv", "chosin")},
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
    ap = argparse.ArgumentParser(description="第 8 关朝鲜模拟器")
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
                for c in ("guerrilla", "cpv", "chosin")},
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
