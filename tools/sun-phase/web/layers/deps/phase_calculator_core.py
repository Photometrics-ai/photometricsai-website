"""
Phase Calculator Core - Extracted calculation logic for Lambda use.

Contains the pure calculation functions from phase_calculator.py,
without CLI/argparse/file I/O dependencies.
"""

import re
from datetime import datetime

import pandas as pd
import pytz
from timezonefinder import TimezoneFinder

from sun_utils import sun_position


def get_twilight_phase(sun_elevation: float, is_dawn: bool = True) -> str:
    """
    Determine twilight phase based on sun elevation angle.

    Streetlights typically turn ON at nautical twilight (sun 6 below horizon).
    """
    if sun_elevation > 0:
        return "Day"
    elif -6 <= sun_elevation <= 0:
        return "Civil Dawn" if is_dawn else "Civil Dusk"
    elif -12 <= sun_elevation < -6:
        return "Nautical Dawn" if is_dawn else "Nautical Dusk"
    elif -18 <= sun_elevation < -12:
        return "Astronomical Dawn" if is_dawn else "Astronomical Dusk"
    else:
        return "Night"


def is_streetlights_on(phase: str) -> bool:
    """Returns True if streetlights would be ON during this phase."""
    return phase in ("Nautical Dawn", "Nautical Dusk",
                     "Astronomical Dawn", "Astronomical Dusk", "Night")


_DATE_FORMATS = [
    "%Y %b %d %H:%M:%S %p",
    "%Y %b %d",
    "%m/%d/%Y",
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%m/%d/%Y %H:%M:%S",
]

# Date-and-time text formats beyond ISO 8601 (which fromisoformat handles)
_DATETIME_FORMATS = [
    "%Y %b %d %I:%M:%S %p",
    "%Y %b %d %H:%M:%S",
    "%m/%d/%Y %I:%M:%S %p",
    "%m/%d/%Y %I:%M %p",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
]


def parse_datetime_value(val):
    """Parse a value holding both a date and a clock time, e.g.
    2026-09-12T14:52:00+00:00, 2026-09-12 14:52, 09/12/2026 2:52 PM,
    2020 Dec 02 12:00:00 AM. Returns a datetime (timezone-aware if the text
    carries a UTC offset or Z), or None. Used by both column detection and
    row processing so the two always agree."""
    if isinstance(val, pd.Timestamp):
        return val.to_pydatetime()
    if not isinstance(val, str) or ':' not in val:
        return None
    s = val.strip()
    try:
        return datetime.fromisoformat(s.replace('Z', '+00:00'))
    except ValueError:
        pass
    for fmt in _DATETIME_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


_TIME_COLON = re.compile(r'(\d{1,2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(?:\s*([AaPp])\.?\s*[Mm]\.?)?')
_TIME_HOUR_AMPM = re.compile(r'(\d{1,2})\s*([AaPp])\.?\s*[Mm]\.?')
_TIME_HHMM = re.compile(r'\d{1,4}')
_TIME_RANGE = re.compile(r'(.+?)\s*-\s*(.+)')


def _parse_time_str(s):
    """Parse a local clock time: 1430, 14:30, 14:30:15, 2:30 PM, 2:30pm, 2 PM.
    Returns (hour, minute) or None."""
    s = s.strip()
    m = _TIME_RANGE.fullmatch(s)
    if m:
        # A range such as 20:00:00-20:59:59 (Quebec SAAQ HEURE_ACCDN): use its midpoint
        start, end = _parse_time_str(m.group(1)), _parse_time_str(m.group(2))
        if start is None or end is None:
            return None
        a, b = start[0] * 60 + start[1], end[0] * 60 + end[1]
        if b < a:
            return None
        mid = (a + b + 1) // 2
        return mid // 60, mid % 60
    if _TIME_HHMM.fullmatch(s):
        t = int(s)
        return t // 100, t % 100
    m = _TIME_COLON.fullmatch(s)
    if m:
        hour, minute, ampm = int(m.group(1)), int(m.group(2)), m.group(3)
    else:
        m = _TIME_HOUR_AMPM.fullmatch(s)
        if not m:
            return None
        hour, minute, ampm = int(m.group(1)), 0, m.group(2)
    if ampm:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm.lower() == 'p' else 0)
    return hour, minute


def _to_local(dt, local_tz):
    """A timestamp with an offset is converted to local time at the record's
    location; one without an offset is already local."""
    return dt.astimezone(local_tz).replace(tzinfo=None) if dt.tzinfo else dt


def _parse_date(date_val, local_tz):
    """Calendar date from the Date column (any time of day in it is ignored)."""
    if isinstance(date_val, pd.Timestamp):
        return _to_local(date_val.to_pydatetime(), local_tz).date()
    if not isinstance(date_val, str):
        return date_val
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(date_val.strip(), fmt).date()
        except ValueError:
            continue
    full = parse_datetime_value(date_val)
    if full is not None:
        return _to_local(full, local_tz).date()
    return None


def _parse_clock(time_val, local_tz):
    """Local (hour, minute) from the Time column (any date in it is ignored)."""
    if isinstance(time_val, (int, float)):
        t = int(time_val)
        return t // 100, t % 100
    if isinstance(time_val, str):
        parsed = _parse_time_str(time_val)
        if parsed is not None:
            return parsed
        full = parse_datetime_value(time_val)
        if full is not None:
            local = _to_local(full, local_tz)
            return local.hour, local.minute
        return None
    return time_val.hour, time_val.minute


_TIME_HELP = ("use a local time like 1430, 14:30 or 2:30 PM, "
              "or a timestamp like 2026-09-12T14:30:00+00:00")


def calculate_phase_for_row(lat, lon, date_val, time_val, tf: TimezoneFinder,
                            combined=None) -> tuple:
    """
    Calculate sun elevation and twilight phase for a single record.

    combined: True  - time_val holds the full date and time (date_val ignored)
              False - date comes from date_val, clock time from time_val
              None  - infer per row (API callers): a full date and time in
                      time_val, or one with a UTC offset in date_val, is used
                      whole; otherwise as False

    Returns:
        Tuple of (sun_elevation, twilight_phase, streetlights_on, error_message)
    """
    try:
        if pd.isna(lat) or pd.isna(lon):
            return None, "Error: Missing coordinates", False, "Missing lat/lon"

        lat = float(lat)
        lon = float(lon)

        if lat == 0 and lon == 0:
            return None, "Null Island", False, "Null Island (0,0)"

        if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
            return None, "Error: Out of bounds", False, "Coordinates out of bounds"

        if pd.isna(date_val) or pd.isna(time_val):
            return None, "Error: Missing date/time", False, "Missing date/time"

        time_zone = tf.timezone_at(lat=lat, lng=lon)
        if time_zone is None:
            return None, "Error: Timezone not found", False, "Could not determine timezone"
        local_tz = pytz.timezone(time_zone)

        full = None
        if combined is None:
            full = parse_datetime_value(time_val)
            if full is None:
                d = parse_datetime_value(date_val)
                if d is not None and d.tzinfo is not None:
                    full = d
        elif combined:
            full = parse_datetime_value(time_val)
            if full is None:
                msg = f"Could not parse date and time: {time_val}"
                return None, f"Error: {msg}", False, msg

        if full is not None and full.tzinfo is not None:
            # A UTC offset already fixes the instant: use it as-is
            utc_time = full.astimezone(pytz.utc)
            hour = utc_time.astimezone(local_tz).hour
            return _phase_at(lat, lon, utc_time, hour)

        if full is not None:
            datetime_obj = full.replace(second=0, microsecond=0)
        else:
            date_obj = _parse_date(date_val, local_tz)
            if date_obj is None:
                msg = f"Could not parse date: {date_val}"
                return None, f"Error: {msg}", False, msg
            clock = _parse_clock(time_val, local_tz)
            if clock is None and not re.search(r'\d', str(time_val)):
                msg = f"Time not given: {time_val}"
                return None, f"Error: {msg}", False, msg
            if clock is None:
                msg = f"Could not parse time: {time_val} ({_TIME_HELP})"
                return None, f"Error: {msg}", False, msg
            datetime_obj = datetime(date_obj.year, date_obj.month, date_obj.day, *clock)

        local_time = local_tz.localize(datetime_obj)
        utc_time = local_time.astimezone(pytz.utc)

        return _phase_at(lat, lon, utc_time, datetime_obj.hour)

    except Exception as e:
        return None, f"Error: {e}", False, str(e)


def _phase_at(lat, lon, utc_time, local_hour):
    """Sun elevation, phase and streetlight status at a UTC instant."""
    day_of_year = utc_time.timetuple().tm_yday
    hour_decimal = utc_time.hour + utc_time.minute / 60.0 + utc_time.second / 3600.0

    sun_elev = sun_position(lat, lon, utc_time.year, day_of_year, hour_decimal)

    is_dawn = local_hour < 12
    phase = get_twilight_phase(sun_elev, is_dawn)
    lights_on = is_streetlights_on(phase)

    return sun_elev, phase, lights_on, None


def auto_detect_columns(columns):
    """
    Attempt to auto-detect common column names for lat/lon/date/time.

    Names are split into words (on any non-alphanumeric character) and a word
    must start with the pattern, so 'intrsct_relat_id' is not taken for
    latitude. Patterns of 1-2 letters (x, y, dt, tm) must match a whole word.

    Returns:
        Dict with keys 'lat', 'lon', 'date', 'time' and detected column names or None
    """
    detected = {'lat': None, 'lon': None, 'date': None, 'time': None}

    patterns = {
        'lat': ['lat', 'latitude', 'y'],
        'lon': ['lon', 'lng', 'longitude', 'long', 'x'],
        'date': ['date', 'dt', 'day'],
        'time': ['time', 'tm', 'hour', 'heure']
    }

    words = {col: [w for w in re.split(r'[^a-z0-9]+', col.lower()) if w] for col in columns}

    def matches(col, pattern):
        if len(pattern) <= 2:
            return pattern in words[col]
        return any(w.startswith(pattern) for w in words[col])

    for field, field_patterns in patterns.items():
        for pattern in field_patterns:
            for col in columns:
                if matches(col, pattern):
                    detected[field] = col
                    break
            if detected[field]:
                break

    return detected


MIN_SAMPLE_VALUES = 5


def detect_datetime_columns(columns, rows):
    """
    Columns whose sampled values all hold a real date AND a real time.

    rows: sampled data rows (lists aligned with columns), ideally drawn at
    random from the whole file. A column whose times are all the same (e.g.
    a date padded with 12:00:00 AM) is a date column; one whose dates are all
    the same (e.g. a time stored as 1899-12-30 14:52) is a time column.
    Neither counts as combined.
    """
    combined = []
    for i, col in enumerate(columns):
        values = [r[i].strip() for r in rows if i < len(r) and r[i].strip()]
        if len(values) < MIN_SAMPLE_VALUES:
            continue
        parsed = [parse_datetime_value(v) for v in values]
        if any(p is None for p in parsed):
            continue
        dates = {p.date() for p in parsed}
        times = {p.time() for p in parsed}
        if len(dates) > 1 and len(times) > 1:
            combined.append(col)
    return combined
