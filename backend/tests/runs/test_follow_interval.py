from chassis.runs.service import ACTIVE_WINDOW_S, IDLE_POLL_MAX_S, POLL_INTERVAL_S, _next_interval


def test_fast_while_output_is_recent_then_backs_off_to_the_cap() -> None:
    assert _next_interval(2.0, ACTIVE_WINDOW_S - 1) == POLL_INTERVAL_S
    interval = POLL_INTERVAL_S
    for _ in range(10):
        interval = _next_interval(interval, ACTIVE_WINDOW_S + 1)
    assert interval == IDLE_POLL_MAX_S
