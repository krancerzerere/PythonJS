"""JavaScript Lexer and Tokenizer for PythonJS."""

from __future__ import annotations

import unicodedata

from typing import List, Optional, Tuple

from .tokens import KEYWORDS, SourceLocation, Token, TokenType


class LexerError(Exception):
    """Raised when the lexer encounters invalid JavaScript syntax."""

    def __init__(self, message: str, location: SourceLocation) -> None:
        self.message = message
        self.location = location
        super().__init__(f"SyntaxError: {message} ({location})")


# Tokens after which a '/' starts a division operator, NOT a regex literal.
_NO_REGEX_AFTER = {
    TokenType.NUMBER,
    TokenType.BIGINT,
    TokenType.STRING,
    TokenType.REGEX,
    TokenType.TRUE,
    TokenType.FALSE,
    TokenType.NULL,
    TokenType.NO_SUB_TEMPLATE,
    TokenType.TEMPLATE_TAIL,
    TokenType.IDENTIFIER,
    TokenType.THIS,
    TokenType.SUPER,
    TokenType.RPAREN,
    TokenType.RBRACKET,
    TokenType.PLUS_PLUS,
    TokenType.MINUS_MINUS,
}


def _combine_surrogates(chars: List[str]) -> str:
    out: List[str] = []
    i = 0
    n = len(chars)
    while i < n:
        c = chars[i]
        if len(c) == 1 and 0xD800 <= ord(c) <= 0xDBFF and i + 1 < n and len(chars[i + 1]) == 1:
            lo = ord(chars[i + 1])
            if 0xDC00 <= lo <= 0xDFFF:
                cp = 0x10000 + ((ord(c) - 0xD800) << 10) + (lo - 0xDC00)
                out.append(chr(cp))
                i += 2
                continue
        out.append(c)
        i += 1
    return "".join(out)


class Lexer:
    """Converts JavaScript source text into a stream of Tokens."""

    def __init__(self, source: str, filename: str = "<input>") -> None:
        self.source = source
        self.filename = filename
        self.length = len(source)
        self.pos = 0
        self.line = 1
        self.column = 1
        self._saw_newline = False
        self._last_token_type: Optional[TokenType] = None
        # Stack of brace depths for active template literal `${ ... }` expressions
        self._template_brace_stack: List[int] = []
        self._brace_depth = 0

    def _loc(self, start_line: int, start_col: int) -> SourceLocation:
        return SourceLocation(
            file=self.filename,
            line=start_line,
            column=start_col,
            end_line=self.line,
            end_column=self.column,
        )

    def _peek(self, offset: int = 0) -> str:
        idx = self.pos + offset
        if idx >= self.length:
            return ""
        return self.source[idx]

    def _advance(self, count: int = 1) -> str:
        out = self.source[self.pos : self.pos + count]
        for ch in out:
            if ch == "\n":
                self.line += 1
                self.column = 1
                self._saw_newline = True
            else:
                self.column += 1
        self.pos += count
        return out

    def _skip_whitespace_and_comments(self) -> None:
        while self.pos < self.length:
            ch = self._peek()
            if ch in (" ", "\t", "\r", "\v", "\f", "\xa0"):
                self._advance()
            elif ch == "\n":
                self._advance()
            elif ch == "/" and self._peek(1) == "/":
                self._advance(2)
                while self.pos < self.length and self._peek() != "\n":
                    self._advance()
            elif ch == "/" and self._peek(1) == "*":
                start_line, start_col = self.line, self.column
                self._advance(2)
                closed = False
                while self.pos < self.length:
                    if self._peek() == "*" and self._peek(1) == "/":
                        self._advance(2)
                        closed = True
                        break
                    self._advance()
                if not closed:
                    raise LexerError(
                        "Unterminated multi-line comment",
                        self._loc(start_line, start_col),
                    )
            else:
                break

    def _is_ident_start(self, ch: str) -> bool:
        if not ch:
            return False
        if ch in ("_", "$"):
            return True
        return unicodedata.category(ch) in ("Lu", "Ll", "Lt", "Lm", "Lo", "Nl")

    def _is_ident_part(self, ch: str) -> bool:
        if not ch:
            return False
        if ch in ("_", "$", "\u200c", "\u200d"):
            return True
        return unicodedata.category(ch) in ("Lu", "Ll", "Lt", "Lm", "Lo", "Nl", "Mn", "Mc", "Nd", "Pc")

    def _read_escape_sequence(self, start_line: int, start_col: int) -> str:
        self._advance()  # consume '\'
        if self.pos >= self.length:
            raise LexerError("Unterminated escape sequence", self._loc(start_line, start_col))
        esc = self._advance()
        simple = {
            "n": "\n",
            "t": "\t",
            "r": "\r",
            "b": "\b",
            "f": "\f",
            "v": "\v",
            "\\": "\\",
            "'": "'",
            '"': '"',
            "`": "`",
            "$": "$",
            "0": "\0",
        }
        if esc in simple:
            # Note: \0 followed by digit is octal in sloppy mode, handle basic \0
            return simple[esc]
        if esc == "\n":
            return ""
        if esc == "\r":
            if self._peek() == "\n":
                self._advance()
            return ""
        if esc == "x":
            hex_digits = self._peek(0) + self._peek(1)
            if len(hex_digits) < 2 or not all(c in "0123456789abcdefABCDEF" for c in hex_digits):
                raise LexerError("Invalid hexadecimal escape sequence", self._loc(start_line, start_col))
            self._advance(2)
            return chr(int(hex_digits, 16))
        if esc == "u":
            if self._peek() == "{":
                self._advance()
                hex_buf = []
                while self.pos < self.length and self._peek() != "}":
                    c = self._advance()
                    if c not in "0123456789abcdefABCDEF":
                        raise LexerError("Invalid Unicode escape sequence", self._loc(start_line, start_col))
                    hex_buf.append(c)
                if self._peek() != "}":
                    raise LexerError("Unterminated Unicode escape sequence", self._loc(start_line, start_col))
                self._advance()
                if not hex_buf:
                    raise LexerError("Empty Unicode escape sequence", self._loc(start_line, start_col))
                cp = int("".join(hex_buf), 16)
                if cp > 0x10FFFF:
                    raise LexerError("Unicode code point out of range", self._loc(start_line, start_col))
                return chr(cp)
            hex_digits = "".join(self._peek(i) for i in range(4))
            if len(hex_digits) < 4 or not all(c in "0123456789abcdefABCDEF" for c in hex_digits):
                raise LexerError("Invalid Unicode escape sequence", self._loc(start_line, start_col))
            self._advance(4)
            return chr(int(hex_digits, 16))
        return esc

    def _read_string(self, quote: str) -> Token:
        start_line, start_col = self.line, self.column
        start_pos = self.pos
        self._advance()  # opening quote
        chars: List[str] = []
        while self.pos < self.length:
            ch = self._peek()
            if ch == quote:
                self._advance()
                raw = self.source[start_pos : self.pos]
                return Token(
                    type=TokenType.STRING,
                    value=_combine_surrogates(chars),
                    raw=raw,
                    location=self._loc(start_line, start_col),
                    preceded_by_newline=self._saw_newline,
                )
            if ch == "\n" or ch == "\r":
                raise LexerError("Unterminated string literal", self._loc(start_line, start_col))
            if ch == "\\":
                chars.append(self._read_escape_sequence(start_line, start_col))
            else:
                chars.append(self._advance())
        raise LexerError("Unterminated string literal", self._loc(start_line, start_col))

    def _read_template_segment(self, is_head: bool) -> Token:
        start_line, start_col = self.line, self.column
        start_pos = self.pos
        if is_head:
            self._advance()  # opening `
        chars: List[str] = []
        while self.pos < self.length:
            ch = self._peek()
            if ch == "`":
                self._advance()
                raw = self.source[start_pos : self.pos]
                tok_type = TokenType.NO_SUB_TEMPLATE if is_head else TokenType.TEMPLATE_TAIL
                return Token(
                    type=tok_type,
                    value=_combine_surrogates(chars),
                    raw=raw,
                    location=self._loc(start_line, start_col),
                    preceded_by_newline=self._saw_newline if is_head else False,
                )
            if ch == "$" and self._peek(1) == "{":
                self._advance(2)
                raw = self.source[start_pos : self.pos]
                # Push current brace depth; when '}' returns us to this depth, resume template
                self._template_brace_stack.append(self._brace_depth)
                self._brace_depth += 1
                tok_type = TokenType.TEMPLATE_HEAD if is_head else TokenType.TEMPLATE_MIDDLE
                return Token(
                    type=tok_type,
                    value=_combine_surrogates(chars),
                    raw=raw,
                    location=self._loc(start_line, start_col),
                    preceded_by_newline=self._saw_newline if is_head else False,
                )
            if ch == "\\":
                chars.append(self._read_escape_sequence(start_line, start_col))
            elif ch == "\r":
                self._advance()
                if self._peek() == "\n":
                    self._advance()
                chars.append("\n")
            else:
                chars.append(self._advance())
        raise LexerError("Unterminated template literal", self._loc(start_line, start_col))

    def _read_number(self) -> Token:
        start_line, start_col = self.line, self.column
        start_pos = self.pos
        saw_nl = self._saw_newline

        def read_digits(valid_chars: str) -> str:
            buf: List[str] = []
            prev_sep = False
            while self.pos < self.length:
                c = self._peek()
                if c == "_":
                    if prev_sep or not buf or self._peek(1) not in valid_chars:
                        raise LexerError("Invalid numeric separator", self._loc(start_line, start_col))
                    prev_sep = True
                    self._advance()
                elif c in valid_chars:
                    prev_sep = False
                    buf.append(self._advance())
                else:
                    break
            return "".join(buf)

        # Hex, Binary, Octal
        if self._peek() == "0" and self._peek(1) in ("x", "X", "b", "B", "o", "O"):
            prefix = self._advance(2).lower()
            base_map = {
                "0x": (16, "0123456789abcdefABCDEF"),
                "0b": (2, "01"),
                "0o": (8, "01234567"),
            }
            base, valid = base_map[prefix]
            digits = read_digits(valid)
            if not digits:
                raise LexerError("Invalid number literal", self._loc(start_line, start_col))
            if self._peek() == "n":
                self._advance()
                return Token(
                    type=TokenType.BIGINT,
                    value=int(digits, base),
                    raw=self.source[start_pos : self.pos],
                    location=self._loc(start_line, start_col),
                    preceded_by_newline=saw_nl,
                )
            return Token(
                type=TokenType.NUMBER,
                value=float(int(digits, base)),
                raw=self.source[start_pos : self.pos],
                location=self._loc(start_line, start_col),
                preceded_by_newline=saw_nl,
            )

        # Decimal / Float
        int_part = read_digits("0123456789")
        is_float = False
        frac_part = ""
        if self._peek() == ".":
            is_float = True
            self._advance()
            frac_part = read_digits("0123456789")

        exp_part = ""
        if self._peek() in ("e", "E"):
            is_float = True
            self._advance()
            sign = ""
            if self._peek() in ("+", "-"):
                sign = self._advance()
            exp_digits = read_digits("0123456789")
            if not exp_digits:
                raise LexerError("Invalid exponent in number literal", self._loc(start_line, start_col))
            exp_part = f"e{sign}{exp_digits}"

        if self._peek() == "n":
            if is_float:
                raise LexerError("BigInt literal cannot have decimal point or exponent", self._loc(start_line, start_col))
            self._advance()
            return Token(
                type=TokenType.BIGINT,
                value=int(int_part),
                raw=self.source[start_pos : self.pos],
                location=self._loc(start_line, start_col),
                preceded_by_newline=saw_nl,
            )

        num_str = f"{int_part or '0'}.{frac_part or '0'}{exp_part}" if "." in self.source[start_pos : self.pos] else f"{int_part}{exp_part}"
        return Token(
            type=TokenType.NUMBER,
            value=float(num_str),
            raw=self.source[start_pos : self.pos],
            location=self._loc(start_line, start_col),
            preceded_by_newline=saw_nl,
        )

    def _read_identifier(self) -> Token:
        start_line, start_col = self.line, self.column
        start_pos = self.pos
        saw_nl = self._saw_newline
        chars: List[str] = []
        has_escape = False
        while self.pos < self.length:
            if self._peek() == "\\" and self._peek(1) == "u":
                has_escape = True
                ch = self._read_escape_sequence(start_line, start_col)
                if not chars and not self._is_ident_start(ch):
                    raise LexerError("Invalid Unicode escape in identifier start", self._loc(start_line, start_col))
                if chars and not self._is_ident_part(ch):
                    raise LexerError("Invalid Unicode escape in identifier", self._loc(start_line, start_col))
                chars.append(ch)
            elif self._is_ident_part(self._peek()):
                chars.append(self._advance())
            else:
                break
        word = "".join(chars)
        raw = self.source[start_pos : self.pos]
        if has_escape and word in KEYWORDS:
            raise LexerError(f"Keyword '{word}' must not contain escaped characters", self._loc(start_line, start_col))
        tok_type = KEYWORDS.get(word, TokenType.IDENTIFIER)
        value: object = word
        if tok_type == TokenType.TRUE:
            value = True
        elif tok_type == TokenType.FALSE:
            value = False
        elif tok_type == TokenType.NULL:
            value = None
        return Token(
            type=tok_type,
            value=value,
            raw=raw,
            location=self._loc(start_line, start_col),
            preceded_by_newline=saw_nl,
        )

    def _read_regex(self) -> Token:
        start_line, start_col = self.line, self.column
        start_pos = self.pos
        saw_nl = self._saw_newline
        self._advance()  # consume '/'
        pattern_chars: List[str] = []
        in_class = False
        while self.pos < self.length:
            ch = self._peek()
            if ch in ("\n", "\r"):
                raise LexerError("Unterminated regular expression literal", self._loc(start_line, start_col))
            if ch == "\\":
                pattern_chars.append(self._advance())
                if self.pos >= self.length or self._peek() in ("\n", "\r"):
                    raise LexerError("Unterminated regular expression literal", self._loc(start_line, start_col))
                pattern_chars.append(self._advance())
                continue
            if ch == "[":
                in_class = True
                pattern_chars.append(self._advance())
                continue
            if ch == "]" and in_class:
                in_class = False
                pattern_chars.append(self._advance())
                continue
            if ch == "/" and not in_class:
                self._advance()
                break
            pattern_chars.append(self._advance())
        else:
            raise LexerError("Unterminated regular expression literal", self._loc(start_line, start_col))

        flags: List[str] = []
        while self.pos < self.length and self._peek().isalpha():
            flag = self._advance()
            if flag not in "gimsuydv":
                raise LexerError(f"Invalid regular expression flag '{flag}'", self._loc(start_line, start_col))
            flags.append(flag)

        pattern = "".join(pattern_chars)
        flag_str = "".join(flags)
        return Token(
            type=TokenType.REGEX,
            value=(pattern, flag_str),
            raw=self.source[start_pos : self.pos],
            location=self._loc(start_line, start_col),
            preceded_by_newline=saw_nl,
        )

    def _next_token(self) -> Token:
        self._saw_newline = False
        self._skip_whitespace_and_comments()
        if self.pos >= self.length:
            return Token(
                type=TokenType.EOF,
                value=None,
                raw="",
                location=self._loc(self.line, self.column),
                preceded_by_newline=self._saw_newline,
            )

        start_line, start_col = self.line, self.column
        saw_nl = self._saw_newline
        ch = self._peek()

        # Strings
        if ch in ('"', "'"):
            return self._read_string(ch)

        # Template literals
        if ch == "`":
            return self._read_template_segment(is_head=True)

        # Numbers
        if ch.isdigit() or (ch == "." and self._peek(1).isdigit()):
            return self._read_number()

        # Identifiers / Keywords (including \uXXXX / \u{...} escapes)
        if self._is_ident_start(ch) or (ch == "\\" and self._peek(1) == "u"):
            return self._read_identifier()

        # Private identifiers (#name)
        if ch == "#" and (self._is_ident_start(self._peek(1)) or (self._peek(1) == "\\" and self._peek(2) == "u")):
            self._advance()  # consume '#'
            ident_tok = self._read_identifier()
            return Token(
                TokenType.PRIVATE_IDENT,
                "#" + str(ident_tok.value),
                "#" + ident_tok.raw,
                self._loc(start_line, start_col),
                saw_nl,
            )

        # Regex vs Slash
        if ch == "/" and self._last_token_type not in _NO_REGEX_AFTER:
            return self._read_regex()

        # Braces (check template literal continuation!)
        if ch == "{":
            self._advance()
            self._brace_depth += 1
            return Token(TokenType.LBRACE, "{", "{", self._loc(start_line, start_col), saw_nl)
        if ch == "}":
            self._advance()
            self._brace_depth -= 1
            if self._template_brace_stack and self._brace_depth == self._template_brace_stack[-1]:
                self._template_brace_stack.pop()
                # Emit the next template segment immediately on the next token call?
                # No: we return RBRACE? Wait: in our design, TEMPLATE_HEAD ends at '${' and
                # TEMPLATE_MIDDLE/TAIL starts at '}'. So consuming '}' here means we return
                # TEMPLATE_MIDDLE or TEMPLATE_TAIL directly!
                return self._read_template_segment(is_head=False)
            return Token(TokenType.RBRACE, "}", "}", self._loc(start_line, start_col), saw_nl)

        # Multi-character operators (longest match first)
        four_char = self.source[self.pos : self.pos + 4]
        if four_char == ">>>=":
            self._advance(4)
            return Token(TokenType.URSHIFT_ASSIGN, ">>>=", ">>>=", self._loc(start_line, start_col), saw_nl)

        three_char = self.source[self.pos : self.pos + 3]
        three_map = {
            "...": TokenType.SPREAD,
            "===": TokenType.STRICT_EQ,
            "!==": TokenType.STRICT_NEQ,
            ">>>": TokenType.URSHIFT,
            "**=": TokenType.STAR_STAR_ASSIGN,
            "<<=": TokenType.LSHIFT_ASSIGN,
            ">>=": TokenType.RSHIFT_ASSIGN,
            "&&=": TokenType.AND_ASSIGN,
            "||=": TokenType.OR_ASSIGN,
            "??=": TokenType.NULLISH_ASSIGN,
        }
        if three_char in three_map:
            self._advance(3)
            return Token(three_map[three_char], three_char, three_char, self._loc(start_line, start_col), saw_nl)

        two_char = self.source[self.pos : self.pos + 2]
        # Note: ?. followed by a digit is ternary `?` followed by `.5` number, not optional chaining!
        if two_char == "?." and not self._peek(2).isdigit():
            self._advance(2)
            return Token(TokenType.OPTIONAL_CHAIN, "?.", "?.", self._loc(start_line, start_col), saw_nl)

        two_map = {
            "=>": TokenType.ARROW,
            "++": TokenType.PLUS_PLUS,
            "--": TokenType.MINUS_MINUS,
            "**": TokenType.STAR_STAR,
            "==": TokenType.EQ,
            "!=": TokenType.NEQ,
            "<=": TokenType.LTE,
            ">=": TokenType.GTE,
            "&&": TokenType.AND,
            "||": TokenType.OR,
            "??": TokenType.NULLISH,
            "<<": TokenType.LSHIFT,
            ">>": TokenType.RSHIFT,
            "+=": TokenType.PLUS_ASSIGN,
            "-=": TokenType.MINUS_ASSIGN,
            "*=": TokenType.STAR_ASSIGN,
            "/=": TokenType.SLASH_ASSIGN,
            "%=": TokenType.PERCENT_ASSIGN,
            "&=": TokenType.BIT_AND_ASSIGN,
            "|=": TokenType.BIT_OR_ASSIGN,
            "^=": TokenType.BIT_XOR_ASSIGN,
        }
        if two_char in two_map:
            self._advance(2)
            return Token(two_map[two_char], two_char, two_char, self._loc(start_line, start_col), saw_nl)

        one_map = {
            "(": TokenType.LPAREN,
            ")": TokenType.RPAREN,
            "[": TokenType.LBRACKET,
            "]": TokenType.RBRACKET,
            ".": TokenType.DOT,
            ";": TokenType.SEMICOLON,
            ",": TokenType.COMMA,
            ":": TokenType.COLON,
            "?": TokenType.QUESTION,
            "+": TokenType.PLUS,
            "-": TokenType.MINUS,
            "*": TokenType.STAR,
            "/": TokenType.SLASH,
            "%": TokenType.PERCENT,
            "=": TokenType.ASSIGN,
            "<": TokenType.LT,
            ">": TokenType.GT,
            "!": TokenType.NOT,
            "&": TokenType.BIT_AND,
            "|": TokenType.BIT_OR,
            "^": TokenType.BIT_XOR,
            "~": TokenType.BIT_NOT,
        }
        if ch in one_map:
            self._advance()
            return Token(one_map[ch], ch, ch, self._loc(start_line, start_col), saw_nl)

        raise LexerError(f"Unexpected character {ch!r}", self._loc(start_line, start_col))

    def tokenize(self) -> List[Token]:
        """Tokenize the entire source string into a list of Tokens ending with EOF."""
        tokens: List[Token] = []
        while True:
            tok = self._next_token()
            tokens.append(tok)
            self._last_token_type = tok.type
            if tok.type == TokenType.EOF:
                break
        return tokens
