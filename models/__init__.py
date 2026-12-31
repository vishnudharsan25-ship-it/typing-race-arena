from datetime import datetime, timezone
from extensions import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Admin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class Tournament(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False, default="Association Championship 2026")
    mode = db.Column(db.String(20), nullable=False, default="quick")
    status = db.Column(db.String(24), nullable=False, default="registration")
    registration_open = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    announcement = db.Column(db.String(500), nullable=False, default="")


class Player(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    normalized_name = db.Column(db.String(80), unique=True, nullable=False)
    registration_number = db.Column(db.String(80), unique=True, nullable=True)
    car = db.Column(db.String(32), nullable=False, default="neon")
    connected = db.Column(db.Boolean, nullable=False, default=False)
    session_token = db.Column(db.String(64), nullable=True)
    tournament_id = db.Column(db.Integer, db.ForeignKey("tournament.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class RaceGroup(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    tournament_id = db.Column(db.Integer, db.ForeignKey("tournament.id"), nullable=False)
    stage = db.Column(db.String(24), nullable=False, default="qualifying")
    group_number = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(24), nullable=False, default="waiting")
    players = db.relationship("Player", secondary="group_player", backref="race_groups")


class GroupPlayer(db.Model):
    __tablename__ = "group_player"
    group_id = db.Column(db.Integer, db.ForeignKey("race_group.id"), primary_key=True)
    player_id = db.Column(db.Integer, db.ForeignKey("player.id"), primary_key=True)


class RaceRound(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey("race_group.id"), nullable=False)
    stage = db.Column(db.String(24), nullable=False, default="qualifying")
    status = db.Column(db.String(24), nullable=False, default="waiting")
    timer_seconds = db.Column(db.Integer, nullable=False, default=180)
    challenge_json = db.Column(db.Text, nullable=False, default="[]")
    mcq_json = db.Column(db.Text, nullable=False, default="[]")
    started_at = db.Column(db.DateTime, nullable=True)
    paused_at = db.Column(db.DateTime, nullable=True)
    paused_total_ms = db.Column(db.Integer, nullable=False, default=0)
    ended_at = db.Column(db.DateTime, nullable=True)


class PlayerScore(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    player_id = db.Column(db.Integer, db.ForeignKey("player.id"), nullable=False)
    round_id = db.Column(db.Integer, db.ForeignKey("race_round.id"), nullable=False)
    progress = db.Column(db.Integer, nullable=False, default=0)
    correct_count = db.Column(db.Integer, nullable=False, default=0)
    mistake_count = db.Column(db.Integer, nullable=False, default=0)
    wrong_typed_count = db.Column(db.Integer, nullable=False, default=0)
    score = db.Column(db.Integer, nullable=False, default=0)
    penalty_points = db.Column(db.Integer, nullable=False, default=0)
    streak = db.Column(db.Integer, nullable=False, default=0)
    nitro_uses = db.Column(db.Integer, nullable=False, default=0)
    completed = db.Column(db.Boolean, nullable=False, default=False)
    completion_ms = db.Column(db.Integer, nullable=True)
    final_elapsed_ms = db.Column(db.Integer, nullable=True)
    started_at = db.Column(db.DateTime, nullable=True)
    mcq_current_index = db.Column(db.Integer, nullable=False, default=0)
    mcq_correct_count = db.Column(db.Integer, nullable=False, default=0)
    mcq_wrong_count = db.Column(db.Integer, nullable=False, default=0)
    group_id = db.Column(db.Integer, db.ForeignKey("race_group.id"), nullable=False)
    player = db.relationship("Player")
    round = db.relationship("RaceRound")
    __table_args__ = (db.UniqueConstraint("player_id", "round_id", name="uq_player_round_score"),)


class TypingAttempt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    score_id = db.Column(db.Integer, db.ForeignKey("player_score.id"), nullable=False)
    position = db.Column(db.Integer, nullable=False)
    submitted = db.Column(db.String(120), nullable=False)
    expected = db.Column(db.String(120), nullable=False)
    correct = db.Column(db.Boolean, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class McqAttempt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    score_id = db.Column(db.Integer, db.ForeignKey("player_score.id"), nullable=False)
    mcq_index = db.Column(db.Integer, nullable=False)
    answer_index = db.Column(db.Integer, nullable=False)
    correct = db.Column(db.Boolean, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class StageWords(db.Model):
    """Admin-entered custom words for one tournament stage (practice/qualifying/...)."""
    id = db.Column(db.Integer, primary_key=True)
    tournament_id = db.Column(db.Integer, db.ForeignKey("tournament.id"), nullable=False)
    stage = db.Column(db.String(24), nullable=False)
    words_json = db.Column(db.Text, nullable=False, default="[]")
    __table_args__ = (db.UniqueConstraint("tournament_id", "stage", name="uq_tournament_stage_words"),)


class TournamentResult(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    tournament_id = db.Column(db.Integer, db.ForeignKey("tournament.id"), nullable=False)
    player_id = db.Column(db.Integer, db.ForeignKey("player.id"), nullable=False)
    rank = db.Column(db.Integer, nullable=False)
    mistakes = db.Column(db.Integer, nullable=False)
    completion_ms = db.Column(db.Integer, nullable=True)
    accuracy = db.Column(db.Float, nullable=False, default=0)
    wpm = db.Column(db.Float, nullable=False, default=0)
    stage = db.Column(db.String(24), nullable=False)
    player = db.relationship("Player")
