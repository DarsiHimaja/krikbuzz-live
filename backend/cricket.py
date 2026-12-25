from dataclasses import dataclass
import random

@dataclass
class Score:
    innings: int = 1
    runs: int = 0
    wickets: int = 0
    legal_count: int = 0
    striker: int = 0
    non_striker: int = 1
    next_batter: int = 2

def delivery(seq: int, previous: Score) -> dict:
    """Produce a reproducible delivery and the resulting innings state."""
    rng = random.Random(seq * 7919)
    kind = rng.choices(["run", "wicket", "wide", "no_ball"], [85, 5, 7, 3])[0]
    bat = rng.choices([0, 1, 2, 3, 4, 6], [30, 34, 12, 1, 17, 6])[0] if kind == "run" else 0
    extra = int(kind in ("wide", "no_ball"))
    legal = kind not in ("wide", "no_ball")
    s = Score(**vars(previous))
    batter = s.striker
    over = s.legal_count // 6
    s.runs += bat + extra
    if kind == "wicket":
        s.wickets += 1
        s.striker = s.next_batter
        s.next_batter += 1
    if bat % 2:
        s.striker, s.non_striker = s.non_striker, s.striker
    if legal:
        s.legal_count += 1
        if s.legal_count % 6 == 0:
            s.striker, s.non_striker = s.non_striker, s.striker
    return dict(seq=seq, kind=kind, bat=bat, extra=extra, legal=legal,
                batter=batter, over=over, ball_in_over=previous.legal_count % 6 + 1, **vars(s))

def bucket(runs: int) -> int:
    return 0 if runs <= 5 else 1 if runs <= 10 else 2

def points(predicted: int, actual: int) -> int:
    return 10 if predicted == actual else 3 if abs(predicted - actual) == 1 else 0

def commentary(ball: dict) -> str:
    kind = ball["kind"]
    if kind == "wicket":
        return "Wicket! The batter heads back to the pavilion."
    if kind == "wide":
        return "Wide called by the umpire."
    if kind == "no_ball":
        return "No-ball called by the umpire."
    return {0: "A dot ball.", 1: "A single taken.", 2: "They come back for two.",
            3: "Three runs added.", 4: "Four! A boundary.", 6: "Six! Over the rope."}[ball["bat"]]

def commentary_choices(ball):
    if ball["kind"] == "wicket":
        alternate = "A wicket falls."
    elif ball["kind"] == "wide":
        alternate = "The delivery is called wide."
    elif ball["kind"] == "no_ball":
        alternate = "The delivery is called a no-ball."
    else:
        alternate = {0: "No run from the ball.", 1: "One run off the ball.",
                     2: "Two runs off the ball.", 3: "Three runs off the ball.",
                     4: "The batter scores four.", 6: "The batter scores six."}[ball["bat"]]
    return [commentary(ball), alternate]
