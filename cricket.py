"""Pure, deterministic T20 scoring. Only the caller chooses a delivery."""
from random import choices

TEAMS = {
    "Australia": ["Travis Head", "Mitchell Marsh", "Josh Inglis", "Glenn Maxwell",
                  "Tim David", "Marcus Stoinis", "Matthew Wade", "Pat Cummins",
                  "Mitchell Starc", "Adam Zampa", "Josh Hazlewood"],
    "India": ["Yashasvi Jaiswal", "Shubman Gill", "Suryakumar Yadav", "Sanju Samson",
              "Hardik Pandya", "Rinku Singh", "Axar Patel", "Ravi Bishnoi",
              "Arshdeep Singh", "Jasprit Bumrah", "Kuldeep Yadav"],
}
BUCKETS = ("0-5", "6-10", "11+")
OUTCOMES = ("0", "1", "2", "3", "4", "6", "W", "Wd", "Nb")
WEIGHTS = (30, 34, 10, 1, 12, 6, 5, 2, 1)


def roll(pick=choices):
    return pick(OUTCOMES, WEIGHTS)[0]


def bucket(runs):
    return BUCKETS[0 if runs <= 5 else 1 if runs <= 10 else 2]


def points(guess, actual):
    return (10, 3, 0)[abs(BUCKETS.index(guess) - BUCKETS.index(actual))]


def overs(legal):
    return f"{legal // 6}.{legal % 6}"


def rate(runs, legal):
    return round(6 * runs / legal, 2) if legal else 0


def new_card(batting, bowling):
    return dict(team=batting, fielding=bowling, runs=0, wickets=0, legal=0,
                overs="0.0", runRate=0, striker=0, partner=1, overRuns=0,
                extras=0, freeHit=False, closed=False, started=False, oversList=[],
                batters=[dict(name=name, runs=0, balls=0, fours=0, sixes=0, out=False)
                         for name in TEAMS[batting]],
                bowlers=[dict(name=TEAMS[bowling][i], runs=0, legal=0, wickets=0)
                         for i in (8, 9, 7, 10, 5 if bowling == "Australia" else 6)])


def new_match(game=1, seq=0):
    return dict(id="demo", game=game, seq=seq, innings=1, target=None, result=None,
                cards=[new_card("Australia", "India"), new_card("India", "Australia")])


def open_window(state):
    """One-based over. The first delivery, even a wide, closes the window."""
    inn = state["innings"]
    card = state["cards"][inn - 1]
    over = card["legal"] // 6 + 1 + int(card["started"])
    if card["closed"] or over > 20:
        if inn == 2:
            return dict(game=state["game"] + 1, innings=1, over=1)
        return dict(game=state["game"], innings=2, over=1)
    return dict(game=state["game"], innings=inn, over=over)


def apply(state, outcome, timestamp):
    if outcome not in OUTCOMES:
        raise ValueError("Invalid simulator outcome")
    if state["result"]:
        state.update(new_match(state["game"] + 1, state["seq"]))
    elif state["cards"][0]["closed"]:
        state["innings"] = 2
    inn = state["innings"]
    c = state["cards"][inn - 1]
    n = c["legal"] // 6
    delivery = f"{n}.{c['legal'] % 6 + 1}"
    batter = c["batters"][c["striker"]]
    bowler = c["bowlers"][n % 5]
    if c["freeHit"] and outcome == "W":
        outcome = "0"  # simulator wickets are bowled, never run-outs
    legal = outcome not in ("Wd", "Nb")
    wicket = outcome == "W"
    runs = (0 if wicket else int(outcome)) if legal else 1
    c["started"] = True
    c["runs"] += runs
    c["overRuns"] += runs
    c["legal"] += int(legal)
    c["wickets"] += int(wicket)
    c["overs"] = overs(c["legal"])
    c["runRate"] = rate(c["runs"], c["legal"])
    bowler["runs"] += runs
    bowler["legal"] += int(legal)
    bowler["wickets"] += int(wicket)
    batter["balls"] += int(outcome != "Wd")
    if legal:
        c["freeHit"] = False
        batter["runs"] += runs
        batter["fours"] += int(runs == 4)
        batter["sixes"] += int(runs == 6)
        if wicket:
            batter["out"] = True
            batter["by"] = bowler["name"]
            if c["wickets"] < 10:
                c["striker"] = c["wickets"] + 1
        elif runs % 2:
            c["striker"], c["partner"] = c["partner"], c["striker"]
    else:
        c["extras"] += runs
        c["freeHit"] |= outcome == "Nb"
    completed = legal and c["legal"] % 6 == 0
    chase = inn == 2 and c["runs"] >= state["target"]
    c["closed"] = chase or c["legal"] == 120 or c["wickets"] == 10
    if c["closed"]:
        if inn == 1:
            state["target"] = c["runs"] + 1
        elif chase:
            left = 10 - c["wickets"]
            state["result"] = f"India win by {left} wicket" + ("s" if left != 1 else "")
        else:
            margin = state["target"] - 1 - c["runs"]
            state["result"] = ("Match tied" if not margin else
                               f"Australia win by {margin} run" + ("s" if margin != 1 else ""))
    state["seq"] += 1
    ball = dict(type="ball", matchId="demo", seq=state["seq"], game=state["game"],
                innings=inn, over=n + 1, ball=delivery, outcome=outcome, legal=legal,
                runs=runs, wicket=wicket, batter=batter["name"], bowler=bowler["name"],
                team=c["team"], total=c["runs"], wickets=c["wickets"], overs=c["overs"],
                legalBalls=c["legal"], runRate=c["runRate"], overRuns=c["overRuns"],
                overEnd=completed, inningsEnd=c["closed"], timestamp=timestamp)
    if completed or c["closed"]:
        c["oversList"].append(c["overRuns"])
        c["overRuns"] = 0
        c["started"] = False
        if completed and not c["closed"]:
            c["striker"], c["partner"] = c["partner"], c["striker"]
    return ball

