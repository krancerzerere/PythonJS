"""JavaScript syntax & semantic analyzer and name resolver."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Set

from ..lexer.tokens import SourceLocation
from ..parser import ast_nodes as ast
from .scope import Binding, Scope, ScopeKind


class SemanticError(Exception):
    """Raised when static semantic analysis detects an invalid JavaScript program."""

    def __init__(self, message: str, location: Optional[SourceLocation] = None) -> None:
        self.message = message
        self.location = location
        loc_str = f" ({location})" if location else ""
        super().__init__(f"SyntaxError: {message}{loc_str}")


@dataclass
class SemanticResult:
    """Output of semantic analysis attached to a parsed Program."""

    program: ast.Program
    root_scope: Scope
    resolved_names: Dict[int, Optional[Binding]]  # id(Identifier) -> Binding or None (global/free)
    warnings: List[str]


class SemanticAnalyzer:
    """Performs static scope construction, hoisting checks, TDZ metadata, and early error validation."""

    def __init__(self) -> None:
        self.resolved_names: Dict[int, Optional[Binding]] = {}
        self.warnings: List[str] = []
        self._in_function = 0
        self._in_loop = 0
        self._in_switch = 0
        self._labels: Set[str] = set()
        self._loop_labels: Set[str] = set()

    def analyze(self, program: ast.Program) -> SemanticResult:
        root_kind = ScopeKind.MODULE if program.source_type == "module" else ScopeKind.GLOBAL
        root = Scope(kind=root_kind)
        self._analyze_statements(program.body, root, is_var_scope=True)
        return SemanticResult(
            program=program,
            root_scope=root,
            resolved_names=self.resolved_names,
            warnings=self.warnings,
        )

    def _declare(self, scope: Scope, name: str, kind: str, loc: Optional[SourceLocation]) -> None:
        if kind == "var":
            target = scope.nearest_var_scope()
            # Check for collision with lexical bindings in any intermediate block scope up to target
            cur: Optional[Scope] = scope
            while cur is not None:
                existing = cur.bindings.get(name)
                if existing is not None and existing.kind in ("let", "const", "class", "import"):
                    raise SemanticError(f"Identifier '{name}' has already been declared", loc)
                if cur is target:
                    break
                cur = cur.parent
            if name not in target.bindings:
                target.bindings[name] = Binding(
                    name=name, kind="var", location=loc, is_mutable=True, is_hoisted=True, is_tdz=False
                )
            return

        if kind == "function":
            existing = scope.bindings.get(name)
            if existing is not None and existing.kind in ("let", "const", "class", "import"):
                raise SemanticError(f"Identifier '{name}' has already been declared", loc)
            scope.bindings[name] = Binding(
                name=name, kind="function", location=loc, is_mutable=True, is_hoisted=True, is_tdz=False
            )
            return

        # Lexical: let, const, class, import
        if name in scope.bindings:
            existing = scope.bindings[name]
            if not (kind == "param" and existing.kind == "param"):
                raise SemanticError(f"Identifier '{name}' has already been declared", loc)
        scope.bindings[name] = Binding(
            name=name,
            kind=kind,
            location=loc,
            is_mutable=(kind != "const"),
            is_hoisted=False,
            is_tdz=(kind in ("let", "const", "class")),
        )

    def _collect_pattern_names(self, pattern: ast.Pattern) -> List[tuple[str, Optional[SourceLocation]]]:
        names: List[tuple[str, Optional[SourceLocation]]] = []
        if isinstance(pattern, ast.Identifier):
            names.append((pattern.name, pattern.location))
        elif isinstance(pattern, ast.RestElement):
            names.extend(self._collect_pattern_names(pattern.argument))
        elif isinstance(pattern, ast.AssignmentPattern):
            names.extend(self._collect_pattern_names(pattern.left))
        elif isinstance(pattern, ast.ArrayPattern):
            for el in pattern.elements:
                if el is not None:
                    names.extend(self._collect_pattern_names(el))
        elif isinstance(pattern, ast.ObjectPattern):
            for prop in pattern.properties:
                if isinstance(prop, ast.RestElement):
                    names.extend(self._collect_pattern_names(prop.argument))
                else:
                    names.extend(self._collect_pattern_names(prop.value))
        return names

    def _hoist_block_declarations(self, stmts: List[ast.Statement], scope: Scope) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.FunctionDeclaration) and stmt.id is not None:
                self._declare(scope, stmt.id.name, "function", stmt.id.location)
            elif isinstance(stmt, ast.ClassDeclaration) and stmt.id is not None:
                self._declare(scope, stmt.id.name, "class", stmt.id.location)
            elif isinstance(stmt, ast.VariableDeclaration) and stmt.kind in ("let", "const"):
                for decl in stmt.declarations:
                    for name, loc in self._collect_pattern_names(decl.id):
                        self._declare(scope, name, stmt.kind, loc)
            elif isinstance(stmt, ast.ImportDeclaration):
                for spec in stmt.specifiers:
                    self._declare(scope, spec.local.name, "import", spec.local.location)
            elif isinstance(stmt, ast.ExportNamedDeclaration) and stmt.declaration is not None:
                self._hoist_block_declarations([stmt.declaration], scope)

    def _analyze_statements(self, stmts: List[ast.Statement], scope: Scope, is_var_scope: bool = False) -> None:
        self._hoist_block_declarations(stmts, scope)
        for stmt in stmts:
            self._analyze_statement(stmt, scope)

    def _analyze_statement(self, stmt: ast.Statement, scope: Scope) -> None:
        if isinstance(stmt, ast.EmptyStatement) or isinstance(stmt, ast.DebuggerStatement):
            return

        if isinstance(stmt, ast.BlockStatement):
            child = Scope(kind=ScopeKind.BLOCK, parent=scope)
            scope.children.append(child)
            self._analyze_statements(stmt.body, child)
            return

        if isinstance(stmt, ast.ExpressionStatement):
            self._analyze_expression(stmt.expression, scope)
            return

        if isinstance(stmt, ast.VariableDeclaration):
            for decl in stmt.declarations:
                if stmt.kind == "const" and decl.init is None:
                    raise SemanticError("Missing initializer in const declaration", decl.location)
                if stmt.kind == "var":
                    for name, loc in self._collect_pattern_names(decl.id):
                        self._declare(scope, name, "var", loc)
                if decl.init is not None:
                    self._analyze_expression(decl.init, scope)
                self._analyze_pattern_defaults(decl.id, scope)
            return

        if isinstance(stmt, ast.FunctionDeclaration):
            self._analyze_function(stmt.params, stmt.body, scope, stmt.id)
            return

        if isinstance(stmt, ast.ClassDeclaration):
            if stmt.super_class is not None:
                self._analyze_expression(stmt.super_class, scope)
            self._analyze_class_body(stmt.body, scope)
            return

        if isinstance(stmt, ast.IfStatement):
            self._analyze_expression(stmt.test, scope)
            self._analyze_statement(stmt.consequent, scope)
            if stmt.alternate is not None:
                self._analyze_statement(stmt.alternate, scope)
            return

        if isinstance(stmt, ast.WithStatement):
            self._analyze_expression(stmt.object, scope)
            self._analyze_statement(stmt.body, scope)
            return

        if isinstance(stmt, ast.WhileStatement):
            self._analyze_expression(stmt.test, scope)
            self._in_loop += 1
            try:
                self._analyze_statement(stmt.body, scope)
            finally:
                self._in_loop -= 1
            return

        if isinstance(stmt, ast.DoWhileStatement):
            self._in_loop += 1
            try:
                self._analyze_statement(stmt.body, scope)
            finally:
                self._in_loop -= 1
            self._analyze_expression(stmt.test, scope)
            return

        if isinstance(stmt, ast.ForStatement):
            loop_scope = Scope(kind=ScopeKind.BLOCK, parent=scope)
            scope.children.append(loop_scope)
            if isinstance(stmt.init, ast.VariableDeclaration):
                if stmt.init.kind in ("let", "const"):
                    for decl in stmt.init.declarations:
                        for name, loc in self._collect_pattern_names(decl.id):
                            self._declare(loop_scope, name, stmt.init.kind, loc)
                self._analyze_statement(stmt.init, loop_scope)
            elif stmt.init is not None:
                self._analyze_expression(stmt.init, loop_scope)
            if stmt.test is not None:
                self._analyze_expression(stmt.test, loop_scope)
            if stmt.update is not None:
                self._analyze_expression(stmt.update, loop_scope)
            self._in_loop += 1
            try:
                self._analyze_statement(stmt.body, loop_scope)
            finally:
                self._in_loop -= 1
            return

        if isinstance(stmt, (ast.ForInStatement, ast.ForOfStatement)):
            loop_scope = Scope(kind=ScopeKind.BLOCK, parent=scope)
            scope.children.append(loop_scope)
            if isinstance(stmt.left, ast.VariableDeclaration):
                if len(stmt.left.declarations) != 1:
                    raise SemanticError("Invalid left-hand side in for-in/of loop", stmt.left.location)
                decl = stmt.left.declarations[0]
                if stmt.left.kind in ("let", "const"):
                    for name, loc in self._collect_pattern_names(decl.id):
                        self._declare(loop_scope, name, stmt.left.kind, loc)
                else:
                    for name, loc in self._collect_pattern_names(decl.id):
                        self._declare(loop_scope, name, "var", loc)
            else:
                self._analyze_expression(stmt.left, loop_scope)  # type: ignore[arg-type]
            self._analyze_expression(stmt.right, loop_scope)
            self._in_loop += 1
            try:
                self._analyze_statement(stmt.body, loop_scope)
            finally:
                self._in_loop -= 1
            return

        if isinstance(stmt, ast.SwitchStatement):
            self._analyze_expression(stmt.discriminant, scope)
            sw_scope = Scope(kind=ScopeKind.BLOCK, parent=scope)
            scope.children.append(sw_scope)
            self._in_switch += 1
            try:
                all_stmts: List[ast.Statement] = []
                for c in stmt.cases:
                    if c.test is not None:
                        self._analyze_expression(c.test, sw_scope)
                    all_stmts.extend(c.consequent)
                self._hoist_block_declarations(all_stmts, sw_scope)
                for s in all_stmts:
                    self._analyze_statement(s, sw_scope)
            finally:
                self._in_switch -= 1
            return

        if isinstance(stmt, ast.BreakStatement):
            if stmt.label is not None:
                if stmt.label.name not in self._labels:
                    raise SemanticError(f"Undefined label '{stmt.label.name}'", stmt.location)
            elif self._in_loop == 0 and self._in_switch == 0:
                raise SemanticError("Illegal break statement", stmt.location)
            return

        if isinstance(stmt, ast.ContinueStatement):
            if stmt.label is not None:
                if stmt.label.name not in self._loop_labels:
                    raise SemanticError(f"Illegal continue statement: '{stmt.label.name}' does not denote a loop", stmt.location)
            elif self._in_loop == 0:
                raise SemanticError("Illegal continue statement: no surrounding iteration statement", stmt.location)
            return

        if isinstance(stmt, ast.LabeledStatement):
            name = stmt.label.name
            if name in self._labels:
                raise SemanticError(f"Label '{name}' has already been declared", stmt.location)
            self._labels.add(name)
            is_loop = isinstance(stmt.body, (ast.WhileStatement, ast.DoWhileStatement, ast.ForStatement, ast.ForInStatement, ast.ForOfStatement))
            if is_loop:
                self._loop_labels.add(name)
            try:
                self._analyze_statement(stmt.body, scope)
            finally:
                self._labels.discard(name)
                self._loop_labels.discard(name)
            return

        if isinstance(stmt, ast.ReturnStatement):
            if self._in_function == 0:
                raise SemanticError("Illegal return statement", stmt.location)
            if stmt.argument is not None:
                self._analyze_expression(stmt.argument, scope)
            return

        if isinstance(stmt, ast.ThrowStatement):
            self._analyze_expression(stmt.argument, scope)
            return

        if isinstance(stmt, ast.TryStatement):
            self._analyze_statement(stmt.block, scope)
            if stmt.handler is not None:
                catch_scope = Scope(kind=ScopeKind.CATCH, parent=scope)
                scope.children.append(catch_scope)
                if stmt.handler.param is not None:
                    for name, loc in self._collect_pattern_names(stmt.handler.param):
                        self._declare(catch_scope, name, "catch", loc)
                    self._analyze_pattern_defaults(stmt.handler.param, catch_scope)
                self._analyze_statements(stmt.handler.body.body, catch_scope)
            if stmt.finalizer is not None:
                self._analyze_statement(stmt.finalizer, scope)
            return

        if isinstance(stmt, ast.ExportNamedDeclaration):
            if stmt.declaration is not None:
                self._analyze_statement(stmt.declaration, scope)
            return

        if isinstance(stmt, ast.ExportDefaultDeclaration):
            decl = stmt.declaration
            if isinstance(decl, (ast.FunctionDeclaration, ast.ClassDeclaration)):
                self._analyze_statement(decl, scope)
            else:
                self._analyze_expression(decl, scope)
            return

    def _analyze_pattern_defaults(self, pattern: ast.Pattern, scope: Scope) -> None:
        if isinstance(pattern, ast.AssignmentPattern):
            self._analyze_expression(pattern.right, scope)
            self._analyze_pattern_defaults(pattern.left, scope)
        elif isinstance(pattern, ast.RestElement):
            self._analyze_pattern_defaults(pattern.argument, scope)
        elif isinstance(pattern, ast.ArrayPattern):
            for el in pattern.elements:
                if el is not None:
                    self._analyze_pattern_defaults(el, scope)
        elif isinstance(pattern, ast.ObjectPattern):
            for prop in pattern.properties:
                if isinstance(prop, ast.RestElement):
                    self._analyze_pattern_defaults(prop.argument, scope)
                else:
                    if prop.computed:
                        self._analyze_expression(prop.key, scope)
                    self._analyze_pattern_defaults(prop.value, scope)

    def _analyze_function(
        self,
        params: List[ast.Pattern],
        body: ast.BlockStatement | ast.Expression,
        parent_scope: Scope,
        func_id: Optional[ast.Identifier] = None,
    ) -> None:
        fn_scope = Scope(kind=ScopeKind.FUNCTION, parent=parent_scope)
        parent_scope.children.append(fn_scope)
        if func_id is not None:
            fn_scope.bindings[func_id.name] = Binding(
                name=func_id.name, kind="function", location=func_id.location, is_mutable=True, is_hoisted=True
            )
        for p in params:
            for name, loc in self._collect_pattern_names(p):
                self._declare(fn_scope, name, "param", loc)
            self._analyze_pattern_defaults(p, fn_scope)

        self._in_function += 1
        try:
            if isinstance(body, ast.BlockStatement):
                self._analyze_statements(body.body, fn_scope)
            else:
                self._analyze_expression(body, fn_scope)
        finally:
            self._in_function -= 1

    def _analyze_class_body(self, body: ast.ClassBody, scope: Scope) -> None:
        cls_scope = Scope(kind=ScopeKind.CLASS, parent=scope)
        scope.children.append(cls_scope)
        for member in body.body:
            if member.computed:
                self._analyze_expression(member.key, cls_scope)
            if isinstance(member, ast.MethodDefinition):
                self._analyze_function(member.value.params, member.value.body, cls_scope)
            elif isinstance(member, ast.PropertyDefinition) and member.value is not None:
                self._analyze_expression(member.value, cls_scope)

    def _analyze_expression(self, expr: ast.Expression, scope: Scope) -> None:
        if isinstance(expr, ast.Identifier):
            self.resolved_names[id(expr)] = scope.resolve(expr.name)
            return
        if isinstance(expr, (ast.Literal, ast.ThisExpression, ast.SuperExpression)):
            return
        if isinstance(expr, ast.TemplateLiteral):
            for e in expr.expressions:
                self._analyze_expression(e, scope)
            return
        if isinstance(expr, ast.TaggedTemplateExpression):
            self._analyze_expression(expr.tag, scope)
            self._analyze_expression(expr.quasi, scope)
            return
        if isinstance(expr, ast.ArrayExpression):
            for el in expr.elements:
                if isinstance(el, ast.SpreadElement):
                    self._analyze_expression(el.argument, scope)
                elif el is not None:
                    self._analyze_expression(el, scope)
            return
        if isinstance(expr, ast.ObjectExpression):
            for p in expr.properties:
                if isinstance(p, ast.SpreadElement):
                    self._analyze_expression(p.argument, scope)
                else:
                    if p.computed:
                        self._analyze_expression(p.key, scope)
                    self._analyze_expression(p.value, scope)
            return
        if isinstance(expr, ast.FunctionExpression):
            self._analyze_function(expr.params, expr.body, scope, expr.id)
            return
        if isinstance(expr, ast.ArrowFunctionExpression):
            self._analyze_function(expr.params, expr.body, scope, None)
            return
        if isinstance(expr, ast.ClassExpression):
            if expr.super_class is not None:
                self._analyze_expression(expr.super_class, scope)
            self._analyze_class_body(expr.body, scope)
            return
        if isinstance(expr, (ast.UnaryExpression, ast.UpdateExpression)):
            self._analyze_expression(expr.argument, scope)
            return
        if isinstance(expr, (ast.BinaryExpression, ast.LogicalExpression)):
            self._analyze_expression(expr.left, scope)
            self._analyze_expression(expr.right, scope)
            return
        if isinstance(expr, ast.AssignmentExpression):
            if isinstance(expr.left, ast.Identifier):
                binding = scope.resolve(expr.left.name)
                self.resolved_names[id(expr.left)] = binding
            self._analyze_expression(expr.right, scope)
            return
        if isinstance(expr, ast.ConditionalExpression):
            self._analyze_expression(expr.test, scope)
            self._analyze_expression(expr.consequent, scope)
            self._analyze_expression(expr.alternate, scope)
            return
        if isinstance(expr, ast.SequenceExpression):
            for e in expr.expressions:
                self._analyze_expression(e, scope)
            return
        if isinstance(expr, ast.MemberExpression):
            self._analyze_expression(expr.object, scope)
            if expr.computed:
                self._analyze_expression(expr.property, scope)
            return
        if isinstance(expr, (ast.CallExpression, ast.NewExpression)):
            self._analyze_expression(expr.callee, scope)
            for arg in expr.arguments:
                if isinstance(arg, ast.SpreadElement):
                    self._analyze_expression(arg.argument, scope)
                else:
                    self._analyze_expression(arg, scope)
            return
        if isinstance(expr, ast.AwaitExpression):
            self._analyze_expression(expr.argument, scope)
            return
        if isinstance(expr, ast.YieldExpression):
            if expr.argument is not None:
                self._analyze_expression(expr.argument, scope)
            return
        if isinstance(expr, ast.ImportExpression):
            self._analyze_expression(expr.source, scope)
            return
