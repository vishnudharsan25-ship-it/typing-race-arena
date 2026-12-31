import json
import os
import re
import secrets
import threading
import time
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

import click
from flask import Flask, abort, current_app, flash, jsonify, redirect, render_template, request, session, url_for
from flask_socketio import emit, join_room
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from extensions import db, socketio
from game.mcq_engine import make_mcqs, pending_mcq_index, public_mcq
from game.racing_engine import elapsed_ms, progress_percent
from game.ranking import rank_results
from game.scoring import accuracy as calc_accuracy, apply_typing_result, wpm as calc_wpm
from game.tournament import qualify, split_groups
from game.typing_engine import is_correct, make_challenge, normalize_submission
from models import Admin, GroupPlayer, McqAttempt, Player, PlayerScore, RaceGroup, RaceRound, StageWords, Tournament, TournamentResult, TypingAttempt

CAR_CHOICES = {
    "sports": "Apex GT", "supercar": "Vortex X", "formula": "Formula Nova",
    "muscle": "Thunder V8", "neon": "Neon Pulse", "classic": "Retro Racer",
}
VALID_STAGES = {"practice", "qualifying", "semi-final", "final", "grand-finale"}
STAGE_TIMERS = {"practice": 120, "qualifying": 180, "semi-final": 240, "final": 300, "grand-finale": 300}
STAGE_PROGRESSION = {"practice": "qualifying", "qualifying": "semi-final", "semi-final": "grand-finale"}


def _parse_words(text_or_list):
    """Parse admin-entered words (text split on whitespace/commas, or a list)."""
    if isinstance(text_or_list, (list, tuple)):
        raw = [str(item) for item in text_or_list]
    else:
        raw = re.split(r"[\s,;]+", str(text_or_list or ""))
    words, seen = [], set()
    for token in raw:
        token = token.strip()
        if not token or len(token) > 30 or token in seen:
            continue
        seen.add(token)
        words.append(token)
        if len(words) >= 200:
            break
    return words


def _challenge_for_stage(tournament_id, stage, number, custom_words=None):
    """Admin custom words for the stage if saved/given, else the built-in list."""
    count = int(current_app.config.get("RACE_WORD_COUNT", 40))
    words = list(custom_words or [])
    if not words:
        row = StageWords.query.filter_by(tournament_id=tournament_id, stage=stage).first()
        if row:
            try:
                words = json.loads(row.words_json or "[]")
            except Exception:
                words = []
    if words:
        return [words[i % len(words)] for i in range(count)]
    return make_challenge(count, seed=f"{tournament_id}:{stage}:{number}")


def _normalized(value):
    return "".join(ch for ch in unicodedata.normalize("NFKC", value).casefold().strip() if not ch.isspace())


def _active_tournament():
    tournament = Tournament.query.order_by(Tournament.id.desc()).first()
    if tournament is None:
        tournament = Tournament(name="Association Championship 2026", mode="quick")
        db.session.add(tournament)
        # Commit immediately so the tournament id is stable across requests
        # (a flush-only row is rolled back at request teardown, which made
        # the "active" tournament appear/disappear between admin and players).
        db.session.commit()
    return tournament


def _latest_round(group_id):
    return RaceRound.query.filter_by(group_id=group_id).order_by(RaceRound.id.desc()).first()


def _score_for(player_id, round_id):
    return PlayerScore.query.filter_by(player_id=player_id, round_id=round_id).first()


def _score_data(score, now=None, include_attempts=True):
    total = len(json.loads(score.round.challenge_json or "[]"))
    if score.completed:
        elapsed = score.completion_ms
    elif score.final_elapsed_ms is not None:
        elapsed = score.final_elapsed_ms
    else:
        if score.round.status == "paused" and score.round.paused_at:
            now = score.round.paused_at
        elapsed = elapsed_ms(score.started_at, now, score.round.paused_total_ms)
    submitted = score.correct_count + score.mistake_count
    accuracy = calc_accuracy(score.correct_count, submitted)
    wpm = calc_wpm(score.correct_count, elapsed) if elapsed else 0.0
    attempts_query = TypingAttempt.query.filter_by(score_id=score.id)
    mcq_query = McqAttempt.query.filter_by(score_id=score.id)
    attempts = attempts_query.order_by(TypingAttempt.position).all() if include_attempts else None
    mcq_attempts = mcq_query.order_by(McqAttempt.mcq_index).all() if include_attempts else None
    mcq_attempt_count = len(mcq_attempts) if mcq_attempts is not None else score.mcq_current_index
    mcqs = json.loads(score.round.mcq_json or "[]")
    pending_idx = pending_mcq_index(score.progress, score.mcq_current_index, mcqs, total) if score.round.status in {"active", "paused"} else None
    mcq_pending = None
    if pending_idx is not None:
        mcq_pending = {"index": pending_idx, **public_mcq(mcqs[pending_idx])}
    return {
        "id": score.id, "player_id": score.player_id, "name": score.player.name,
        "car": score.player.car, "progress": score.progress, "total_words": total,
        "progress_percent": progress_percent(score.progress, total), "correct_count": score.correct_count,
        "mistake_count": score.mistake_count, "wrong_typed_count": score.wrong_typed_count,
        "attempts_total": submitted, "score": score.score, "penalty_points": score.penalty_points,
        "accuracy": accuracy, "wpm": wpm, "completed": score.completed,
        "completion_ms": score.completion_ms, "time_ms": score.completion_ms if score.completed else elapsed,
        "elapsed_ms": score.completion_ms if score.completed else elapsed, "started_at": score.started_at.isoformat() if score.started_at else None,
        "nitro_uses": score.nitro_uses, "streak": score.streak, "mcq_pending": mcq_pending,
        "mcq_correct_count": score.mcq_correct_count, "mcq_wrong_count": score.mcq_wrong_count,
        "mcq_attempted": mcq_attempt_count, "mcq_total": len(mcqs),
        "mcq_accuracy": calc_accuracy(score.mcq_correct_count, mcq_attempt_count),
        "mcq_attempts": ([{"correct": attempt.correct, "mcq_index": attempt.mcq_index} for attempt in mcq_attempts] if mcq_attempts is not None else []),
        "attempts": ([{"position": a.position, "submitted": a.submitted, "expected": a.expected, "correct": a.correct} for a in attempts] if attempts is not None else []),
    }


def _round_results(round_id):
    scores = PlayerScore.query.filter_by(round_id=round_id).all()
    return rank_results([_score_data(score, include_attempts=False) for score in scores])


def _official_tournament_results(tournament_id):
    stages = ("grand-finale", "final", "semi-final", "qualifying", "practice")
    for stage in stages:
        rows = TournamentResult.query.filter_by(tournament_id=tournament_id, stage=stage).order_by(TournamentResult.rank).all()
        if rows:
            return rows
    return []


def _auto_create_next_stage(tournament_id, stage, stage_results):
    """Auto-build the next stage once EVERY group of `stage` has ended.

    Top ADVANCE_PER_STAGE completed racers advance; the new groups wait for an
    explicit admin START (permission-gated, 5-second countdown). Returns the
    created round ids (empty when nothing was created).
    """
    next_stage = STAGE_PROGRESSION.get(stage)
    if not next_stage:
        return []
    if RaceGroup.query.filter_by(tournament_id=tournament_id, stage=next_stage).first():
        return []
    stage_groups = RaceGroup.query.filter_by(tournament_id=tournament_id, stage=stage).all()
    if not stage_groups or any(
        (_latest_round(g.id) is None or _latest_round(g.id).status != "ended") for g in stage_groups
    ):
        return []
    try:
        advance_count = int(current_app.config.get("ADVANCE_PER_STAGE", 10))
    except (TypeError, ValueError):
        advance_count = 10
    selected_ids = [r["player_id"] for r in stage_results if r.get("completed")][:advance_count]
    selected = [p for p in (db.session.get(Player, pid) for pid in selected_ids) if p]
    if len(selected) < 2:
        return []
    try:
        group_size = int(current_app.config.get("DEFAULT_GROUP_SIZE", 5))
    except (TypeError, ValueError):
        group_size = 5
    timer = STAGE_TIMERS.get(next_stage, 180)
    created = []
    for number, members in enumerate(split_groups(selected, group_size), start=1):
        group = RaceGroup(tournament_id=tournament_id, stage=next_stage, group_number=number, status="waiting")
        group.players = members
        db.session.add(group)
        db.session.flush()
        race_round = RaceRound(
            group_id=group.id, stage=next_stage, status="waiting", timer_seconds=timer,
            challenge_json=json.dumps(_challenge_for_stage(tournament_id, next_stage, number)),
            mcq_json=json.dumps(make_mcqs(5, seed=f"{tournament_id}:{next_stage}:{number}"))
            if current_app.config.get("ENABLE_RACE_MCQS", False) else [],
        )
        db.session.add(race_round)
        db.session.flush()
        created.append(race_round.id)
        for member in members:
            db.session.add(PlayerScore(player_id=member.id, round_id=race_round.id, group_id=group.id))
    tournament = db.session.get(Tournament, tournament_id)
    if tournament:
        tournament.status = "ready"
        tournament.announcement = (
            f"{next_stage.replace('-', ' ').title()} created for {len(selected)} selected racers. "
            "Waiting for the race director to start it."
        )
    return created


def _expire_round(round_obj):
    if round_obj.status not in {"active", "paused", "countdown"}:
        return
    if round_obj.status == "paused" and round_obj.paused_at:
        round_obj.paused_total_ms += int((datetime.utcnow() - round_obj.paused_at).total_seconds() * 1000)
        round_obj.paused_at = None
    round_obj.status = "ended"
    round_obj.ended_at = datetime.utcnow()
    group = db.session.get(RaceGroup, round_obj.group_id)
    if group:
        group.status = "ended"
    db.session.flush()
    for score in PlayerScore.query.filter_by(round_id=round_obj.id).all():
        if score.completed:
            continue
        # Freeze elapsed display separately; incomplete racers never receive completion times.
        score.completion_ms = None
        score.final_elapsed_ms = elapsed_ms(score.started_at, round_obj.ended_at, round_obj.paused_total_ms)
    db.session.flush()
    final_results = _round_results(round_obj.id)
    if group:
        tournament_id = group.tournament_id
        stage_results = []
        stage_rounds = RaceRound.query.join(RaceGroup).filter(
            RaceGroup.tournament_id == tournament_id,
            RaceRound.stage == round_obj.stage,
            RaceRound.status == "ended",
        ).all()
        for stage_round in stage_rounds:
            stage_results.extend(_round_results(stage_round.id))
        stage_results = rank_results(stage_results)
        for old in TournamentResult.query.filter_by(tournament_id=tournament_id, stage=round_obj.stage).all():
            db.session.delete(old)
        for position, result in enumerate(stage_results, start=1):
            db.session.add(TournamentResult(
                tournament_id=tournament_id, player_id=result["player_id"], rank=position,
                mistakes=result["mistake_count"], completion_ms=result["completion_ms"],
                accuracy=result["accuracy"], wpm=result["wpm"], stage=round_obj.stage,
            ))
        _auto_create_next_stage(tournament_id, round_obj.stage, stage_results)
    db.session.commit()
    socketio.emit("round:ended", {"round_id": round_obj.id, "results": final_results}, to=f"group_{round_obj.group_id}")


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["SQLALCHEMY_DATABASE_URI"].replace("sqlite:///", "")).parent.mkdir(parents=True, exist_ok=True) if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite:///") else None
    db.init_app(app)
    socketio.init_app(app, cors_allowed_origins=app.config.get("SOCKETIO_CORS_ALLOWED_ORIGINS", []), manage_session=True)

    with app.app_context():
        db.create_all()
        # Bootstrap the admin from env (ADMIN_USERNAME / ADMIN_PASSWORD) when
        # configured and that user doesn't exist yet — used by tests and by
        # fresh hosting deploys (e.g. Render) where no admin rows exist.
        _admin_username = app.config.get("TEST_ADMIN_USERNAME", "admin")
        _admin_password = app.config.get("TEST_ADMIN_PASSWORD") or ""
        if _admin_password and not Admin.query.filter_by(username=_admin_username).first():
            db.session.add(Admin(username=_admin_username, password_hash=generate_password_hash(_admin_password)))
            db.session.commit()

    @app.cli.command("create-admin")
    @click.option("--username", prompt=True)
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin(username, password):
        if len(password) < 12:
            raise click.ClickException("Use an admin password of at least 12 characters.")
        if Admin.query.filter_by(username=username).first():
            raise click.ClickException("That administrator already exists.")
        db.session.add(Admin(username=username.strip(), password_hash=generate_password_hash(password)))
        db.session.commit()
        click.echo("Administrator created.")

    def current_player():
        player_id = session.get("player_id")
        return db.session.get(Player, player_id) if player_id else None

    def admin_required():
        if not session.get("admin_id"):
            abort(401)
        admin = db.session.get(Admin, session["admin_id"])
        if admin is None:
            session.clear()
            abort(401)
        return admin

    def player_required():
        player = current_player()
        if player is None:
            if request.path.startswith("/race/"):
                return None
            abort(401)
        return player

    @app.get("/")
    def index():
        tournament = _active_tournament()
        count = Player.query.filter_by(tournament_id=tournament.id).count()
        return render_template("index.html", tournament=tournament, participant_count=count, max_players=app.config["MAX_PLAYERS"], cars=CAR_CHOICES)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        tournament = _active_tournament()
        if request.method == "GET":
            return render_template("register.html", tournament=tournament, cars=CAR_CHOICES, participant_count=Player.query.filter_by(tournament_id=tournament.id).count(), max_players=app.config["MAX_PLAYERS"])
        name = (request.form.get("name") or "").strip()
        reg_number = (request.form.get("registration_number") or "").strip()
        car = request.form.get("car", "neon")
        if not tournament.registration_open:
            flash("Registration is closed.", "error")
        elif len(name) < 2 or len(name) > 40 or any(ord(c) < 32 for c in name):
            flash("Enter a name between 2 and 40 characters.", "error")
        elif car not in CAR_CHOICES:
            flash("Choose one of the available cars.", "error")
        elif Player.query.filter_by(tournament_id=tournament.id).count() >= app.config["MAX_PLAYERS"]:
            flash("The participant limit has been reached.", "error")
        elif Player.query.filter_by(tournament_id=tournament.id, normalized_name=_normalized(name)).first():
            flash("That name is already registered.", "error")
        elif reg_number and Player.query.filter_by(tournament_id=tournament.id, registration_number=reg_number).first():
            flash("That registration number is already in use.", "error")
        else:
            player = Player(name=name, normalized_name=_normalized(name), registration_number=reg_number or None, car=car, tournament_id=tournament.id, session_token=secrets.token_urlsafe(32))
            db.session.add(player)
            db.session.commit()
            # Drop any previous player's identity only (keep an admin login in the same browser).
            session.pop("player_id", None)
            session.pop("player_token", None)
            session["player_id"] = player.id
            session["player_token"] = player.session_token
            session.permanent = True
            return redirect(url_for("waiting_room"))
        return render_template("register.html", tournament=tournament, cars=CAR_CHOICES, participant_count=Player.query.filter_by(tournament_id=tournament.id).count(), max_players=app.config["MAX_PLAYERS"]), 400

    @app.get("/waiting")
    def waiting_room():
        player = player_required()
        tournament = _active_tournament()
        return render_template("waiting_room.html", player=player, tournament=tournament, cars=CAR_CHOICES)

    @app.get("/race/<int:group_id>")
    def race_page(group_id):
        player = current_player()
        group = db.session.get(RaceGroup, group_id)
        if player is None or group is None or player not in group.players:
            return render_template("session_expired.html"), 401
        race_round = _latest_round(group_id)
        if race_round is None:
            return redirect(url_for("waiting_room"))
        return render_template("race.html", player=player, group=group, race_round=race_round, cars=CAR_CHOICES)

    @app.get("/admin/login")
    def admin_login_page():
        return render_template("admin_login.html")

    @app.post("/admin/login")
    def admin_login():
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        admin = Admin.query.filter_by(username=username).first()
        if not admin or not check_password_hash(admin.password_hash, password):
            flash("Invalid administrator credentials.", "error")
            return render_template("admin_login.html"), 401
        # Drop any previous player's identity only (keep a player session in the same browser).
        session.pop("player_id", None)
        session.pop("player_token", None)
        session["admin_id"] = admin.id
        session["role"] = "admin"
        session.permanent = True
        return redirect(url_for("admin_dashboard"))

    @app.post("/admin/logout")
    def admin_logout():
        session.clear()
        return redirect(url_for("admin_login_page"))

    @app.get("/admin")
    def admin_dashboard():
        admin_required()
        tournament = _active_tournament()
        return render_template("admin.html", tournament=tournament, cars=CAR_CHOICES)

    @app.get("/leaderboard")
    def leaderboard():
        tournament = _active_tournament()
        results = _official_tournament_results(tournament.id)
        return render_template("leaderboard.html", tournament=tournament, results=results)

    @app.get("/winners")
    def winners():
        tournament = _active_tournament()
        results = [row for row in _official_tournament_results(tournament.id) if row.completion_ms is not None]
        return render_template("winners.html", tournament=tournament, winners=results[:3])

    @app.get("/api/media-assets")
    def media_assets():
        """Which optional car pictures / race song file exist (avoids 404 probing)."""
        cars_dir = Path(app.static_folder) / "cars"
        cars = [t for t in ("sports", "supercar", "formula", "muscle", "neon", "classic")
                if (cars_dir / f"{t}.png").is_file()]
        theme = Path(app.static_folder) / "audio" / "race-theme.mp3"
        return jsonify(cars=cars, raceTheme=theme.is_file())

    @app.get("/api/public-state")
    def public_state():
        tournament = _active_tournament()
        groups = RaceGroup.query.filter_by(tournament_id=tournament.id).order_by(RaceGroup.id).all()
        result_groups = []
        for group in groups:
            race_round = _latest_round(group.id)
            score_rows = PlayerScore.query.filter_by(round_id=race_round.id).all() if race_round else []
            result_groups.append({
                "id": group.id, "stage": group.stage, "group_number": group.group_number, "status": group.status,
                "players": [{"name": p.name, "car": p.car, "connected": p.connected} for p in group.players],
                "round": ({"id": race_round.id, "stage": race_round.stage, "status": race_round.status,
                           "timer_seconds": race_round.timer_seconds, "results": rank_results([_score_data(x, include_attempts=False) for x in score_rows])} if race_round else None),
            })
        players = Player.query.filter_by(tournament_id=tournament.id).order_by(Player.created_at).all()
        other_count = Player.query.filter(Player.tournament_id != tournament.id).count()
        stage_words = {}
        for row in StageWords.query.filter_by(tournament_id=tournament.id).all():
            try:
                stage_words[row.stage] = json.loads(row.words_json or "[]")
            except Exception:
                stage_words[row.stage] = []
        return jsonify({"tournament": {"id": tournament.id, "name": tournament.name, "mode": tournament.mode, "status": tournament.status, "registration_open": tournament.registration_open, "announcement": tournament.announcement},
                        "participant_count": len(players), "participants": [{"name": p.name, "car": p.car, "connected": p.connected} for p in players],
                        "other_participant_count": other_count, "stage_words": stage_words, "groups": result_groups})

    @app.get("/api/player-state/<int:group_id>")
    def player_state(group_id):
        player = player_required()
        group = db.session.get(RaceGroup, group_id)
        if group is None or player not in group.players:
            abort(404)
        race_round = _latest_round(group_id)
        if race_round is None:
            abort(404)
        if race_round.status == "active" and race_round.started_at and (datetime.utcnow() - race_round.started_at).total_seconds() >= race_round.timer_seconds + race_round.paused_total_ms / 1000:
            _expire_round(race_round)
        score = _score_for(player.id, race_round.id)
        if not score:
            abort(404)
        scores = PlayerScore.query.filter_by(round_id=race_round.id).all()
        return jsonify({"round": {"id": race_round.id, "stage": race_round.stage, "status": race_round.status,
                                  "timer_seconds": race_round.timer_seconds, "challenge": json.loads(race_round.challenge_json),
                                  "remaining_seconds": max(0, race_round.timer_seconds - ((elapsed_ms(race_round.started_at, race_round.paused_at if race_round.status == "paused" else None, race_round.paused_total_ms) or 0) // 1000)) if race_round.started_at else race_round.timer_seconds,
                                  "results": rank_results([_score_data(x) for x in scores])}, "my_score": _score_data(score)})

    def admin_action(payload):
        admin_required()
        action = payload.get("action")
        created_round_ids = []
        selected_round_id = None
        tournament = _active_tournament()

        def _resolve_round(statuses):
            """Requested round, else newest round of the active tournament in one of `statuses`."""
            try:
                requested = int(payload.get("round_id", 0) or 0)
            except (TypeError, ValueError):
                requested = 0
            resolved = db.session.get(RaceRound, requested) if requested else None
            if resolved is None:
                resolved = (
                    RaceRound.query.join(RaceGroup)
                    .filter(RaceGroup.tournament_id == tournament.id, RaceRound.status.in_(statuses))
                    .order_by(RaceRound.id.desc()).first()
                )
            return resolved
        if action == "registration_open":
            tournament.registration_open = True
        elif action == "registration_close":
            tournament.registration_open = False
        elif action == "create_tournament":
            mode = payload.get("mode", "quick")
            if mode not in {"quick", "championship"}:
                return {"error": "Invalid tournament mode."}, 400
            # Never orphan registered players: previously this inserted a NEW
            # tournament row, after which the admin roster (filtered to the
            # newest tournament) appeared empty while players existed.
            has_players = Player.query.filter_by(tournament_id=tournament.id).count()
            has_groups = RaceGroup.query.filter_by(tournament_id=tournament.id).count()
            if has_players or has_groups:
                return {"error": "This tournament already has registered players, so it cannot be replaced. Keep using it, or use RESET TOURNAMENT (danger zone) to clear everything first."}, 409
            tournament.name = "Association Championship 2026"
            tournament.mode = mode
            tournament.status = "registration"
            tournament.registration_open = True
            tournament.announcement = ""
        elif action == "announce":
            tournament.announcement = str(payload.get("message", ""))[:500]
        elif action == "save_stage_words":
            stage = payload.get("stage", "practice")
            if stage not in VALID_STAGES:
                return {"error": "Invalid stage."}, 400
            words = _parse_words(payload.get("text") or payload.get("words_text") or payload.get("words") or "")
            if not words:
                return {"error": "Type at least one word for this stage."}, 400
            row = StageWords.query.filter_by(tournament_id=tournament.id, stage=stage).first()
            if row is None:
                row = StageWords(tournament_id=tournament.id, stage=stage, words_json=json.dumps(words))
                db.session.add(row)
            else:
                row.words_json = json.dumps(words)
            db.session.commit()
            return {"ok": True, "stage": stage, "word_count": len(words)}, 200
        elif action in {"create_groups", "start_practice"}:
            players = Player.query.filter_by(tournament_id=tournament.id).order_by(Player.id).all()
            is_practice = action == "start_practice" or payload.get("stage") == "practice"
            if len(players) < (1 if is_practice else 2):
                message = "Practice requires at least one player." if is_practice else "At least two players are required."
                return {"error": message}, 400
            stage = "practice" if action == "start_practice" else payload.get("stage", "qualifying")
            if stage not in VALID_STAGES:
                return {"error": "Invalid stage."}, 400
            try:
                size = int(payload.get("group_size", app.config["DEFAULT_GROUP_SIZE"]))
                timer = int(payload.get("timer_seconds", STAGE_TIMERS.get(stage, 180)))
            except (TypeError, ValueError):
                return {"error": "Group size and timer must be numbers."}, 400
            if not 1 <= timer <= 600:
                return {"error": "Timer must be between 1 and 600 seconds."}, 400
            try:
                group_sets = split_groups(players, size, allow_singletons=is_practice)
            except ValueError as error:
                return {"error": str(error)}, 400
            # Words typed in the admin box for this creation win; otherwise the
            # stage's saved words; otherwise the built-in word list.
            custom_words = _parse_words(payload.get("words_text") or payload.get("text") or payload.get("words") or "") or None
            if custom_words:
                row = StageWords.query.filter_by(tournament_id=tournament.id, stage=stage).first()
                if row is None:
                    db.session.add(StageWords(tournament_id=tournament.id, stage=stage, words_json=json.dumps(custom_words)))
                else:
                    row.words_json = json.dumps(custom_words)
                db.session.flush()
            group_offset = RaceGroup.query.filter_by(tournament_id=tournament.id, stage=stage).count()
            for number, members in enumerate(group_sets, start=group_offset + 1):
                group = RaceGroup(tournament_id=tournament.id, stage=stage, group_number=number, status="waiting")
                group.players = members
                db.session.add(group)
                db.session.flush()
                challenge = _challenge_for_stage(tournament.id, stage, number, custom_words=custom_words)
                mcqs = make_mcqs(5, seed=f"{tournament.id}:{stage}:{number}") if app.config.get("ENABLE_RACE_MCQS", False) else []
                race_round = RaceRound(group_id=group.id, stage=stage, status="waiting", timer_seconds=timer, challenge_json=json.dumps(challenge), mcq_json=json.dumps(mcqs))
                db.session.add(race_round)
                db.session.flush()
                created_round_ids.append(race_round.id)
                for member in members:
                    db.session.add(PlayerScore(player_id=member.id, round_id=race_round.id, group_id=group.id))
            tournament.status = "ready"
        elif action in {"start_round", "start_race"}:
            try:
                requested_round_id = int(payload.get("round_id", 0) or 0)
            except (TypeError, ValueError):
                requested_round_id = 0
            race_round = db.session.get(RaceRound, requested_round_id) if requested_round_id else None
            if race_round is None:
                # No round selected in the UI: fall back to the newest waiting
                # (or ended, for a restart) round of the active tournament.
                race_round = (
                    RaceRound.query.join(RaceGroup)
                    .filter(RaceGroup.tournament_id == tournament.id, RaceRound.status.in_(["waiting", "ended"]))
                    .order_by(RaceRound.id.desc()).first()
                )
            if not race_round or race_round.status not in {"waiting", "ended"}:
                return {"error": "Round is not ready to start. Create a practice or qualifying round first."}, 400
            selected_round_id = race_round.id
            race_round.status = "countdown"
            race_round.ended_at = None
            group = db.session.get(RaceGroup, race_round.group_id)
            group.status = "countdown"
            for score in PlayerScore.query.filter_by(round_id=race_round.id).all():
                TypingAttempt.query.filter_by(score_id=score.id).delete()
                McqAttempt.query.filter_by(score_id=score.id).delete()
                score.started_at = None
                score.final_elapsed_ms = None
                score.completed = False
                score.completion_ms = None
                score.progress = score.correct_count = score.mistake_count = score.wrong_typed_count = 0
                score.score = score.penalty_points = score.streak = score.nitro_uses = 0
                score.mcq_current_index = score.mcq_correct_count = score.mcq_wrong_count = 0
            db.session.commit()
            socketio.emit("race:countdown", {"seconds": 5, "round_id": race_round.id}, to=f"group_{group.id}")
            def begin_round(round_id):
                for seconds in (5, 4, 3, 2, 1):
                    socketio.emit("race:countdown-tick", {"seconds": seconds, "round_id": round_id}, to=f"group_{group.id}")
                    socketio.sleep(1)
                with app.app_context():
                    race = db.session.get(RaceRound, round_id)
                    if race and race.status == "countdown":
                        now = datetime.utcnow()
                        race.status = "active"
                        race.started_at = now
                        race_group = db.session.get(RaceGroup, race.group_id)
                        race_group.status = "active"
                        for row in PlayerScore.query.filter_by(round_id=race.id).all():
                            row.started_at = now
                        db.session.commit()
                        socketio.emit("race:go", {"round_id": race.id, "started_at": now.isoformat()}, to=f"group_{race.group_id}")
                        socketio.start_background_task(expiration_watch, race.id, race.timer_seconds)
            socketio.start_background_task(begin_round, race_round.id)
        elif action == "pause_round":
            race_round = _resolve_round(["active"])
            if not race_round or race_round.status != "active":
                return {"error": "Only an active round can be paused."}, 400
            selected_round_id = race_round.id
            race_round.status = "paused"
            race_round.paused_at = datetime.utcnow()
            db.session.commit()
            socketio.emit("race:paused", {"round_id": race_round.id}, to=f"group_{race_round.group_id}")
        elif action == "resume_round":
            race_round = _resolve_round(["paused"])
            if not race_round or race_round.status != "paused":
                return {"error": "Round is not paused."}, 400
            selected_round_id = race_round.id
            if race_round.paused_at:
                race_round.paused_total_ms += int((datetime.utcnow() - race_round.paused_at).total_seconds() * 1000)
            race_round.paused_at = None
            race_round.status = "active"
            db.session.commit()
            socketio.emit("race:resumed", {"round_id": race_round.id}, to=f"group_{race_round.group_id}")
        elif action == "extend_timer":
            race_round = _resolve_round(["active", "paused"])
            if race_round:
                selected_round_id = race_round.id
            try:
                extension = int(payload.get("seconds", 60))
            except (TypeError, ValueError):
                return {"error": "Invalid timer extension."}, 400
            if not race_round or race_round.status not in {"active", "paused"} or not 1 <= extension <= 600:
                return {"error": "Invalid timer extension."}, 400
            race_round.timer_seconds += extension
            db.session.commit()
            socketio.emit("race:timer", {"round_id": race_round.id, "timer_seconds": race_round.timer_seconds}, to=f"group_{race_round.group_id}")
        elif action in {"end_round", "stop_round"}:
            race_round = _resolve_round(["countdown", "active", "paused"])
            if not race_round or race_round.status in {"ended", "waiting"}:
                return {"error": "Round cannot be ended in its current state."}, 400
            selected_round_id = race_round.id
            _expire_round(race_round)
        elif action == "qualify_players":
            stage = payload.get("stage", "qualifying")
            take = int(payload.get("count", 10))
            candidates = []
            for race_round in RaceRound.query.join(RaceGroup).filter(
                RaceGroup.tournament_id == tournament.id,
                RaceRound.stage == stage,
                RaceRound.status == "ended",
            ).all():
                candidates.extend(_round_results(race_round.id))
            chosen = [row for row in qualify(candidates, take) if row["completed"]]
            tournament.qualification_json = json.dumps([row["player_id"] for row in chosen])
            tournament.announcement = "Qualified: " + ", ".join(item["name"] for item in chosen)
            db.session.commit()
            return {"ok": True, "qualified": chosen}, 200
        elif action == "approve_qualification":
            selected_ids = json.loads(tournament.qualification_json or "[]")
            players = [db.session.get(Player, player_id) for player_id in selected_ids]
            players = [player for player in players if player and player.tournament_id == tournament.id]
            stage = payload.get("next_stage", "semi-final")
            if len(players) < 2 or stage not in VALID_STAGES:
                return {"error": "Review at least two qualified racers and select a valid next stage."}, 400
            timer = int(payload.get("timer_seconds", STAGE_TIMERS.get(stage, 180)))
            if not 1 <= timer <= 600:
                return {"error": "Timer must be between 1 and 600 seconds."}, 400
            if RaceGroup.query.filter_by(tournament_id=tournament.id, stage=stage).count():
                return {"error": "Groups for that stage already exist."}, 400
            for number, members in enumerate(split_groups(players, int(payload.get("group_size", app.config["DEFAULT_GROUP_SIZE"]))), start=1):
                group = RaceGroup(tournament_id=tournament.id, stage=stage, group_number=number, status="waiting")
                group.players = members
                db.session.add(group)
                db.session.flush()
                race_round = RaceRound(
                    group_id=group.id, stage=stage, status="waiting", timer_seconds=timer,
                    challenge_json=json.dumps(_challenge_for_stage(tournament.id, stage, number)),
                    mcq_json=json.dumps(make_mcqs(5, seed=f"{tournament.id}:{stage}:{number}") if app.config.get("ENABLE_RACE_MCQS", False) else []),
                )
                db.session.add(race_round)
                db.session.flush()
                for member in members:
                    db.session.add(PlayerScore(player_id=member.id, round_id=race_round.id, group_id=group.id))
            tournament.status = "ready"
            tournament.announcement = f"Qualification approved for {stage}. The next round is waiting for the race director."
        elif action == "reset_tournament":
            if payload.get("confirm") != "RESET":
                return {"error": "Confirmation required: RESET."}, 400
            GroupPlayer.query.delete()
            for model in (TypingAttempt, McqAttempt, PlayerScore, RaceRound, RaceGroup, TournamentResult, Player):
                model.query.delete()
            tournament.status = "registration"
            tournament.registration_open = True
            tournament.announcement = ""
            db.session.commit()
            return {"ok": True}, 200
        elif action == "announce_winners":
            final_results = [row for row in _official_tournament_results(tournament.id) if row.completion_ms is not None]
            if not final_results:
                return {"error": "There are no completed racers to announce yet."}, 400
            tournament.status = "complete"
            tournament.registration_open = False
        else:
            return {"error": "Unknown admin action."}, 400
        db.session.commit()
        return {"ok": True, "round_ids": created_round_ids, "round_id": selected_round_id}, 200

    def expiration_watch(round_id, _initial_seconds):
        while True:
            with app.app_context():
                race = db.session.get(RaceRound, round_id)
                if race is None or race.status in {"ended", "waiting"}:
                    return
                if race.status == "paused":
                    remaining = 1
                elif race.status == "active":
                    spent = elapsed_ms(race.started_at, datetime.utcnow(), race.paused_total_ms) or 0
                    remaining = max(0, race.timer_seconds - spent / 1000)
                    if remaining <= 0:
                        _expire_round(race)
                        return
                else:
                    return
            socketio.sleep(min(1, remaining))

    def _unpack_admin_result(result):
        """admin_action returns (payload, status); tolerate a bare payload defensively."""
        if isinstance(result, tuple):
            return result
        return result, 200

    @app.post("/api/admin/action")
    def admin_action_route():
        result, status = _unpack_admin_result(admin_action(request.get_json(silent=True) or {}))
        return jsonify(result), status

    @app.post("/api/admin/action/<action>")
    def admin_action_named_route(action):
        payload = request.get_json(silent=True) or {}
        payload["action"] = action
        result, status = _unpack_admin_result(admin_action(payload))
        return jsonify(result), status

    @app.get("/api/waiting-state")
    def waiting_state():
        player = player_required()
        tournament = _active_tournament()
        all_players = Player.query.filter_by(tournament_id=tournament.id).order_by(Player.created_at).all()
        # Prefer the player's latest non-ended heat; fall back to their latest heat overall.
        ordered_groups = sorted(player.race_groups, key=lambda g: g.id, reverse=True)
        assigned_group = next((group for group in ordered_groups if _latest_round(group.id) and _latest_round(group.id).status not in {"ended"}), None)
        if assigned_group is None and ordered_groups:
            assigned_group = ordered_groups[0] if _latest_round(ordered_groups[0].id) else None
        # Elimination: the player's latest stage ended, the next stage was
        # auto-created, but this player was not selected into it.
        eliminated = False
        next_stage = None
        for past_group in ordered_groups:
            past_round = _latest_round(past_group.id)
            if not past_round or past_round.status != "ended":
                continue
            candidate = STAGE_PROGRESSION.get(past_round.stage)
            if not candidate:
                break
            next_groups = RaceGroup.query.filter_by(tournament_id=tournament.id, stage=candidate).all()
            if not next_groups:
                break
            if any(player in ng.players for ng in next_groups):
                break
            eliminated = True
            next_stage = candidate
            break
        return jsonify({"participant_count": len(all_players), "participants": [{"name": p.name, "car": p.car, "connected": p.connected} for p in all_players],
                        "tournament_status": tournament.status, "registration_open": tournament.registration_open, "announcement": tournament.announcement,
                        "eliminated": eliminated, "next_stage": next_stage,
                        "group_id": assigned_group.id if assigned_group else None, "round_status": _latest_round(assigned_group.id).status if assigned_group else None})

    @app.get("/api/leaderboard")
    def leaderboard_data():
        tournament = _active_tournament()
        rows = TournamentResult.query.filter_by(tournament_id=tournament.id).order_by(TournamentResult.rank).all()
        def _row_name(player_id):
            player = db.session.get(Player, player_id)
            return player.name if player else "Unknown racer"
        return jsonify([{"rank": r.rank, "name": _row_name(r.player_id), "stage": r.stage, "mistakes": r.mistakes,
                         "completion_ms": r.completion_ms, "accuracy": r.accuracy, "wpm": r.wpm} for r in rows])

    @socketio.on("race:join")
    def socket_race_join(payload):
        player = current_player()
        group_id = int((payload or {}).get("group_id", 0))
        group = db.session.get(RaceGroup, group_id)
        if not player or group is None or player not in group.players:
            return {"error": "Not authorized for this race group."}
        join_room(f"group_{group_id}")
        player.connected = True
        db.session.commit()
        race_round = _latest_round(group_id)
        score = _score_for(player.id, race_round.id) if race_round else None
        if not score:
            return {"error": "No race score is assigned."}
        emit("race:presence", {"player_id": player.id, "connected": True}, to=f"group_{group_id}")
        return {"ok": True, "state": {"round": {"id": race_round.id, "status": race_round.status, "challenge": json.loads(race_round.challenge_json)}, "my_score": _score_data(score)}}

    @socketio.on("lobby:join")
    def socket_lobby_join():
        player = current_player()
        if not player:
            return {"error": "Player registration required."}
        tournament = db.session.get(Tournament, player.tournament_id)
        if not tournament:
            return {"error": "Tournament not found."}
        join_room(f"tournament_{tournament.id}")
        player.connected = True
        db.session.commit()
        emit("lobby:presence", {"player_id": player.id, "connected": True}, to=f"tournament_{tournament.id}")
        return {"ok": True}

    @socketio.on("race:submit")
    def socket_race_submit(payload):
        player = current_player()
        group_id = int((payload or {}).get("group_id", 0))
        group = db.session.get(RaceGroup, group_id)
        if not player or group is None or player not in group.players:
            return {"error": "Not authorized for this race group."}
        race_round = _latest_round(group_id)
        score = _score_for(player.id, race_round.id) if race_round else None
        if not score or race_round.status != "active" or score.completed:
            return {"error": "Race is not accepting submissions."}
        if datetime.utcnow() >= race_round.started_at + timedelta(seconds=race_round.timer_seconds + race_round.paused_total_ms / 1000):
            _expire_round(race_round)
            return {"error": "Round timer expired."}
        challenge = json.loads(race_round.challenge_json)
        mcqs = json.loads(race_round.mcq_json or "[]")
        pending = pending_mcq_index(score.progress, score.mcq_current_index, mcqs, len(challenge)) if app.config.get("ENABLE_RACE_MCQS", False) else None
        if pending is not None:
            return {"error": "Answer the checkpoint question first.", "mcq_required": True, "state": {"my_score": _score_data(score)}}
        if score.progress >= len(challenge):
            return {"error": "Race is complete."}
        submitted = normalize_submission((payload or {}).get("word", ""))
        if not submitted or len(submitted) > 120:
            return {"error": "Submit the current word."}
        position = score.progress
        expected = challenge[position]
        correct = is_correct(submitted, expected)
        db.session.add(TypingAttempt(score_id=score.id, position=position, submitted=submitted, expected=expected, correct=correct))
        penalty = int(app.config["INCORRECT_PENALTY"])
        apply_typing_result(score, correct, correct_points=int(app.config["CORRECT_POINTS"]), incorrect_penalty=penalty)
        score.progress += 1
        if correct and score.streak >= 5 and score.streak % 5 == 0:
            score.nitro_uses += 1
            socketio.emit("race:nitro", {"player_id": player.id, "uses": score.nitro_uses}, to=f"group_{group_id}")
        if score.progress >= len(challenge):
            score.completed = True
            score.completion_ms = elapsed_ms(score.started_at, datetime.utcnow(), race_round.paused_total_ms)
            score.score += 20
            if score.mistake_count == 0:
                score.score += 25
        db.session.commit()
        serialized = _score_data(score)
        packet = {"ok": True, "correct": correct, "expected": expected, "state": {"my_score": serialized}}
        socketio.emit("race:progress", {"player_id": player.id, "progress": score.progress, "total": len(challenge), "completed": score.completed,
                                         "mistake_count": score.mistake_count, "nitro_uses": score.nitro_uses}, to=f"group_{group_id}")
        if score.completed:
            socketio.emit("race:finished", {"player_id": player.id, "name": player.name, "completion_ms": score.completion_ms}, to=f"group_{group_id}")
        packet["state"]["my_score"] = serialized
        return packet

    @socketio.on("race:mcq_submit")
    def socket_race_mcq_submit(payload):
        player = current_player()
        group_id = int((payload or {}).get("group_id", 0))
        group = db.session.get(RaceGroup, group_id)
        if not app.config.get("ENABLE_RACE_MCQS", False) or not player or group is None or player not in group.players:
            return {"error": "MCQ checkpoint is unavailable."}
        race_round = _latest_round(group_id)
        score = _score_for(player.id, race_round.id) if race_round else None
        mcqs = json.loads(race_round.mcq_json or "[]") if race_round else []
        pending = pending_mcq_index(score.progress, score.mcq_current_index, mcqs, len(json.loads(race_round.challenge_json))) if score and race_round.status == "active" else None
        if pending is None or pending != int((payload or {}).get("index", pending)):
            return {"error": "No matching question is pending."}
        answer_index = int((payload or {}).get("answer_index", -1))
        correct = answer_index == int(mcqs[pending]["answer_index"])
        db.session.add(McqAttempt(score_id=score.id, mcq_index=pending, answer_index=answer_index, correct=correct))
        if correct:
            score.mcq_correct_count += 1
            score.score += int(app.config.get("MCQ_CORRECT_POINTS", 25))
        else:
            score.mcq_wrong_count += 1
            wrong_penalty = int(app.config.get("MCQ_WRONG_PENALTY", 15))
            score.penalty_points += wrong_penalty
            score.score = max(0, score.score - wrong_penalty)
        score.mcq_current_index += 1
        db.session.commit()
        return {"ok": True, "correct": correct, "state": {"my_score": _score_data(score)}}

    @socketio.on("disconnect")
    def socket_disconnect():
        player = current_player()
        if player:
            player.connected = False
            db.session.commit()
            if player.tournament_id:
                emit("lobby:presence", {"player_id": player.id, "connected": False}, to=f"tournament_{player.tournament_id}")
            for group in player.race_groups:
                emit("race:presence", {"player_id": player.id, "connected": False}, to=f"group_{group.id}")

    @socketio.on("admin:action")
    def socket_admin_action(payload):
        if not session.get("admin_id") or db.session.get(Admin, session.get("admin_id")) is None:
            return {"error": "Administrator authorization required."}
        result, status = _unpack_admin_result(admin_action(payload or {}))
        return {**result, "status": status}

    @app.errorhandler(401)
    def unauthorized(_error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Authentication required."}), 401
        return render_template("session_expired.html"), 401

    @app.after_request
    def _no_store_dynamic(response):
        # Admin/race pages and live-state APIs must never be served from a
        # stale browser/proxy cache (symptom: roster stuck at an old count).
        if "text/html" in response.content_type or request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app


app = create_app()

if __name__ == "__main__":
    # Bind all interfaces so LAN devices and hosting platforms (Render/Railway) can reach it.
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "5000"))
    socketio.run(app, host=host, port=port, debug=os.environ.get("FLASK_DEBUG") == "1", allow_unsafe_werkzeug=True)
