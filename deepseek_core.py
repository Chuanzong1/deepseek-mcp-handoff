"""Bounded, read-only code context and deterministic patches. No model file writes."""
from __future__ import annotations

import difflib
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from pydantic import BaseModel, ConfigDict, Field

MAX_CONTEXT_BYTES = 60_000
MAX_FILE_BYTES = 1_000_000
MAX_RESULT_BYTES = 60_000
BLOCKED_PARTS = {'.git', '.codex', '.agents', '.aws', '.ssh', '.venv', 'venv',
                 'node_modules', '__pycache__', 'dist', 'build', '.next'}
BLOCKED_NAMES = {'auth.json', 'credentials', 'credentials.json', 'id_rsa', 'id_ed25519',
                 'secrets.json', 'secrets.toml', 'config.toml'}
BLOCKED_SUFFIXES = {'.pem', '.key', '.pfx', '.p12', '.sqlite', '.db', '.exe', '.dll',
                    '.png', '.jpg', '.zip', '.pdf', '.docx', '.pptx'}
SECRET_PATTERN = re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|'
                            r'\bsk-[A-Za-z0-9_-]{20,}|\bAKIA[A-Z0-9]{16}\b|'
                            r'\bgh[pousr]_[A-Za-z0-9]{30,}')


class TaskError(ValueError):
    """Safe error text, never raw API bodies or source contents."""


class FileSlice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    path: str = Field(description='Project-relative file path, forward slashes.')
    start_line: int = Field(default=1, ge=1)
    end_line: int | None = Field(default=None, ge=1)


@dataclass
class Snapshot:
    text: str
    digest: str
    exists: bool
    excerpts: list[str]


@dataclass
class Context:
    root: Path
    snapshots: dict[str, Snapshot]
    payload: dict


def safe_path(root: Path, name: str) -> Path:
    if not isinstance(name, str) or not name or '\\' in name or ':' in name:
        raise TaskError('Use a relative path with forward slashes.')
    relative = PurePosixPath(name)
    if relative.is_absolute() or '..' in relative.parts or str(relative) != name:
        raise TaskError('Non-canonical or escaping path rejected.')
    target = root / name
    try:
        resolved = target.resolve()
        parts = resolved.relative_to(root).parts
    except (ValueError, OSError):
        raise TaskError('Path or symlink escapes the project.') from None
    for components in (relative.parts, parts):
        lowered = [part.lower() for part in components]
        if any(part in BLOCKED_PARTS or part.startswith('.env') for part in lowered):
            raise TaskError('Dependency, configuration or secret path rejected.')
        leaf = lowered[-1]
        if leaf in BLOCKED_NAMES or Path(leaf).suffix in BLOCKED_SUFFIXES:
            raise TaskError('Configuration, secret or binary file rejected.')
    return target


def check_secret(text: str) -> None:
    if SECRET_PATTERN.search(text):
        raise TaskError('Recognizable credential detected; exclude it from context.')


def snapshot(path: Path) -> Snapshot:
    if not path.exists():
        return Snapshot('', '', False, [])
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise TaskError('Context file is not a small regular file (limit 1 MB).')
    raw = path.read_bytes()
    if len(raw) > MAX_FILE_BYTES or b'\0' in raw:
        raise TaskError('Oversized or binary context rejected.')
    try:
        text = raw.decode('utf-8-sig').replace('\r\n', '\n')
    except UnicodeDecodeError:
        raise TaskError('Context files must be UTF-8.') from None
    return Snapshot(text, hashlib.sha256(raw).hexdigest(), True, [])


def build_context(project_root: str, task: str, files: list[FileSlice],
                  new_files: list[str], constraints: str, acceptance: str,
                  feedback: str) -> Context:
    root = Path(project_root)
    if not root.is_absolute() or not root.is_dir():
        raise TaskError('project_root must be an existing absolute directory.')
    root = root.resolve()
    if not task.strip() or len(files) + len(new_files) > 16:
        raise TaskError('Provide a task and at most 16 file selections.')
    snapshots: dict[str, Snapshot] = {}
    snippets = []
    for selection in files:
        path = safe_path(root, selection.path)
        if selection.path not in snapshots:
            snapshots[selection.path] = snapshot(path)
        source = snapshots[selection.path]
        if not source.exists:
            raise TaskError('Selected source file does not exist; use new_files.')
        lines = source.text.splitlines(keepends=True)
        end = selection.end_line if selection.end_line is not None else len(lines)
        if not lines and selection.start_line == 1 and selection.end_line is None:
            end = 0
        elif end < selection.start_line or end > len(lines):
            raise TaskError('Invalid source line range.')
        excerpt = ''.join(lines[selection.start_line - 1:end])
        check_secret(excerpt)
        source.excerpts.append(excerpt)
        snippets.append({'path': selection.path, 'start_line': selection.start_line,
                         'end_line': end, 'code': excerpt})
    for name in new_files:
        path = safe_path(root, name)
        if path.exists() or name in snapshots:
            raise TaskError('new_files must name absent files without duplicates.')
        snapshots[name] = Snapshot('', '', False, [])
    payload = {'task': task, 'constraints': constraints, 'acceptance': acceptance,
               'feedback': feedback, 'files': snippets, 'new_files': new_files}
    encoded = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    check_secret(encoded.decode('utf-8'))
    if len(encoded) > MAX_CONTEXT_BYTES:
        raise TaskError('Context exceeds 60 KB; use smaller ranges or split the task.')
    return Context(root, snapshots, payload)


def patch_for(name: str, before: str, after: str, exists: bool) -> str:
    source = json.dumps('a/' + name, ensure_ascii=False) if exists else '/dev/null'
    target = json.dumps('b/' + name, ensure_ascii=False)
    result = []
    for line in difflib.unified_diff(before.splitlines(keepends=True),
                                     after.splitlines(keepends=True),
                                     fromfile=source, tofile=target):
        result.append(line)
        if not line.endswith('\n'):
            result.append('\n\\ No newline at end of file\n')
    return ''.join(result)


def short_list(value: object, name: str, limit: int = 5) -> list[str]:
    if not isinstance(value, list) or len(value) > limit or any(
        not isinstance(item, str) or len(item) > 300 for item in value
    ):
        raise TaskError(f'{name} must be at most {limit} short strings.')
    return value


def build_result(context: Context, answer: dict) -> dict:
    if not isinstance(answer, dict):
        raise TaskError('DeepSeek output must be a JSON object.')
    summary = answer.get('summary', '')
    if not isinstance(summary, str) or len(summary) > 500:
        raise TaskError('Summary exceeds 500 characters.')
    tests = short_list(answer.get('tests', []), 'tests')
    needs = short_list(answer.get('needs_context', []), 'needs_context', 3)
    edits = answer.get('edits', [])
    if not isinstance(edits, list) or len(edits) > 64:
        raise TaskError('Invalid edits list (maximum 64).')
    if needs:
        if edits:
            raise TaskError('Context request must not also include a partial patch.')
        return {'status': 'needs_context', 'needs_context': needs, 'summary': summary}
    if not edits:
        raise TaskError('No edits returned; no patch was produced.')
    grouped: dict[str, list[tuple[int, int, str]]] = {}
    creations = {}
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) != {'path', 'old', 'new'}:
            raise TaskError('Each edit needs exactly path, old and new.')
        name, old, new = edit['path'], edit['old'], edit['new']
        if not isinstance(name, str) or name not in context.snapshots:
            raise TaskError('Patch touches an unselected file.')
        if not isinstance(old, str) or not isinstance(new, str) or old == new:
            raise TaskError('Invalid or unchanged replacement.')
        check_secret(new)
        source = context.snapshots[name]
        if not source.exists or not source.text:
            if old or name in creations or not new:
                raise TaskError('New/empty files require a single empty-old edit.')
            creations[name] = new
            continue
        if not old or source.text.count(old) != 1:
            raise TaskError('Replacement old text must match exactly once.')
        if not any(old in excerpt for excerpt in source.excerpts):
            raise TaskError('Replacement targets text outside supplied ranges.')
        start = source.text.index(old)
        grouped.setdefault(name, []).append((start, start + len(old), new))
    patches, bases = [], {}
    for name in sorted(set(grouped) | set(creations)):
        source = context.snapshots[name]
        # Reject stale context before returning a patch. No file writes occur.
        current = snapshot(safe_path(context.root, name))
        if current.exists != source.exists or current.digest != source.digest:
            raise TaskError('Source changed during the request; refresh context.')
        after = creations.get(name, source.text)
        if name in grouped:
            replacements = sorted(grouped[name])
            if any(left[1] > right[0] for left, right in zip(replacements, replacements[1:])):
                raise TaskError('Overlapping replacements rejected.')
            for start, end, new in reversed(replacements):
                after = after[:start] + new + after[end:]
        if after == source.text:
            raise TaskError('Edits cancel out; no effective change.')
        patches.append(patch_for(name, source.text, after, source.exists))
        bases[name] = source.digest if source.exists else None
    result = {'status': 'patch', 'patch': ''.join(patches), 'base_sha256': bases,
              'summary': summary, 'tests': tests,
              'validation': 'Exact matches and paths checked; tests have NOT been run.'}
    if len(json.dumps(result, ensure_ascii=False).encode('utf-8')) > MAX_RESULT_BYTES:
        raise TaskError('Patch exceeds 60 KB; split the task. Nothing was applied.')
    return result
