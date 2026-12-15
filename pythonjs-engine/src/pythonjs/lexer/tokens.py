"""Token types, token representation, and source location metadata."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import Any


@dataclass(frozen=True)
class SourceLocation:
    """Represents a span in JavaScript source code."""

    file: str
    line: int
    column: int
    end_line: int = 0
    end_column: int = 0

    def __post_init__(self) -> None:
        if self.end_line == 0:
            object.__setattr__(self, "end_line", self.line)
        if self.end_column == 0:
            object.__setattr__(self, "end_column", self.column)

    def __str__(self) -> str:
        return f"{self.file}:{self.line}:{self.column}"


class TokenType(Enum):
    # End of file
    EOF = auto()

    # Literals
    NUMBER = auto()
    BIGINT = auto()
    STRING = auto()
    REGEX = auto()
    TRUE = auto()
    FALSE = auto()
    NULL = auto()

    # Template literals
    NO_SUB_TEMPLATE = auto()
    TEMPLATE_HEAD = auto()
    TEMPLATE_MIDDLE = auto()
    TEMPLATE_TAIL = auto()

    # Identifiers
    IDENTIFIER = auto()
    PRIVATE_IDENT = auto()

    # Keywords
    BREAK = auto()
    CASE = auto()
    CATCH = auto()
    CLASS = auto()
    CONST = auto()
    CONTINUE = auto()
    DEBUGGER = auto()
    DEFAULT = auto()
    DELETE = auto()
    DO = auto()
    ELSE = auto()
    EXPORT = auto()
    EXTENDS = auto()
    FINALLY = auto()
    FOR = auto()
    FUNCTION = auto()
    IF = auto()
    IMPORT = auto()
    IN = auto()
    INSTANCEOF = auto()
    NEW = auto()
    RETURN = auto()
    SUPER = auto()
    SWITCH = auto()
    THIS = auto()
    THROW = auto()
    TRY = auto()
    TYPEOF = auto()
    VAR = auto()
    VOID = auto()
    WHILE = auto()
    WITH = auto()
    YIELD = auto()
    LET = auto()
    STATIC = auto()
    ASYNC = auto()
    AWAIT = auto()
    OF = auto()
    FROM = auto()
    AS = auto()

    # Punctuators & Operators
    LPAREN = auto()       # (
    RPAREN = auto()       # )
    LBRACE = auto()       # {
    RBRACE = auto()       # }
    LBRACKET = auto()     # [
    RBRACKET = auto()     # ]
    DOT = auto()          # .
    SPREAD = auto()       # ...
    SEMICOLON = auto()    # ;
    COMMA = auto()        # ,
    COLON = auto()        # :
    QUESTION = auto()     # ?
    OPTIONAL_CHAIN = auto()  # ?.
    ARROW = auto()        # =>

    # Arithmetic / Bitwise / Logical / Comparison / Assignment
    PLUS = auto()         # +
    MINUS = auto()        # -
    STAR = auto()         # *
    SLASH = auto()        # /
    PERCENT = auto()      # %
    STAR_STAR = auto()    # **
    PLUS_PLUS = auto()    # ++
    MINUS_MINUS = auto()  # --

    ASSIGN = auto()           # =
    PLUS_ASSIGN = auto()      # +=
    MINUS_ASSIGN = auto()     # -=
    STAR_ASSIGN = auto()      # *=
    SLASH_ASSIGN = auto()     # /=
    PERCENT_ASSIGN = auto()   # %=
    STAR_STAR_ASSIGN = auto() # **=
    LSHIFT_ASSIGN = auto()    # <<=
    RSHIFT_ASSIGN = auto()    # >>=
    URSHIFT_ASSIGN = auto()   # >>>=
    BIT_AND_ASSIGN = auto()   # &=
    BIT_OR_ASSIGN = auto()    # |=
    BIT_XOR_ASSIGN = auto()   # ^=
    AND_ASSIGN = auto()       # &&=
    OR_ASSIGN = auto()        # ||=
    NULLISH_ASSIGN = auto()   # ??=

    EQ = auto()           # ==
    NEQ = auto()          # !=
    STRICT_EQ = auto()    # ===
    STRICT_NEQ = auto()   # !==
    LT = auto()           # <
    LTE = auto()          # <=
    GT = auto()           # >
    GTE = auto()          # >=

    AND = auto()          # &&
    OR = auto()           # ||
    NULLISH = auto()      # ??
    NOT = auto()          # !

    BIT_AND = auto()      # &
    BIT_OR = auto()       # |
    BIT_XOR = auto()      # ^
    BIT_NOT = auto()      # ~
    LSHIFT = auto()       # <<
    RSHIFT = auto()       # >>
    URSHIFT = auto()      # >>>


KEYWORDS: dict[str, TokenType] = {
    "break": TokenType.BREAK,
    "case": TokenType.CASE,
    "catch": TokenType.CATCH,
    "class": TokenType.CLASS,
    "const": TokenType.CONST,
    "continue": TokenType.CONTINUE,
    "debugger": TokenType.DEBUGGER,
    "default": TokenType.DEFAULT,
    "delete": TokenType.DELETE,
    "do": TokenType.DO,
    "else": TokenType.ELSE,
    "export": TokenType.EXPORT,
    "extends": TokenType.EXTENDS,
    "finally": TokenType.FINALLY,
    "for": TokenType.FOR,
    "function": TokenType.FUNCTION,
    "if": TokenType.IF,
    "import": TokenType.IMPORT,
    "in": TokenType.IN,
    "instanceof": TokenType.INSTANCEOF,
    "new": TokenType.NEW,
    "return": TokenType.RETURN,
    "super": TokenType.SUPER,
    "switch": TokenType.SWITCH,
    "this": TokenType.THIS,
    "throw": TokenType.THROW,
    "try": TokenType.TRY,
    "typeof": TokenType.TYPEOF,
    "var": TokenType.VAR,
    "void": TokenType.VOID,
    "while": TokenType.WHILE,
    "with": TokenType.WITH,
    "yield": TokenType.YIELD,
    "let": TokenType.LET,
    "static": TokenType.STATIC,
    "async": TokenType.ASYNC,
    "await": TokenType.AWAIT,
    "of": TokenType.OF,
    "from": TokenType.FROM,
    "as": TokenType.AS,
    "true": TokenType.TRUE,
    "false": TokenType.FALSE,
    "null": TokenType.NULL,
}


@dataclass
class Token:
    """A single lexical token."""

    type: TokenType
    value: Any
    raw: str
    location: SourceLocation
    preceded_by_newline: bool = False

    def __repr__(self) -> str:
        return f"Token({self.type.name}, {self.value!r}, {self.location})"
