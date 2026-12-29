"""One recoverable writer for Seed plans, including files in bound worktrees.

Plans are private server-side records. HTTP clients only receive a plan key;
they must never supply these records or their resolved root paths to apply.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from typing import Any, Callable, Iterator


def digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def bounded_path(root: Path, relative: str) -> Path:
    part = Path(relative)
    if not relative or part.is_absolute() or ".." in part.parts or ".git" in part.parts or "\\" in relative:
        raise ValueError("seed_change_path_invalid")
    if any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError("seed_change_symlink_forbidden")
    root = root.resolve(strict=True)
    cursor = root
    for name in part.parts:
        cursor = cursor / name
        if cursor.is_symlink():
            raise ValueError("seed_change_symlink_forbidden")
    cursor.resolve(strict=False).relative_to(root)
    return cursor


def read_text(path: Path) -> tuple[str, int, bool]:
    if path.is_symlink():
        raise ValueError("seed_change_symlink_forbidden")
    if not path.exists():
        return "", 0o600, False
    if not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("seed_change_source_unavailable")
    return path.read_bytes().decode("utf-8"), stat.S_IMODE(path.stat().st_mode), True


def atomic_write(path: Path, text: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def _lock(path: Path) -> Iterator[None]:
    # Shared across projects and CLI/Host instances for the same physical file.
    owner = str(os.getuid()) if hasattr(os, "getuid") else os.environ.get("USERNAME", "user")
    directory = Path(tempfile.gettempdir()) / f"mawflow-file-locks-{owner}"
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or (hasattr(os, "getuid") and directory.stat().st_uid != os.getuid()):
        raise ValueError("seed_change_lock_directory_invalid")
    key = hashlib.sha256(os.path.normcase(str(path.resolve())).encode()).hexdigest()
    lock = directory / key
    if lock.is_symlink():
        raise ValueError("seed_change_lock_directory_invalid")
    handle = os.fdopen(os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600), "a+b")
    try:
        os.chmod(lock, 0o600)
        if os.name == "nt":
            import msvcrt
            if lock.stat().st_size == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise ValueError("seed_change_operation_in_progress") from exc
    try:
        yield
    finally:
        handle.close()  # OS releases the lock, including after a process crash.


def _target(root: Path, write: dict[str, Any]) -> Path:
    base = Path(str(write.get("root_path") or root)).absolute()
    return bounded_path(base, str(write["source_ref"]))


def _save_journal(path: Path, journal: dict[str, Any]) -> None:
    atomic_write(path, json.dumps(journal, ensure_ascii=False, indent=2), 0o600)


def _compensate(root: Path, journal: dict[str, Any], journal_path: Path) -> bool:
    conflict = False
    for entry in reversed(journal["entries"]):
        if entry["state"] not in {"writing", "written"}:
            continue
        try:
            path = _target(root, entry)
            current, _, exists = read_text(path)
            original_exists = bool(entry["existed"])
            if exists == original_exists and digest(current) == entry["actual_original_hash"]:
                entry["state"] = "restored"
            elif entry.get("remove_created_entry") and not exists and original_exists:
                atomic_write(path, entry["actual_original_text"], int(entry["mode"]))
                entry["state"] = "restored"
            elif exists and digest(current) == entry["proposed_hash"]:
                if original_exists:
                    atomic_write(path, entry["actual_original_text"], int(entry["mode"]))
                else:
                    path.unlink()
                entry["state"] = "restored"
            else:
                entry["state"] = "conflict"
                conflict = True
        except (OSError, ValueError):
            entry["state"] = "conflict"
            conflict = True
        _save_journal(journal_path, journal)
    journal["status"] = "recovery_required" if conflict else "rolled_back"
    _save_journal(journal_path, journal)
    return not conflict


def apply_file_transaction(
    root: Path,
    *,
    plan_key: str,
    writes: list[dict[str, Any]],
    backup_root: Path,
    preflight: Callable[[], None],
    validate: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}", plan_key):
        raise ValueError("seed_change_plan_invalid")
    paths = [_target(root, item) for item in writes]
    if len(set(paths)) != len(paths):
        raise ValueError("seed_change_duplicate_target")
    if any(p.is_symlink() for p in (backup_root, *backup_root.parents)):
        raise ValueError("seed_change_symlink_forbidden")
    backup_root.mkdir(parents=True, mode=0o700, exist_ok=True)
    directory = bounded_path(backup_root, plan_key)
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(directory, 0o700)
    journal_path = bounded_path(directory, "transaction.json")
    plan_digest = digest(json.dumps(writes, sort_keys=True, default=str))
    with ExitStack() as stack:
        for path in sorted({*paths, journal_path}, key=str):
            stack.enter_context(_lock(path))
        if journal_path.exists():
            journal = json.loads(journal_path.read_text(encoding="utf-8"))
            if journal.get("plan_digest") != plan_digest:
                raise ValueError("seed_change_idempotency_conflict")
            if journal.get("status") == "applied":
                return journal["result"]
            if journal.get("status") == "applying":
                _compensate(root, journal, journal_path)
            raise ValueError("seed_change_" + str(journal.get("status", "recovery_required")))
        preflight()
        entries = []
        # Check every file before the first write. Missing YAML skeletons are
        # logical plan inputs, while rollback must remember actual absence.
        for write, path in zip(writes, paths):
            current, _, exists = read_text(path)
            logical_current = current if exists else str(write.get("original_text") or "")
            if exists != bool(write["existed"]) or digest(logical_current) != write["expected_hash"]:
                raise ValueError("seed_change_config_conflict")
            entries.append({**write, "actual_original_text": current,
                            "actual_original_hash": digest(current),
                            "proposed_hash": digest(str(write["proposed_text"])), "state": "pending"})
        journal = {"schema": "mawflow.file_transaction.v1", "plan_key": plan_key,
                   "plan_digest": plan_digest, "status": "applying", "entries": entries}
        _save_journal(journal_path, journal)
        try:
            for entry, path in zip(entries, paths):
                # An editor that ignores our lock may have changed a later file.
                current, _, exists = read_text(_target(root, entry))
                if exists != bool(entry["existed"]) or digest(current) != entry["actual_original_hash"]:
                    raise ValueError("seed_change_config_conflict")
                entry["state"] = "writing"
                _save_journal(journal_path, journal)
                if entry.get("remove_created_entry"):
                    if not plan_key.startswith("agent-") or not exists or entry["proposed_text"]:
                        raise ValueError("seed_change_invalid_restore")
                    path.unlink()
                else:
                    atomic_write(path, str(entry["proposed_text"]), int(entry["mode"]) or 0o600)
                entry["state"] = "written"
                _save_journal(journal_path, journal)
                if read_text(path)[0] != entry["proposed_text"]:
                    raise ValueError("seed_change_readback_failed")
            result = validate()
            # Keep the in-progress journal usable if serializing or persisting
            # the final receipt fails. Compensation only needs the file entries.
            _save_journal(journal_path, {**journal, "status": "applied", "result": result})
            return result
        except Exception:
            if not _compensate(root, journal, journal_path):
                raise ValueError("seed_change_recovery_required") from None
            raise


def public_transaction_file(root: Path, entry: dict[str, Any]) -> dict[str, str]:
    return {"source_ref": entry["source_ref"], "state": entry["state"],
            "root_ref": "project" if Path(entry.get("root_path") or root) == root else "worktree"}


def recover_file_transaction(root: Path, journal_path: Path) -> dict[str, Any]:
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    paths = [_target(root, entry) for entry in journal["entries"]]
    with ExitStack() as stack:
        for path in sorted({*paths, journal_path}, key=str):
            stack.enter_context(_lock(path))
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        if journal["status"] not in {"applied", "rolled_back"}:
            # Retry conflicts only after the user has resolved them back to one
            # of this operation's known hashes; never overwrite another value.
            for entry in journal["entries"]:
                if entry["state"] == "conflict":
                    entry["state"] = "written"
            _compensate(root, journal, journal_path)
    return {"plan_key": journal["plan_key"], "status": journal["status"],
            "files": [public_transaction_file(root, entry) for entry in journal["entries"]]}
