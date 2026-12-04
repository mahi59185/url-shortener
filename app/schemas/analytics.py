from datetime import date

from pydantic import BaseModel


class ClickDay(BaseModel):
    date: date
    count: int


class TopReferrer(BaseModel):
    host: str
    count: int


class LinkStats(BaseModel):
    total_clicks: int
    days: int
    clicks_per_day: list[ClickDay]
    top_referrers: list[TopReferrer]
