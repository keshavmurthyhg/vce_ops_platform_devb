"""
common/utils/formula.py
=========================
Column formatting presets + a small, safe formula language for Module
Builder's table columns — lives in common/ (not module_builder/) because a
*generated* module's routes.py calls apply_column_format()/evaluate() at
request time, and must keep working after promotion to TEST/PROD.

The formula language deliberately does NOT use eval()/exec() — it's a
hand-rolled recursive-descent parser over a small fixed grammar with a
whitelisted function set, so a formula string can never execute arbitrary
Python. Mirrored client-side in module_builder/statics/formula-engine.js
for the live canvas preview — keep the two in sync if this grammar changes.

Grammar:
    expr       := term (('+'|'-') term)*
    term       := factor (('*'|'/') factor)*
    factor     := NUMBER | STRING | column_ref | func_call | '(' expr ')' | '-' factor
    column_ref := '{' IDENT '}'
    func_call  := IDENT '(' (expr (',' expr)*)? ')'
    comparison := expr (('=='|'!='|'>='|'<='|'>'|'<') expr)?   -- only inside IF's 1st arg

Functions: UPPER(x) LOWER(x) CONCAT(a, b, ...) DATE_FORMAT(x, "pattern") IF(cond, a, b)
"""

import re
from urllib.parse import urlparse, parse_qs

import pandas as pd


class FormulaError(ValueError):
    pass


# ── Tokenizer ────────────────────────────────────────────────────────────

_TOKEN_RE = re.compile(r"""
    \s*(?:
        (?P<NUMBER>\d+\.\d+|\d+)
      | (?P<STRING>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')
      | (?P<COLREF>\{[^{}]+\})
      | (?P<OP>==|!=|>=|<=|[+\-*/(),><])
      | (?P<IDENT>[A-Za-z_][A-Za-z0-9_]*)
    )
""", re.VERBOSE)


def _tokenize(expr):
    tokens = []
    pos = 0
    while pos < len(expr):
        m = _TOKEN_RE.match(expr, pos)
        if not m or m.end() == pos:
            if expr[pos:].strip() == "":
                break
            raise FormulaError(f"Unexpected character at position {pos}: {expr[pos:pos+10]!r}")
        pos = m.end()
        kind = m.lastgroup
        value = m.group(kind)
        tokens.append((kind, value))
    return tokens


# ── Parser (produces a small nested-tuple AST) ─────────────────────────────

class _Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.i = 0

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else (None, None)

    def next(self):
        tok = self.peek()
        self.i += 1
        return tok

    def expect_op(self, val):
        kind, v = self.next()
        if kind != "OP" or v != val:
            raise FormulaError(f"Expected '{val}'")

    def parse_expr(self):
        node = self.parse_term()
        while self.peek()[1] in ("+", "-"):
            op = self.next()[1]
            node = ("binop", op, node, self.parse_term())
        return node

    def parse_term(self):
        node = self.parse_factor()
        while self.peek()[1] in ("*", "/"):
            op = self.next()[1]
            node = ("binop", op, node, self.parse_factor())
        return node

    def parse_factor(self):
        kind, val = self.peek()
        if kind == "OP" and val == "-":
            self.next()
            return ("neg", self.parse_factor())
        if kind == "OP" and val == "(":
            self.next()
            node = self.parse_expr()
            self.expect_op(")")
            return node
        if kind == "NUMBER":
            self.next()
            return ("num", float(val) if "." in val else int(val))
        if kind == "STRING":
            self.next()
            return ("str", val[1:-1])
        if kind == "COLREF":
            self.next()
            return ("col", val[1:-1])
        if kind == "IDENT":
            name = self.next()[1]
            self.expect_op("(")
            args = []
            if self.peek()[1] != ")":
                args.append(self.parse_comparison())
                while self.peek()[1] == ",":
                    self.next()
                    args.append(self.parse_comparison())
            self.expect_op(")")
            return ("call", name.upper(), args)
        raise FormulaError(f"Unexpected token: {val!r}")

    def parse_comparison(self):
        left = self.parse_expr()
        if self.peek()[0] == "OP" and self.peek()[1] in ("==", "!=", ">=", "<=", ">", "<"):
            op = self.next()[1]
            right = self.parse_expr()
            return ("cmp", op, left, right)
        return left


def parse(expr):
    tokens = _tokenize(expr)
    parser = _Parser(tokens)
    node = parser.parse_comparison()
    if parser.i != len(tokens):
        raise FormulaError("Unexpected trailing tokens in formula.")
    return node


# ── Evaluator ────────────────────────────────────────────────────────────

_FUNCS = {}


def _fn_upper(args, row):
    return str(_eval(args[0], row)).upper()


def _fn_lower(args, row):
    return str(_eval(args[0], row)).lower()


def _fn_concat(args, row):
    return "".join(str(_eval(a, row)) for a in args)


def _fn_date_format(args, row):
    value = _eval(args[0], row)
    pattern = str(_eval(args[1], row)) if len(args) > 1 else "%Y-%m-%d"
    ts = pd.to_datetime(value, errors="coerce")
    if pd.isna(ts):
        return str(value)
    return ts.strftime(pattern)


def _fn_if(args, row):
    if len(args) != 3:
        raise FormulaError("IF() takes exactly 3 arguments.")
    return _eval(args[1], row) if _eval(args[0], row) else _eval(args[2], row)


_FUNCS = {"UPPER": _fn_upper, "LOWER": _fn_lower, "CONCAT": _fn_concat,
          "DATE_FORMAT": _fn_date_format, "IF": _fn_if}


def _eval(node, row):
    kind = node[0]
    if kind == "num":
        return node[1]
    if kind == "str":
        return node[1]
    if kind == "col":
        return row.get(node[1])
    if kind == "neg":
        return -_eval(node[1], row)
    if kind == "binop":
        _, op, left, right = node
        lv, rv = _eval(left, row), _eval(right, row)
        if op == "+":
            try:
                return lv + rv
            except TypeError:
                return str(lv) + str(rv)
        if op == "-":
            return lv - rv
        if op == "*":
            return lv * rv
        if op == "/":
            return lv / rv if rv else None
    if kind == "cmp":
        _, op, left, right = node
        lv, rv = _eval(left, row), _eval(right, row)
        return {"==": lambda a, b: a == b, "!=": lambda a, b: a != b,
                ">": lambda a, b: a > b, "<": lambda a, b: a < b,
                ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b}[op](lv, rv)
    if kind == "call":
        _, name, args = node
        fn = _FUNCS.get(name)
        if not fn:
            raise FormulaError(f"Unknown function: {name}")
        return fn(args, row)
    raise FormulaError(f"Unknown node type: {kind}")


def evaluate(expr, row):
    """Evaluates a formula expression string against one data row (dict)."""
    try:
        node = parse(expr)
        return _eval(node, row)
    except FormulaError:
        raise
    except Exception as exc:
        raise FormulaError(str(exc))


# ── Column format presets (Text/Number/Date/Name/URL/Status) ─────────────

def apply_column_format(value, fmt, options=None):
    """fmt in text|number|date|name|url|status|formula. For 'formula',
    call evaluate(options['expression'], row) separately — this function
    only handles the non-formula presets, applied to an already-resolved
    cell value."""
    options = options or {}
    if value is None:
        return value

    if fmt == "number":
        try:
            return float(value)
        except (TypeError, ValueError):
            return value

    if fmt == "date":
        pattern = options.get("pattern", "%Y-%m-%d")
        ts = pd.to_datetime(value, errors="coerce")
        return str(value) if pd.isna(ts) else ts.strftime(pattern)

    if fmt == "name":
        return str(value).title()

    if fmt == "url":
        mode = options.get("mode", "full")
        try:
            parsed = urlparse(str(value))
        except ValueError:
            return value
        if mode == "domain":
            return parsed.netloc
        if mode == "param":
            param_name = options.get("param", "")
            values = parse_qs(parsed.query).get(param_name, [])
            return values[0] if values else ""
        return value

    return value
