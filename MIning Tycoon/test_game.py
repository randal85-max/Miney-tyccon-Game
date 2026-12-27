"""QA suite. Run: python test_game.py"""
import copy
import json
import os
import random
import shutil
import tempfile
import time
import unittest

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
import mining_tycoon_3d as mt
import playthrough

pg = mt.import_pygame()
pg.init()


def rich(seed=7, cash=10**12):
    """A game with plenty of money, booked properly as a grant so the books balance."""
    g = mt.Game(seed)
    g._earn("grants", cash)
    return g


def starter(seed=7):
    g = mt.Game(seed)
    for cat in mt.CATEGORIES:
        assert g.buy(cat, 0)[0]
    assert g.staff_all()[0]
    return g


def invariants(t, g):
    t.assertEqual(g.reconcile(), 0)
    t.assertGreaterEqual(g.cash, 0)
    t.assertGreaterEqual(g.arrears, 0)
    t.assertTrue(g.cash == 0 or g.arrears == 0)
    for pile in (g.yard, g.bin, g.stock):
        for v in pile.values():
            t.assertGreaterEqual(v, 0)
    for land in g.lands:
        t.assertLessEqual(g.count("drill", land), g.slot_limit("drill", land))
    for cat in ("truck", "plant"):
        t.assertLessEqual(g.count(cat), g.slot_limit(cat))
    for p in g.price_mult.values():
        t.assertTrue(0.6 <= p <= 1.6)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.environ["MT3D_SAVE_DIR"] = self.dir

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class Machinery(Base):                                   # feature 1
    def test_buy_charges_exact_price_and_slots_are_enforced(self):
        g = mt.Game(1)
        self.assertTrue(g.buy("drill", 0, 0)[0])
        self.assertEqual(g.cash, 2_000_000 - 300_000)
        g = rich()
        for _ in range(4):
            self.assertTrue(g.buy("drill", 0, 0)[0])
        cash = g.cash
        self.assertFalse(g.buy("drill", 0, 0)[0])
        self.assertEqual(g.cash, cash)

    def test_locked_unaffordable_unowned_and_invalid_rejected(self):
        g = mt.Game(1)
        for args in [("drill", 1, 0), ("drill", 9, 0), ("drill", -1, 0), ("boat", 0, 0), ("drill", 0, 3)]:
            self.assertFalse(g.buy(*args)[0], args)
        g.cash = 100
        g.ledger["land"] += 2_000_000 - 100
        self.assertFalse(g.buy("drill", 0, 0)[0])
        self.assertEqual(g.cash, 100)

    def test_upgrade_levels_cost_capacity_and_resale(self):
        g = rich()
        g.buy("drill", 0, 0)
        m = g.machines[0]
        paid = 300_000
        for level in range(1, 5):
            cost = 60_000 * level
            self.assertEqual(g.upgrade_cost(m), cost)
            cash = g.cash
            self.assertTrue(g.upgrade(m["id"])[0])
            self.assertEqual(cash - g.cash, cost)
            paid += cost
        self.assertEqual(g.capacity(m), 20)          # 10 * (1 + 4 * 25%)
        self.assertFalse(g.upgrade(m["id"])[0])
        cash = g.cash
        self.assertTrue(g.sell_machine(m["id"])[0])
        self.assertEqual(g.cash - cash, paid // 2)
        self.assertFalse(g.sell_machine(m["id"])[0])
        self.assertFalse(g.upgrade(999)[0])


class Production(Base):                                  # features 2 and 3
    def test_exact_first_day(self):
        g = starter()
        g.auto_sell = False
        g.step_day()
        # 10 drill units: coal 7/1.0 = 7 t, iron 3/1.2 = 2.5 t
        self.assertAlmostEqual(g.flow["mined"], 9.5)
        self.assertAlmostEqual(g.flow["hauled"], 9.5)
        self.assertAlmostEqual(g.stock["coal"], 7 * 0.85)
        self.assertAlmostEqual(g.stock["iron"], 2.5 * 0.85)

    def test_no_crew_no_output(self):
        for role in ("operator", "driver", "technician"):
            g = starter()
            g.fire(role)
            g.step_day()
            self.assertEqual(g.flow["processed"], 0, role)
            invariants(self, g)

    def test_bottlenecks_and_storage_conserve_ore(self):
        g = rich()
        for _ in range(4):
            g.buy("drill", 0, 0)
        g.staff_all()
        for _ in range(40):
            g.step_day()
        self.assertAlmostEqual(sum(g.yard.values()), 300)     # full yard stops drills
        self.assertEqual(g.flow["mined"], 0)
        g.buy("truck", 0)
        g.staff_all()
        before = sum(g.yard.values())
        g.step_day()
        self.assertAlmostEqual(g.flow["hauled"], 14)
        self.assertAlmostEqual(sum(g.yard.values()) + 14 - g.flow["mined"], before)
        self.assertEqual(sum(g.stock.values()), 0)

    def test_every_plant_tier_yield(self):
        for tier in range(4):
            g = rich()
            g.researched = list(mt.RESEARCH)
            g.auto_sell = False
            g.buy("drill", 0, 0)
            g.buy("truck", 0)
            g.buy("plant", tier)
            g.staff_all()
            g.step_day()
            self.assertAlmostEqual(sum(g.stock.values()), 9.5 * mt.PLANT_YIELD[tier])


class Money(Base):                                       # features 4 and 5
    def test_exact_daily_profit_and_loss(self):
        g = starter()
        self.assertEqual(g.cash, 2_000_000 - 950_000 - (4000 + 3500 + 5000) * 5)
        cash = g.cash
        price_coal, price_iron = g.sell_price("coal"), g.sell_price("iron")
        self.assertEqual((price_coal, price_iron), (6000, 11000))
        revenue = round(7 * 0.85 * 6000) + round(2.5 * 0.85 * 11000)
        power = 2000 * 1.0 + 1200 * 9.5 / 14 + 2000 * 9.5 / 14     # by utilisation
        costs = 12500 + int(round(power / 100 * 100)) + 2300
        g.step_day()
        self.assertEqual(g.ledger["revenue"], revenue)
        self.assertEqual(g.ledger["salaries"], 12500)
        self.assertEqual(g.ledger["maintenance"], 2300)
        self.assertAlmostEqual(g.ledger["power"], power, delta=1)
        self.assertAlmostEqual(g.cash - cash, revenue - costs, delta=1)
        self.assertEqual(g.history[-1][1], revenue)
        self.assertEqual(g.history[-1][3], 950_000)
        invariants(self, g)

    def test_salaries_hiring_severance_and_limits(self):
        g = rich()
        self.assertFalse(g.hire("operator")[0])          # nothing to operate
        for _ in range(2):
            g.buy("drill", 0, 0)
        self.assertTrue(g.hire("operator")[0])
        self.assertTrue(g.hire("operator")[0])
        self.assertFalse(g.hire("operator")[0])
        self.assertEqual(g.ledger["hiring"], 2 * 4000 * 5)
        for _ in range(5):
            self.assertTrue(g.hire("manager")[0])
        self.assertFalse(g.hire("manager")[0])
        self.assertEqual(g.daily_costs()["salaries"], 2 * 4000 + 5 * 25000)
        g.fire("operator")
        self.assertEqual(g.ledger["severance"], 4000 * 3)
        self.assertFalse(g.fire("driver")[0])
        self.assertFalse(g.hire("pilot")[0])

    def test_manager_and_research_price_bonus(self):
        g = rich()
        g.hire("manager")
        g.hire("manager")
        self.assertEqual(g.sell_price("gold"), round(150000 * 1.06))
        g.researched.append("market")
        self.assertEqual(g.sell_price("gold"), round(150000 * 1.14))

    def test_unpaid_wages_become_arrears_then_get_cleared(self):
        g = starter()
        g.ledger["land"] += g.cash
        g.cash = 0
        g.auto_sell = False
        g.step_day()
        self.assertGreater(g.arrears, 0)
        invariants(self, g)
        self.assertFalse(g.buy("drill", 0, 0)[0])
        self.assertFalse(g.hire("manager")[0])
        owed = g.arrears
        g.step_day()
        self.assertAlmostEqual(g.flow["mined"], 4.75)     # half speed while unpaid
        self.assertGreater(g.arrears, owed)
        g.sell_all()
        self.assertEqual(g.arrears, 0)
        invariants(self, g)

    def test_idle_territory_has_no_upkeep(self):
        g = rich()
        g.researched = ["geology1"]
        g.buy_land(1)
        self.assertEqual(g.daily_costs()["upkeep"], 0)
        g.buy("drill", 0, 1)
        self.assertEqual(g.daily_costs()["upkeep"], 8000)

    def test_no_soft_lock(self):
        g = starter()
        for m in list(g.machines):
            g.sell_machine(m["id"])
        for role in ("operator", "driver", "technician"):
            g.fire(role)
        g.ledger["land"] += g.cash
        g.cash = 0
        g.step_day()
        self.assertGreater(g.ledger["grants"], 0)
        for cat in mt.CATEGORIES:
            self.assertTrue(g.buy(cat, 0)[0], cat)
        self.assertTrue(g.staff_all()[0])
        g.step_day()
        self.assertGreater(g.flow["processed"], 0)
        invariants(self, g)

    def test_no_grant_for_a_healthy_company(self):
        g = mt.Game(1)
        for _ in range(100):
            g.step_day()
        self.assertEqual((g.ledger["grants"], g.cash), (0, 2_000_000))


class Market(Base):                                      # feature 6
    def test_prices_move_stay_bounded_and_cannot_be_rerolled(self):
        g = mt.Game(99)
        seen = set()
        for _ in range(3000):
            g.step_day()
            for m, p in g.price_mult.items():
                self.assertTrue(0.6 <= p <= 1.6)
            seen.add(g.price_mult["gold"])
        self.assertGreater(len(seen), 500)
        self.assertEqual(len(g.price_history["gold"]), 60)
        mt.write_save(g)
        a, b = mt.read_save()[0], mt.read_save()[0]
        a.step_day()
        b.step_day()
        self.assertEqual(a.price_mult, b.price_mult)

    def test_manual_and_auto_selling(self):
        g = starter()
        self.assertTrue(g.toggle_auto_sell()[0])
        g.step_day()
        self.assertEqual(g.ledger["revenue"], 0)
        value = round(g.stock["coal"] * g.sell_price("coal"))
        self.assertTrue(g.sell("coal")[0])
        self.assertEqual(g.ledger["revenue"], value)
        self.assertFalse(g.sell("coal")[0])
        self.assertFalse(g.sell("plutonium")[0])
        self.assertTrue(g.sell_all()[0])
        self.assertFalse(g.sell_all()[0])


class Research(Base):                                    # feature 7
    def test_prerequisites_timing_and_single_queue(self):
        g = rich()
        self.assertFalse(g.start_research("drill3")[0])
        cash = g.cash
        self.assertTrue(g.start_research("drill2")[0])
        self.assertEqual(cash - g.cash, 900_000)
        self.assertFalse(g.start_research("truck2")[0])
        for _ in range(3):
            g.step_day()
        self.assertFalse(g.buy("drill", 1, 0)[0])
        g.step_day()
        self.assertTrue(g.buy("drill", 1, 0)[0])
        self.assertFalse(g.start_research("drill2")[0])
        self.assertFalse(g.start_research("nope")[0])

    def test_every_project_completes_in_order_and_has_its_effect(self):
        g = rich()
        todo = list(mt.RESEARCH)
        while todo:
            rid = next(r for r in todo if all(p in g.researched for p in mt.RESEARCH[r][3]))
            self.assertTrue(g.start_research(rid)[0], rid)
            for _ in range(mt.RESEARCH[rid][2]):
                g.step_day()
            self.assertIn(rid, g.researched)
            todo.remove(rid)
        for cat in mt.CATEGORIES:
            self.assertTrue(all(g.unlocked(cat, t) for t in range(4)))
        self.assertEqual(g.storage_cap(), 600)
        self.assertEqual(g.offline_rules(), (86400, 0.75))
        g.buy("drill", 0, 0)
        g.hire("operator")
        self.assertEqual(g.daily_costs()["power"], 1600)


class Territory(Base):                                   # feature 8
    def test_order_research_and_cost(self):
        g = rich()
        self.assertFalse(g.buy_land(1)[0])
        g.researched = [r for r in mt.RESEARCH if r.startswith("geology")]
        self.assertFalse(g.buy_land(2)[0])
        for i in range(1, 5):
            cash = g.cash
            self.assertTrue(g.buy_land(i)[0])
            self.assertEqual(cash - g.cash, mt.cents(mt.TERRITORIES[i][1]))
            self.assertFalse(g.buy_land(i)[0])
            self.assertTrue(g.buy("drill", 0, i)[0])
        self.assertEqual(g.slot_limit("truck"), 20)
        self.assertIsNone(g.next_land())
        self.assertFalse(g.buy_land(5)[0])

    def test_territory_determines_minerals(self):
        for i in range(5):
            g = rich()
            g.lands = list(range(5))
            g.buy("drill", 0, i)
            g.hire("operator")
            g.step_day()
            self.assertEqual({m for m, q in g.yard.items() if q > 0}, set(mt.TERRITORIES[i][5]))


class Offline(Base):                                     # feature 9
    def test_short_negative_and_junk_durations(self):
        for secs in (0, 179, -5000, float("nan"), float("inf"), None):
            g = starter()
            self.assertIsNone(g.apply_offline(secs), secs)
            self.assertEqual(g.day, 1)

    def test_one_hour_is_half_rate(self):
        g = starter()
        r = g.apply_offline(3600)
        self.assertEqual(r["days"], 20)
        self.assertEqual(g.day, 21)
        live = starter()
        for _ in range(20):
            live.step_day()
        live_gain = live.cash - starter().cash
        self.assertTrue(0.4 < r["earned"] / live_gain < 0.6, r["earned"] / live_gain)
        invariants(self, g)

    def test_a_night_away_does_not_skip_the_game(self):
        g = starter()
        r = g.apply_offline(10**7)
        self.assertEqual(r["days"], 160)
        self.assertLess(r["earned"], 6_000_000)       # under $60,000 from a starter mine
        self.assertEqual(g.lands, [0])

    def test_cap(self):
        a, b = starter(), starter()
        ra, rb = a.apply_offline(8 * 3600), b.apply_offline(10**9)
        self.assertEqual(ra["earned"], rb["earned"])
        self.assertTrue(rb["capped"] and not ra["capped"])

    def test_held_stock_is_not_sold(self):
        g = starter()
        g.auto_sell = False
        g.step_day()
        held = dict(g.stock)
        g.apply_offline(3600)
        self.assertEqual(g.stock, held)
        self.assertFalse(g.auto_sell)

    def test_never_loses_money_and_never_pays_grants(self):
        g = starter()
        g.fire("driver")
        for _ in range(20):
            g.hire("manager")
        worth = g.cash - g.arrears
        r = g.apply_offline(3600)
        self.assertEqual((r["days"], r["earned"], g.cash - g.arrears, g.day), (0, 0, worth, 1))
        g = mt.Game(1)
        g.ledger["land"] += g.cash
        g.cash = 0
        r = g.apply_offline(3600)
        self.assertEqual((r["earned"], g.ledger["grants"]), (0, 0))
        invariants(self, g)

    def test_claimed_only_once_across_restarts(self):
        g = starter()
        mt.write_save(g, now=1000.0)
        screen = pg.display.set_mode((1280, 720))
        first = mt.App(screen, now=1000.0 + 3600)
        self.assertEqual(first.game.day, 21)
        saved_at = mt.read_save()[1]
        second = mt.App(screen, now=saved_at + 5)
        self.assertEqual((second.game.day, second.game.cash), (21, first.game.cash))

    def test_maximum_offline_load_time(self):
        g = playthrough.play(1)[0]
        g.researched = list(mt.RESEARCH)
        start = time.perf_counter()
        r = g.apply_offline(10**7)
        took = time.perf_counter() - start
        print(f"\n  24 h of offline time on a full empire: {r['days']} days in {took:.2f} s")
        self.assertLess(took, 8)
        invariants(self, g)


class SaveLoad(Base):                                    # feature 10
    def late_game(self):
        g = playthrough.play(5)[0]
        g.auto_sell = False
        g.step_day()
        g.start_research("night")
        return g

    def test_round_trip_is_exact(self):
        g = self.late_game()
        mt.write_save(g)
        h = mt.read_save()[0]
        self.assertEqual(g.to_dict(), h.to_dict())
        for _ in range(50):
            g.step_day()
            h.step_day()
        self.assertEqual(g.to_dict(), h.to_dict())

    def test_reloading_every_few_days_matches_never_reloading(self):
        a = playthrough.play(4)[0]
        b = playthrough.play(4, save_every=7)[0]
        self.assertEqual(a.to_dict(), b.to_dict())

    def test_damaged_file_uses_backup(self):
        g = starter()
        mt.write_save(g)
        g.step_day()
        mt.write_save(g)
        with open(mt.save_path("autosave"), "w") as f:
            f.write('{"version": 1, "ga')
        h, _, warn = mt.read_save()
        self.assertEqual(h.day, 1)
        self.assertIn("backup", warn)

    def test_all_copies_damaged_is_reported_not_crashed(self):
        with open(mt.save_path("autosave"), "wb") as f:
            f.write(b"\x00\xff garbage")
        h, _, warn = mt.read_save()
        self.assertIsNone(h)
        self.assertIn("damaged", warn)
        self.assertTrue(os.path.exists(mt.save_path("autosave") + ".damaged"))

    def test_tampered_or_inconsistent_saves_rejected(self):
        good = starter().to_dict()
        edits = [("cash", 10**12), ("cash", -1), ("cash", 1.5), ("day", 0), ("lands", [0, 2]),
                 ("researched", ["magic"]), ("staff", {}), ("machines", [{"cat": "x"}]),
                 ("yard", {m: -1 for m in mt.MINERALS}), ("auto_sell", 1),
                 ("price_mult", {m: float("nan") for m in mt.MINERALS}),
                 ("research_job", ["drill2", 0]), ("next_id", 1), ("history", [[1]])]
        for key, value in edits:
            bad = copy.deepcopy(good)
            bad[key] = value
            with self.assertRaises(mt.SaveError, msg=key):
                mt.Game.from_dict(bad)
        for junk in (None, [], {}, "x"):
            with self.assertRaises(mt.SaveError):
                mt.Game.from_dict(junk)

    def test_fuzzed_save_files_never_crash(self):
        g = starter()
        mt.write_save(g)
        with open(mt.save_path("autosave"), "rb") as f:
            raw = f.read()
        rng = random.Random(3)
        for _ in range(1500):
            data = bytearray(raw)
            for _ in range(rng.randint(1, 6)):
                data[rng.randrange(len(data))] = rng.choice(b'0123456789-{}[]",.eNax ')
            with open(mt.save_path("fz"), "wb") as f:
                f.write(data)
            h = mt.read_save("fz")[0]
            if h:
                h.step_day()


class Stress(Base):
    def test_random_actions(self):
        for seed in range(150):
            rng = random.Random(seed)
            g = mt.Game(seed + 1) if seed % 3 else rich(seed + 1, 10**9)
            for step in range(600):
                ids = [m["id"] for m in g.machines] or [0]
                rng.choice([
                    lambda: g.buy(rng.choice(mt.CATEGORIES), rng.randrange(4), rng.randrange(5)),
                    lambda: g.upgrade(rng.choice(ids)), lambda: g.sell_machine(rng.choice(ids)),
                    lambda: g.hire(rng.choice(list(mt.STAFF))), lambda: g.fire(rng.choice(list(mt.STAFF))),
                    g.staff_all, lambda: g.start_research(rng.choice(list(mt.RESEARCH))),
                    lambda: g.buy_land(rng.randrange(5)), lambda: g.sell(rng.choice(mt.MINERALS)),
                    g.sell_all, g.toggle_auto_sell, g.step_day, g.step_day, g.step_day,
                    lambda: g.apply_offline(rng.choice([10, 61, 600])),
                ])()
                if step % 25 == 0:
                    invariants(self, g)
                    mt.Game.from_dict(json.loads(json.dumps(g.to_dict())))
            invariants(self, g)

    def test_long_run(self):
        g = playthrough.play(2)[0]
        for _ in range(20000):
            g.step_day()
        invariants(self, g)
        self.assertEqual(len(g.history), 30)
        self.assertLess(len(json.dumps(g.to_dict())), 60_000)


class Interface(Base):
    def setUp(self):
        super().setUp()
        self.screen = pg.display.set_mode((1280, 720))
        self.app = mt.App(self.screen)

    def click(self, key):
        self.app.draw()
        found = [r for r, k, _ in self.app.buttons if k == key]
        self.assertTrue(found, f"no button {key}")
        r = found[-1]
        sw, sh = self.screen.get_size()
        s = min(sw / mt.W, sh / mt.H)
        pos = (r.centerx * s + (sw - mt.W * s) / 2, r.centery * s + (sh - mt.H * s) / 2)
        pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=(int(pos[0]), int(pos[1]))))
        for e in pg.event.get():
            self.app.handle(e)

    def key(self, k):
        self.app.handle(pg.event.Event(pg.KEYDOWN, key=k))

    def test_new_player_path_by_clicks_only(self):
        app = self.app
        self.assertIn("Welcome", app.dialog[0])
        app.update(60)
        self.assertEqual(app.game.day, 1)               # paused behind the dialog
        self.click("dlg0")
        for cat in mt.CATEGORIES:
            self.click("cat" + cat)
            self.click("buy0")
        self.click("tabStaff")
        self.click("staffall")
        self.click("speed4")
        for _ in range(400):
            app.update(0.1)
        self.assertGreater(app.game.ledger["revenue"], 0)

    def test_every_button_on_every_screen(self):
        self.click("dlg0")
        app = self.app
        app.game = playthrough.play(1)[0]
        app.game.auto_sell = False
        app.game.step_day()
        app.game.researched.remove("night")
        base = app.game.to_dict()
        total = 0
        views = [(t, c) for t in app.TABS for c in (mt.CATEGORIES if t == "Fleet" else [None])]
        for tab, cat in views:
            app.tab, app.scroll, app.land = tab, 0, 0
            app.category = cat or "drill"
            app.draw()
            keys = [k for _, k, _ in app.buttons]
            self.assertEqual(len(keys), len(set(keys)), keys)
            for k in keys:
                app.game = mt.Game.from_dict(copy.deepcopy(base))
                app.tab, app.category, app.dialog, app.running = tab, cat or "drill", None, True
                app.scroll, app.land = (1 if k == "up" else 0), 0
                self.click(k)
                app.draw()
                invariants(self, app.game)
                total += 1
        print(f"\n  clicked {total} button instances across {len(views)} screens")

    def test_buttons_change_what_they_claim(self):
        app = self.app
        self.click("dlg0")
        app.game = rich()
        self.click("buy0")
        self.click("upg0")
        self.assertEqual(app.game.machines[0]["level"], 2)
        self.click("sellm0")
        self.assertEqual(app.game.machines, [])
        self.click("tabStaff")
        self.click("hiremanager")
        self.assertEqual(app.game.staff["manager"], 1)
        self.click("firemanager")
        self.assertEqual(app.game.staff["manager"], 0)
        self.click("tabMarket")
        self.click("auto")
        self.assertFalse(app.game.auto_sell)
        app.game.stock["gold"] = 2
        self.click("sellgold")
        self.assertEqual(app.game.stock["gold"], 0)
        app.game.stock["coal"] = 2
        self.click("sellall")
        self.assertEqual(app.game.stock["coal"], 0)
        self.click("tabR&D")
        self.click("resgeology1")
        self.assertEqual(app.game.research_job[0], "geology1")
        for _ in range(4):
            app.game.step_day()
        self.click("tabLand")
        self.click("land1")
        self.assertEqual(app.game.lands, [0, 1])
        self.click("view1")
        self.assertEqual(app.land, 1)
        self.click("land0")
        self.assertEqual(app.land, 0)
        for k, check in [("cam0", "yaw"), ("cam2", "dist")]:
            before = getattr(app.camera, check)
            self.click(k)
            self.assertNotEqual(getattr(app.camera, check), before)
        for speed in (0, 2, 1):
            self.click(f"speed{speed}")
            self.assertEqual(app.speed, speed)

    def test_menu_save_load_new_quit(self):
        app = self.app
        self.click("dlg0")
        self.click("tabMenu")
        self.click("load")
        self.assertIn("No saved game", app.toast)
        app.game.buy("drill", 0, 0)
        self.click("save")
        app.game.buy("truck", 0)
        self.click("load")
        self.assertEqual(len(app.game.machines), 1)
        self.click("new")
        self.click("dlg1")                               # cancel
        self.assertEqual(len(app.game.machines), 1)
        self.click("new")
        self.click("dlg0")
        self.assertEqual((app.game.machines, app.game.day), ([], 1))
        self.click("tabMenu")
        self.click("load")                               # manual save survives a new game
        self.assertEqual(len(app.game.machines), 1)
        self.click("quit")
        self.assertFalse(app.running)
        self.assertEqual(len(mt.read_save()[0].machines), 1)

    def test_keys_mouse_wheel_drag_and_resize(self):
        app = self.app
        self.key(pg.K_RETURN)
        self.assertIsNone(app.dialog)
        self.key(pg.K_SPACE)
        self.assertEqual(app.speed, 0)
        app.update(30)
        self.assertEqual(app.game.day, 1)
        for k, v in [(pg.K_2, 2), (pg.K_3, 4), (pg.K_1, 1)]:
            self.key(k)
            self.assertEqual(app.speed, v)
        for k in (pg.K_q, pg.K_e, pg.K_PLUS, pg.K_MINUS, pg.K_UP, pg.K_DOWN, pg.K_LEFT, pg.K_RIGHT):
            self.key(k)
            app.draw()
        self.key(pg.K_ESCAPE)
        self.assertEqual(app.tab, "Menu")
        app.draw()
        yaw = app.camera.yaw
        app.handle(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=(400, 400)))
        app.handle(pg.event.Event(pg.MOUSEMOTION, rel=(50, 500), pos=(450, 500), buttons=(1, 0, 0)))
        app.handle(pg.event.Event(pg.MOUSEBUTTONUP, button=1, pos=(450, 500)))
        self.assertNotEqual(app.camera.yaw, yaw)
        self.assertLessEqual(app.camera.pitch, 1.35)
        for _ in range(60):
            app.handle(pg.event.Event(pg.MOUSEWHEEL, y=1, x=0))
        app.draw()
        for size in [(1920, 1080), (800, 600), (640, 900)]:
            self.screen = app.screen = pg.display.set_mode(size)
            self.click("tabStaff")
            self.assertEqual(app.tab, "Staff", size)
            self.click("tabBooks")

    def test_stalled_window_does_not_skip_days(self):
        self.click("dlg0")
        self.app.update(3600)
        self.assertEqual(self.app.game.day, 1)

    def test_extreme_views_and_frame_time(self):
        self.click("dlg0")
        app = self.app
        app.game = playthrough.play(1)[0]
        rng = random.Random(1)
        worst = 0
        for n in range(600):
            app.land = rng.randrange(5)
            app.camera.yaw = rng.uniform(0, 6.3)
            app.camera.pitch = rng.uniform(0.3, 1.35)
            app.camera.dist = rng.uniform(18, 90)
            app.tab = rng.choice(app.TABS)
            app.update(0.25)
            t = time.perf_counter()
            app.draw()
            worst = max(worst, time.perf_counter() - t)
        t = time.perf_counter()
        for _ in range(600):
            app.update(1 / 30)
            app.draw()
        avg = (time.perf_counter() - t) / 600
        print(f"\n  full empire frame time: average {avg * 1000:.1f} ms, worst {worst * 1000:.1f} ms")
        self.assertLess(avg, 0.033)
        self.assertLessEqual(len(app.text_cache), 601)


class Regressions(Base):
    def test_failed_save_warns_before_quitting(self):
        app = mt.App(pg.display.set_mode((1280, 720)))
        blocker = os.path.join(self.dir, "file")
        open(blocker, "w").close()
        os.environ["MT3D_SAVE_DIR"] = os.path.join(blocker, "nope")
        app.quit()
        self.assertTrue(app.running)
        self.assertIn("Could not save", app.dialog[0])
        app.force_quit()
        self.assertFalse(app.running)

    def test_full_storage_is_reported(self):
        g = starter()
        g.auto_sell = False
        for _ in range(60):
            g.step_day()
        self.assertTrue(g.blocked("plant"))
        app = mt.App(pg.display.set_mode((1280, 720)), load=False)
        app.game = g
        self.assertIn("Warehouse full", app.next_goal())


if __name__ == "__main__":
    unittest.main(verbosity=1)
