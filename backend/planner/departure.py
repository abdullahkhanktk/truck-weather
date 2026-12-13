from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def parse_departure(value, zone_name=None):
    departure = datetime.fromisoformat(value)
    if zone_name is None:
        if departure.utcoffset() is None:
            raise ValueError("Departure must include a time zone.")
        return departure.astimezone(UTC)

    if departure.tzinfo is not None:
        raise ValueError("Enter a local departure time for the selected time zone.")
    try:
        zone = ZoneInfo(zone_name)
    except (ValueError, ZoneInfoNotFoundError) as error:
        raise ValueError("Choose a valid departure time zone.") from error

    instants = set()
    for fold in (0, 1):
        instant = departure.replace(tzinfo=zone, fold=fold).astimezone(UTC)
        if instant.astimezone(zone).replace(tzinfo=None) == departure:
            instants.add(instant)
    if not instants:
        raise ValueError("That departure time is skipped by daylight saving time. Choose a different time.")
    if len(instants) > 1:
        raise ValueError("That departure time occurs twice during daylight saving time. Choose a different time.")
    return instants.pop()
