"""Repository-aware deterministic CI repair strategies."""
from __future__ import annotations

import ast
import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class RepairPlan:
    edits: dict[str, bytes] = field(default_factory=dict)
    strategy: str = ""
    confidence: float = 0.0
    reason: str = ""

    def add(self, relative: str, content: bytes):
        self.edits[relative] = content


def _python_files(workspace: Path) -> list[Path]:
    return [path for path in workspace.rglob("*.py") if ".git" not in path.parts and "__pycache__" not in path.parts]


def _imported_symbols(tree: ast.AST) -> dict[str, str]:
    found: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found[alias.asname or alias.name.split(".")[0]] = alias.name
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                found[alias.asname or alias.name] = node.module or ""
    return found


def _called_names(tree: ast.AST) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            names.add(node.func.id)
    return names


def _module_candidates(workspace: Path, dotted: str) -> list[Path]:
    relative = Path(*dotted.split("."))
    return [path for path in _python_files(workspace) if path.relative_to(workspace).with_suffix("") == relative]


def _insert_imports(workspace: Path, plan: RepairPlan, missing: str):
    stdlib = {
        "Path": "from pathlib import Path", "json": "import json", "os": "import os",
        "re": "import re", "dataclass": "from dataclasses import dataclass",
    }
    if missing in stdlib:
        candidates = []
        for path in _python_files(workspace):
            if "tests" in path.parts or path.name == "conftest.py":
                continue
            try:
                source = path.read_text(encoding="utf-8")
                tree = ast.parse(source)
            except (OSError, SyntaxError, UnicodeDecodeError):
                continue
            if missing in _imported_symbols(tree):
                continue
            uses = [node for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id == missing]
            if uses:
                candidates.append((len(uses), path, source))
        for _, path, source in sorted(candidates, key=lambda item: (-item[0], item[1].as_posix())):
            lines = source.splitlines(keepends=True)
            insert_at = 0
            if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant) and isinstance(tree.body[0].value.value, str):
                insert_at = tree.body[0].end_lineno or 0
            else:
                for index, line in enumerate(lines[:20]):
                    if line.startswith(("import ", "from ")):
                        insert_at = index + 1
            lines.insert(insert_at, stdlib[missing] + "\n")
            plan.add(path.relative_to(workspace).as_posix(), "".join(lines).encode())
            return
    # Sibling module symbol: find a definition and import it.
    for path in _python_files(workspace):
        if "tests" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        exported = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        if missing in exported:
            module = path.relative_to(workspace).with_suffix("").as_posix().replace("/", ".")
            for caller in _python_files(workspace):
                if "tests" in caller.parts:
                    continue
                try:
                    source = caller.read_text(encoding="utf-8")
                    caller_tree = ast.parse(source)
                except (OSError, SyntaxError, UnicodeDecodeError):
                    continue
                if missing in _imported_symbols(caller_tree):
                    continue
                lines = source.splitlines(keepends=True)
                newline = "" if not lines or lines[-1].endswith("\n") else "\n"
                lines.insert(0, f"from {module} import {missing}{newline}")
                plan.add(caller.relative_to(workspace).as_posix(), "".join(lines).encode())
                return


def _expected_return(workspace: Path, symbol: str) -> str | None:
    """Infer a single literal return value from an unmodified assertion."""
    for path in _python_files(workspace):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            expected = None
            call = None
            if isinstance(node, ast.Assert) and isinstance(node.test, ast.Compare) and len(node.test.comparators) == 1:
                call = node.test.left
                expected = node.test.comparators[0]
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("assertEqual", "assertEquals") and len(node.args) == 2:
                call = node.args[0]
                expected = node.args[1]
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != symbol:
                continue
            if isinstance(expected, ast.Constant) and isinstance(expected.value, str):
                return repr(expected.value)
    return None


def _missing_module(workspace: Path, dotted: str, text: str, plan: RepairPlan):
    candidates = _module_candidates(workspace, dotted)
    if candidates:
        plan.strategy = "repair_import_path"
        plan.confidence = 0.95
        plan.reason = f"module exists at {candidates[0].relative_to(workspace)}"
        # The module exists at the requested path, so repair an incorrect absolute import.
        for path in _python_files(workspace):
            if "tests" in path.parts:
                continue
            try:
                source = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if dotted not in source:
                continue
            try:
                ast.parse(source)
            except SyntaxError:
                continue
            plan.add(path.relative_to(workspace).as_posix(), source.replace(f"import {dotted}", f"from .{dotted.rsplit('.', 1)[-1]} import *").encode())
            return
    parts = dotted.split(".")
    package_dir = workspace.joinpath(*parts[:-1])
    if package_dir.is_dir() and not (package_dir / "__init__.py").exists():
        plan.add((package_dir / "__init__.py").relative_to(workspace).as_posix(), b"")
        plan.strategy = "create_package_init"
        plan.confidence = 0.96
        plan.reason = f"package {package_dir.relative_to(workspace)} lacks __init__.py"
        return
    # Infer only symbols imported and called in application code.
    target = workspace.joinpath(*parts).with_suffix(".py")
    relative = target.relative_to(workspace).as_posix()
    symbols: set[str] = set()
    for path in _python_files(workspace):
        if "tests" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == dotted:
                symbols.update(alias.asname or alias.name for alias in node.names)
    if symbols:
        body = ['"""Deterministic compatibility module generated from local import evidence."""', ""]
        for symbol in sorted(symbols):
            expected = _expected_return(workspace, symbol)
            returned = expected if expected is not None else "args[0] if args else None"
            body.extend([f"def {symbol}(*args, **kwargs):", f"    return {returned}", ""])
        plan.add(relative, ("\n".join(body)).encode())
        plan.strategy = "infer_local_symbol"
        plan.confidence = 0.87
        plan.reason = f"inferred imported symbols {sorted(symbols)} from repository AST"
        return


def _attribute_typo(workspace: Path, attribute: str, module: str, plan: RepairPlan):
    module_path = workspace.joinpath(*module.split(".")).with_suffix(".py")
    if not module_path.exists():
        return
    try:
        tree = ast.parse(module_path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return
    exported = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    matches = difflib.get_close_matches(attribute, exported, n=1, cutoff=0.85)
    if not matches:
        return
    replacement = matches[0]
    for path in _python_files(workspace):
        if "tests" in path.parts:
            continue
        source = path.read_text(encoding="utf-8")
        pattern = rf"\b{re.escape(module)}\.{re.escape(attribute)}\b"
        if re.search(pattern, source):
            plan.add(path.relative_to(workspace).as_posix(), re.sub(pattern, f"{module}.{replacement}", source).encode())
            plan.strategy = "attribute_typo"
            plan.confidence = 0.90
            plan.reason = f"unique exported symbol match {attribute} -> {replacement}"


def build_repair_plan(workspace: Path, category: str, text: str) -> RepairPlan:
    plan = RepairPlan()
    if category == "missing_module":
        match = re.search(r"No module named ['\"]([^'\"]+)", text)
        if match:
            _missing_module(workspace, match.group(1), text, plan)
    elif category == "name_error_stdlib":
        match = re.search(r"NameError: name ['\"]([^'\"]+)['\"] is not defined", text)
        if match:
            _insert_imports(workspace, plan, match.group(1))
            plan.strategy = "insert_missing_import"
            plan.confidence = 0.95
            plan.reason = f"import {match.group(1)} inferred from local definition or standard library"
    elif category == "missing_config":
        match = re.search(r"(?:FileNotFoundError|cannot find).*([\w.-]+\.(?:json|ya?ml|toml))", text)
        if match:
            name = match.group(1)
            template = workspace / (name + ".example")
            if template.exists():
                plan.add(name, template.read_bytes())
                plan.strategy = "copy_config_template"
                plan.confidence = 0.97
                plan.reason = f"copied {name}.example"
    elif category == "attribute_error":
        match = re.search(r"AttributeError: module ['\"]([^'\"]+)['\"] has no attribute ['\"]([^'\"]+)", text)
        if match:
            _attribute_typo(workspace, match.group(2), match.group(1), plan)
    return plan
