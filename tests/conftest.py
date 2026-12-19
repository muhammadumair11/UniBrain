"""Every test runs away from the owner's machine (see ``support.machine``).

HOME and the configuration folders point at a temporary folder for the whole run, the real
machine is fingerprinted before and after, and no test may open the private window, a browser
or an app (``support.guards``). Vaults are always temporary.
"""

import os

import pytest
from hypothesis import HealthCheck, settings
from support import guards, machine

# Property tests: quick by default; HYPOTHESIS_PROFILE=thorough tries far more cases.
settings.register_profile(
    "default",
    max_examples=40,
    deadline=None,
    derandomize=True,  # the same examples every run: stable results and coverage
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
settings.register_profile(
    "thorough", parent=settings.get_profile("default"), max_examples=1000, derandomize=False
)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))

pytest_plugins = ("support.setup_fixtures", "support.task_fixtures")


def pytest_configure(config: pytest.Config) -> None:
    machine.isolate()
    config.addinivalue_line("markers", "scenario: a whole journey run in its own process (slow)")


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Start the slow whole-journey tests first so parallel workers finish together. Runs after
    random ordering; the order within each group stays random."""
    items.sort(key=lambda item: item.get_closest_marker("scenario") is None)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if machine.untouched() is False:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
        reporter = session.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_line(
                "THE REAL MACHINE CHANGED during the tests: client guides, skills, UniBrain "
                "settings or AI client settings. Find the test that escaped its temp folder.",
                red=True,
            )


@pytest.fixture(autouse=True)
def _guards(monkeypatch: pytest.MonkeyPatch) -> None:
    for target, name, value in guards.patches():
        monkeypatch.setattr(target, name, value)
