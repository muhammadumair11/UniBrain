"""Shared intake and delivery for unsolicited reminders."""

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from brain.agency.policy import PolicyError, settings
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock

STATE = "_brain/state/attention.json"


def local_now(config: dict[str, Any], now: dt.datetime | None = None) -> dt.datetime:
    timezone = config.get("timezone")
    if timezone is not None and not isinstance(timezone, str):
        raise PolicyError("Use an IANA timezone or a numeric offset such as +05:00.")
    try:
        zone: dt.tzinfo | None = None
        if timezone == "UTC":
            zone = dt.UTC
        elif timezone and re.fullmatch(r"[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]", timezone):
            zone = dt.datetime.fromisoformat(f"2000-01-01T00:00{timezone}").tzinfo
        elif timezone:
            zone = ZoneInfo(timezone)
        return (now or dt.datetime.now().astimezone()).astimezone(zone)
    except ZoneInfoNotFoundError as exc:
        raise PolicyError("The configured attention timezone is unavailable.") from exc


def _times(value: Any) -> list[dt.time]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise PolicyError("Attention times must be strings in HH:MM format.")
    try:
        return [dt.datetime.strptime(item, "%H:%M").time() for item in value]
    except ValueError as exc:
        raise PolicyError("Attention times must use HH:MM format.") from exc


def _in_quiet_period(config: dict[str, Any], current: dt.time) -> bool:
    quiet = config.get("quiet_periods", [])
    if not isinstance(quiet, list):
        raise PolicyError("quiet_periods must be a list of start/end pairs.")
    for period in quiet:
        times = _times(period)
        if len(times) != 2:
            raise PolicyError("Each quiet period needs a start and end time.")
        start, end = times
        if start <= current < end if start < end else current >= start or current < end:
            return True
    return False


def _select(
    candidates: list[dict[str, Any]],
    state: dict[str, Any],
    seen: set[str],
    cap: int,
    week_key: str,
) -> list[dict[str, Any]]:
    """Pick the best candidates not yet seen today or blocked by their groups."""
    weekly = state["weekly"]
    daily = state["daily"]
    delivered = []
    ranked = sorted(candidates, key=lambda item: (*(-v for v in item["score"]), item["key"]))
    for item in ranked:
        if len(seen) >= cap:
            break
        group = item.get("weekly_group")
        daily_group = item.get("daily_group")
        if (
            item["key"] not in seen
            and (not group or weekly.get(group) != week_key)
            and daily_group not in daily
        ):
            delivered.append(
                {
                    k: v
                    for k, v in item.items()
                    if k not in {"score", "key", "weekly_group", "daily_group"}
                }
            )
            seen.add(item["key"])
            if group:
                weekly[group] = week_key
            if daily_group:
                daily.append(daily_group)
    return delivered


def deliver(
    root: Path, candidates: list[dict[str, Any]], *, now: dt.datetime | None = None
) -> list[dict[str, Any]]:
    """Reserve a shared daily slot for each newly surfaced candidate."""
    with vault_lock(root):
        config = settings(root, "attention")
        cap = config.get("daily_limit", 3)
        if type(cap) is not int or not 0 <= cap <= 100:
            raise PolicyError("Set daily_limit from 0 to 100.")
        local = local_now(config, now)
        current = local.time()
        if _in_quiet_period(config, current):
            return []
        eligible = [time for time in _times(config.get("digest_times", [])) if time <= current]
        if config.get("digest_times") and not eligible:
            return []
        slot = max(eligible).isoformat() if eligible else None
        old = fileio.read_text(root, STATE)
        state = json.loads(old) if old else {}
        date = local.date().isoformat()
        if state.get("date") != date:
            state = {"date": date, "seen": [], "slots": [], "weekly": state.get("weekly", {})}
        state.setdefault("weekly", {})
        state.setdefault("daily", [])
        week = local.date().isocalendar()
        week_key = f"{week.year}-{week.week}"
        if slot is not None and slot in state["slots"]:
            return []
        seen = set(state["seen"])
        delivered = _select(candidates, state, seen, cap, week_key)
        if delivered:
            state["seen"] = sorted(seen)
            if slot is not None:
                state["slots"].append(slot)
            text = json.dumps(state, sort_keys=True) + "\n"
            (fileio.replace if old is not None else fileio.write_new)(root, STATE, text)
        return delivered
