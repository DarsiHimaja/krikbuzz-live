from backend.cricket import Score, delivery, bucket, points

def test_scoring_and_reproducibility():
    state = Score()
    for seq in range(1, 100):
        ball = delivery(seq, state)
        assert ball == delivery(seq, state)
        assert ball["runs"] == state.runs + ball["bat"] + ball["extra"]
        assert ball["legal_count"] == state.legal_count + int(ball["legal"])
        assert ball["wickets"] == state.wickets + int(ball["kind"] == "wicket")
        state = Score(**{key: ball[key] for key in vars(state)})
        if state.wickets == 10:
            break

def test_extras_do_not_advance_over():
    extras = [delivery(n, Score(legal_count=5)) for n in range(1, 500)]
    extras = [b for b in extras if b["kind"] in ("wide", "no_ball")]
    assert extras
    assert all(b["legal_count"] == 5 and b["extra"] == 1 for b in extras)

def test_buckets_and_points():
    assert [bucket(n) for n in [0, 5, 6, 10, 11, 20]] == [0, 0, 1, 1, 2, 2]
    assert points(1, 1) == 10
    assert points(0, 1) == 3
    assert points(0, 2) == 0
