"""Plays a new game to full expansion using only the actions a player has."""
import os
import sys
import mining_tycoon_3d as mt


def best_tier(g, cat):
    return max(t for t in range(4) if g.unlocked(cat, t))


def turn(g):
    # keep the chain balanced: haulage and processing must cover what the drills dig
    for role in ("operator", "driver", "technician"):
        while g.staff[role] < g.needed(role) and g.hire(role)[0]:
            pass
    if g.arrears:
        return
    dug = sum(g.capacity(d) * share / mt.MINERAL[m][1]
              for d in g.machines if d["cat"] == "drill"
              for m, share in mt.TERRITORIES[d["land"]][5].items())
    for cat in ("drill", "truck", "plant"):
        if not g.count(cat):
            g.buy(cat, 0, 0)
            return
    for cat in ("truck", "plant"):
        have = sum(g.capacity(m) for m in g.machines if m["cat"] == cat)
        if have < dug:
            tier = best_tier(g, cat)
            if g.count(cat) < g.slot_limit(cat):
                g.buy(cat, tier)
                return
            worst = min((m for m in g.machines if m["cat"] == cat), key=g.capacity)
            if worst["tier"] < tier and g.cash >= mt.cents(mt.MACHINES[cat][tier][1]):
                g.sell_machine(worst["id"])
                g.buy(cat, tier)
                return
            for m in sorted((m for m in g.machines if m["cat"] == cat), key=lambda m: -m["tier"]):
                if m["level"] < mt.MAX_LEVEL and g.upgrade(m["id"])[0]:
                    return
    # fill the first slots before spending on research
    if g.count("drill", 0) < g.slot_limit("drill", 0) and g.buy("drill", best_tier(g, "drill"), 0)[0]:
        return
    # goals in order: research, then the next territory
    nxt = g.next_land()
    if nxt is not None and g.buy_land(nxt)[0]:
        return
    if not g.research_job:
        for rid in mt.RESEARCH:
            if rid not in g.researched and g.start_research(rid)[0]:
                return
    # grow production, best territory first
    tier = best_tier(g, "drill")
    for land in reversed(g.lands):
        if g.count("drill", land) < g.slot_limit("drill", land):
            if g.buy("drill", tier, land)[0]:
                return
        else:
            old = min((m for m in g.machines if m["cat"] == "drill" and m["land"] == land),
                      key=g.capacity)
            if old["tier"] < tier and g.cash >= mt.cents(mt.MACHINES["drill"][tier][1]):
                g.sell_machine(old["id"])
                g.buy("drill", tier, land)
                return
    for m in g.machines:
        if m["cat"] == "drill" and m["level"] < mt.MAX_LEVEL and g.upgrade(m["id"])[0]:
            return


def play(seed, max_days=6000, verbose=False, save_every=0):
    g = mt.Game(seed)
    stages = {}
    worst_arrears = 0
    for _ in range(max_days):
        for _ in range(3):
            turn(g)
        g.step_day()
        assert g.reconcile() == 0, f"books broke on day {g.day}"
        worst_arrears = max(worst_arrears, g.arrears)
        for i in g.lands:
            stages.setdefault(mt.TERRITORIES[i][0], g.day)
        if save_every and g.day % save_every == 0:     # keep playing on a reloaded copy
            mt.write_save(g)
            g = mt.read_save()[0]
        if len(g.lands) == 5 and len(g.researched) == len(mt.RESEARCH):
            stages["all research done"] = g.day
            break
    if verbose:
        for k, d in stages.items():
            print(f"  {k:20s} day {d:5d}  ({d * mt.DAY_SECONDS / 60:5.1f} min at 1x)")
        print(f"  end: day {g.day}, cash {mt.money(g.cash)}, machines {len(g.machines)}, "
              f"grants {mt.money(g.ledger['grants'])}, max arrears {mt.money(worst_arrears)}")
    return g, stages


if __name__ == "__main__":
    for seed in (1, 2, 3):
        print("seed", seed)
        play(seed, verbose=True)
