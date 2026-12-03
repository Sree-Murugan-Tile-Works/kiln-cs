"""``tick`` is how both runners advance without a thread (the thread calls it; the browser build calls it
from a timer), so its arithmetic is pinned here."""
import pytest

from sim.kiln_runner import KilnRunner, MAX_STEPS_PER_TICK
from sim.server import SimRunner, MAX_SCANS_PER_TICK


@pytest.fixture()
def runner():
    r = SimRunner(autostart=False)
    yield r
    r.stop()


@pytest.fixture()
def kiln():
    k = KilnRunner(autostart=False)
    yield k
    k.stop()


def test_tick_advances_by_speed_times_wall_time(runner):
    runner.control("none", 20)                       # 20 simulated s per wall s, scan interval 1 s
    before = len(runner.history)
    runner.tick(0.5)
    assert len(runner.history) - before == 10


def test_tick_keeps_the_fraction_for_next_time(runner):
    runner.control("none", 5)
    runner.tick(0.1)                                 # 0.5 scans: none yet
    assert len(runner.history) == 0
    runner.tick(0.1)                                 # 1.0 scans in total
    assert len(runner.history) == 1


def test_tick_does_nothing_while_paused(runner):
    runner.control("pause")
    runner.tick(5)
    assert len(runner.history) == 0


def test_tick_is_capped_so_a_long_pause_cannot_freeze_the_page(runner):
    runner.control("none", 200)
    runner.tick(1000)
    assert len(runner.history) == MAX_SCANS_PER_TICK
    runner.tick(0.0)
    assert len(runner.history) == MAX_SCANS_PER_TICK     # the rest was dropped, not queued


def test_kiln_tick_matches_speed(kiln):
    kiln.control("none", 3600)                       # 1 h per wall second, 300 s steps: 12 steps a second
    before = len(kiln.history)
    kiln.tick(0.5)
    assert len(kiln.history) - before == 6


def test_kiln_tick_is_capped_and_paused_state_respected(kiln):
    before = len(kiln.history)
    kiln.control("pause")
    kiln.tick(100)
    assert len(kiln.history) == before
    kiln.control("run")
    kiln.tick(10000)
    assert len(kiln.history) - before == MAX_STEPS_PER_TICK
