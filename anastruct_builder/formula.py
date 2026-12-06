"""Safe evaluation of spreadsheet-style formula cells."""

import ast
import math
import operator
from typing import Callable


class FormulaError(ValueError):
    """A formula is invalid or cannot be evaluated."""


_BINARY: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


def evaluate_formula(text: str) -> float:
    """Evaluate a formula using numbers, brackets and + - * / only.

    The optional leading ``=`` is accepted for spreadsheet compatibility.
    Python's AST parser is used only as a parser; no names or calls are
    permitted and only arithmetic AST nodes are evaluated.
    """
    if not isinstance(text, str):
        raise FormulaError("Formula must be text")
    source = text.strip()
    if source.startswith("="):
        source = source[1:].strip()
    if not source:
        raise FormulaError("Formula is empty")

    try:
        tree = ast.parse(source, mode="eval")
    except (SyntaxError, ValueError) as exc:
        raise FormulaError("Invalid formula") from exc

    def evaluate(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = float(node.value)
            if not math.isfinite(value):
                raise FormulaError("Formula result must be finite")
            return value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = evaluate(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            left = evaluate(node.left)
            right = evaluate(node.right)
            if isinstance(node.op, ast.Div) and right == 0:
                raise FormulaError("Division by zero")
            try:
                value = _BINARY[type(node.op)](left, right)
            except (ArithmeticError, OverflowError) as exc:
                raise FormulaError("Formula could not be evaluated") from exc
            if not math.isfinite(value):
                raise FormulaError("Formula result must be finite")
            return value
        raise FormulaError("Only numbers, brackets and +, -, *, / are allowed")

    try:
        value = evaluate(tree)
    except RecursionError as exc:
        raise FormulaError("Formula is too deeply nested") from exc
    return int(value) if value.is_integer() else value


def evaluate(value):
    """Evaluate formulas from table cells; return ordinary numbers unchanged."""
    if isinstance(value, str):
        return evaluate_formula(value)
    if type(value) not in (int, float):
        raise FormulaError("Cell value must be a number or formula")
    if not math.isfinite(float(value)):
        raise FormulaError("Cell value must be finite")
    return value


parse_formula = evaluate_formula
evaluate_expression = evaluate_formula

