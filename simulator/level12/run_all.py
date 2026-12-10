#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
第 12 关全量验证：8 打法 × 9,375 局 = 75,000 局，
统计口径与合入时一致，输出 run_all_5k.json。种子 seed 从 0 起。
"""
import json
from collections import Counter

import sim

GAMES_PER_STRATEGY = 9375


def main():
    strategies = sim.REASONABLE + ["no_cards", "random"]
    summaries = []
    action_usage = Counter()
    for s in strategies:
        results = [sim.run_game(s, i) for i in range(GAMES_PER_STRATEGY)]
        survivors = [r for r in results if r["survived"]]
        for r in survivors:
            action_usage.update(r["actions"])
        summaries.append(sim.summarize(s, GAMES_PER_STRATEGY, 0, results=results))
        print(s, summaries[-1]["survival_rate"], flush=True)
    reasonable = [x for x in summaries if x["strategy"] in sim.REASONABLE]
    tot_games = sum(x["games"] for x in reasonable)
    tot_surv = sum(x["survived"] for x in reasonable)
    card_keys = list(summaries[0]["card_rates"].keys())
    report = {
        "games_per_strategy": GAMES_PER_STRATEGY,
        "total_games": GAMES_PER_STRATEGY * len(strategies),
        "seed": 0,
        "strategies": summaries,
        "reasonable_aggregate": {
            "strategies": sim.REASONABLE,
            "games": tot_games,
            "survived": tot_surv,
            "survival_rate": round(tot_surv / tot_games, 4),
            "card_rates": {
                c: round(sum(x["card_rates"][c] * x["games"]
                             for x in reasonable) / tot_games, 4)
                for c in card_keys},
            "actions_in_survivors": sorted(set().union(
                *[set(x["actions_in_survivors"]) for x in reasonable])),
            "survivor_action_usage": dict(sorted(action_usage.items())),
        },
    }
    report["reasonable_aggregate"]["action_count_in_survivors"] = len(
        report["reasonable_aggregate"]["actions_in_survivors"])
    with open("run_all_5k.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report["reasonable_aggregate"],
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
