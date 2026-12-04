import logging
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import Click

logger = logging.getLogger(__name__)
REFERRER_MAX_LENGTH = 2048
USER_AGENT_MAX_LENGTH = 1024


def record_click_after_response(
    link_id: int,
    referrer: str | None,
    user_agent: str | None,
) -> None:
    try:
        with SessionLocal() as session:
            session.add(
                Click(
                    link_id=link_id,
                    referrer=referrer[:REFERRER_MAX_LENGTH] if referrer else None,
                    user_agent=user_agent[:USER_AGENT_MAX_LENGTH] if user_agent else None,
                )
            )
            session.commit()
    except Exception:
        logger.warning("Failed to record click for link id %s.", link_id, exc_info=True)


def _utc_referrer_host(referrer: str | None) -> str:
    if not referrer or not referrer.strip():
        return "direct"
    try:
        host = urlsplit(referrer).hostname
    except ValueError:
        host = None
    return host.lower().rstrip(".") if host else "unknown"


def get_link_stats(
    session: Session,
    link_id: int,
    days: int,
    *,
    now: datetime | None = None,
) -> dict[str, object]:
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    else:
        current_time = current_time.astimezone(timezone.utc)

    today = current_time.date()
    first_day = today - timedelta(days=days - 1)
    start_time = datetime.combine(first_day, time.min, tzinfo=timezone.utc)
    end_time = datetime.combine(today + timedelta(days=1), time.min, tzinfo=timezone.utc)
    link_filter = Click.link_id == link_id

    total_clicks = session.scalar(
        select(func.count(Click.id)).where(link_filter)
    ) or 0

    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        click_day = func.date(func.timezone("UTC", Click.clicked_at))
    else:
        click_day = func.date(Click.clicked_at)

    daily_rows = session.execute(
        select(click_day, func.count(Click.id))
        .where(
            link_filter,
            Click.clicked_at >= start_time,
            Click.clicked_at < end_time,
        )
        .group_by(click_day)
    ).all()
    daily_counts = {first_day + timedelta(days=offset): 0 for offset in range(days)}
    for click_date, count in daily_rows:
        if isinstance(click_date, datetime):
            click_date = click_date.date()
        if isinstance(click_date, str):
            click_date = date.fromisoformat(click_date)
        if click_date in daily_counts:
            daily_counts[click_date] = int(count)

    referrer_rows = session.execute(
        select(Click.referrer, func.count(Click.id))
        .where(
            link_filter,
            Click.clicked_at >= start_time,
            Click.clicked_at < end_time,
        )
        .group_by(Click.referrer)
    ).all()
    referrer_counts: dict[str, int] = {}
    for referrer, count in referrer_rows:
        host = _utc_referrer_host(referrer)
        referrer_counts[host] = referrer_counts.get(host, 0) + int(count)

    top_referrers = sorted(
        referrer_counts.items(), key=lambda item: (-item[1], item[0])
    )[:10]
    return {
        "total_clicks": int(total_clicks),
        "days": days,
        "clicks_per_day": [
            {"date": click_date, "count": daily_counts[click_date]}
            for click_date in sorted(daily_counts)
        ],
        "top_referrers": [
            {"host": host, "count": count} for host, count in top_referrers
        ],
    }
