"""프로젝트에서 반복된 함수명과 사진 반복 변수의 축약을 검사한다."""

import ast
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
RENAMED_FUNCTIONS = {
    ("photos/access.py", "", "authenticated_photos"): "open_photo_service_for_session",
    ("photos/repository.py", "PhotoRepository", "remove"): "delete_by_photo_id",
    ("photos/repository.py", "PhotoRepository", "find_existing_photos_for_upload"): (
        "find_candidates_by_id_or_file_name"
    ),
    ("photos/repository.py", "PhotoRepository", "insert_photos_and_restore_file_keys"): (
        "insert_photos_and_fill_missing_file_keys"
    ),
    ("photos/models.py", "PhotoCollection", "to_dtos"): "to_save_inputs",
    ("photos/models.py", "PhotoCollection", "check_ids"): "reject_duplicate_photo_ids",
    ("photos/models.py", "PhotoInput", "check_coordinates"): "validate_coordinate_pair",
}
READ_VERBS = {"select", "find", "get", "fetch", "list", "read", "load"}
LOCKED_SELECT = re.compile(r"^\s*SELECT\b.*\bFOR\s+(?:NO\s+KEY\s+)?UPDATE\b", re.I | re.S)
SQL_QUOTES_AND_COMMENTS = re.compile(r"""'(?:''|[^'])*'|"(?:""|[^"])*"|--[^\n]*|/\*.*?\*/""", re.S)


def iter_function_body_nodes(function):
    pending = list(function.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        yield node
        pending.extend(ast.iter_child_nodes(node))


def reads_value_for_update(function):
    nodes = list(iter_function_body_nodes(function))
    calls = [
        node
        for node in nodes
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    ]
    statements = [call for call in calls if call.func.attr in {"execute", "executemany"}]
    if len(statements) != 1 or not statements[0].args:
        return False
    query = statements[0].args[0]
    return (
        isinstance(query, ast.Constant)
        and isinstance(query.value, str)
        and LOCKED_SELECT.search(SQL_QUOTES_AND_COMMENTS.sub(" ", query.value)) is not None
        and any(call.func.attr in {"fetchone", "fetchall", "fetchmany"} for call in calls)
        and any(
            isinstance(node, ast.Return)
            and node.value is not None
            and not (isinstance(node.value, ast.Constant) and node.value.value is None)
            for node in nodes
        )
    )


def name_errors(module_path, source):
    module = ast.parse(source, filename=module_path)
    for loop in ast.walk(module):
        if not isinstance(loop, (ast.For, ast.AsyncFor, ast.comprehension)):
            continue
        match loop.iter:
            case ast.Name(id="photos") | ast.Attribute(attr="photos"):
                target = loop.target
                if isinstance(target, ast.Name) and len(target.id) == 1 and target.id != "_":
                    yield target.lineno, f"photos의 각 사진은 {target.id} 대신 photo로 표기"

    scopes = [("", module.body)]
    scopes.extend((node.name, node.body) for node in module.body if isinstance(node, ast.ClassDef))
    for owner, body in scopes:
        for function in body:
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            name = function.name
            preferred = RENAMED_FUNCTIONS.get((module_path, owner, name))
            if preferred:
                yield function.lineno, f"{name} 대신 실제 동작을 담은 {preferred} 사용"
            if owner.endswith("Repository") and reads_value_for_update(function):
                starts_with_read_verb = name.partition("_")[0] in READ_VERBS
                has_lock_suffix = name.endswith(("_for_update", "_for_no_key_update", "_with_lock"))
                if not (starts_with_read_verb and has_lock_suffix):
                    message = (
                        f"{name}에 조회 동사와 행 잠금을 표시 (예: select_uploaded_at_for_update)"
                    )
                    yield function.lineno, message


def main():
    failures = 0
    for path in sorted(APP.rglob("*.py")):
        relative = path.relative_to(APP).as_posix()
        for line, message in name_errors(relative, path.read_text(encoding="utf-8")):
            print(f"app/{relative}:{line}: {message}")
            failures += 1
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
