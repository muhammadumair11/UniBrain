"""Keep machine-local locations out of portable evidence labels."""

import re
from urllib.parse import unquote

_LOCAL = re.compile(
    r"(?i)(?:\bfile:|(?:^|[\s(\x22\x27=:])(?:[a-z]:[\\/]|[\\/]|~[\\/]|\.{1,2}[\\/]|%userprofile%))"
)


def private_path(label: str) -> bool:
    text = unquote(label)
    text = re.sub(r"(?i)\bhttps?://[^\s]+", "URL", text)
    return bool(_LOCAL.search(text))
