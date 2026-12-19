"""The one table of commands, filled by the feature slices as they are imported.

``load`` imports every module under ``brain.features`` once; each command module registers its
own commands. Local commands for the owner's terminal are declared in
``brain.interfaces.declarations``, which the CLI imports. Views are sorted
by command name, so listings do not depend on import order.
"""

import pkgutil
from importlib import import_module

from brain.app.command import DECLARED, Command

FEATURES = "brain.features"
_loaded = False


def _discover() -> None:
    """Import each feature and its modules; a feature's ``tests`` folder is never imported."""
    package = import_module(FEATURES)
    for feature in pkgutil.iter_modules(package.__path__, FEATURES + "."):
        imported = import_module(feature.name)
        for module in pkgutil.iter_modules(getattr(imported, "__path__", []), feature.name + "."):
            if module.name.rsplit(".", 1)[-1] != "tests":
                import_module(module.name)


def load() -> dict[str, Command]:
    """Every registered command, engine and local, sorted by name."""
    global _loaded
    if not _loaded:
        _discover()
        _loaded = True
    return dict(sorted(DECLARED.items()))


def get(name: str) -> Command | None:
    return load().get(name)


def engine_commands() -> dict[str, Command]:
    """Commands any client may call through the bus."""
    return {name: cmd for name, cmd in load().items() if not cmd.local}


def local_commands() -> dict[str, Command]:
    """Local commands for the owner's own terminal, once the CLI has declared them."""
    return {name: cmd for name, cmd in load().items() if cmd.local}
