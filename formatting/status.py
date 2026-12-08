"""Builds the Telegram messages (HTML) from flat match dicts. Pure: no I/O.

A match dict (see providers/sportsapipro.py) has: team, opponent, is_home,
goals_for, goals_against, competition, stadium, city, country, local_dt, utc_dt.
`now` is always passed in, so everything here is easy to test.

`night_from` (a datetime.time, e.g. 18:30) is optional. When given, the next
match line gets a day word such as «فرداشب». The caller passes it in, because
this layer must not import settings."""
import html
from datetime import datetime, time
from typing import Dict, Optional

from formatting import fmt, names

esc = html.escape

# کمتر از این تعداد دقیقه تا شروع، پیام «بازی بعدی» حالت هیجانی و کوتاه می‌گیرد.
# این یک ثابت نمایشی است؛ چون این لایه `settings` را import نمی‌کند، اینجا تعریف شده.
NEAR_MATCH_MIN = 390


def _outcome(gf: int, ga: int, team: str) -> tuple:
    """Return an appropriate icon and natural match-result sentence."""
    diff = gf - ga

    if diff > 0:
        sentence = (
            f"{team} با اختلاف {fmt.fa_digits(diff)} گل "
            "حریفش رو شکست داد."
        )
        return "✅", sentence

    if diff == 0 and gf == 0:
        return "🤝", "این دیدار بدون ردوبدل شدن گل به پایان رسید."

    if diff == 0:
        return "🤝", "این دیدار با نتیجه مساوی به پایان رسید."

    if diff <= -3:
        return "❌", f"{team} با اختلاف {fmt.fa_digits(abs(diff))} گل شکست خورد."

    return "❌", f"{team} این دیدار رو با شکست به پایان رسوند."



def _days_ago(kickoff: datetime, now: datetime, night_from: Optional[time] = None) -> str:
    """Relative day word for a finished match.

    Reuses the shared day/night word tables from ``fmt`` (lines 20-27):
    - 0..2 days ago today / yesterday / the-day-before-yesterday (امروز / دیروز / پریروز)
    - If it kicked off in the night (>= `night_from`), امشب / دیشب / پریشب
    """
    days = (now.date() - kickoff.date()).days

    # Matches that started after the night threshold use the night word table.
    if night_from is not None and kickoff.time() >= night_from:
        return fmt._NIGHT_WORDS.get(days, "")

    return fmt._DAY_WORDS.get(days, f"{fmt.fa_digits(abs(days))} روز پیش")


def _stadium_line(ev: dict) -> str:
    """Stadium line, or empty string when the venue is unknown.

    Returns nothing (not even «نامشخص») when the stadium is unavailable, so the
    caller can simply skip the line rather than print a placeholder."""
    stadium = ev.get("stadium") or ""
    if not stadium:
        return ""
    city, country = ev.get("city") or "", ev.get("country") or ""
    text = esc(stadium)
    if city and country:
        text += f" در شهر {esc(city)}، {esc(country)}"
    elif city:
        text += f" در شهر {esc(city)}"
    return text


def _short_remaining(diff) -> str:
    """«۲ ساعت و ۱۵ دقیقه» (بدون «دیگر»)، برای خط شمارش معکوس حالت هیجانی."""
    total = max(int(diff.total_seconds() // 60), 0)
    hours, minutes = divmod(total, 60)
    if hours and minutes:
        return f"{fmt.fa_digits(hours)} ساعت و {fmt.fa_digits(minutes)} دقیقه"
    if hours:
        return f"{fmt.fa_digits(hours)} ساعت"
    return f"{fmt.fa_digits(minutes)} دقیقه"


def result_block(ev: dict, now: datetime,
                 title: str = "نتیجه آخرین بازی") -> str:
    team = names.team_fa(ev["team"]) or ev["team"]
    team_short = names.team_fa(ev["team"], short=True) or team
    opponent = names.team_fa(ev["opponent"]) or ev["opponent"]
    gf, ga = ev["goals_for"], ev["goals_against"]

    icon, outcome = _outcome(gf, ga, team_short)

    venue = _stadium_line(ev)
    if ev["is_home"]:
        where = f"ورزشگاه خانگی: {venue}" if venue else "ورزشگاه خانگی"
    else:
        where = f"زمین حریف: {venue}" if venue else "زمین حریف"

    date_fa = fmt.jalali_date_str(ev["local_dt"].date())

    return "\n".join([
        f"⚽️ <b>{title}</b>",
        f"{icon} <b>{esc(team)}</b> "
        f"{fmt.fa_digits(gf)} - {fmt.fa_digits(ga)} "
        f"<b>{esc(opponent)}</b>",
        f"📅 {date_fa} | {_days_ago(ev['local_dt'], now)}",
        f"🏟️ محل برگزاری: {where}",
        f"🏆 رقابت: {esc(names.competition_fa(ev['competition']))}",
        f"📊 {esc(outcome)}",
    ])



def _near_title(local: datetime, now: datetime, night_from: Optional[time],
                minutes: float) -> str:
    """عنوان حالت هیجانی: «امشب بارسا می‌ره تو زمین!» یا، اگر کمتر از یک ساعت مانده، شمارش معکوس."""
    if minutes < 60:
        left = fmt.fa_digits(max(round(minutes), 1))
        return f"🚨 <b>فقط {left} دقیقه‌ی دیگه مونده تا شروع بازی بارسا!</b>"
    # برچسب مثل «امشب» یا «فردا - ۰۰:۳۰ بامداد، امشب»؛ کلمه‌ی آخر را برمی‌داریم
    label = fmt.day_label(local, now, night_from) if night_from else ""
    word = label.split("، ")[-1] if label else ""
    if not word:
        return "‼️ <b>بچه‌های بارسا تا چند لحظه‌ی دیگه می‌رن تو زمین!</b>"
    return f"🔥 <b>{word} بارسا می‌ره تو زمین که یه بازی حسابی ببینیم!</b>"


def _near_next_block(ev: dict, now: datetime, night_from: Optional[time],
                     minutes: float) -> str:
    """پیام کوتاه و هیجانی وقتی کمتر از NEAR_MATCH_MIN دقیقه تا شروع مانده."""
    opponent = names.team_fa(ev["opponent"]) or ev["opponent"]
    place = "در خانه" if ev["is_home"] else "خارج از خانه"
    clock = fmt.fa_digits(f"{ev['local_dt']:%H:%M}")
    lines = [
        _near_title(ev["local_dt"], now, night_from, minutes),
        "",
        f"🆚 <b>{esc(opponent)}</b> | {place}",
        f"🏆 <b>{esc(names.competition_fa(ev['competition']))}</b>",
        f"⏰ ساعت <b>{clock}</b> به وقت ایران",
    ]
    if minutes >= 60:
        lines.append(
            f"⏳ <b>{_short_remaining(ev['local_dt'] - now)}</b> تا سوت شروع"
        )
    return "\n".join(lines)


def next_block(ev: dict, now: datetime, night_from: Optional[time] = None) -> str:
    minutes = (ev["local_dt"] - now).total_seconds() / 60
    if 0 <= minutes <= NEAR_MATCH_MIN:
        return _near_next_block(ev, now, night_from, minutes)

    fa = names.team_fa(ev["opponent"])
    opponent = f"{esc(fa)} ({esc(ev['opponent'])})" if fa else esc(ev["opponent"])
    side = "بازی خانگی (Home)" if ev["is_home"] else "بازی در خانه حریف (Away)"
    local, utc = ev["local_dt"], ev["utc_dt"]

    # کلمه‌ی روز مثل «فرداشب» فقط بعد از خط «X روز و Y ساعت مانده تا شروع».
    # فقط وقتی ساعت شب داده شده باشد.
    day = f" ({fmt.day_label(local, now, night_from)})" if night_from is not None else ""
    date_line = (
        f"📆 تاریخ: {fmt.jalali_date_str(local.date())}، "
        f"({fmt.gregorian_date_str(local.date())})"
    )

    lines = [
        "🔜 <b>بازی بعدی:</b>",
        f"🏆 رقابت: {esc(names.competition_fa(ev['competition']))}",
        f"⚔️ حریف: {opponent} - {side}",
    ]

    # خط ورزشگاه فقط وقتی چاپ می‌شود که داده‌ای برای آن وجود داشته باشد.
    venue = _stadium_line(ev)
    if venue:
        lines.append(f"🏟️ ورزشگاه: {venue}")

    lines.extend([
        date_line,
        # The bot is for Iranian users, so the local time is always labelled "Iran time".
        f"⏰ ساعت: حدود ساعت {fmt.fa_digits(f'{local:%H:%M}')} به وقت ایران "
        f"({fmt.fa_digits(f'{utc:%H:%M}')} به وقت جهانی UTC)",
        f"⏳ {fmt.format_remaining_time(local - now)}{day}",
    ])
    return "\n".join(lines)


def _too_close(nxt: Optional[dict], now: datetime, window: Optional[int]) -> bool:
    """True if the next match starts within `window` minutes. None = no limit."""
    if window is None or not nxt:
        return False
    return (nxt["local_dt"] - now).total_seconds() / 60 <= window


def status_message(
    last: Optional[dict], nxt: Optional[dict], now: datetime,
    hide_last_within_min: Optional[int] = None,
    night_from: Optional[time] = None,
) -> str:
    if _too_close(nxt, now, hide_last_within_min):
        last = None  # close to kick-off: only the next match is shown
    blocks = []
    if last:
        blocks.append(result_block(last, now))
    if nxt:
        blocks.append(next_block(nxt, now, night_from))
    return "\n\n".join(blocks) or "📅 اطلاعاتی برای نمایش وجود ندارد."


def result_message(ev: dict, now: datetime) -> str:
    """The message sent automatically when a match has just finished."""
    return result_block(ev, now, title="نتیجه بازی")


def _reminder_label(minutes: int) -> str:
    if minutes % 60 == 0 and minutes < 120:
        return f"‼️ <b>{fmt.fa_digits(minutes // 60)} ساعت تا شروع بازی!</b>"
    return f"⏰ <b>{fmt.fa_digits(minutes)} دقیقه تا شروع بازی!</b>"


def reminder_message(
    minutes: int, last: Optional[dict], nxt: dict, now: datetime,
    hide_last_within_min: Optional[int] = None,
    night_from: Optional[time] = None,
) -> str:
    return (
        f"{_reminder_label(minutes)}\n\n"
        f"{status_message(last, nxt, now, hide_last_within_min, night_from)}"
    )


def delivery_report(title: str, results: Dict[int, bool], labels: Dict[int, str]) -> str:
    """گزارش ارسال گروهی: موفق‌ها و ناموفق‌ها، با نام یا username هر کاربر."""
    ok = [uid for uid, good in results.items() if good]
    bad = [uid for uid, good in results.items() if not good]

    def block(ids: list) -> str:
        if not ids:
            return "—"
        return "\n".join(f"• {esc(labels.get(uid, str(uid)))}" for uid in ids)

    return "\n".join([
        f"📬 <b>{esc(title)}</b>",
        f"برای {fmt.fa_digits(len(ok))} از {fmt.fa_digits(len(results))} کاربر ارسال شد.",
        "",
        f"✅ <b>موفق ({fmt.fa_digits(len(ok))}):</b>",
        block(ok),
        "",
        f"❌ <b>ناموفق ({fmt.fa_digits(len(bad))}):</b>",
        block(bad),
    ])