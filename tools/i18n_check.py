#!/usr/bin/env python3
"""Comprueba las traducciones de KASAII.

Extrae los textos traducibles del código (el texto en español es la clave):
  - webui/app.py: tr('…') y tn(n,'…','…') en JavaScript, _t("…") en Python, y los textos y atributos
    (title, placeholder, aria-label, alt) del HTML fijo, más los bloques data-i18n-html.
  - kasaii/*.py: _("…").
y los compara con webui/i18n/<idioma>.json y kasaii/i18n/<idioma>.json.

  python3 tools/i18n_check.py            informe: qué falta y qué sobra en cada idioma
  python3 tools/i18n_check.py --write    añade las claves que faltan (con valor "") y quita las que sobran
  python3 tools/i18n_check.py --keys     lista las claves extraídas

Sale con código 1 si falta alguna traducción (útil en la integración continua).
"""
from __future__ import annotations

import ast
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LANGS = ("en", "fr", "it", "de")
ATTRS = ("title", "placeholder", "aria-label", "alt")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


# nombres propios y siglas que no se traducen
STOP = {"AI", "API", "KAS", "KASAII", "URL", "duckduckgo", "Temp", "GGUF", "MCP"}


def worth(s: str) -> bool:
    """¿Es texto para personas? (no código, URLs, números ni símbolos sueltos)"""
    if s in STOP:
        return False
    if not re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]{2,}", s):
        return False
    if " " not in s and re.search(r"[_./:{}=&?*~\d-]", s):
        return False        # identificadores, rutas, URLs, nombres de ajustes
    return True


class _HtmlTexts(HTMLParser):
    SKIP = {"script", "style", "code", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.keys: set[str] = set()
        self.stack: list[tuple[str, bool]] = []

    def _skipping(self) -> bool:
        return any(tag in self.SKIP or block for tag, block in self.stack)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for k in ATTRS:
            if a.get(k) and worth(norm(a[k])):
                self.keys.add(norm(a[k]))
        if tag not in ("br", "input", "img", "meta", "link", "hr", "source", "path", "rect", "polygon", "ellipse"):
            self.stack.append((tag, "data-i18n-html" in a))

    def handle_startendtag(self, tag, attrs):
        a = dict(attrs)
        for k in ATTRS:
            if a.get(k) and worth(norm(a[k])):
                self.keys.add(norm(a[k]))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self._skipping():
            return
        k = norm(data)
        if k and worth(k):
            self.keys.add(k)


def _str_arg(node) -> str | None:
    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
        return node.args[0].value
    return None


def py_keys(src: str, names: tuple[str, ...]) -> set[str]:
    keys = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute)):
            fname = node.func.id if isinstance(node.func, ast.Name) else node.func.attr
            if fname in names:
                s = _str_arg(node)
                if s:
                    keys.add(s)
    return keys


_JS_STR = r"""(['"])((?:\\.|(?!\1).)*)\1"""


def _unjs(s: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def webui_keys() -> set[str]:
    src = (ROOT / "webui" / "app.py").read_text(encoding="utf-8")
    keys = py_keys(src, ("_t",))
    for f in sorted((ROOT / "webui").glob("*.py")):     # módulos de la WebUI (p. ej. lan.py)
        if f.name != "app.py":
            keys |= py_keys(f.read_text(encoding="utf-8"), ("_t",))
    start = src.index('HTML = r"""') + len('HTML = r"""')
    html = src[start:src.index('"""', start)]
    script_at = html.rindex("<script>")
    static, js = html[:script_at], html[script_at:]
    for m in re.finditer(r"(?<![\w.$])tr\(\s*" + _JS_STR, js):
        keys.add(_unjs(m.group(2)))
    for m in re.finditer(r"(?<![\w.$])tn\([^,]+,\s*" + _JS_STR + r"\s*,\s*" + _JS_STR, js):
        keys.add(_unjs(m.group(2)))
        keys.add(_unjs(m.group(4)))
    for m in re.finditer(r"<(\w+)[^>]*\sdata-i18n-html[^>]*>(.*?)</\1>", static, re.S):
        keys.add(norm(m.group(2)))
    p = _HtmlTexts()
    p.feed(static)
    keys |= p.keys
    return keys


def core_keys() -> set[str]:
    keys = set()
    for f in sorted((ROOT / "kasaii").glob("*.py")):
        keys |= py_keys(f.read_text(encoding="utf-8"), ("_", "N_"))
    return keys


def check(name: str, keys: set[str], folder: Path, write: bool) -> int:
    missing_total = 0
    print(f"\n== {name}: {len(keys)} textos ({folder.relative_to(ROOT)})")
    for lang in LANGS:
        f = folder / f"{lang}.json"
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        meta = {k: v for k, v in d.items() if k.startswith("_")}
        missing = sorted(k for k in keys if not d.get(k))
        extra = sorted(k for k in d if not k.startswith("_") and k not in keys)
        missing_total += len(missing)
        print(f"  {lang}: {len(keys) - len(missing)}/{len(keys)} traducidos"
              + (f" · faltan {len(missing)}" if missing else "") + (f" · sobran {len(extra)}" if extra else ""))
        for k in missing[:15]:
            print(f"      falta: {k[:100]}")
        if len(missing) > 15:
            print(f"      … y {len(missing) - 15} más")
        for k in extra[:5]:
            print(f"      sobra: {k[:100]}")
        if write:
            out = dict(meta)
            out.setdefault("_comment", f"Traducción de KASAII ({lang}). Clave = texto en español del código. "
                                       "Valor vacío = sin traducir (se muestra en español). Ver docs/localizacion.md.")
            for k in sorted(keys, key=str.lower):
                out[k] = d.get(k, "")
            folder.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return missing_total


def main() -> int:
    write = "--write" in sys.argv
    w, c = webui_keys(), core_keys()
    if "--keys" in sys.argv:
        for k in sorted(w | c, key=str.lower):
            print(k)
        return 0
    missing = check("WebUI", w, ROOT / "webui" / "i18n", write)
    missing += check("Programa (servidor y terminal)", c, ROOT / "kasaii" / "i18n", write)
    print("\nTodo traducido." if not missing else f"\nFaltan {missing} traducciones.")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
