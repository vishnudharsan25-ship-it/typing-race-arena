"""Full play-through test: register -> admin groups -> race typing + coding MCQs -> performance data."""
import json
import time

import pytest

from extensions import db, socketio
from models import McqAttempt, Player, PlayerScore, RaceGroup, RaceRound, Tournament, TypingAttempt


def _register(app, name, car="neon"):
    client = app.test_client()
    resp = client.post("/register", data={
        "name": name, "car": car,
        "registration_number": f"{name[:3].upper()}-001",
    }, follow_redirects=False)
    assert resp.status_code == 302 and "/waiting" in resp.headers.get("Location", ""), resp.data[:200]
    return client


def _admin_client(app):
    client = app.test_client()
    resp = client.post("/admin/login", data={
        "username": app.config["TEST_ADMIN_USERNAME"],
        "password": app.config["TEST_ADMIN_PASSWORD"],
    }, follow_redirects=False)
    assert resp.status_code == 302 and "/admin" in resp.headers.get("Location", "")
    return client


def _wait_active(app, round_id, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        with app.app_context():
            race = db.session.get(RaceRound, round_id)
            if race and race.status == "active":
                return race
        time.sleep(0.25)
    raise AssertionError("round never became active")


def _answer_index_for(app, round_id, mcq_index):
    with app.app_context():
        race = db.session.get(RaceRound, round_id)
        return json.loads(race.mcq_json)[mcq_index]["answer_index"]


def _play(app, client, group_id, round_id, wrong_at_progress=2, mcq_mode=None, max_steps=90):
    """Play via real socket events. mcq_mode: {mcq_index: 'correct'|'wrong'}."""
    mcq_mode = mcq_mode or {}
    sio = socketio.test_client(app, flask_test_client=client)
    scores_after_each = []
    try:
        joined = sio.emit("race:join", {"group_id": group_id}, callback=True)
        assert joined and not joined.get("error"), joined
        for _ in range(max_steps):
            state = client.get(f"/api/player-state/{group_id}").get_json()
            my = state["my_score"]
            if my["completed"]:
                break
            if my.get("mcq_pending"):
                idx = my["mcq_pending"]["index"]
                correct_idx = _answer_index_for(app, round_id, idx)
                mode = mcq_mode.get(idx, "correct")
                chosen = correct_idx if mode == "correct" else (correct_idx + 1) % len(my["mcq_pending"]["options"])
                resp = sio.emit("race:mcq_submit", {"group_id": group_id, "answer_index": chosen}, callback=True)
                assert resp.get("ok"), resp
                assert resp["correct"] == (mode == "correct")
                scores_after_each.append(resp["state"]["my_score"]["score"])
                continue
            progress = my["progress"]
            token = state["round"]["challenge"][progress]
            submitted = "WRONGTOKEN" if progress == wrong_at_progress else token
            resp = sio.emit("race:submit", {"group_id": group_id, "word": submitted}, callback=True)
            assert resp.get("ok"), resp
            scores_after_each.append(resp["state"]["my_score"]["score"])
            if resp["state"]["my_score"].get("mcq_pending"):
                # Typing must be gated while the MCQ checkpoint is pending.
                blocked = sio.emit("race:submit", {"group_id": group_id, "word": token}, callback=True)
                assert blocked.get("mcq_required"), blocked
        final = client.get(f"/api/player-state/{group_id}").get_json()
        return final, scores_after_each
    finally:
        sio.disconnect()


def test_admin_login_and_pages(app):
    admin = _admin_client(app)
    assert admin.get("/admin").status_code == 200
    dash = admin.get("/admin").data.decode()
    assert "admin-performance-body" in dash
    assert "PLAYER PERFORMANCE BOARD" in dash
    login_page = app.test_client().get("/admin/login")
    assert login_page.status_code == 200


def test_expired_player_session_shows_recovery_instructions(app):
    player = _register(app, "SessionTester")
    with player.session_transaction() as player_session:
        player_session.clear()

    response = player.get("/race/1")

    assert response.status_code == 401
    assert b"SESSION EXPIRED" in response.data
    assert b"Register again in this browser" in response.data


def test_admin_can_create_practice_round_for_one_player(app):
    _register(app, "SoloTester")
    admin = _admin_client(app)

    rejected = admin.post("/api/admin/action", json={
        "action": "create_groups", "stage": "qualifying", "group_size": 1,
    })
    assert rejected.status_code == 400

    response = admin.post("/api/admin/action", json={
        "action": "start_practice", "group_size": 1, "timer_seconds": 120,
    })
    assert response.status_code == 200, response.get_json()
    round_id = response.get_json()["round_ids"][0]
    with app.app_context():
        race = db.session.get(RaceRound, round_id)
        assert race is not None and race.stage == "practice"
        assert PlayerScore.query.filter_by(round_id=race.id).count() == 1
    # The created practice round must be visible to the admin round-select
    # (admin.js populates it from /api/public-state groups[].round).
    public = admin.get("/api/public-state").get_json()
    practice_groups = [g for g in public["groups"] if g["stage"] == "practice" and g["round"]]
    assert len(practice_groups) == 1
    assert practice_groups[0]["round"]["id"] == round_id
    assert practice_groups[0]["round"]["status"] == "waiting"
    assert [p["name"] for p in practice_groups[0]["players"]] == ["SoloTester"]
    # ...and the admin can start it straight from that selection.
    started = admin.post("/api/admin/action", json={"action": "start_round", "round_id": round_id})
    assert started.status_code == 200, started.get_json()


def test_start_round_without_selection_starts_newest_waiting(app):
    # Regression (admin screenshot "Select a round first"): START RACE with no
    # round_id must resolve the newest waiting round server-side, not dead-end.
    _register(app, "SoloFallback")
    admin = _admin_client(app)
    created = admin.post("/api/admin/action", json={
        "action": "start_practice", "group_size": 1, "timer_seconds": 120,
    })
    assert created.status_code == 200, created.get_json()
    assert created.get_json().get("round_ids"), created.get_json()
    started = admin.post("/api/admin/action", json={"action": "start_round"})
    assert started.status_code == 200, started.get_json()
    assert started.get_json().get("round_id") == created.get_json()["round_ids"][0]
    with app.app_context():
        race = RaceRound.query.first()
        assert race.status == "countdown"


def test_new_tournament_does_not_orphan_registered_players(app):
    # Regression (live Render report): clicking NEW TOURNAMENT after a player
    # registered used to create a new tournament row, hiding that player from
    # the admin roster. It must now be refused while players exist.
    _register(app, "KeepMeTester")
    admin = _admin_client(app)
    resp = admin.post("/api/admin/action", json={"action": "create_tournament", "mode": "quick"})
    assert resp.status_code == 409, resp.get_json()
    public = admin.get("/api/public-state").get_json()
    assert [p["name"] for p in public["participants"]] == ["KeepMeTester"]
    assert public["participant_count"] == 1


def test_new_tournament_reuses_empty_tournament(app):
    admin = _admin_client(app)
    assert admin.post("/api/admin/action", json={"action": "create_tournament", "mode": "quick"}).status_code == 200
    assert admin.post("/api/admin/action", json={"action": "create_tournament", "mode": "championship"}).status_code == 200
    with app.app_context():
        assert Tournament.query.count() == 1
        assert Tournament.query.first().mode == "championship"


def test_full_race_typing_mcq_penalties_and_performance(app):
    alice = _register(app, "AliceTester", "neon")
    bob = _register(app, "BobTester", "sports")
    admin = _admin_client(app)

    resp = admin.post("/api/admin/action", json={
        "action": "create_groups", "stage": "qualifying", "group_size": 5, "timer_seconds": 180,
    })
    assert resp.status_code == 200, resp.get_json()
    with app.app_context():
        race = RaceRound.query.first()
        assert race is not None
        mcqs = json.loads(race.mcq_json or "[]")
        assert len(mcqs) == 5 and all("answer_index" in m and len(m["options"]) == 4 for m in mcqs)
        group_id, round_id = race.group_id, race.id

    # Race page renders MCQ panel + performance board.
    race_page = alice.get(f"/race/{group_id}")
    assert race_page.status_code == 200
    html = race_page.data.decode()
    for marker in ("mcq-panel", "mcq-options", "performance-body", "mcq-correct", "elapsed-time"):
        assert marker in html, marker

    resp = admin.post("/api/admin/action", json={"action": "start_round", "round_id": round_id})
    assert resp.status_code == 200, resp.get_json()
    _wait_active(app, round_id)

    # Bob plays a few tokens (1 wrong) then stops - incomplete racer.
    bob_sio = socketio.test_client(app, flask_test_client=bob)
    try:
        bob_sio.emit("race:join", {"group_id": group_id}, callback=True)
        st = bob.get(f"/api/player-state/{group_id}").get_json()
        for i in range(4):
            word = "WRONGTOKEN" if i == 3 else st["round"]["challenge"][st["my_score"]["progress"]]
            out = bob_sio.emit("race:submit", {"group_id": group_id, "word": word}, callback=True)
            assert out.get("ok"), out
            st = bob.get(f"/api/player-state/{group_id}").get_json()
    finally:
        bob_sio.disconnect()

    # Alice completes: 1 wrong token, MCQ #1 wrong, rest correct.
    final, score_history = _play(
        app, alice, group_id, round_id,
        wrong_at_progress=2, mcq_mode={1: "wrong"},
    )
    my = final["my_score"]

    # Typing performance
    assert my["correct_count"] == 39, my
    assert my["mistake_count"] == 1 and my["wrong_typed_count"] == 1
    assert my["attempts_total"] == 40
    assert my["accuracy"] == pytest.approx(97.5)
    # Wrong-token deduction: +10, +10, then -10 => 10 after 3rd submission.
    assert score_history[2] == 10, score_history[:5]

    # MCQ performance
    assert my["mcq_correct_count"] == 4, my
    assert my["mcq_wrong_count"] == 1
    assert my["mcq_attempted"] == 5 and my["mcq_total"] == 5
    assert my["mcq_accuracy"] == pytest.approx(80.0)
    assert my["mcq_pending"] is None
    assert len(my["mcq_attempts"]) == 5
    assert [a["correct"] for a in my["mcq_attempts"]] == [True, False, True, True, True]

    # Overall round points / penalty / time
    assert my["penalty_points"] == 1 * 10 + 1 * 15
    assert my["completed"] is True
    assert my["completion_ms"] is not None
    assert my["time_ms"] == my["completion_ms"]
    assert my["elapsed_ms"] == my["completion_ms"]

    # Stored server-side (admin can audit every action)
    with app.app_context():
        alice_row = Player.query.filter_by(normalized_name="alicetester").first()
        score = PlayerScore.query.filter_by(player_id=alice_row.id).first()
        assert TypingAttempt.query.filter_by(score_id=score.id).count() == 40
        assert TypingAttempt.query.filter_by(score_id=score.id, correct=False).count() == 1
        assert McqAttempt.query.filter_by(score_id=score.id).count() == 5
        assert McqAttempt.query.filter_by(score_id=score.id, correct=False).count() == 1
        bob_row = Player.query.filter_by(normalized_name="bobtester").first()
        bob_score = PlayerScore.query.filter_by(player_id=bob_row.id).first()
        assert bob_score.correct_count == 3 and bob_score.mistake_count == 1
        assert bob_score.completed is False
        assert bob_score.started_at is not None  # live elapsed time derivable

    # Public/admin state carries the full performance board data for both racers.
    public = admin.get("/api/public-state").get_json()
    results = {r["name"]: r for g in public["groups"] for r in g["round"]["results"]}
    assert results["AliceTester"]["mcq_correct_count"] == 4
    assert results["AliceTester"]["mcq_wrong_count"] == 1
    assert results["AliceTester"]["mistake_count"] == 1
    assert results["AliceTester"]["completed"] is True
    assert results["BobTester"]["correct_count"] == 3
    assert results["BobTester"]["mistake_count"] == 1
    assert results["BobTester"]["time_ms"] is not None  # elapsed time shown live
    # Leaderboard ordering data: completed Alice ahead of incomplete Bob.
    ordered = public["groups"][0]["round"]["results"]
    assert ordered[0]["name"] == "AliceTester"


def test_custom_stage_words_are_used_in_challenge(app):
    player = _register(app, "WordTester")
    admin = _admin_client(app)
    saved = admin.post("/api/admin/action", json={
        "action": "save_stage_words", "stage": "practice",
        "text": "alpha bravo charlie delta",
    })
    assert saved.status_code == 200, saved.get_json()
    assert saved.get_json()["word_count"] == 4
    created = admin.post("/api/admin/action", json={
        "action": "start_practice", "group_size": 1, "timer_seconds": 120,
    })
    assert created.status_code == 200, created.get_json()
    with app.app_context():
        race = RaceRound.query.first()
        challenge = json.loads(race.challenge_json)
        assert challenge[:6] == ["alpha", "bravo", "charlie", "delta", "alpha", "bravo"]
        group_id = race.group_id
    state = player.get(f"/api/player-state/{group_id}").get_json()
    assert state["round"]["challenge"][:4] == ["alpha", "bravo", "charlie", "delta"]


def test_auto_progression_semi_final_and_elimination(app):
    alice = _register(app, "AlSemi", "neon")
    bob = _register(app, "BobSemi", "sports")
    carol = _register(app, "CarSemi", "formula")
    admin = _admin_client(app)
    resp = admin.post("/api/admin/action", json={
        "action": "create_groups", "stage": "qualifying", "group_size": 5, "timer_seconds": 300,
    })
    assert resp.status_code == 200, resp.get_json()
    with app.app_context():
        race = RaceRound.query.first()
        group_id, round_id = race.group_id, race.id
    assert admin.post("/api/admin/action", json={"action": "start_round", "round_id": round_id}).status_code == 200
    _wait_active(app, round_id)

    # Carol starts but never finishes; Alice and Bob complete the challenge.
    carol_sio = socketio.test_client(app, flask_test_client=carol)
    try:
        carol_sio.emit("race:join", {"group_id": group_id}, callback=True)
        st = carol.get(f"/api/player-state/{group_id}").get_json()
        for _ in range(2):
            out = carol_sio.emit("race:submit", {"group_id": group_id, "word": st["round"]["challenge"][st["my_score"]["progress"]]}, callback=True)
            assert out.get("ok"), out
            st = carol.get(f"/api/player-state/{group_id}").get_json()
    finally:
        carol_sio.disconnect()
    _play(app, alice, group_id, round_id, wrong_at_progress=-1, mcq_mode={})
    _play(app, bob, group_id, round_id, wrong_at_progress=-1, mcq_mode={})

    # Admin ends the heat -> semi-final must be auto-created for finishers only,
    # still waiting for the admin's START permission.
    ended = admin.post("/api/admin/action", json={"action": "end_round", "round_id": round_id})
    assert ended.status_code == 200, ended.get_json()
    with app.app_context():
        semi = RaceRound.query.join(RaceGroup).filter(RaceGroup.stage == "semi-final").first()
        assert semi is not None and semi.status == "waiting"
        semi_group = db.session.get(RaceGroup, semi.group_id)
        assert {p.name for p in semi_group.players} == {"AlSemi", "BobSemi"}
        semi_round_id = semi.id

    alice_waiting = alice.get("/api/waiting-state").get_json()
    assert alice_waiting["eliminated"] is False
    assert alice_waiting["group_id"] == semi_group.id and alice_waiting["round_status"] == "waiting"
    carol_waiting = carol.get("/api/waiting-state").get_json()
    assert carol_waiting["eliminated"] is True and carol_waiting["next_stage"] == "semi-final"

    # Admin permission starts it (5s countdown -> active).
    started = admin.post("/api/admin/action", json={"action": "start_round", "round_id": semi_round_id})
    assert started.status_code == 200, started.get_json()
    with app.app_context():
        assert db.session.get(RaceRound, semi_round_id).status == "countdown"
    _wait_active(app, semi_round_id)
