"""Portable Git identity and literal branch policy shared by Seed Kit and release tools."""
from pathlib import PurePosixPath
import re
import subprocess
from functools import lru_cache
from urllib.parse import urlsplit

SCP = re.compile(r"^(?:[A-Za-z0-9._-]+@)?([A-Za-z0-9.-]+):([^?#\s]+)$")


def repository_url_valid(value: str) -> bool:
    if "://" not in value:
        match = SCP.fullmatch(value)
        return bool(match and match[2].strip("/") and ".." not in PurePosixPath(match[2]).parts)
    try:
        url = urlsplit(value)
        return (url.scheme in {"http", "https", "ssh"} and bool(url.hostname and url.path.strip("/"))
            and not url.password and not url.query and not url.fragment
            and not (url.scheme in {"http", "https"} and url.username)
            and (url.port is None or 1 <= url.port <= 65535)
            and ".." not in PurePosixPath(url.path).parts and not any(c.isspace() for c in value))
    except ValueError:
        return False


def repository_identity(value: str) -> str:
    value = value.strip()
    if not repository_url_valid(value):
        raise ValueError("seed_component_repository_url_invalid")
    match = SCP.fullmatch(value) if "://" not in value else None
    if match:
        host, path = match[1], match[2]
    else:
        url = urlsplit(value); host, path = str(url.hostname), url.path
        if url.port is not None and url.port != {"ssh": 22, "https": 443, "http": 80}[url.scheme]:
            host += ":" + str(url.port)
    return host.lower() + "/" + path.strip("/").removesuffix(".git")


def legacy_repository_identity(value: str) -> str:
    # Read compatibility only for the previous parser's exact output. Actual
    # worktree origin is always checked with the corrected identity policy.
    match = SCP.fullmatch(value.strip())
    if match:
        host, path = match[1], match[2]
    else:
        url = urlsplit(value); host, path = str(url.hostname or ""), url.path
    return host.lower() + "/" + path.strip("/").removesuffix(".git")


@lru_cache(maxsize=512)
def literal_head_ref(value: str) -> bool:
    return (value.startswith("refs/heads/") and len(value) <= 255 and "\x00" not in value
            and not value.startswith("refs/heads/-")
            and subprocess.run(["git", "check-ref-format", value], capture_output=True).returncode == 0)
