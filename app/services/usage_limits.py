"""Serialize model admission across workers before spending provider credits."""

from app.core.exceptions import CommerceError


async def admit(db, owner, settings):
    # Caller holds a transaction through admission and the reservation insert.
    await db.execute("SELECT pg_advisory_xact_lock(602701)")
    row = await (
        await db.execute(
            """SELECT
        count(*) AS global_day,
        count(*) FILTER (WHERE a.user_id=%s) AS user_day,
        count(*) FILTER (WHERE a.user_id=%s AND a.created_at>now()-interval '1 minute') AS user_minute,
        count(*) FILTER (WHERE r.status='RUNNING' AND a.created_at>
            now()-(%s * interval '1 second')) AS active
        FROM llm_admissions a JOIN agent_runs r ON r.id=a.run_id
        WHERE a.created_at>now()-interval '24 hours'""",
            (owner, owner, settings.agent_run_timeout_seconds + 60),
        )
    ).fetchone()
    if (
        row["global_day"] >= settings.llm_global_per_day
        or row["user_day"] >= settings.llm_user_per_day
        or row["user_minute"] >= settings.llm_user_per_minute
        or row["active"] >= settings.llm_max_concurrent
    ):
        raise CommerceError("LLM_RATE_LIMIT", "Chat usage limit reached. Try again later.", 429)
