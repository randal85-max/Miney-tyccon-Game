"""New game to full expansion where every player action is a mouse click on a real button."""
import os, tempfile
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["MT3D_SAVE_DIR"] = tempfile.mkdtemp()
import mining_tycoon_3d as mt, playthrough
pg = mt.import_pygame(); pg.init()
app = mt.App(pg.display.set_mode((mt.W, mt.H)))
clicks = 0

def click(key):
    global clicks
    app.draw()
    rect = [r for r, k, _ in app.buttons if k == key][-1]
    app.handle(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=rect.center))
    app.handle(pg.event.Event(pg.MOUSEBUTTONUP, button=1, pos=rect.center))
    clicks += 1

class Clicker:
    """Looks like the game to the bot, but acts only through the interface."""
    def __getattr__(self, name):
        return getattr(app.game, name)

    def did(self, before):
        return app.toast_good, app.toast

    def press(self, key):
        app.toast_good = False
        click(key)
        return app.toast_good, app.toast

    def fleet(self, cat, land):
        if cat == "drill" and app.land != land:
            click(f"view{land}")
        click("tabFleet"); click("cat" + cat)

    def buy(self, cat, tier, land=0):
        self.fleet(cat, land)
        return self.press(f"buy{tier}")

    def row(self, mid, key):
        m = app.game.machine(mid)
        self.fleet(m["cat"], m["land"])
        owned = [x for x in app.game.machines if x["cat"] == m["cat"]
                 and (m["cat"] != "drill" or x["land"] == m["land"])]
        index = owned.index(m)
        app.draw()
        while index >= app.scroll + 6:
            click("down"); app.draw()
        while index < app.scroll:
            click("up"); app.draw()
        return self.press(f"{key}{index - app.scroll}")

    def upgrade(self, mid): return self.row(mid, "upg")
    def sell_machine(self, mid): return self.row(mid, "sellm")
    def hire(self, role): click("tabStaff"); return self.press("hire" + role)
    def buy_land(self, i): click("tabLand"); return self.press(f"land{i}")

    def start_research(self, rid):
        click("tabR&D"); app.draw()
        while not any(k == "res" + rid for _, k, _ in app.buttons):
            if not any(k == "down" for _, k, _ in app.buttons) or app.scroll >= len(mt.RESEARCH) - 10:
                return False, "not listed"
            click("down"); app.draw()
        return self.press("res" + rid)

click("dlg0")
g = Clicker()
reached = {}
while app.game.day < 2000:
    for _ in range(3):
        playthrough.turn(g)
    day = app.game.day
    while app.game.day == day:          # real frame loop advances the calendar
        app.update(0.25)
    assert app.game.reconcile() == 0
    for i in app.game.lands:
        if i not in reached:
            reached[i] = app.game.day
            print(f"reached {mt.TERRITORIES[i][0]:15s} day {app.game.day:4d}  cash {mt.money(app.game.cash)}")
    if app.game.day % 50 == 0:          # save, reload and carry on
        click("tabMenu"); click("save"); click("load")
    if len(app.game.lands) == 5 and len(app.game.researched) == len(mt.RESEARCH):
        break
for _ in range(2000):
    app.update(0.25)
app.draw()
print(f"done: day {app.game.day}, territories {len(app.game.lands)}/5, research "
      f"{len(app.game.researched)}/{len(mt.RESEARCH)}, machines {len(app.game.machines)}, {clicks} clicks, "
      f"books difference {app.game.reconcile()}")
assert len(app.game.lands) == 5 and len(app.game.researched) == len(mt.RESEARCH)
