from datetime import datetime, timedelta, timezone


CELESTIAL_EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


def new_start():
    return (datetime.now(timezone.utc) - CELESTIAL_EPOCH).total_seconds()


def simulated_date(state):
    return CELESTIAL_EPOCH + timedelta(seconds=state["utc_start"] + state["time"])
