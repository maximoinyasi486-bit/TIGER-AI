"""Non-executing static coding-output checks for model smoke evaluations."""

from __future__ import annotations

import ast

from pydantic import BaseModel, Field


class CodingEvaluationCase(BaseModel):
    case_id: str = Field(min_length=1, max_length=64)
    prompt: str = Field(min_length=1, max_length=4_000)
    required_functions: list[str] = Field(default_factory=list)
    required_imports: list[str] = Field(default_factory=list)


class CodingEvaluationResult(BaseModel):
    case_id: str
    passed: bool
    syntax_valid: bool
    missing_functions: list[str] = Field(default_factory=list)
    missing_imports: list[str] = Field(default_factory=list)
    error: str | None = None


def evaluate_python_source(source: str, case: CodingEvaluationCase) -> CodingEvaluationResult:
    """Parse untrusted model output as AST; never execute generated source."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, TypeError):
        return CodingEvaluationResult(
            case_id=case.case_id, passed=False, syntax_valid=False,
            error="Generated Python source has invalid syntax",
        )

    functions = {
        node.name for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    imports = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            imports.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".", 1)[0])

    missing_functions = sorted(set(case.required_functions) - functions)
    missing_imports = sorted(set(case.required_imports) - imports)
    passed = not missing_functions and not missing_imports
    return CodingEvaluationResult(
        case_id=case.case_id, passed=passed, syntax_valid=True,
        missing_functions=missing_functions, missing_imports=missing_imports,
    )
