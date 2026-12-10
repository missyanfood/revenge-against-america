#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《向美国复仇》第 7 关：古巴 1906-1909（简单难度）平衡模拟器。

规则口径与网页原型 prototype/level7-cuba/index.html 保持一致
（同一套行动表、事件表、三张牌、绝境求生、尾声）。
改数值时两边一起改，并重跑 run_all。

- 玩家身份（已定）：何塞·米格尔·戈麦斯，自由派领袖。
  不是帕尔马政府，也不是古巴共和国整体。
- T1 = 1906-08-01（自由派起义前夕），10 天/回合，共 92 回合，
  T92 含 1909-01-28 戈麦斯就任总统、美军撤出。
- 开局：金钱 45 / 民心 55 / 军事 30 / 外交 30，正面武装对峙 2/5。
- 每回合内政 + 军事 + 外交各选 1 个行动；卡牌不占行动点。
- 赢：活到 T92 就任与美军撤出，哈瓦那与戈麦斯 intact。
- 输：金钱 <0、民心 <=0、军事 <0、外交 <0、T12 戈麦斯被捕、
  事件中军事过低导致自由派崩溃、T3 接受美国吞并提议。
- 绝境求生：一局一次，T92 禁用，只救金钱/民心崩盘（同前几关口径）。
- 不拿牌存活 0% 接受，牌链是入场券（任务书已定）。
- 尾声 T93-T96「驱逐美国军官团」：一次决断，军事定驱逐规模，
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

NUM_TURNS = 92
START_DATE = date(1906, 8, 1)
INITIAL = {"money": 45, "people": 55, "army": 30, "diplo": 30}
FRONT_START = 2
FRONT_MAX = 5

# ---------------------------------------------------------------- 行动表
# fx 顺序：money, people, army, diplo
ACTIONS = {
    "internal": [
        {"id": "relief",          "name": "赈济战乱难民",       "fx": (-6, 7, 0, 0)},
        {"id": "mobilize_oriente", "name": "动员东方省",        "fx": (-3, -1, 4, 0)},
        {"id": "mobilize_havana", "name": "动员哈瓦那与西部",   "fx": (-4, 1, 3, 0)},
        {"id": "sugar_trade",     "name": "糖业与烟草贸易",     "fx": (7, 0, 0, -1)},
        {"id": "evidence_prep",   "name": "秘密搜集账本证据",   "fx": (-5, 0, 0, 0)},
        {"id": "tobacco_smuggling", "name": "烟草走私", "fx": (1, -3, 0, -3)},  # 新增 T30 解锁
    ],
    "military": [
        {"id": "drill",        "name": "操练自由派民兵",   "fx": (-3, 0, 4, 0)},
        {"id": "fortify_camp", "name": "加固营地正面防线", "fx": (-6, 1, 2, 0)},
        {"id": "patrol",       "name": "乡村巡逻与护送",   "fx": (-3, 2, 3, 0)},
        {"id": "raid_supply",  "name": "袭扰占领军补给线", "fx": (3, -1, 2, -2)},
        {"id": "arms_cache",   "name": "秘密军火储备",     "fx": (-6, 0, 5, 0)},
    ],
    "diplo": [
        {"id": "latin",      "name": "联络拉美国家",       "fx": (-3, 0, 1, 3)},
        {"id": "washington", "name": "与华盛顿交涉",       "fx": (-3, 0, 0, 3)},
        {"id": "negotiate",  "name": "与马贡当局谈判",     "fx": (2, -1, 0, 3)},
        {"id": "church",     "name": "争取教会与糖业精英", "fx": (-2, 3, 0, 2)},
        {"id": "press",      "name": "国际舆论与报界",     "fx": (-3, 1, 0, 2)},
        {"id": "spanish_exiles", "name": "联络西班牙侨民", "fx": (-4, 0, 0, 1)},  # 新增 T54 解锁
    ],
}
ACTION_BY_ID = {a["id"]: a for cat in ACTIONS.values() for a in cat}
ACTION_CATEGORY = {a["id"]: cat for cat, acts in ACTIONS.items() for a in acts}

SHOCKS = [
    (0.15, "supply_shortage", (-5, 0, 0, 0)),
    (0.25, "disease",         (0, -4, -3, 0)),
    (0.32, "sugar_harvest",   (5, 2, 0, 0)),
    (0.39, "volunteers",      (0, 1, 3, 0)),
    (0.47, "desertion",       (0, -2, -4, 0)),
]

CARD_NAMES = {
    "lay_down": "放下武器·保住旗帜（希望牌）",
    "mediation": "拉美调解",
    "ledger": "马贡账本（隐藏牌）",
}

# ------------------------------------------------- 行动随回合变化（复制第 1 关 v2.8）
CHAPTERS = [
    (1, 12, "起义与占领"),
    (13, 29, "占领初期与糖业季"),
    (30, 53, "地方选举与飓风"),
    (54, 71, "换防施压与大选前夜"),
    (72, 92, "审计摊牌与就职"),
]
ACTION_UNLOCK_TURN = {
    "tobacco_smuggling": 30,  # 地方选举与占领管制下，烟草走私兴起
    "spanish_exiles": 54,  # 换防施压期，西班牙侨民与糖业圈成为外交后备
}
ACTION_LOCK_WINDOWS = {
    "patrol": (42, 45),  # 飓风袭击，乡村道路中断巡逻停摆
}
ACTION_FX_WINDOWS = {
    "raid_supply": (54, 67, 0, -1),  # 美军换防车队护卫加强，袭扰战利品减少,
    "drill": (66, 77, 2, -1),  # 大选竞选期民兵忙于助选，整训效果打折,
    "arms_cache": (72, 83, 0, -1),  # 审计摊牌后军火渠道被盯紧，储备成本上升,
}
ACTION_RENAME_WINDOWS = {
    "raid_supply": (54, 67, "袭扰换防车队"),
    "drill": (66, 77, "大选民兵整训"),
    "arms_cache": (72, 83, "审计后军火储备"),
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
    if action_id == "sugar_trade" and turn >= 8:
        fx[0] = 5  # 基线规则（非本次改动）
    window = ACTION_FX_WINDOWS.get(action_id)
    if window is not None and window[0] <= turn <= window[1]:
        fx[window[2]] += window[3]
    return fx



def turn_date(turn):
    return START_DATE + timedelta(days=(turn - 1) * 10)


def is_hurricane(turn):
    """飓风季（6-10 月）：民心与补给更吃紧。"""
    return turn_date(turn).month in (6, 7, 8, 9, 10)


def upkeep(turn):
    """每回合占领期消耗。简单难度：与第 3 关相近的口径，
    选举阶段（T66 起）全面加重。"""
    if turn >= 66:
        return (-5, -2, -3, -1)
    if is_hurricane(turn):
        return (-4, -2, -2, 0)
    return (-4, -1, -2, 0)


class Game:
    def __init__(self, rng):
        self.rng = rng
        self.turn = 1
        self.money, self.people, self.army, self.diplo = (
            INITIAL["money"], INITIAL["people"], INITIAL["army"], INITIAL["diplo"])
        self.front = FRONT_START
        self.mobilized_oriente = False
        self.mobilized_havana = False
        self.refused_annex = False
        self.latin_contacts = 0
        self.evidence_prep = 0
        self.cards = {"lay_down": False, "mediation": False, "ledger": False}
        self.card_turns = {}
        self.arrested = False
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

    def state(self):
        return {
            "turn": self.turn, "date": turn_date(self.turn).isoformat(),
            "money": self.money, "people": self.people,
            "army": self.army, "diplo": self.diplo,
            "front": self.front,
            "mobilized_oriente": self.mobilized_oriente,
            "mobilized_havana": self.mobilized_havana,
            "refused_annex": self.refused_annex,
            "latin_contacts": self.latin_contacts,
            "evidence_prep": self.evidence_prep,
            "cards": dict(self.cards),
            "rescue_used": self.rescue_used,
        }

    # ------------------------------------------------------------ 卡牌
    def card_ready(self, card):
        if self.cards[card]:
            return False
        if card == "lay_down":
            # 内政动员成功（东方省+哈瓦那各一次）+ 民心>=50 + 拒绝过吞并提议
            return (self.mobilized_oriente and self.mobilized_havana
                    and self.people >= 50 and self.refused_annex)
        if card == "mediation":
            # 已有放下武器 + 成功联络拉美国家两次 + 有足够金钱买礼物给养 + 民心>=50
            return (self.cards["lay_down"] and self.latin_contacts >= 2
                    and self.money >= 18 and self.people >= 50)
        if card == "ledger":
            # 隐藏牌：已有拉美调解 + 提前拿到账本证据并备好渠道
            # （秘密搜集账本证据>=3，该行动无即时回报）
            # + 故意不正面硬抗（正面武装对峙<=3）
            # + 最晚在 T72 审计摊牌结算前的行动阶段打出
            return (self.cards["mediation"] and self.evidence_prep >= 3
                    and self.front <= 3 and self.turn <= 72
                    and not self.arrested)
        return False

    def play_card(self, card):
        if not self.card_ready(card):
            return False
        self.cards[card] = True
        self.card_turns[card] = self.turn
        if card == "lay_down":
            # 放下武器、保住旗帜：军事压力减轻，民心上升
            self.apply((0, 8, 8, 0))
        elif card == "mediation":
            # 礼物与给养的钱在这里扣（前置要求金钱 >=18）；
            # 拉美国家出面调解，军事 +20，美军补给线受威胁
            self.apply((-15, 0, 20, 3))
        elif card == "ledger":
            self.apply((0, 5, 5, 0))
        self.clamp()
        return True

    # ------------------------------------------------------------ 事件
    def battle(self, name, need_good, need_ok, good_fx, ok_fx, bad_fx,
               capital_floor=None):
        if capital_floor is not None and self.army < capital_floor:
            self.arrested = True
            self.die("liberal_collapse")
            return "capital"
        if self.army >= need_good:
            self.apply(good_fx)
            return "good"
        if self.army >= need_ok:
            fx = list(ok_fx)
            if self.cards["lay_down"] or self.cards["mediation"]:
                fx[2] += 2   # 军事压力减轻，苦战损失更小
            self.apply(tuple(fx))
            return "ok"
        self.apply(bad_fx)
        return "bad"

    def event(self, choice_refuse=True):
        t = self.turn
        if t == 2:
            # 自由派起义爆发
            r = self.battle("revolt", 44, 34, (0, 4, -2, 0),
                            (0, -1, -5, 0), (0, -3, -8, 0))
            return "revolt_" + r
        if t == 3:
            # 美方提议：接受吞并/保护国地位换和平。拒绝是希望牌前置。
            if choice_refuse:
                self.refused_annex = True
                self.apply((0, 3, 0, -2))
                return "refuse_annex"
            self.die("annexed")
            return "annexed"
        if t == 6:
            # 帕尔马辞职，塔夫脱临时政府，美军登陆占领
            self.apply((0, -1, 0, -3))
            return "palma_falls"
        if t == 8:
            # 马贡就任总督
            self.apply((-3, -2, 0, -2))
            return "magoon"
        if t == 12:
            # 解除武装清剿：戈麦斯被捕关口
            if self.army < 22 and self.people < 40:
                self.arrested = True
                self.die("arrested")
                return "arrested"
            r = self.battle("disarm", 50, 38, (0, 4, -3, 0),
                            (0, -2, -6, 0), (0, -6, -9, 0))
            return "disarm_" + r
        if t == 20:
            self.apply((5, 2, 0, 0))
            return "sugar_season"
        if t == 30:
            # 1907 地方选举试探
            if self.people >= 55:
                self.apply((0, 3, 0, 2))
                return "local_election_good"
            self.apply((0, -3, 0, -2))
            return "local_election_bad"
        if t == 42:
            self.apply((-5, -4, -2, 0))
            return "hurricane"
        if t == 54:
            r = self.battle("rotation", 56, 42, (0, 3, -3, 0),
                            (0, -2, -6, 0), (0, -6, -9, 0), capital_floor=22)
            return "rotation_" + r
        if t == 66:
            # 1908 大选竞选开打
            if self.diplo >= 50:
                self.apply((3, 3, 0, 2))
                return "campaign_good"
            self.apply((-3, -2, 0, 0))
            return "campaign_hard"
        if t == 72:
            # 马贡账目审计摊牌：隐藏牌结算点
            if self.cards["ledger"]:
                if self.army < 18:
                    self.arrested = True
                    self.die("arrested")
                    return "arrested"
                # 贪腐证据曝光，占领当局被迫谈判让步
                self.apply((8, 8, -2, 6))
                return "ledger_exposed"
            score = self.army + self.front * 8
            if self.front >= 4 and self.army >= 52:
                self.apply((0, 4, -4, 0))
                return "audit_held"
            if score >= 92:
                self.apply((0, 2, -7, 0))
                self.front = max(0, self.front - 1)
                return "audit_costly"
            self.apply((0, -7, -8, 0))
            self.front = max(0, self.front - 1)
            return "audit_rout"
        if t == 84:
            # 1908 大选：戈麦斯胜选判定
            if self.people >= 45 or self.diplo >= 55:
                self.apply((0, 6, 0, 3))
                return "election_won"
            self.apply((0, -6, 0, -3))
            return "election_lost"
        if t == 88:
            # 政权交接谈判
            if self.diplo >= 55:
                self.apply((4, 0, 0, 3))
                return "transition_good"
            self.apply((-3, 0, 0, 0))
            return "transition_hard"
        if t == 90:
            # 普拉特修正案压力：最后通牒
            r = self.battle("platt", 54, 42, (0, 3, -3, 0),
                            (0, -3, -6, 0), (0, -6, -9, 0), capital_floor=26)
            return "platt_" + r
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
            self.apply(tuple(fx))
            if aid == "mobilize_oriente":
                self.mobilized_oriente = True
            elif aid == "mobilize_havana":
                self.mobilized_havana = True
            elif aid == "fortify_camp":
                self.front = min(FRONT_MAX, self.front + 1)
            elif aid == "evidence_prep":
                self.evidence_prep += 1
            elif aid == "latin":
                self.latin_contacts += 1
            elif aid == "raid_supply":
                if self.rng.random() < 0.25:
                    self.apply((0, 0, -5, 0))
                elif self.cards["mediation"]:
                    self.apply((2, 0, 0, 0))   # 调解掩护下缴获更多
            elif aid == "negotiate":
                if self.rng.random() < 0.20:
                    self.apply((0, 0, 0, -4))
        # 卡牌持续效果
        if self.cards["lay_down"] and self.turn % 4 == 0:
            if self.rng.random() < 0.7:
                self.apply((0, 1, 2, 0))       # 新支持者加入
        if self.cards["mediation"] and self.turn % 6 == 0:
            self.apply((0, 0, 2, 0))           # 调解渠道持续补给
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
    def epilogue(self, choice="expel"):
        """T93-T96 驱逐美国军官团：一次决断。返回 (评级, 尾声分)。"""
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
        if self.diplo >= 30:
            kept = scale
        elif self.diplo >= 18:
            kept = max(1, scale - 1)
        else:
            return ("到手又丢了", 0)
        score = kept * 5
        grade = {3: "大仇得报", 2: "驱逐主力", 1: "留了个念想"}[kept]
        return (grade, score)


def grade(total, money, people, army, diplo, lines=(334, 275)):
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
    "flag_first":     dict(w=(0.95, 1.15, 1.05, 0.9), noise=1.7, cards=True, front_target=3, trap=True),
    "front_fortress": dict(w=(1.05, 1.0, 1.0, 0.8), noise=2.1, cards=True,  front_target=5, trap=False),
    "trade_diplo":    dict(w=(1.15, 1.05, 0.85, 1.1), noise=2.2, cards=True,  front_target=4, trap=False),
    "people_first":   dict(w=(1.05, 1.2, 0.9, 0.85), noise=2.1, cards=True,  front_target=3, trap=True),
    "army_rush":      dict(w=(1.0, 1.05, 1.2, 0.8), noise=2.2, cards=True,  front_target=4, trap=False),
    "no_cards":       dict(w=(1.0, 1.1, 1.0, 0.9), noise=2.0, cards=False, front_target=4, trap=False),
}
REASONABLE = ["balanced", "flag_first", "front_fortress",
              "trade_diplo", "people_first", "army_rush"]


def choose_actions(game, persona, rng):
    cfg = PERSONAS[persona]
    picks = {}
    deficit = {
        "money": 1.8 if game.money < 20 else (0.6 if game.money > 70 else 1.0),
        "people": 1.9 if game.people < 40 else (0.6 if game.people > 75 else 1.0),
        "army": 1.5 if game.army < 48 else (0.55 if game.army > 80 else 1.0),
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
            score = sum(weights[i] * fx[i] for i in range(4))
            if cfg["cards"] and game.turn <= 12:
                if a["id"] == "mobilize_oriente" and not game.mobilized_oriente:
                    score += 16
                if a["id"] == "mobilize_havana" and not game.mobilized_havana:
                    score += 16
                if a["id"] == "latin" and game.latin_contacts < 2:
                    score += 16
            if a["id"] == "fortify_camp":
                if game.front < cfg["front_target"] and game.turn < 72:
                    score += 10 if game.turn > 40 else 5
                elif game.front >= FRONT_MAX:
                    score -= 8
            if a["id"] == "evidence_prep":
                if cfg["trap"] and game.evidence_prep < 3 and 20 <= game.turn < 72:
                    score += 9
                elif game.evidence_prep >= 3:
                    score -= 6
            if a["id"] in ("mobilize_oriente", "mobilize_havana") \
                    and game.turn > 50:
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
            picks = {cat: rng.choice(
                [a for a in acts if action_unlocked(a["id"], game.turn, game)])["id"]
                for cat, acts in ACTIONS.items()}
            for card in ("lay_down", "mediation", "ledger"):
                if game.card_ready(card) and rng.random() < 0.5:
                    game.play_card(card)
            refuse = rng.random() >= 0.1
        else:
            if PERSONAS[strategy]["cards"]:
                for card in ("lay_down", "mediation", "ledger"):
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
        "front": game.front, "evidence_prep": game.evidence_prep,
        "rescue_used": game.rescue_used,
        "actions": dict(game.action_counts),
    }
    if survived:
        choice = "expel" if game.army >= 40 else "consolidate"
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
            for c in ("lay_down", "mediation", "ledger")},
        "card_rates_survivors": {
            c: (round(sum(1 for r in survivors if r["cards"][c])
                      / len(survivors), 4) if survivors else None)
            for c in ("lay_down", "mediation", "ledger")},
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
    ap = argparse.ArgumentParser(description="第 7 关古巴模拟器")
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
                for c in ("lay_down", "mediation", "ledger")},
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
