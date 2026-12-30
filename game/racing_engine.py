from datetime import datetime


def elapsed_ms(started_at, now=None, paused_total_ms=0):
    if not started_at:
        return None
    now = now or datetime.utcnow()
    return max(0, int((now - started_at).total_seconds() * 1000) - int(paused_total_ms or 0))


def progress_percent(progress, total):
    return min(100.0, max(0.0, 100.0 * progress / max(total, 1)))
