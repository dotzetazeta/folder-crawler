from __future__ import annotations

import io

import pytest

from crawler.tools import ProgressMeter


class FakeClock:
    """A monotonic clock that only moves when told to."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    fake = FakeClock()
    monkeypatch.setattr("crawler._common.progress.time.monotonic", fake)
    return fake


def test_meter_stays_silent_for_quick_operations(clock: FakeClock) -> None:
    stream = io.StringIO()

    with ProgressMeter("Scanning", stream=stream) as meter:
        meter.advance(10)

    assert stream.getvalue() == ""


def test_meter_shows_percentage_with_a_total(clock: FakeClock) -> None:
    stream = io.StringIO()

    with ProgressMeter("Hashing", total=4, stream=stream) as meter:
        clock.now += 1.0
        meter.advance(2)

    output = stream.getvalue()
    assert "Hashing: 2/4 files (50%)" in output
    assert output.endswith("\n")


def test_meter_shows_count_without_a_total(clock: FakeClock) -> None:
    stream = io.StringIO()

    with ProgressMeter("Scanning", unit="entries", stream=stream) as meter:
        clock.now += 2.0
        meter.advance(1000)

    assert "Scanning: 1,000 entries, 500/s" in stream.getvalue()


def test_meter_marks_interrupted_operations(clock: FakeClock) -> None:
    stream = io.StringIO()

    with (
        pytest.raises(KeyboardInterrupt),
        ProgressMeter("Scanning", stream=stream) as meter,
    ):
        clock.now += 1.0
        meter.advance()
        raise KeyboardInterrupt

    assert stream.getvalue().rstrip().endswith("interrupted")


def test_disabled_meter_writes_nothing_but_counts(clock: FakeClock) -> None:
    stream = io.StringIO()

    with ProgressMeter("Scanning", enabled=False, stream=stream) as meter:
        clock.now += 5.0
        consumed = list(meter.track(range(3)))

    assert consumed == [0, 1, 2]
    assert meter.completed == 3
    assert stream.getvalue() == ""


def test_meter_redraws_at_most_a_few_times_a_second(clock: FakeClock) -> None:
    stream = io.StringIO()

    with ProgressMeter("Hashing", total=100, stream=stream) as meter:
        clock.now += 1.0
        meter.advance(1)
        drawn = stream.getvalue()
        meter.advance(1)  # no time has passed: the line is not drawn again

        assert stream.getvalue() == drawn


def test_meter_writes_to_standard_error_by_default(
    clock: FakeClock, capsys: pytest.CaptureFixture[str]
) -> None:
    with ProgressMeter("Scanning") as meter:
        clock.now += 1.0
        meter.advance(3)

    assert "Scanning: 3 files" in capsys.readouterr().err
