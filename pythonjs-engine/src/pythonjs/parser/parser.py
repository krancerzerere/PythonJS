"""Recursive-descent JavaScript Parser for PythonJS."""

from __future__ import annotations

from typing import List, Optional, Tuple, Union

from ..lexer.tokens import SourceLocation, Token, TokenType
from .ast_nodes import (
    ArrayExpression,
    ArrayPattern,
    ArrowFunctionExpression,
    AssignmentExpression,
    AssignmentPattern,
    AwaitExpression,
    BinaryExpression,
    BlockStatement,
    BreakStatement,
    CallExpression,
    CatchClause,
    ClassBody,
    ClassDeclaration,
    ClassExpression,
    ConditionalExpression,
    ContinueStatement,
    DebuggerStatement,
    DoWhileStatement,
    EmptyStatement,
    ExportAllDeclaration,
    ExportDefaultDeclaration,
    ExportNamedDeclaration,
    ExportSpecifier,
    Expression,
    ExpressionStatement,
    ForInStatement,
    ForOfStatement,
    ForStatement,
    FunctionDeclaration,
    FunctionExpression,
    Identifier,
    PrivateIdentifier,
    IfStatement,
    ImportDeclaration,
    ImportDefaultSpecifier,
    ImportExpression,
    ImportNamespaceSpecifier,
    ImportSpecifier,
    LabeledStatement,
    Literal,
    LogicalExpression,
    MemberExpression,
    MethodDefinition,
    NewExpression,
    ObjectExpression,
    ObjectPattern,
    ObjectProperty,
    Pattern,
    Program,
    PropertyDefinition,
    PropertyPattern,
    RestElement,
    ReturnStatement,
    SequenceExpression,
    SpreadElement,
    Statement,
    SuperExpression,
    SwitchCase,
    SwitchStatement,
    TaggedTemplateExpression,
    TemplateLiteral,
    ThisExpression,
    ThrowStatement,
    TryStatement,
    UnaryExpression,
    UpdateExpression,
    VariableDeclaration,
    VariableDeclarator,
    WhileStatement,
    WithStatement,
    YieldExpression,
)


class ParseError(Exception):
    """Raised when the parser encounters a syntax error."""

    def __init__(self, message: str, location: SourceLocation) -> None:
        self.message = message
        self.location = location
        super().__init__(f"SyntaxError: {message} ({location})")


_CONTEXTUAL_IDENT_TOKENS = {
    TokenType.IDENTIFIER,
    TokenType.AS,
    TokenType.ASYNC,
    TokenType.AWAIT,
    TokenType.FROM,
    TokenType.LET,
    TokenType.OF,
    TokenType.STATIC,
    TokenType.YIELD,
}

_ASSIGNMENT_OPS = {
    TokenType.ASSIGN: "=",
    TokenType.PLUS_ASSIGN: "+=",
    TokenType.MINUS_ASSIGN: "-=",
    TokenType.STAR_ASSIGN: "*=",
    TokenType.SLASH_ASSIGN: "/=",
    TokenType.PERCENT_ASSIGN: "%=",
    TokenType.STAR_STAR_ASSIGN: "**=",
    TokenType.LSHIFT_ASSIGN: "<<=",
    TokenType.RSHIFT_ASSIGN: ">>=",
    TokenType.URSHIFT_ASSIGN: ">>>=",
    TokenType.BIT_AND_ASSIGN: "&=",
    TokenType.BIT_OR_ASSIGN: "|=",
    TokenType.BIT_XOR_ASSIGN: "^=",
    TokenType.AND_ASSIGN: "&&=",
    TokenType.OR_ASSIGN: "||=",
    TokenType.NULLISH_ASSIGN: "??=",
}


class Parser:
    """Parses a stream of Tokens into a PythonJS AST."""

    def __init__(self, tokens: List[Token], source_type: str = "module") -> None:
        self.tokens = tokens
        self.pos = 0
        self.source_type = source_type
        self._in_async = (source_type == "module")
        self._in_generator = False

    def _peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[idx]

    def _prev(self) -> Token:
        if self.pos == 0:
            return self.tokens[0]
        return self.tokens[self.pos - 1]

    def _advance(self) -> Token:
        tok = self._peek()
        if tok.type != TokenType.EOF:
            self.pos += 1
        return tok

    def _match(self, *types: TokenType) -> bool:
        if self._peek().type in types:
            self._advance()
            return True
        return False

    def _expect(self, tok_type: TokenType, message: Optional[str] = None) -> Token:
        tok = self._peek()
        if tok.type != tok_type:
            msg = message or f"Expected {tok_type.name}, got {tok.type.name} ({tok.raw!r})"
            raise ParseError(msg, tok.location)
        return self._advance()

    def _can_insert_semicolon(self) -> bool:
        tok = self._peek()
        return tok.type in (TokenType.SEMICOLON, TokenType.RBRACE, TokenType.EOF) or tok.preceded_by_newline

    def _consume_semicolon(self) -> None:
        if self._peek().type == TokenType.SEMICOLON:
            self._advance()
            return
        if self._peek().type in (TokenType.RBRACE, TokenType.EOF) or self._peek().preceded_by_newline:
            return
        tok = self._peek()
        raise ParseError(f"Unexpected token {tok.raw!r}, expected ';'", tok.location)

    def _is_ident_name(self, tok: Token) -> bool:
        # Used for property names after '.' or in object literals where keywords are allowed
        return tok.type == TokenType.IDENTIFIER or tok.raw.isalpha() or tok.raw.startswith(("_", "$"))

    def _is_binding_ident(self, tok: Token) -> bool:
        if tok.type == TokenType.IDENTIFIER:
            return True
        if tok.type in _CONTEXTUAL_IDENT_TOKENS:
            if tok.type == TokenType.AWAIT and self._in_async:
                return False
            if tok.type == TokenType.YIELD and self._in_generator:
                return False
            return True
        return False

    def _parse_binding_identifier(self) -> Identifier:
        tok = self._peek()
        if not self._is_binding_ident(tok):
            raise ParseError(f"Expected identifier, got {tok.raw!r}", tok.location)
        self._advance()
        name = str(tok.value) if tok.type == TokenType.IDENTIFIER else tok.raw
        return Identifier(name=name, location=tok.location)

    def _parse_property_key(self) -> Tuple[Expression, bool]:
        """Returns (key_expr, computed)."""
        if self._match(TokenType.LBRACKET):
            expr = self._parse_assignment()
            self._expect(TokenType.RBRACKET, "Expected ']' after computed property name")
            return expr, True
        tok = self._peek()
        if tok.type in (TokenType.STRING, TokenType.NUMBER):
            self._advance()
            kind = "string" if tok.type == TokenType.STRING else "number"
            return Literal(value=tok.value, raw=tok.raw, kind=kind, location=tok.location), False
        if self._is_ident_name(tok):
            self._advance()
            name = str(tok.value) if tok.type == TokenType.IDENTIFIER else tok.raw
            return Identifier(name=name, location=tok.location), False
        raise ParseError(f"Unexpected property key {tok.raw!r}", tok.location)

    # --- Top-level Program ---

    def parse(self) -> Program:
        start_loc = self._peek().location
        body: List[Statement] = []
        try:
            while self._peek().type != TokenType.EOF:
                body.append(self._parse_module_item())
        except RecursionError:
            raise ParseError("Maximum nesting depth exceeded", self._peek().location)
        return Program(body=body, source_type=self.source_type, location=start_loc)

    def _parse_module_item(self) -> Statement:
        tok = self._peek()
        if tok.type == TokenType.IMPORT and self._peek(1).type != TokenType.LPAREN:
            return self._parse_import_declaration()
        if tok.type == TokenType.EXPORT:
            return self._parse_export_declaration()
        return self._parse_statement()

    # --- Module Declarations ---

    def _parse_import_declaration(self) -> ImportDeclaration:
        loc = self._expect(TokenType.IMPORT).location
        specifiers: List[Union[ImportSpecifier, ImportDefaultSpecifier, ImportNamespaceSpecifier]] = []

        if self._peek().type == TokenType.STRING:
            src_tok = self._advance()
            self._consume_semicolon()
            return ImportDeclaration(specifiers=[], source=str(src_tok.value), location=loc)

        # Default import: import foo from 'mod'
        if self._is_binding_ident(self._peek()):
            ident = self._parse_binding_identifier()
            specifiers.append(ImportDefaultSpecifier(local=ident, location=ident.location))
            if self._match(TokenType.COMMA):
                pass
            else:
                self._expect(TokenType.FROM, "Expected 'from' in import declaration")
                src_tok = self._expect(TokenType.STRING, "Expected module specifier string")
                self._consume_semicolon()
                return ImportDeclaration(specifiers=specifiers, source=str(src_tok.value), location=loc)

        # Namespace import: import * as ns from 'mod'
        if self._match(TokenType.STAR):
            self._expect(TokenType.AS, "Expected 'as' after '*'")
            local = self._parse_binding_identifier()
            specifiers.append(ImportNamespaceSpecifier(local=local, location=local.location))
        elif self._match(TokenType.LBRACE):
            while self._peek().type != TokenType.RBRACE:
                imported_tok = self._peek()
                if not self._is_ident_name(imported_tok):
                    raise ParseError("Expected imported identifier", imported_tok.location)
                self._advance()
                imported = Identifier(name=imported_tok.raw, location=imported_tok.location)
                if self._match(TokenType.AS):
                    local = self._parse_binding_identifier()
                else:
                    local = Identifier(name=imported.name, location=imported.location)
                specifiers.append(ImportSpecifier(imported=imported, local=local, location=imported.location))
                if not self._match(TokenType.COMMA):
                    break
            self._expect(TokenType.RBRACE, "Expected '}' after import specifiers")

        self._expect(TokenType.FROM, "Expected 'from' in import declaration")
        src_tok = self._expect(TokenType.STRING, "Expected module specifier string")
        self._consume_semicolon()
        return ImportDeclaration(specifiers=specifiers, source=str(src_tok.value), location=loc)

    def _parse_export_declaration(self) -> Statement:
        loc = self._expect(TokenType.EXPORT).location
        if self._match(TokenType.DEFAULT):
            if self._peek().type == TokenType.FUNCTION or (
                self._peek().type == TokenType.ASYNC and self._peek(1).type == TokenType.FUNCTION
            ):
                decl = self._parse_function_declaration(require_id=False)
                return ExportDefaultDeclaration(declaration=decl, location=loc)
            if self._peek().type == TokenType.CLASS:
                decl_cls = self._parse_class_declaration(require_id=False)
                return ExportDefaultDeclaration(declaration=decl_cls, location=loc)
            expr = self._parse_assignment()
            self._consume_semicolon()
            return ExportDefaultDeclaration(declaration=expr, location=loc)

        if self._match(TokenType.STAR):
            exported: Optional[Identifier] = None
            if self._match(TokenType.AS):
                exported = self._parse_binding_identifier()
            self._expect(TokenType.FROM, "Expected 'from' in export * declaration")
            src_tok = self._expect(TokenType.STRING, "Expected module specifier string")
            self._consume_semicolon()
            return ExportAllDeclaration(source=str(src_tok.value), exported=exported, location=loc)

        if self._match(TokenType.LBRACE):
            specifiers: List[ExportSpecifier] = []
            while self._peek().type != TokenType.RBRACE:
                local_tok = self._peek()
                if not self._is_ident_name(local_tok):
                    raise ParseError("Expected identifier in export", local_tok.location)
                self._advance()
                local = Identifier(name=local_tok.raw, location=local_tok.location)
                if self._match(TokenType.AS):
                    exp_tok = self._peek()
                    if not self._is_ident_name(exp_tok):
                        raise ParseError("Expected export name", exp_tok.location)
                    self._advance()
                    exported_id = Identifier(name=exp_tok.raw, location=exp_tok.location)
                else:
                    exported_id = Identifier(name=local.name, location=local.location)
                specifiers.append(ExportSpecifier(local=local, exported=exported_id, location=local.location))
                if not self._match(TokenType.COMMA):
                    break
            self._expect(TokenType.RBRACE, "Expected '}' after export specifiers")
            source: Optional[str] = None
            if self._match(TokenType.FROM):
                source = str(self._expect(TokenType.STRING).value)
            self._consume_semicolon()
            return ExportNamedDeclaration(declaration=None, specifiers=specifiers, source=source, location=loc)

        # export var/let/const/function/class
        tok = self._peek()
        if tok.type in (TokenType.VAR, TokenType.LET, TokenType.CONST):
            decl = self._parse_variable_declaration()
            return ExportNamedDeclaration(declaration=decl, location=loc)
        if tok.type == TokenType.FUNCTION or (tok.type == TokenType.ASYNC and self._peek(1).type == TokenType.FUNCTION):
            decl_fn = self._parse_function_declaration(require_id=True)
            return ExportNamedDeclaration(declaration=decl_fn, location=loc)
        if tok.type == TokenType.CLASS:
            decl_c = self._parse_class_declaration(require_id=True)
            return ExportNamedDeclaration(declaration=decl_c, location=loc)
        raise ParseError(f"Unexpected token in export: {tok.raw!r}", tok.location)

    # --- Statements ---

    def _parse_statement(self) -> Statement:
        tok = self._peek()

        if tok.type == TokenType.SEMICOLON:
            self._advance()
            return EmptyStatement(location=tok.location)
        if tok.type == TokenType.LBRACE:
            return self._parse_block_statement()
        if tok.type == TokenType.VAR or tok.type == TokenType.CONST:
            return self._parse_variable_declaration()
        if tok.type == TokenType.LET and self._is_let_declaration_start():
            return self._parse_variable_declaration()
        if tok.type == TokenType.FUNCTION:
            return self._parse_function_declaration()
        if tok.type == TokenType.ASYNC and self._peek(1).type == TokenType.FUNCTION and not self._peek(1).preceded_by_newline:
            return self._parse_function_declaration()
        if tok.type == TokenType.CLASS:
            return self._parse_class_declaration()
        if tok.type == TokenType.IF:
            return self._parse_if_statement()
        if tok.type == TokenType.WHILE:
            return self._parse_while_statement()
        if tok.type == TokenType.WITH:
            return self._parse_with_statement()
        if tok.type == TokenType.DO:
            return self._parse_do_while_statement()
        if tok.type == TokenType.FOR:
            return self._parse_for_statement()
        if tok.type == TokenType.BREAK:
            return self._parse_break_statement()
        if tok.type == TokenType.CONTINUE:
            return self._parse_continue_statement()
        if tok.type == TokenType.RETURN:
            return self._parse_return_statement()
        if tok.type == TokenType.THROW:
            return self._parse_throw_statement()
        if tok.type == TokenType.TRY:
            return self._parse_try_statement()
        if tok.type == TokenType.SWITCH:
            return self._parse_switch_statement()
        if tok.type == TokenType.DEBUGGER:
            self._advance()
            self._consume_semicolon()
            return DebuggerStatement(location=tok.location)

        # Labeled statement: ident : stmt
        if self._is_binding_ident(tok) and self._peek(1).type == TokenType.COLON:
            label = self._parse_binding_identifier()
            self._advance()  # ':'
            body = self._parse_statement()
            return LabeledStatement(label=label, body=body, location=tok.location)

        expr = self._parse_expression()
        self._consume_semicolon()
        return ExpressionStatement(expression=expr, location=tok.location)

    def _is_let_declaration_start(self) -> bool:
        nxt = self._peek(1)
        if nxt.type in (TokenType.LBRACE, TokenType.LBRACKET):
            return True
        if self._is_binding_ident(nxt) and not nxt.preceded_by_newline:
            return True
        return False

    def _parse_block_statement(self) -> BlockStatement:
        loc = self._expect(TokenType.LBRACE).location
        body: List[Statement] = []
        while self._peek().type not in (TokenType.RBRACE, TokenType.EOF):
            body.append(self._parse_statement())
        self._expect(TokenType.RBRACE, "Expected '}'")
        return BlockStatement(body=body, location=loc)

    def _parse_variable_declaration(self, consume_semi: bool = True) -> VariableDeclaration:
        kind_tok = self._advance()
        kind = kind_tok.raw
        declarations: List[VariableDeclarator] = []
        while True:
            pat = self._parse_binding_pattern()
            init: Optional[Expression] = None
            if self._match(TokenType.ASSIGN):
                init = self._parse_assignment()
            declarations.append(VariableDeclarator(id=pat, init=init, location=pat.location))
            if not self._match(TokenType.COMMA):
                break
        if consume_semi:
            self._consume_semicolon()
        return VariableDeclaration(kind=kind, declarations=declarations, location=kind_tok.location)

    def _parse_binding_pattern(self) -> Pattern:
        tok = self._peek()
        if tok.type == TokenType.LBRACKET:
            return self._parse_array_pattern()
        if tok.type == TokenType.LBRACE:
            return self._parse_object_pattern()
        return self._parse_binding_identifier()

    def _parse_binding_pattern_with_default(self) -> Pattern:
        pat = self._parse_binding_pattern()
        if self._match(TokenType.ASSIGN):
            right = self._parse_assignment()
            return AssignmentPattern(left=pat, right=right, location=pat.location)
        return pat

    def _parse_array_pattern(self) -> ArrayPattern:
        loc = self._expect(TokenType.LBRACKET).location
        elements: List[Optional[Pattern]] = []
        while self._peek().type != TokenType.RBRACKET:
            if self._match(TokenType.COMMA):
                elements.append(None)
                continue
            if self._match(TokenType.SPREAD):
                arg = self._parse_binding_pattern()
                elements.append(RestElement(argument=arg, location=arg.location))
                if self._peek().type == TokenType.COMMA:
                    self._advance()
                break
            elements.append(self._parse_binding_pattern_with_default())
            if not self._match(TokenType.COMMA):
                break
        self._expect(TokenType.RBRACKET, "Expected ']' in array destructuring pattern")
        return ArrayPattern(elements=elements, location=loc)

    def _parse_object_pattern(self) -> ObjectPattern:
        loc = self._expect(TokenType.LBRACE).location
        properties: List[Union[PropertyPattern, RestElement]] = []
        while self._peek().type != TokenType.RBRACE:
            if self._match(TokenType.SPREAD):
                arg = self._parse_binding_identifier()
                properties.append(RestElement(argument=arg, location=arg.location))
                if self._peek().type == TokenType.COMMA:
                    self._advance()
                break
            key, computed = self._parse_property_key()
            if self._match(TokenType.COLON):
                val = self._parse_binding_pattern_with_default()
                properties.append(
                    PropertyPattern(key=key, value=val, computed=computed, shorthand=False, location=key.location)
                )
            else:
                if computed or not isinstance(key, Identifier):
                    raise ParseError("Expected ':' after computed or non-identifier property key", key.location)
                val: Pattern = Identifier(name=key.name, location=key.location)
                if self._match(TokenType.ASSIGN):
                    default_expr = self._parse_assignment()
                    val = AssignmentPattern(left=val, right=default_expr, location=key.location)
                properties.append(
                    PropertyPattern(key=key, value=val, computed=False, shorthand=True, location=key.location)
                )
            if not self._match(TokenType.COMMA):
                break
        self._expect(TokenType.RBRACE, "Expected '}' in object destructuring pattern")
        return ObjectPattern(properties=properties, location=loc)

    def _parse_function_params(self) -> List[Pattern]:
        self._expect(TokenType.LPAREN, "Expected '(' before parameter list")
        params: List[Pattern] = []
        while self._peek().type != TokenType.RPAREN:
            if self._match(TokenType.SPREAD):
                arg = self._parse_binding_pattern()
                params.append(RestElement(argument=arg, location=arg.location))
                self._match(TokenType.COMMA)
                break
            params.append(self._parse_binding_pattern_with_default())
            if not self._match(TokenType.COMMA):
                break
        self._expect(TokenType.RPAREN, "Expected ')' after parameter list")
        return params

    def _parse_function_declaration(self, require_id: bool = True) -> FunctionDeclaration:
        start_loc = self._peek().location
        is_async = self._match(TokenType.ASYNC)
        self._expect(TokenType.FUNCTION)
        is_generator = self._match(TokenType.STAR)

        func_id: Optional[Identifier] = None
        if self._peek().type != TokenType.LPAREN:
            func_id = self._parse_binding_identifier()
        elif require_id:
            raise ParseError("Function declaration requires a name", self._peek().location)

        prev_async, prev_gen = self._in_async, self._in_generator
        self._in_async, self._in_generator = is_async, is_generator
        try:
            params = self._parse_function_params()
            body = self._parse_block_statement()
        finally:
            self._in_async, self._in_generator = prev_async, prev_gen

        return FunctionDeclaration(
            id=func_id,
            params=params,
            body=body,
            is_async=is_async,
            is_generator=is_generator,
            location=start_loc,
        )

    def _parse_class_declaration(self, require_id: bool = True) -> ClassDeclaration:
        loc = self._expect(TokenType.CLASS).location
        cls_id: Optional[Identifier] = None
        if self._peek().type not in (TokenType.EXTENDS, TokenType.LBRACE):
            cls_id = self._parse_binding_identifier()
        elif require_id:
            raise ParseError("Class declaration requires a name", self._peek().location)

        super_class: Optional[Expression] = None
        if self._match(TokenType.EXTENDS):
            super_class = self._parse_left_hand_side(allow_call=True)

        body = self._parse_class_body()
        return ClassDeclaration(id=cls_id, super_class=super_class, body=body, location=loc)

    def _parse_class_body(self) -> ClassBody:
        loc = self._expect(TokenType.LBRACE).location
        members: List[Union[MethodDefinition, PropertyDefinition]] = []
        while self._peek().type not in (TokenType.RBRACE, TokenType.EOF):
            if self._match(TokenType.SEMICOLON):
                continue
            m_loc = self._peek().location
            is_static = False
            if self._peek().type == TokenType.STATIC and self._peek(1).type not in (
                TokenType.LPAREN,
                TokenType.ASSIGN,
                TokenType.SEMICOLON,
            ):
                self._advance()
                is_static = True

            is_async = False
            if self._peek().type == TokenType.ASYNC and self._peek(1).type not in (
                TokenType.LPAREN,
                TokenType.ASSIGN,
                TokenType.SEMICOLON,
            ):
                self._advance()
                is_async = True

            is_generator = self._match(TokenType.STAR)

            kind = "method"
            if (
                not is_async
                and not is_generator
                and self._peek().raw in ("get", "set")
                and self._peek(1).type not in (TokenType.LPAREN, TokenType.ASSIGN, TokenType.SEMICOLON)
            ):
                kind = self._advance().raw

            is_private = False
            if self._peek().type == TokenType.PRIVATE_IDENT:
                ptok = self._advance()
                key = PrivateIdentifier(name=str(ptok.value), location=ptok.location)
                computed = False
                is_private = True
            else:
                key, computed = self._parse_property_key()

            # Class field: foo = 1; or foo;
            if kind == "method" and not is_async and not is_generator and self._peek().type != TokenType.LPAREN:
                val: Optional[Expression] = None
                if self._match(TokenType.ASSIGN):
                    val = self._parse_assignment()
                self._consume_semicolon()
                members.append(
                    PropertyDefinition(
                        key=key,
                        value=val,
                        computed=computed,
                        static=is_static,
                        location=m_loc,
                    )
                )
                continue

            if not computed and isinstance(key, Identifier) and key.name == "constructor" and not is_static:
                kind = "constructor"

            prev_async, prev_gen = self._in_async, self._in_generator
            self._in_async, self._in_generator = is_async, is_generator
            try:
                params = self._parse_function_params()
                body = self._parse_block_statement()
            finally:
                self._in_async, self._in_generator = prev_async, prev_gen

            fn_expr = FunctionExpression(
                id=None,
                params=params,
                body=body,
                is_async=is_async,
                is_generator=is_generator,
                location=m_loc,
            )
            members.append(
                MethodDefinition(
                    key=key,
                    is_private=is_private,
                    value=fn_expr,
                    kind=kind,
                    computed=computed,
                    static=is_static,
                    location=m_loc,
                )
            )
        self._expect(TokenType.RBRACE, "Expected '}' after class body")
        return ClassBody(body=members, location=loc)

    def _parse_if_statement(self) -> IfStatement:
        loc = self._expect(TokenType.IF).location
        self._expect(TokenType.LPAREN, "Expected '(' after 'if'")
        test = self._parse_expression()
        self._expect(TokenType.RPAREN, "Expected ')' after if condition")
        consequent = self._parse_statement()
        alternate = self._parse_statement() if self._match(TokenType.ELSE) else None
        return IfStatement(test=test, consequent=consequent, alternate=alternate, location=loc)

    def _parse_while_statement(self) -> WhileStatement:
        loc = self._expect(TokenType.WHILE).location
        self._expect(TokenType.LPAREN, "Expected '(' after 'while'")
        test = self._parse_expression()
        self._expect(TokenType.RPAREN, "Expected ')' after while condition")
        body = self._parse_statement()
        return WhileStatement(test=test, body=body, location=loc)

    def _parse_with_statement(self) -> WithStatement:
        loc = self._expect(TokenType.WITH).location
        self._expect(TokenType.LPAREN, "Expected '(' after 'with'")
        obj = self._parse_expression()
        self._expect(TokenType.RPAREN, "Expected ')' after with expression")
        body = self._parse_statement()
        return WithStatement(object=obj, body=body, location=loc)

    def _parse_do_while_statement(self) -> DoWhileStatement:
        loc = self._expect(TokenType.DO).location
        body = self._parse_statement()
        self._expect(TokenType.WHILE, "Expected 'while' after do body")
        self._expect(TokenType.LPAREN)
        test = self._parse_expression()
        self._expect(TokenType.RPAREN)
        if self._peek().type == TokenType.SEMICOLON:
            self._advance()
        return DoWhileStatement(body=body, test=test, location=loc)

    def _parse_for_statement(self) -> Statement:
        loc = self._expect(TokenType.FOR).location
        is_await = self._match(TokenType.AWAIT)
        self._expect(TokenType.LPAREN, "Expected '(' after 'for'")

        init: Optional[Union[VariableDeclaration, Expression]] = None
        if self._peek().type != TokenType.SEMICOLON:
            if self._peek().type in (TokenType.VAR, TokenType.CONST) or (
                self._peek().type == TokenType.LET and self._is_let_declaration_start()
            ):
                init = self._parse_variable_declaration(consume_semi=False)
                if self._match(TokenType.IN):
                    right = self._parse_expression()
                    self._expect(TokenType.RPAREN)
                    body = self._parse_statement()
                    return ForInStatement(left=init, right=right, body=body, location=loc)
                if self._match(TokenType.OF):
                    right = self._parse_expression()
                    self._expect(TokenType.RPAREN)
                    body = self._parse_statement()
                    return ForOfStatement(left=init, right=right, body=body, is_await=is_await, location=loc)
            else:
                init = self._parse_expression(allow_in=False)
                if self._match(TokenType.IN):
                    left_pat = self._to_assignable(init)
                    right = self._parse_expression()
                    self._expect(TokenType.RPAREN)
                    body = self._parse_statement()
                    return ForInStatement(left=left_pat, right=right, body=body, location=loc)
                if self._match(TokenType.OF):
                    left_pat = self._to_assignable(init)
                    right = self._parse_expression()
                    self._expect(TokenType.RPAREN)
                    body = self._parse_statement()
                    return ForOfStatement(left=left_pat, right=right, body=body, is_await=is_await, location=loc)

        self._expect(TokenType.SEMICOLON, "Expected ';' in for loop")
        test: Optional[Expression] = None
        if self._peek().type != TokenType.SEMICOLON:
            test = self._parse_expression()
        self._expect(TokenType.SEMICOLON, "Expected ';' in for loop")
        update: Optional[Expression] = None
        if self._peek().type != TokenType.RPAREN:
            update = self._parse_expression()
        self._expect(TokenType.RPAREN, "Expected ')' after for clauses")
        body = self._parse_statement()
        return ForStatement(init=init, test=test, update=update, body=body, location=loc)

    def _parse_break_statement(self) -> BreakStatement:
        loc = self._expect(TokenType.BREAK).location
        label: Optional[Identifier] = None
        if not self._can_insert_semicolon() and self._is_binding_ident(self._peek()):
            label = self._parse_binding_identifier()
        self._consume_semicolon()
        return BreakStatement(label=label, location=loc)

    def _parse_continue_statement(self) -> ContinueStatement:
        loc = self._expect(TokenType.CONTINUE).location
        label: Optional[Identifier] = None
        if not self._can_insert_semicolon() and self._is_binding_ident(self._peek()):
            label = self._parse_binding_identifier()
        self._consume_semicolon()
        return ContinueStatement(label=label, location=loc)

    def _parse_return_statement(self) -> ReturnStatement:
        loc = self._expect(TokenType.RETURN).location
        arg: Optional[Expression] = None
        if not self._can_insert_semicolon():
            arg = self._parse_expression()
        self._consume_semicolon()
        return ReturnStatement(argument=arg, location=loc)

    def _parse_throw_statement(self) -> ThrowStatement:
        loc = self._expect(TokenType.THROW).location
        if self._peek().preceded_by_newline:
            raise ParseError("Illegal newline after 'throw'", self._peek().location)
        arg = self._parse_expression()
        self._consume_semicolon()
        return ThrowStatement(argument=arg, location=loc)

    def _parse_try_statement(self) -> TryStatement:
        loc = self._expect(TokenType.TRY).location
        block = self._parse_block_statement()
        handler: Optional[CatchClause] = None
        if self._match(TokenType.CATCH):
            c_loc = self._prev().location
            param: Optional[Pattern] = None
            if self._match(TokenType.LPAREN):
                param = self._parse_binding_pattern()
                self._expect(TokenType.RPAREN, "Expected ')' after catch parameter")
            c_body = self._parse_block_statement()
            handler = CatchClause(param=param, body=c_body, location=c_loc)
        finalizer: Optional[BlockStatement] = None
        if self._match(TokenType.FINALLY):
            finalizer = self._parse_block_statement()
        if handler is None and finalizer is None:
            raise ParseError("Missing catch or finally after try", loc)
        return TryStatement(block=block, handler=handler, finalizer=finalizer, location=loc)

    def _parse_switch_statement(self) -> SwitchStatement:
        loc = self._expect(TokenType.SWITCH).location
        self._expect(TokenType.LPAREN)
        discriminant = self._parse_expression()
        self._expect(TokenType.RPAREN)
        self._expect(TokenType.LBRACE)
        cases: List[SwitchCase] = []
        while self._peek().type not in (TokenType.RBRACE, TokenType.EOF):
            c_loc = self._peek().location
            if self._match(TokenType.CASE):
                test: Optional[Expression] = self._parse_expression()
                self._expect(TokenType.COLON)
            elif self._match(TokenType.DEFAULT):
                test = None
                self._expect(TokenType.COLON)
            else:
                raise ParseError("Expected 'case' or 'default' in switch", self._peek().location)
            consequent: List[Statement] = []
            while self._peek().type not in (TokenType.CASE, TokenType.DEFAULT, TokenType.RBRACE, TokenType.EOF):
                consequent.append(self._parse_statement())
            cases.append(SwitchCase(test=test, consequent=consequent, location=c_loc))
        self._expect(TokenType.RBRACE)
        return SwitchStatement(discriminant=discriminant, cases=cases, location=loc)

    # --- Expressions ---

    def _parse_expression(self, allow_in: bool = True) -> Expression:
        expr = self._parse_assignment(allow_in=allow_in)
        if self._peek().type == TokenType.COMMA:
            exprs = [expr]
            while self._match(TokenType.COMMA):
                exprs.append(self._parse_assignment(allow_in=allow_in))
            return SequenceExpression(expressions=exprs, location=expr.location)
        return expr

    def _parse_assignment(self, allow_in: bool = True) -> Expression:
        # Check for YieldExpression
        if self._peek().type == TokenType.YIELD and self._in_generator:
            loc = self._advance().location
            delegate = self._match(TokenType.STAR)
            arg: Optional[Expression] = None
            if not self._can_insert_semicolon() and self._peek().type not in (
                TokenType.COMMA,
                TokenType.RPAREN,
                TokenType.RBRACKET,
                TokenType.COLON,
            ):
                arg = self._parse_assignment(allow_in=allow_in)
            return YieldExpression(argument=arg, delegate=delegate, location=loc)

        # Check for ArrowFunctionExpression
        arrow = self._try_parse_arrow_function()
        if arrow is not None:
            return arrow

        expr = self._parse_conditional(allow_in=allow_in)
        tok = self._peek()
        if tok.type in _ASSIGNMENT_OPS:
            op = _ASSIGNMENT_OPS[tok.type]
            self._advance()
            left = self._to_assignable(expr) if op == "=" else expr
            right = self._parse_assignment(allow_in=allow_in)
            return AssignmentExpression(operator=op, left=left, right=right, location=expr.location)
        return expr

    def _try_parse_arrow_function(self) -> Optional[ArrowFunctionExpression]:
        saved_pos = self.pos
        start_loc = self._peek().location
        is_async = False
        if self._peek().type == TokenType.ASYNC and not self._peek(1).preceded_by_newline:
            if self._peek(1).type == TokenType.LPAREN or self._is_binding_ident(self._peek(1)):
                is_async = True
                self._advance()

        # Single identifier: x => ...
        if self._is_binding_ident(self._peek()) and self._peek(1).type == TokenType.ARROW and not self._peek(1).preceded_by_newline:
            param = self._parse_binding_identifier()
            self._advance()  # =>
            return self._parse_arrow_body([param], is_async, start_loc)

        # Parenthesized params: (...) => ...
        if self._peek().type == TokenType.LPAREN:
            try:
                params = self._parse_function_params()
            except ParseError:
                self.pos = saved_pos
                return None
            if self._peek().type == TokenType.ARROW and not self._peek().preceded_by_newline:
                self._advance()  # =>
                return self._parse_arrow_body(params, is_async, start_loc)

        self.pos = saved_pos
        return None

    def _parse_arrow_body(
        self, params: List[Pattern], is_async: bool, loc: SourceLocation
    ) -> ArrowFunctionExpression:
        prev_async, prev_gen = self._in_async, self._in_generator
        self._in_async, self._in_generator = is_async, False
        try:
            if self._peek().type == TokenType.LBRACE:
                body: Union[BlockStatement, Expression] = self._parse_block_statement()
                is_expr = False
            else:
                body = self._parse_assignment()
                is_expr = True
        finally:
            self._in_async, self._in_generator = prev_async, prev_gen
        return ArrowFunctionExpression(
            params=params,
            body=body,
            is_async=is_async,
            expression=is_expr,
            location=loc,
        )

    def _to_assignable(self, expr: Expression) -> Union[Pattern, Expression]:
        if isinstance(expr, (Identifier, MemberExpression, ArrayPattern, ObjectPattern)):
            return expr
        if isinstance(expr, ArrayExpression):
            elems: List[Optional[Pattern]] = []
            for el in expr.elements:
                if el is None:
                    elems.append(None)
                elif isinstance(el, SpreadElement):
                    elems.append(RestElement(argument=self._to_assignable(el.argument), location=el.location))  # type: ignore[arg-type]
                elif isinstance(el, AssignmentExpression) and el.operator == "=":
                    elems.append(AssignmentPattern(left=self._to_assignable(el.left), right=el.right, location=el.location))  # type: ignore[arg-type]
                else:
                    elems.append(self._to_assignable(el))  # type: ignore[arg-type]
            return ArrayPattern(elements=elems, location=expr.location)
        if isinstance(expr, ObjectExpression):
            props: List[Union[PropertyPattern, RestElement]] = []
            for p in expr.properties:
                if isinstance(p, SpreadElement):
                    props.append(RestElement(argument=self._to_assignable(p.argument), location=p.location))  # type: ignore[arg-type]
                elif isinstance(p, ObjectProperty):
                    val = self._to_assignable(p.value)
                    props.append(
                        PropertyPattern(
                            key=p.key,
                            value=val,  # type: ignore[arg-type]
                            computed=p.computed,
                            shorthand=p.shorthand,
                            location=p.location,
                        )
                    )
            return ObjectPattern(properties=props, location=expr.location)
        if isinstance(expr, AssignmentExpression) and expr.operator == "=":
            return AssignmentPattern(left=self._to_assignable(expr.left), right=expr.right, location=expr.location)  # type: ignore[arg-type]
        return expr

    def _parse_conditional(self, allow_in: bool = True) -> Expression:
        test = self._parse_nullish_or_logical(allow_in=allow_in)
        if self._match(TokenType.QUESTION):
            consequent = self._parse_assignment(allow_in=True)
            self._expect(TokenType.COLON, "Expected ':' in conditional expression")
            alternate = self._parse_assignment(allow_in=allow_in)
            return ConditionalExpression(test=test, consequent=consequent, alternate=alternate, location=test.location)
        return test

    def _parse_nullish_or_logical(self, allow_in: bool = True) -> Expression:
        expr = self._parse_logical_and(allow_in=allow_in)
        while self._peek().type in (TokenType.OR, TokenType.NULLISH):
            op = self._advance().raw
            right = self._parse_logical_and(allow_in=allow_in)
            expr = LogicalExpression(operator=op, left=expr, right=right, location=expr.location)
        return expr

    def _parse_logical_and(self, allow_in: bool = True) -> Expression:
        expr = self._parse_bit_or(allow_in=allow_in)
        while self._match(TokenType.AND):
            right = self._parse_bit_or(allow_in=allow_in)
            expr = LogicalExpression(operator="&&", left=expr, right=right, location=expr.location)
        return expr

    def _parse_bit_or(self, allow_in: bool = True) -> Expression:
        expr = self._parse_bit_xor(allow_in=allow_in)
        while self._match(TokenType.BIT_OR):
            right = self._parse_bit_xor(allow_in=allow_in)
            expr = BinaryExpression(operator="|", left=expr, right=right, location=expr.location)
        return expr

    def _parse_bit_xor(self, allow_in: bool = True) -> Expression:
        expr = self._parse_bit_and(allow_in=allow_in)
        while self._match(TokenType.BIT_XOR):
            right = self._parse_bit_and(allow_in=allow_in)
            expr = BinaryExpression(operator="^", left=expr, right=right, location=expr.location)
        return expr

    def _parse_bit_and(self, allow_in: bool = True) -> Expression:
        expr = self._parse_equality(allow_in=allow_in)
        while self._match(TokenType.BIT_AND):
            right = self._parse_equality(allow_in=allow_in)
            expr = BinaryExpression(operator="&", left=expr, right=right, location=expr.location)
        return expr

    def _parse_equality(self, allow_in: bool = True) -> Expression:
        expr = self._parse_relational(allow_in=allow_in)
        while self._peek().type in (TokenType.EQ, TokenType.NEQ, TokenType.STRICT_EQ, TokenType.STRICT_NEQ):
            op = self._advance().raw
            right = self._parse_relational(allow_in=allow_in)
            expr = BinaryExpression(operator=op, left=expr, right=right, location=expr.location)
        return expr

    def _parse_relational(self, allow_in: bool = True) -> Expression:
        if allow_in and self._peek().type == TokenType.PRIVATE_IDENT and self._peek(1).type == TokenType.IN:
            ptok = self._advance()
            self._advance()  # consume 'in'
            right = self._parse_shift()
            return BinaryExpression(
                operator="in",
                left=PrivateIdentifier(name=str(ptok.value), location=ptok.location),
                right=right,
                location=ptok.location,
            )
        expr = self._parse_shift()
        while True:
            tok = self._peek()
            if tok.type in (TokenType.LT, TokenType.LTE, TokenType.GT, TokenType.GTE, TokenType.INSTANCEOF):
                op = self._advance().raw
                right = self._parse_shift()
                expr = BinaryExpression(operator=op, left=expr, right=right, location=expr.location)
            elif allow_in and tok.type == TokenType.IN:
                self._advance()
                right = self._parse_shift()
                expr = BinaryExpression(operator="in", left=expr, right=right, location=expr.location)
            else:
                break
        return expr

    def _parse_shift(self) -> Expression:
        expr = self._parse_additive()
        while self._peek().type in (TokenType.LSHIFT, TokenType.RSHIFT, TokenType.URSHIFT):
            op = self._advance().raw
            right = self._parse_additive()
            expr = BinaryExpression(operator=op, left=expr, right=right, location=expr.location)
        return expr

    def _parse_additive(self) -> Expression:
        expr = self._parse_multiplicative()
        while self._peek().type in (TokenType.PLUS, TokenType.MINUS):
            op = self._advance().raw
            right = self._parse_multiplicative()
            expr = BinaryExpression(operator=op, left=expr, right=right, location=expr.location)
        return expr

    def _parse_multiplicative(self) -> Expression:
        expr = self._parse_exponentiation()
        while self._peek().type in (TokenType.STAR, TokenType.SLASH, TokenType.PERCENT):
            op = self._advance().raw
            right = self._parse_exponentiation()
            expr = BinaryExpression(operator=op, left=expr, right=right, location=expr.location)
        return expr

    def _parse_exponentiation(self) -> Expression:
        expr = self._parse_unary()
        if self._match(TokenType.STAR_STAR):
            right = self._parse_exponentiation()
            return BinaryExpression(operator="**", left=expr, right=right, location=expr.location)
        return expr

    def _parse_unary(self) -> Expression:
        tok = self._peek()
        if tok.type in (TokenType.PLUS, TokenType.MINUS, TokenType.NOT, TokenType.BIT_NOT, TokenType.TYPEOF, TokenType.VOID, TokenType.DELETE):
            self._advance()
            arg = self._parse_unary()
            return UnaryExpression(operator=tok.raw, argument=arg, prefix=True, location=tok.location)
        if tok.type in (TokenType.PLUS_PLUS, TokenType.MINUS_MINUS):
            self._advance()
            arg = self._parse_unary()
            return UpdateExpression(operator=tok.raw, argument=arg, prefix=True, location=tok.location)
        if tok.type == TokenType.AWAIT and self._in_async:
            self._advance()
            arg = self._parse_unary()
            return AwaitExpression(argument=arg, location=tok.location)
        return self._parse_postfix()

    def _parse_postfix(self) -> Expression:
        expr = self._parse_left_hand_side(allow_call=True)
        tok = self._peek()
        if tok.type in (TokenType.PLUS_PLUS, TokenType.MINUS_MINUS) and not tok.preceded_by_newline:
            self._advance()
            return UpdateExpression(operator=tok.raw, argument=expr, prefix=False, location=expr.location)
        return expr

    def _parse_left_hand_side(self, allow_call: bool = True) -> Expression:
        tok = self._peek()
        if tok.type == TokenType.NEW:
            self._advance()
            callee = self._parse_left_hand_side(allow_call=False)
            args: List[Union[Expression, SpreadElement]] = []
            if self._peek().type == TokenType.LPAREN:
                args = self._parse_arguments()
            expr: Expression = NewExpression(callee=callee, arguments=args, location=tok.location)
        else:
            expr = self._parse_primary()

        while True:
            nxt = self._peek()
            if nxt.type == TokenType.DOT:
                self._advance()
                prop_tok = self._peek()
                if prop_tok.type == TokenType.PRIVATE_IDENT:
                    self._advance()
                    prop_node: Expression = PrivateIdentifier(name=str(prop_tok.value), location=prop_tok.location)
                elif self._is_ident_name(prop_tok):
                    self._advance()
                    prop_node = Identifier(name=str(prop_tok.value) if prop_tok.type == TokenType.IDENTIFIER else prop_tok.raw, location=prop_tok.location)
                else:
                    raise ParseError(f"Expected property name after '.', got {prop_tok.raw!r}", prop_tok.location)
                expr = MemberExpression(
                    object=expr,
                    property=prop_node,
                    computed=False,
                    optional=False,
                    location=expr.location,
                )
            elif nxt.type == TokenType.OPTIONAL_CHAIN:
                self._advance()
                if self._peek().type == TokenType.LBRACKET:
                    self._advance()
                    prop = self._parse_expression()
                    self._expect(TokenType.RBRACKET)
                    expr = MemberExpression(object=expr, property=prop, computed=True, optional=True, location=expr.location)
                elif self._peek().type == TokenType.LPAREN and allow_call:
                    args = self._parse_arguments()
                    expr = CallExpression(callee=expr, arguments=args, optional=True, location=expr.location)
                else:
                    prop_tok = self._peek()
                    if not self._is_ident_name(prop_tok):
                        raise ParseError("Expected property name after '?.'", prop_tok.location)
                    self._advance()
                    expr = MemberExpression(
                        object=expr,
                        property=Identifier(name=prop_tok.raw, location=prop_tok.location),
                        computed=False,
                        optional=True,
                        location=expr.location,
                    )
            elif nxt.type == TokenType.LBRACKET:
                self._advance()
                prop = self._parse_expression()
                self._expect(TokenType.RBRACKET, "Expected ']'")
                expr = MemberExpression(object=expr, property=prop, computed=True, optional=False, location=expr.location)
            elif nxt.type == TokenType.LPAREN and allow_call:
                args = self._parse_arguments()
                expr = CallExpression(callee=expr, arguments=args, optional=False, location=expr.location)
            elif nxt.type in (TokenType.NO_SUB_TEMPLATE, TokenType.TEMPLATE_HEAD):
                quasi = self._parse_template_literal()
                expr = TaggedTemplateExpression(tag=expr, quasi=quasi, location=expr.location)
            else:
                break
        return expr

    def _parse_arguments(self) -> List[Union[Expression, SpreadElement]]:
        self._expect(TokenType.LPAREN)
        args: List[Union[Expression, SpreadElement]] = []
        while self._peek().type != TokenType.RPAREN:
            if self._match(TokenType.SPREAD):
                s_loc = self._prev().location
                args.append(SpreadElement(argument=self._parse_assignment(), location=s_loc))
            else:
                args.append(self._parse_assignment())
            if not self._match(TokenType.COMMA):
                break
        self._expect(TokenType.RPAREN, "Expected ')' after arguments")
        return args

    def _parse_primary(self) -> Expression:
        tok = self._peek()

        if tok.type == TokenType.THIS:
            self._advance()
            return ThisExpression(location=tok.location)
        if tok.type == TokenType.SUPER:
            self._advance()
            return SuperExpression(location=tok.location)
        if tok.type == TokenType.IMPORT and self._peek(1).type == TokenType.LPAREN:
            self._advance()
            self._expect(TokenType.LPAREN)
            src = self._parse_assignment()
            self._expect(TokenType.RPAREN)
            return ImportExpression(source=src, location=tok.location)

        if tok.type == TokenType.NUMBER:
            self._advance()
            return Literal(value=tok.value, raw=tok.raw, kind="number", location=tok.location)
        if tok.type == TokenType.BIGINT:
            self._advance()
            return Literal(value=tok.value, raw=tok.raw, kind="bigint", location=tok.location)
        if tok.type == TokenType.STRING:
            self._advance()
            return Literal(value=tok.value, raw=tok.raw, kind="string", location=tok.location)
        if tok.type in (TokenType.TRUE, TokenType.FALSE):
            self._advance()
            return Literal(value=tok.value, raw=tok.raw, kind="boolean", location=tok.location)
        if tok.type == TokenType.NULL:
            self._advance()
            return Literal(value=None, raw=tok.raw, kind="null", location=tok.location)
        if tok.type == TokenType.REGEX:
            self._advance()
            pat, flags = tok.value
            return Literal(value=tok.value, raw=tok.raw, kind="regex", regex_pattern=pat, regex_flags=flags, location=tok.location)

        if tok.type in (TokenType.NO_SUB_TEMPLATE, TokenType.TEMPLATE_HEAD):
            return self._parse_template_literal()

        if tok.type == TokenType.LBRACKET:
            return self._parse_array_literal()
        if tok.type == TokenType.LBRACE:
            return self._parse_object_literal()

        if tok.type == TokenType.FUNCTION or (
            tok.type == TokenType.ASYNC and self._peek(1).type == TokenType.FUNCTION and not self._peek(1).preceded_by_newline
        ):
            return self._parse_function_expression()
        if tok.type == TokenType.CLASS:
            return self._parse_class_expression()

        if tok.type == TokenType.LPAREN:
            self._advance()
            expr = self._parse_expression()
            self._expect(TokenType.RPAREN, "Expected ')'")
            return expr

        if self._is_binding_ident(tok):
            self._advance()
            name = str(tok.value) if tok.type == TokenType.IDENTIFIER else tok.raw
        return Identifier(name=name, location=tok.location)

        raise ParseError(f"Unexpected token {tok.raw!r}", tok.location)

    def _parse_template_literal(self) -> TemplateLiteral:
        tok = self._advance()
        if tok.type == TokenType.NO_SUB_TEMPLATE:
            return TemplateLiteral(quasis=[str(tok.value)], expressions=[], location=tok.location)
        quasis: List[str] = [str(tok.value)]
        expressions: List[Expression] = []
        while True:
            expressions.append(self._parse_expression())
            nxt = self._peek()
            if nxt.type == TokenType.TEMPLATE_MIDDLE:
                self._advance()
                quasis.append(str(nxt.value))
            elif nxt.type == TokenType.TEMPLATE_TAIL:
                self._advance()
                quasis.append(str(nxt.value))
                break
            else:
                raise ParseError(f"Unexpected token {nxt.raw!r} in template literal", nxt.location)
        return TemplateLiteral(quasis=quasis, expressions=expressions, location=tok.location)

    def _parse_array_literal(self) -> ArrayExpression:
        loc = self._expect(TokenType.LBRACKET).location
        elements: List[Optional[Union[Expression, SpreadElement]]] = []
        while self._peek().type != TokenType.RBRACKET:
            if self._match(TokenType.COMMA):
                elements.append(None)
                continue
            if self._match(TokenType.SPREAD):
                s_loc = self._prev().location
                elements.append(SpreadElement(argument=self._parse_assignment(), location=s_loc))
            else:
                elements.append(self._parse_assignment())
            if not self._match(TokenType.COMMA):
                break
        self._expect(TokenType.RBRACKET, "Expected ']'")
        return ArrayExpression(elements=elements, location=loc)

    def _parse_object_literal(self) -> ObjectExpression:
        loc = self._expect(TokenType.LBRACE).location
        properties: List[Union[ObjectProperty, SpreadElement]] = []
        while self._peek().type != TokenType.RBRACE:
            p_loc = self._peek().location
            if self._match(TokenType.SPREAD):
                properties.append(SpreadElement(argument=self._parse_assignment(), location=p_loc))
                if not self._match(TokenType.COMMA):
                    break
                continue

            is_async = False
            if self._peek().type == TokenType.ASYNC and self._peek(1).type not in (
                TokenType.COLON,
                TokenType.COMMA,
                TokenType.RBRACE,
                TokenType.LPAREN,
            ):
                self._advance()
                is_async = True
            is_generator = self._match(TokenType.STAR)

            kind = "init"
            if (
                not is_async
                and not is_generator
                and self._peek().raw in ("get", "set")
                and self._peek(1).type not in (TokenType.COLON, TokenType.COMMA, TokenType.RBRACE, TokenType.LPAREN)
            ):
                kind = self._advance().raw

            key, computed = self._parse_property_key()

            # Method shorthand: foo() { ... } or get x() { ... }
            if self._peek().type == TokenType.LPAREN:
                prev_async, prev_gen = self._in_async, self._in_generator
                self._in_async, self._in_generator = is_async, is_generator
                try:
                    params = self._parse_function_params()
                    body = self._parse_block_statement()
                finally:
                    self._in_async, self._in_generator = prev_async, prev_gen
                fn = FunctionExpression(
                    id=None,
                    params=params,
                    body=body,
                    is_async=is_async,
                    is_generator=is_generator,
                    location=p_loc,
                )
                properties.append(
                    ObjectProperty(
                        key=key,
                        value=fn,
                        kind="init" if kind == "init" else kind,
                        computed=computed,
                        shorthand=False,
                        method=(kind == "init"),
                        location=p_loc,
                    )
                )
            elif self._match(TokenType.COLON):
                val = self._parse_assignment()
                properties.append(
                    ObjectProperty(
                        key=key,
                        value=val,
                        kind="init",
                        computed=computed,
                        shorthand=False,
                        method=False,
                        location=p_loc,
                    )
                )
            else:
                # Shorthand property { a, b = 1 }
                if computed or not isinstance(key, Identifier):
                    raise ParseError("Expected ':' after property key", p_loc)
                val_expr: Expression = Identifier(name=key.name, location=key.location)
                if self._match(TokenType.ASSIGN):
                    default_val = self._parse_assignment()
                    val_expr = AssignmentExpression(operator="=", left=val_expr, right=default_val, location=p_loc)
                properties.append(
                    ObjectProperty(
                        key=key,
                        value=val_expr,
                        kind="init",
                        computed=False,
                        shorthand=True,
                        method=False,
                        location=p_loc,
                    )
                )
            if not self._match(TokenType.COMMA):
                break
        self._expect(TokenType.RBRACE, "Expected '}'")
        return ObjectExpression(properties=properties, location=loc)

    def _parse_function_expression(self) -> FunctionExpression:
        loc = self._peek().location
        is_async = self._match(TokenType.ASYNC)
        self._expect(TokenType.FUNCTION)
        is_generator = self._match(TokenType.STAR)
        func_id: Optional[Identifier] = None
        if self._peek().type != TokenType.LPAREN:
            func_id = self._parse_binding_identifier()
        prev_async, prev_gen = self._in_async, self._in_generator
        self._in_async, self._in_generator = is_async, is_generator
        try:
            params = self._parse_function_params()
            body = self._parse_block_statement()
        finally:
            self._in_async, self._in_generator = prev_async, prev_gen
        return FunctionExpression(
            id=func_id,
            params=params,
            body=body,
            is_async=is_async,
            is_generator=is_generator,
            location=loc,
        )

    def _parse_class_expression(self) -> ClassExpression:
        loc = self._expect(TokenType.CLASS).location
        cls_id: Optional[Identifier] = None
        if self._peek().type not in (TokenType.EXTENDS, TokenType.LBRACE):
            cls_id = self._parse_binding_identifier()
        super_class: Optional[Expression] = None
        if self._match(TokenType.EXTENDS):
            super_class = self._parse_left_hand_side(allow_call=True)
        body = self._parse_class_body()
        return ClassExpression(id=cls_id, super_class=super_class, body=body, location=loc)
