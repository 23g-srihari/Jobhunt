"""Enforce the architectural rules that ARCHITECTURE.md and RULES.md state."""

import ast
from collections.abc import Iterator
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[1] / "src" / "jobhunt_api"
MAXIMUM_SOURCE_LINES = 350
MAXIMUM_DOCSTRING_LINES = 5
MAXIMUM_FUNCTION_STATEMENTS = 30
MAXIMUM_PARAMETERS = 5
FORBIDDEN_DOMAIN_IMPORTS = frozenset(
    {"fastapi", "pandas", "jobspy", "boto3", "supabase"}
)

DocumentedNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef


def source_modules() -> Iterator[Path]:
    """Yield every source module of the application."""
    yield from sorted(SOURCE_ROOT.rglob("*.py"))


def domain_modules() -> Iterator[Path]:
    """Yield the domain modules that must stay free of outer libraries."""
    collection_root = SOURCE_ROOT / "modules" / "collection"
    for path in sorted(collection_root.rglob("*.py")):
        if "adapters" not in path.parts:
            yield path


def documented_nodes(module: ast.Module) -> Iterator[DocumentedNode]:
    """Yield the functions and classes of one module."""
    for node in ast.walk(module):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            yield node


def real_parameter_count(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Count the parameters of one function, ignoring self and cls."""
    names = [argument.arg for argument in node.args.args]
    if names and names[0] in {"self", "cls"}:
        names = names[1:]
    return len(names) + len(node.args.kwonlyargs)


def test_every_source_module_has_a_docstring() -> None:
    """A module must state its single responsibility in a brief docstring."""
    missing = [
        path.relative_to(SOURCE_ROOT).as_posix()
        for path in source_modules()
        if not ast.get_docstring(ast.parse(path.read_text(encoding="utf-8")))
    ]
    assert not missing, f"Modules without a docstring: {missing}"


def test_no_docstring_is_longer_than_five_lines() -> None:
    """A docstring must stay concise and never exceed five lines."""
    too_long: list[str] = []
    for path in source_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        module_docstring = ast.get_docstring(tree, clean=False)
        if (
            module_docstring
            and len(module_docstring.splitlines()) > MAXIMUM_DOCSTRING_LINES
        ):
            too_long.append(f"{path.relative_to(SOURCE_ROOT).as_posix()} (module)")
        for node in documented_nodes(tree):
            docstring = ast.get_docstring(node, clean=False)
            if docstring and len(docstring.splitlines()) > MAXIMUM_DOCSTRING_LINES:
                name = getattr(node, "name", "?")
                too_long.append(f"{path.relative_to(SOURCE_ROOT).as_posix()}:{name}")

    assert not too_long, (
        f"Docstrings longer than {MAXIMUM_DOCSTRING_LINES} lines: {too_long}"
    )


def test_no_ceremonial_docstring_tags() -> None:
    """Prohibit bureaucratic WHAT:, WHY:, RETURNS: tags in code."""
    ceremonial = [
        f"{path.relative_to(SOURCE_ROOT).as_posix()}:{node.name}"
        for path in source_modules()
        for node in documented_nodes(ast.parse(path.read_text(encoding="utf-8")))
        if (docstring := ast.get_docstring(node, clean=False))
        and any(
            line.strip().startswith(("WHAT:", "RETURNS:"))
            for line in docstring.splitlines()
        )
    ]
    assert not ceremonial, f"Ceremonial docstring tags found: {ceremonial}"


def test_no_source_file_is_longer_than_three_hundred_and_fifty_lines() -> None:
    """One file carries one responsibility."""
    oversized = [
        f"{path.relative_to(SOURCE_ROOT).as_posix()} ({count} lines)"
        for path in source_modules()
        if (count := len(path.read_text(encoding="utf-8").splitlines()))
        > MAXIMUM_SOURCE_LINES
    ]
    assert not oversized, f"Files over {MAXIMUM_SOURCE_LINES} lines: {oversized}"


def test_no_function_is_longer_than_thirty_statements() -> None:
    """A function does one thing."""
    oversized = [
        f"{path.relative_to(SOURCE_ROOT).as_posix()}:{node.name} ({count} statements)"
        for path in source_modules()
        for node in documented_nodes(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and (count := len(node.body)) > MAXIMUM_FUNCTION_STATEMENTS
    ]
    assert not oversized, f"Functions over {MAXIMUM_FUNCTION_STATEMENTS}: {oversized}"


def test_no_function_takes_more_than_five_parameters() -> None:
    """Parameters describe one decision, not a bag of data."""
    oversized = [
        f"{path.relative_to(SOURCE_ROOT).as_posix()}:{node.name} ({count} parameters)"
        for path in source_modules()
        if "api" not in path.relative_to(SOURCE_ROOT).parts
        for node in documented_nodes(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and (count := real_parameter_count(node)) > MAXIMUM_PARAMETERS
    ]
    assert not oversized, (
        f"Signatures over {MAXIMUM_PARAMETERS} parameters: {oversized}"
    )


def test_the_domain_layer_does_not_import_outer_libraries() -> None:
    """Domain code stays free of frameworks and provider libraries."""
    offenders = [
        f"{path.relative_to(SOURCE_ROOT).as_posix()}: {imported}"
        for path in domain_modules()
        for imported in _imported_root_modules(path)
        if imported in FORBIDDEN_DOMAIN_IMPORTS
    ]
    assert not offenders, f"Forbidden imports in the domain layer: {offenders}"


def test_no_unreferenced_private_functions() -> None:
    """Every private helper function must be called within its module."""
    unreferenced: list[str] = []
    for path in source_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        private_funcs = [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("_")
            and not node.name.startswith("__")
        ]
        references: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                references.add(node.id)
            elif isinstance(node, ast.Attribute):
                references.add(node.attr)
        for func in private_funcs:
            if func not in references:
                unreferenced.append(
                    f"{path.relative_to(SOURCE_ROOT).as_posix()}:{func}"
                )

    assert not unreferenced, (
        f"Dead unreferenced private functions found: {unreferenced}"
    )


def _imported_root_modules(path: Path) -> Iterator[str]:
    """Yield the top-level module names one file imports."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0]
