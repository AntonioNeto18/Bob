# Confere o padrão do projeto: tipos em tudo, docstring de uma linha e nada de docstring de módulo.
# Uso (na raiz):  python scripts/check_style.py            -> confere src/ e main.py
#                 python scripts/check_style.py arquivo.py -> confere só os arquivos dados
import ast
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import TypeAlias

ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_TARGETS: list[Path] = sorted((ROOT / "src").rglob("*.py")) + [ROOT / "main.py", Path(__file__).resolve()]
FunctionNode: TypeAlias = ast.FunctionDef | ast.AsyncFunctionDef

problems: list[str] = []


def report(path: Path, node: ast.AST, message: str) -> None:
    """Guarda um problema com arquivo e linha."""
    problems.append(f"{path}:{getattr(node, 'lineno', 1)}: {message}")


def is_tool(function: FunctionNode) -> bool:
    """Diz se a função é uma ferramenta do agente (@bob_tool), que tem docstring completa."""
    return any(isinstance(d, ast.Name) and d.id == "bob_tool" for d in function.decorator_list)


def is_enum(cls: ast.ClassDef) -> bool:
    """Diz se a classe herda de Enum (os membros não levam tipo)."""
    return any(isinstance(base, ast.Name) and base.id == "Enum" for base in cls.bases)


def target_names(target: ast.AST) -> Iterator[str]:
    """Nomes atribuídos por um alvo (x, ou x, y = ...)."""
    if isinstance(target, ast.Name):
        yield target.id
    elif isinstance(target, (ast.Tuple, ast.List)):
        for element in target.elts:
            yield from target_names(element)


def statements(node: ast.AST) -> Iterator[ast.AST]:
    """Comandos dentro de node, sem entrar em funções, classes e lambdas aninhadas."""
    stack: list[ast.AST] = [node]
    while stack:
        current: ast.AST = stack.pop(0)
        if current is not node and isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                         ast.ClassDef, ast.Lambda)):
            continue
        yield current
        for field in ("body", "orelse", "finalbody", "handlers"):
            stack.extend(getattr(current, field, []) or [])


def check_function(path: Path, function: FunctionNode, class_attrs: set[str]) -> None:
    """Confere tipos dos parâmetros e do retorno, a docstring e o corpo da função."""
    args: ast.arguments = function.args
    every: list[ast.arg] = args.posonlyargs + args.args + args.kwonlyargs
    for index, arg in enumerate(every):
        if index == 0 and arg.arg in ("self", "cls"):
            continue
        if arg.annotation is None:
            report(path, function, f"{function.name}: parâmetro '{arg.arg}' sem tipo")
    for star in (args.vararg, args.kwarg):
        if star is not None and star.annotation is None:
            report(path, function, f"{function.name}: parâmetro '*{star.arg}' sem tipo")
    if function.returns is None:
        report(path, function, f"{function.name}: sem tipo de retorno")

    doc: str | None = ast.get_docstring(function, clean=False)
    if not doc:
        report(path, function, f"{function.name}: sem docstring")
    elif not is_tool(function) and "\n" in doc.strip():
        report(path, function, f"{function.name}: docstring com mais de uma linha")
    elif is_tool(function) and every and "Args:" not in doc:
        report(path, function, f"{function.name}: function tool sem seção Args")

    known: set[str] = {arg.arg for arg in every} | {a.arg for a in (args.vararg, args.kwarg) if a}
    check_body(path, function.body, known, class_attrs, function.name)


def check_body(path: Path, body: list[ast.stmt], known: set[str], class_attrs: set[str], where: str) -> None:
    """Confere se toda variável e atributo self.x é anotado na primeira atribuição."""
    for node in body:
        # Variáveis de for, with, except e := não precisam de tipo
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for sub in ast.walk(node):
                if isinstance(sub, (ast.For, ast.AsyncFor, ast.comprehension)):
                    known.update(target_names(sub.target))
                elif isinstance(sub, ast.withitem) and sub.optional_vars is not None:
                    known.update(target_names(sub.optional_vars))
                elif isinstance(sub, ast.ExceptHandler) and sub.name:
                    known.add(sub.name)
                elif isinstance(sub, ast.NamedExpr):
                    known.add(sub.target.id)
        # Funções aninhadas são conferidas à parte (check_function), com os próprios parâmetros
        nested: bool = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        for statement in [] if nested else statements(node):
            if isinstance(statement, ast.AnnAssign):
                target: ast.expr = statement.target
                if isinstance(target, ast.Name):
                    known.add(target.id)
                elif (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                      and target.value.id == "self"):
                    class_attrs.add(target.attr)
            elif isinstance(statement, ast.Assign):
                for assigned in statement.targets:
                    check_assigned(path, statement, assigned, known, class_attrs, where)
        for sub in ast.walk(node):
            if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                check_function(path, sub, class_attrs)


def check_assigned(path: Path, statement: ast.Assign, target: ast.expr, known: set[str],
                   class_attrs: set[str], where: str) -> None:
    """Reclama de um alvo de atribuição que ainda não tinha tipo."""
    if isinstance(target, ast.Name) and target.id not in known:
        report(path, statement, f"{where}: variável '{target.id}' sem tipo")
        known.add(target.id)
    elif isinstance(target, (ast.Tuple, ast.List)):
        for name in target_names(target):
            if name not in known:
                report(path, statement, f"{where}: variável '{name}' (desempacotada) sem tipo declarado antes")
                known.add(name)
    elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "self":
        if target.attr not in class_attrs:
            report(path, statement, f"{where}: atributo 'self.{target.attr}' sem tipo")
            class_attrs.add(target.attr)


def check_class(path: Path, cls: ast.ClassDef) -> None:
    """Confere atributos de classe e os métodos."""
    attrs: set[str] = set()
    # Anotações self.x valem em qualquer método: a ordem dos métodos não importa
    for sub in ast.walk(cls):
        if (isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Attribute)
                and isinstance(sub.target.value, ast.Name) and sub.target.value.id == "self"):
            attrs.add(sub.target.attr)
    enum: bool = is_enum(cls)
    for node in cls.body:
        if isinstance(node, ast.Assign) and not enum:
            for target in node.targets:
                report(path, node, f"{cls.name}: atributo de classe '{ast.unparse(target)}' sem tipo")
        elif isinstance(node, ast.AnnAssign):
            attrs.add(ast.unparse(node.target))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            check_function(path, node, attrs)
        elif isinstance(node, ast.ClassDef):
            check_class(path, node)


def check_file(path: Path) -> None:
    """Confere um arquivo .py inteiro."""
    tree: ast.Module = ast.parse(path.read_text(encoding="utf-8"))
    if ast.get_docstring(tree):
        report(path, tree, "docstring no topo do arquivo (use um comentário #)")
    known: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            check_class(path, node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            check_function(path, node, set())
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                for name in target_names(target):
                    if name not in known:
                        report(path, node, f"módulo: variável '{name}' sem tipo")
                    known.add(name)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            known.add(node.target.id)
        elif isinstance(node, ast.If):  # if __name__ == "__main__": ...
            check_body(path, node.body, known, set(), "módulo")


def main() -> int:
    """Confere os arquivos pedidos (ou o projeto) e devolve 1 se houver problema."""
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]  # acentos no console do Windows
    targets: list[Path] = [Path(arg) for arg in sys.argv[1:]] or DEFAULT_TARGETS
    for path in targets:
        check_file(path)
    print("\n".join(problems) or "OK: nenhum problema")
    print(f"{len(problems)} problema(s) em {len(targets)} arquivo(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
