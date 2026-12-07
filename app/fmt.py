"""Small helpers that turn times and passes into friendly text."""

from datetime import datetime, timedelta

from .i18n import tr
from .predict import compass_key


def local(dt: datetime) -> datetime:
    return dt.astimezone()


def fmt_time(dt: datetime, seconds: bool = False) -> str:
    return local(dt).strftime("%H:%M:%S" if seconds else "%H:%M")


def fmt_date(dt: datetime) -> str:
    d = local(dt).date()
    today = datetime.now().astimezone().date()
    if d == today:
        return tr("today")
    if d == today + timedelta(days=1):
        return tr("tomorrow")
    return f"{tr('wd_%d' % d.weekday())} {d.strftime('%d-%m')}"


def fmt_countdown(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return tr("countdown_hm", h=h, m=m)
    return tr("countdown_ms", m=m, s=s)


def direction_text(p) -> str:
    return f"{tr(compass_key(p.rise_azimuth))} → {tr(compass_key(p.set_azimuth))}"


def elev_desc_key(max_elevation: float) -> str:
    if max_elevation >= 60:
        return "elev_desc_excellent"
    if max_elevation >= 35:
        return "elev_desc_good"
    return "elev_desc_fair"
