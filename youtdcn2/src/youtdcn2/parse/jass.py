import ctypes
import os
import warnings
from collections import defaultdict
from functools import cached_property
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from tree_sitter import Language, Node, Parser

_PARSER = None


def _find_dll() -> Path:
    env = os.environ.get("YTD_JASS_DLL")
    if env:
        p = Path(env)
        if p.exists():
            return p
    here = Path(__file__).resolve()
    candidates = [
        here.parents[3] / "jass.dll",
        Path.cwd() / "jass.dll",
        here / "jass.dll",
    ]
    cur = Path.cwd()
    for _ in range(4):
        candidates.append(cur / "jass.dll")
        cur = cur.parent
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        "找不到 jass.dll: 请在项目目录运行, 或执行 python tools/build_grammar.py 重新编译, "
        "或设置环境变量 YTD_JASS_DLL 指向 dll 路径"
    )


def get_parser() -> Parser:
    global _PARSER
    if _PARSER is None:
        dll = _find_dll()
        lib = ctypes.CDLL(str(dll))
        fn = lib.tree_sitter_jass
        fn.restype = ctypes.c_void_p
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            lang = Language(fn())
        _PARSER = Parser(lang)
    return _PARSER


def walk_preorder(node: Node):
    cursor = node.walk()
    reached_root = False
    while not reached_root:
        yield cursor.node
        if cursor.goto_first_child():
            continue
        if cursor.goto_next_sibling():
            continue
        while cursor.goto_parent():
            if cursor.goto_next_sibling():
                break
        else:
            reached_root = True


def arg_shape(node: Node) -> str:
    t = node.type
    if t == "rawcode":
        return "rawcode"
    if t == "string":
        return "string"
    if t == "number":
        return "number"
    if t == "float":
        return "float"
    if t == "expr":
        kids = [c for c in node.children if c.type not in ("(", ")")]
        if len(kids) == 1 and kids[0].type in ("rawcode", "string", "number", "float"):
            return kids[0].type
    return "expr"


def call_args(call_node: Node) -> list:
    for c in call_node.children:
        if c.type == "function_arguments":
            return [a for a in c.children if a.type == "expr"]
    return []


def callee_of(call_node: Node) -> str:
    name = call_node.child_by_field_name("name")
    return (name if name is not None else call_node.children[0]).text.decode()


def strip_parens(node):
    while node is not None:
        t = node.type
        if t == "parens":
            node = node.child(1)
        elif t == "expr" and node.child_count == 1:
            node = node.child(0)
        else:
            break
    return node


def rawcode_of(expr_node) -> str | None:
    txt = expr_node.text.decode().strip()
    while txt.startswith("(") and txt.endswith(")"):
        txt = txt[1:-1].strip()
    if len(txt) >= 2 and txt.startswith("'") and txt.endswith("'"):
        return txt[1:-1]
    return None


def param_types(func_node) -> list[tuple[str, str]]:
    params = func_node.child_by_field_name("parameters")
    if params is None or params.type != "parameter_list":
        return []
    out = []
    for c in params.children:
        if c.type != "parameter":
            continue
        t, n = c.child_by_field_name("type"), c.child_by_field_name("name")
        if t is not None and n is not None:
            out.append((t.text.decode(), n.text.decode()))
    return out


def param_names(func_node) -> list:
    return [name for _type, name in param_types(func_node)]


class CallSite(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    callee: str
    node: Node
    enclosing: str

    @cached_property
    def arg_nodes(self) -> list:
        return call_args(self.node)

    @cached_property
    def args(self) -> list[str]:
        return [arg_shape(a) for a in self.arg_nodes]

    @property
    def line(self) -> int:
        return self.node.start_point.row + 1


class JassFile(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    path: Path
    src: bytes
    tree: object
    functions: dict[str, Node]
    calls: list[CallSite]
    call_by_callee: dict[str, list[CallSite]]
    rawcode_funcs: dict[str, set[str]]
    encoding: str = "utf-8"

    def decode(self, b: bytes) -> str:
        return b.decode(self.encoding, "surrogateescape")

    @classmethod
    def parse(cls, path) -> "JassFile":
        path = Path(path)
        src = path.read_bytes()
        encoding = "utf-8"
        parser = get_parser()
        tree = parser.parse(src)
        root = tree.root_node
        if root.has_error:
            raise ValueError(f"{path} 存在语法错误, 解析结果不可靠")

        functions = {}
        calls = []
        rawcode_funcs = defaultdict(set)
        cur_func = "<global>"

        def top_name(node):
            return (node.children[1].text.decode()
                    if node.type == "function_statement"
                    and len(node.children) > 1 else "?")

        cursor = root.walk()
        depth = 0
        reached_root = False
        while not reached_root:
            node = cursor.node
            t = node.type
            if depth <= 1:
                if t == "function_statement":
                    cur_func = top_name(node)
                    functions[cur_func] = node
                else:
                    cur_func = "<global>"
            elif t == "function_call":
                calls.append(CallSite(callee=node.children[0].text.decode(), node=node,
                                      enclosing=cur_func))
            elif t == "rawcode":
                txt = node.text.decode()
                rawcode_funcs[txt[1:-1] if len(txt) >= 2 and txt[0] == "'"
                              and txt[-1] == "'" else txt].add(cur_func)

            if cursor.goto_first_child():
                depth += 1
                continue
            if cursor.goto_next_sibling():
                continue
            while True:
                if not cursor.goto_parent():
                    reached_root = True
                    break
                depth -= 1
                if cursor.goto_next_sibling():
                    break

        call_by_callee = defaultdict(list)
        for c in calls:
            call_by_callee[c.callee].append(c)
        return cls(path=path, src=src, tree=tree, functions=functions,
                   calls=calls, call_by_callee=dict(call_by_callee),
                   rawcode_funcs={k: set(v) for k, v in rawcode_funcs.items()},
                   encoding=encoding)
