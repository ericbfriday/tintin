"""Wall-clock transitions with an independent model of event names and arguments."""

from datetime import datetime, timedelta

from case_helpers import DONE, fixture, steps_for_ready


def callbacks(previous, now):
    # The initial tick establishes calendar state. Midnight emits WEEK on
    # every new day, with Sunday numbered zero, before DATE and DAY.
    if previous:
        if previous.year != now.year:
            yield "YEAR"
            yield now.strftime("YEAR %Y")
        if previous.month != now.month:
            yield "MONTH"
            yield now.strftime("MONTH %m")
        if previous.date() != now.date():
            yield "WEEK"
            yield now.strftime("WEEK %w")
            yield now.strftime("DATE %m-%d")
            yield "DAY"
            yield now.strftime("DAY %d")
        if previous.hour != now.hour:
            yield "HOUR"
            yield now.strftime("HOUR %H")
        if previous.minute != now.minute:
            yield now.strftime("DATE %m-%d %H:%M")
            yield now.strftime("TIME %H:%M")
            yield "MINUTE"
            yield now.strftime("MINUTE %M")
    yield now.strftime("TIME %H:%M:%S")
    yield "SECOND"
    yield now.strftime("SECOND %S")


def transition(name, before, after, zone):
    # Explicit offsets make the expected local times independent of libc's
    # interpretation of the test process's POSIX timezone rule.
    first, middle = map(datetime.fromisoformat, (before, after))
    times = [first, middle, middle + timedelta(seconds=1)]
    assert middle.timestamp() == first.timestamp() + 1
    log = []
    events = {}
    steps = []
    marker = "START"
    for prev, now in zip([None, *times], times):
        steps.append(steps_for_ready("stdout", marker.encode() + b"\x1b[0m\n"))
        steps.append(["clock", int(now.timestamp())])
        values = now.strftime("[%Y][%m][%w][%d][%H][%M][%S]")
        for event in callbacks(prev, now):
            log.append(event + values + "\n")
            events[event] = "#line log events {" + event + "[%0][%1][%2][%3][%4][%5][%6]}"
        # Advance only after the last keyed SECOND handler ran. Check the
        # epoch independently of the calendar fields, even on DST changes.
        marker = "tick" + str(int(now.timestamp()))
        events[now.strftime("SECOND %S")] += ";#format epoch {%T} {};#showme {tick$epoch}"
    events[times[-1].strftime("SECOND %S")] += ";" + DONE
    for event in ("YEAR", "MONTH", "WEEK", "DAY", "HOUR", "MINUTE", "SECOND 47", "DATE 11-30"):
        events.setdefault(event, "#line log events unexpected")
    script = "".join(f"#event {{{key}}} {{{body}}}\n" for key, body in events.items()) + "#showme START"
    covers = ["SECOND", "TIME "]
    changed = set(callbacks(first, middle))
    covers.extend(key for key in ("YEAR", "MONTH", "WEEK", "DAY", "HOUR", "MINUTE")
                  if key in changed)
    if first.minute != middle.minute:
        covers.append("DATE")
    return fixture("calendar-" + name, script, suite="calendar", driver="clock", steps=steps,
                   timezone=zone, files={"clock": ""}, file_bytes={"work/events": "".join(log)},
                   exact_files=True, stderr="", expect=["START", *("tick" + str(int(t.timestamp())) for t in times)],
                   counts={"#ERROR": 0, "#SYNTAX": 0}, covers=["event:" + key for key in covers])


def calendar_fixtures():
    for name, before, after in (
        ("second", "2024-04-08T12:34:08", "2024-04-08T12:34:09"),
        ("minute", "2024-04-08T12:08:59", "2024-04-08T12:09:00"),
        ("hour", "2024-04-08T09:59:59", "2024-04-08T10:00:00"),
        ("sunday", "2024-04-06T23:59:59", "2024-04-07T00:00:00"),
        ("leap-day", "2024-02-28T23:59:59", "2024-02-29T00:00:00"),
        ("leap-end", "2024-02-29T23:59:59", "2024-03-01T00:00:00"),
        ("century", "2100-02-28T23:59:59", "2100-03-01T00:00:00"),
        ("year", "2023-12-31T23:59:59", "2024-01-01T00:00:00"),
        ("epoch32", "2038-01-19T03:14:07", "2038-01-19T03:14:08"),
    ):
        yield transition(name, before + "+00:00", after + "+00:00", "UTC")
    eastern = "EST5EDT,M3.2.0,M11.1.0"
    yield transition("spring", "2024-03-10T01:59:59-05:00", "2024-03-10T03:00:00-04:00", eastern)
    yield transition("fall", "2024-11-03T01:59:59-04:00", "2024-11-03T01:00:00-05:00", eastern)
