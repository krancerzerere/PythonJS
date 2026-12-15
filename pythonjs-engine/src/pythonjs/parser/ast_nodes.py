"""Abstract Syntax Tree (AST) node definitions for PythonJS."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple, Union

from ..lexer.tokens import SourceLocation


@dataclass
class Node:
    """Base class for all AST nodes."""

    location: Optional[SourceLocation] = field(default=None, kw_only=True)


# --- Program ---


@dataclass
class Program(Node):
    body: List[Statement]
    source_type: str = "module"  # "script" or "module"


# --- Patterns & Identifiers ---


@dataclass
class Identifier(Node):
    name: str


@dataclass
class PrivateIdentifier(Node):
    name: str


@dataclass
class RestElement(Node):
    argument: Pattern


@dataclass
class AssignmentPattern(Node):
    left: Pattern
    right: Expression


@dataclass
class ArrayPattern(Node):
    elements: List[Optional[Pattern]]  # None for elisions like [a, , b]


@dataclass
class PropertyPattern(Node):
    key: Expression
    value: Pattern
    computed: bool = False
    shorthand: bool = False


@dataclass
class ObjectPattern(Node):
    properties: List[Union[PropertyPattern, RestElement]]


Pattern = Union[Identifier, ArrayPattern, ObjectPattern, AssignmentPattern, RestElement]


# --- Statements ---


@dataclass
class EmptyStatement(Node):
    pass


@dataclass
class BlockStatement(Node):
    body: List[Statement]


@dataclass
class ExpressionStatement(Node):
    expression: Expression


@dataclass
class VariableDeclarator(Node):
    id: Pattern
    init: Optional[Expression] = None


@dataclass
class VariableDeclaration(Node):
    kind: str  # "var", "let", "const"
    declarations: List[VariableDeclarator]


@dataclass
class IfStatement(Node):
    test: Expression
    consequent: Statement
    alternate: Optional[Statement] = None


@dataclass
class WhileStatement(Node):
    test: Expression
    body: Statement


@dataclass
class WithStatement(Node):
    object: Expression
    body: Statement


@dataclass
class DoWhileStatement(Node):
    body: Statement
    test: Expression


@dataclass
class ForStatement(Node):
    init: Optional[Union[VariableDeclaration, Expression]]
    test: Optional[Expression]
    update: Optional[Expression]
    body: Statement


@dataclass
class ForInStatement(Node):
    left: Union[VariableDeclaration, Pattern, Expression]
    right: Expression
    body: Statement


@dataclass
class ForOfStatement(Node):
    left: Union[VariableDeclaration, Pattern, Expression]
    right: Expression
    body: Statement
    is_await: bool = False


@dataclass
class BreakStatement(Node):
    label: Optional[Identifier] = None


@dataclass
class ContinueStatement(Node):
    label: Optional[Identifier] = None


@dataclass
class ReturnStatement(Node):
    argument: Optional[Expression] = None


@dataclass
class ThrowStatement(Node):
    argument: Expression


@dataclass
class CatchClause(Node):
    param: Optional[Pattern]
    body: BlockStatement


@dataclass
class TryStatement(Node):
    block: BlockStatement
    handler: Optional[CatchClause] = None
    finalizer: Optional[BlockStatement] = None


@dataclass
class SwitchCase(Node):
    test: Optional[Expression]  # None for default:
    consequent: List[Statement]


@dataclass
class SwitchStatement(Node):
    discriminant: Expression
    cases: List[SwitchCase]


@dataclass
class LabeledStatement(Node):
    label: Identifier
    body: Statement


@dataclass
class DebuggerStatement(Node):
    pass


@dataclass
class FunctionDeclaration(Node):
    id: Optional[Identifier]
    params: List[Pattern]
    body: BlockStatement
    is_async: bool = False
    is_generator: bool = False


@dataclass
class MethodDefinition(Node):
    key: Expression
    value: FunctionExpression
    kind: str = "method"  # "constructor", "method", "get", "set"
    computed: bool = False
    static: bool = False
    is_private: bool = False


@dataclass
class PropertyDefinition(Node):
    key: Expression
    value: Optional[Expression] = None
    computed: bool = False
    static: bool = False
    is_private: bool = False


@dataclass
class ClassBody(Node):
    body: List[Union[MethodDefinition, PropertyDefinition]]


@dataclass
class ClassDeclaration(Node):
    id: Optional[Identifier]
    super_class: Optional[Expression]
    body: ClassBody


# --- Module Statements ---


@dataclass
class ImportSpecifier(Node):
    imported: Identifier
    local: Identifier


@dataclass
class ImportDefaultSpecifier(Node):
    local: Identifier


@dataclass
class ImportNamespaceSpecifier(Node):
    local: Identifier


@dataclass
class ImportDeclaration(Node):
    specifiers: List[Union[ImportSpecifier, ImportDefaultSpecifier, ImportNamespaceSpecifier]]
    source: str


@dataclass
class ExportSpecifier(Node):
    local: Identifier
    exported: Identifier


@dataclass
class ExportNamedDeclaration(Node):
    declaration: Optional[Statement] = None
    specifiers: List[ExportSpecifier] = field(default_factory=list)
    source: Optional[str] = None


@dataclass
class ExportDefaultDeclaration(Node):
    declaration: Union[FunctionDeclaration, ClassDeclaration, Expression]


@dataclass
class ExportAllDeclaration(Node):
    source: str
    exported: Optional[Identifier] = None


# --- Expressions ---


@dataclass
class Literal(Node):
    value: Any
    raw: str
    kind: str  # "number", "bigint", "string", "boolean", "null", "regex"
    regex_pattern: Optional[str] = None
    regex_flags: Optional[str] = None


@dataclass
class TemplateLiteral(Node):
    quasis: List[str]
    expressions: List[Expression]


@dataclass
class TaggedTemplateExpression(Node):
    tag: Expression
    quasi: TemplateLiteral


@dataclass
class ThisExpression(Node):
    pass


@dataclass
class SuperExpression(Node):
    pass


@dataclass
class SpreadElement(Node):
    argument: Expression


@dataclass
class ArrayExpression(Node):
    elements: List[Optional[Union[Expression, SpreadElement]]]


@dataclass
class ObjectProperty(Node):
    key: Expression
    value: Expression
    kind: str = "init"  # "init", "get", "set"
    computed: bool = False
    shorthand: bool = False
    method: bool = False


@dataclass
class ObjectExpression(Node):
    properties: List[Union[ObjectProperty, SpreadElement]]


@dataclass
class FunctionExpression(Node):
    id: Optional[Identifier]
    params: List[Pattern]
    body: BlockStatement
    is_async: bool = False
    is_generator: bool = False


@dataclass
class ArrowFunctionExpression(Node):
    params: List[Pattern]
    body: Union[BlockStatement, Expression]
    is_async: bool = False
    expression: bool = False  # True if concise body (x => x + 1)


@dataclass
class ClassExpression(Node):
    id: Optional[Identifier]
    super_class: Optional[Expression]
    body: ClassBody


@dataclass
class UnaryExpression(Node):
    operator: str
    argument: Expression
    prefix: bool = True


@dataclass
class UpdateExpression(Node):
    operator: str  # "++" or "--"
    argument: Expression
    prefix: bool


@dataclass
class BinaryExpression(Node):
    operator: str
    left: Expression
    right: Expression


@dataclass
class LogicalExpression(Node):
    operator: str  # "&&", "||", "??"
    left: Expression
    right: Expression


@dataclass
class AssignmentExpression(Node):
    operator: str
    left: Union[Pattern, Expression]
    right: Expression


@dataclass
class ConditionalExpression(Node):
    test: Expression
    consequent: Expression
    alternate: Expression


@dataclass
class SequenceExpression(Node):
    expressions: List[Expression]


@dataclass
class MemberExpression(Node):
    object: Expression
    property: Expression
    computed: bool = False
    optional: bool = False


@dataclass
class CallExpression(Node):
    callee: Expression
    arguments: List[Union[Expression, SpreadElement]]
    optional: bool = False


@dataclass
class NewExpression(Node):
    callee: Expression
    arguments: List[Union[Expression, SpreadElement]]


@dataclass
class AwaitExpression(Node):
    argument: Expression


@dataclass
class YieldExpression(Node):
    argument: Optional[Expression] = None
    delegate: bool = False


@dataclass
class ImportExpression(Node):
    source: Expression


Statement = Union[
    EmptyStatement,
    BlockStatement,
    ExpressionStatement,
    VariableDeclaration,
    IfStatement,
    WhileStatement,
    DoWhileStatement,
    ForStatement,
    ForInStatement,
    ForOfStatement,
    BreakStatement,
    ContinueStatement,
    ReturnStatement,
    ThrowStatement,
    TryStatement,
    SwitchStatement,
    LabeledStatement,
    DebuggerStatement,
    FunctionDeclaration,
    ClassDeclaration,
    ImportDeclaration,
    ExportNamedDeclaration,
    ExportDefaultDeclaration,
    ExportAllDeclaration,
]

Expression = Union[
    Identifier,
    PrivateIdentifier,
    Literal,
    TemplateLiteral,
    TaggedTemplateExpression,
    ThisExpression,
    SuperExpression,
    ArrayExpression,
    ObjectExpression,
    FunctionExpression,
    ArrowFunctionExpression,
    ClassExpression,
    UnaryExpression,
    UpdateExpression,
    BinaryExpression,
    LogicalExpression,
    AssignmentExpression,
    ConditionalExpression,
    SequenceExpression,
    MemberExpression,
    CallExpression,
    NewExpression,
    AwaitExpression,
    YieldExpression,
    ImportExpression,
]
