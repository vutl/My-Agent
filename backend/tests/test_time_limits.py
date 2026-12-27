"""Time limits in the tests only stop a hang: a slow machine must not reach them.

A limit that is itself under test belongs to a clock or an event the test controls. Limits of 0.1 s or less are
allowed, because they are there to expire.
"""
import ast
from pathlib import Path

LIMITED = {"wait_for": 1, "timeout": 0}  # Position of the seconds in asyncio.wait_for and asyncio.timeout.


def short_limits(source):
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute) or node.func.attr not in LIMITED:
            continue
        values = [k.value for k in node.keywords if k.arg in {"timeout", "delay"}] + node.args[LIMITED[node.func.attr]:][:1]
        for value in values:
            if isinstance(value, ast.Constant) and isinstance(value.value, int | float) and 0.1 < value.value < 15:
                yield node.lineno


def test_no_test_races_a_short_real_time_limit():
    found = [f"{path.name}:{line}" for path in sorted(Path(__file__).parent.glob("test_*.py"))
             for line in short_limits(path.read_text(encoding="utf-8"))]
    assert not found, f"Use 30 s or more, or a clock the test controls: {found}"


def test_the_check_sees_each_form():
    assert list(short_limits("asyncio.wait_for(x, 2)\nasyncio.wait_for(x, timeout=1.0)\nasyncio.timeout(0.5)")) == [1, 2, 3]
    assert not list(short_limits("asyncio.wait_for(x, 30)\nasyncio.wait_for(x, 0.01)\nasyncio.wait_for(x, limit)"))
