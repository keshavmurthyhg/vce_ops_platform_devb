// formula-engine.js — mirrors common/utils/formula.py's grammar/evaluator
// exactly (same tokens, same function whitelist) so the canvas preview
// shows the same values the generated module will compute server-side.
// No eval()/Function() — a hand-rolled recursive-descent parser, same
// safety posture as the Python side.
window.FormulaEngine = (function () {
    'use strict';

    const TOKEN_RE = /\s*(?:(\d+\.\d+|\d+)|("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(\{[^{}]+\})|(==|!=|>=|<=|[+\-*/(),><])|([A-Za-z_][A-Za-z0-9_]*))/y;

    function tokenize(expr) {
        const tokens = [];
        let pos = 0;
        while (pos < expr.length) {
            TOKEN_RE.lastIndex = pos;
            const m = TOKEN_RE.exec(expr);
            if (!m || m.index !== pos || m[0].length === 0) {
                if (expr.slice(pos).trim() === '') break;
                throw new Error('Unexpected character at position ' + pos);
            }
            pos = TOKEN_RE.lastIndex;
            if (m[1] !== undefined) tokens.push(['NUMBER', m[1]]);
            else if (m[2] !== undefined) tokens.push(['STRING', m[2]]);
            else if (m[3] !== undefined) tokens.push(['COLREF', m[3]]);
            else if (m[4] !== undefined) tokens.push(['OP', m[4]]);
            else if (m[5] !== undefined) tokens.push(['IDENT', m[5]]);
        }
        return tokens;
    }

    class Parser {
        constructor(tokens) { this.tokens = tokens; this.i = 0; }
        peek() { return this.i < this.tokens.length ? this.tokens[this.i] : [null, null]; }
        next() { const t = this.peek(); this.i++; return t; }
        expectOp(val) {
            const [kind, v] = this.next();
            if (kind !== 'OP' || v !== val) throw new Error("Expected '" + val + "'");
        }
        parseExpr() {
            let node = this.parseTerm();
            while (this.peek()[1] === '+' || this.peek()[1] === '-') {
                const op = this.next()[1];
                node = ['binop', op, node, this.parseTerm()];
            }
            return node;
        }
        parseTerm() {
            let node = this.parseFactor();
            while (this.peek()[1] === '*' || this.peek()[1] === '/') {
                const op = this.next()[1];
                node = ['binop', op, node, this.parseFactor()];
            }
            return node;
        }
        parseFactor() {
            const [kind, val] = this.peek();
            if (kind === 'OP' && val === '-') { this.next(); return ['neg', this.parseFactor()]; }
            if (kind === 'OP' && val === '(') {
                this.next();
                const node = this.parseExpr();
                this.expectOp(')');
                return node;
            }
            if (kind === 'NUMBER') { this.next(); return ['num', parseFloat(val)]; }
            if (kind === 'STRING') { this.next(); return ['str', val.slice(1, -1)]; }
            if (kind === 'COLREF') { this.next(); return ['col', val.slice(1, -1)]; }
            if (kind === 'IDENT') {
                const name = this.next()[1];
                this.expectOp('(');
                const args = [];
                if (this.peek()[1] !== ')') {
                    args.push(this.parseComparison());
                    while (this.peek()[1] === ',') { this.next(); args.push(this.parseComparison()); }
                }
                this.expectOp(')');
                return ['call', name.toUpperCase(), args];
            }
            throw new Error('Unexpected token: ' + val);
        }
        parseComparison() {
            const left = this.parseExpr();
            const [kind, val] = this.peek();
            if (kind === 'OP' && ['==', '!=', '>=', '<=', '>', '<'].includes(val)) {
                this.next();
                const right = this.parseExpr();
                return ['cmp', val, left, right];
            }
            return left;
        }
    }

    function parse(expr) {
        const tokens = tokenize(expr);
        const parser = new Parser(tokens);
        const node = parser.parseComparison();
        if (parser.i !== tokens.length) throw new Error('Unexpected trailing tokens in formula.');
        return node;
    }

    function pad(n) { return String(n).padStart(2, '0'); }

    function formatDate(d, pattern) {
        if (isNaN(d.getTime())) return String(d);
        return pattern
            .replace('%Y', d.getFullYear())
            .replace('%m', pad(d.getMonth() + 1))
            .replace('%d', pad(d.getDate()))
            .replace('%H', pad(d.getHours()))
            .replace('%M', pad(d.getMinutes()))
            .replace('%S', pad(d.getSeconds()));
    }

    const FUNCS = {
        UPPER: (args, row) => String(evalNode(args[0], row)).toUpperCase(),
        LOWER: (args, row) => String(evalNode(args[0], row)).toLowerCase(),
        CONCAT: (args, row) => args.map(a => String(evalNode(a, row))).join(''),
        DATE_FORMAT: (args, row) => {
            const value = evalNode(args[0], row);
            const pattern = args.length > 1 ? String(evalNode(args[1], row)) : '%Y-%m-%d';
            const d = new Date(value);
            return formatDate(d, pattern);
        },
        IF: (args, row) => {
            if (args.length !== 3) throw new Error('IF() takes exactly 3 arguments.');
            return evalNode(args[0], row) ? evalNode(args[1], row) : evalNode(args[2], row);
        },
    };

    function evalNode(node, row) {
        const kind = node[0];
        if (kind === 'num') return node[1];
        if (kind === 'str') return node[1];
        if (kind === 'col') return row ? row[node[1]] : undefined;
        if (kind === 'neg') return -evalNode(node[1], row);
        if (kind === 'binop') {
            const [, op, l, r] = node;
            const lv = evalNode(l, row), rv = evalNode(r, row);
            if (op === '+') return (typeof lv === 'number' && typeof rv === 'number') ? lv + rv : String(lv) + String(rv);
            if (op === '-') return lv - rv;
            if (op === '*') return lv * rv;
            if (op === '/') return rv ? lv / rv : null;
        }
        if (kind === 'cmp') {
            const [, op, l, r] = node;
            const lv = evalNode(l, row), rv = evalNode(r, row);
            switch (op) {
                case '==': return lv === rv;
                case '!=': return lv !== rv;
                case '>': return lv > rv;
                case '<': return lv < rv;
                case '>=': return lv >= rv;
                case '<=': return lv <= rv;
            }
        }
        if (kind === 'call') {
            const [, name, args] = node;
            const fn = FUNCS[name];
            if (!fn) throw new Error('Unknown function: ' + name);
            return fn(args, row);
        }
        throw new Error('Unknown node type: ' + kind);
    }

    function evaluate(expr, row) {
        try {
            return evalNode(parse(expr), row);
        } catch (e) {
            return '#ERR: ' + e.message;
        }
    }

    function applyColumnFormat(value, fmt, options) {
        options = options || {};
        if (value == null) return value;
        if (fmt === 'number') {
            const n = parseFloat(value);
            return isNaN(n) ? value : n;
        }
        if (fmt === 'date') {
            const d = new Date(value);
            return isNaN(d.getTime()) ? String(value) : formatDate(d, options.pattern || '%Y-%m-%d');
        }
        if (fmt === 'name') {
            return String(value).replace(/\w\S*/g, w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase());
        }
        if (fmt === 'url') {
            try {
                const u = new URL(String(value));
                if (options.mode === 'domain') return u.hostname;
                if (options.mode === 'param') return u.searchParams.get(options.param || '') || '';
                return value;
            } catch (e) { return value; }
        }
        return value;
    }

    return { evaluate, applyColumnFormat };
})();
