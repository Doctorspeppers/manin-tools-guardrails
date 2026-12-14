#!/usr/bin/env python3
"""Lint das cenas Manim da série Arquiteturas de Aprendizado.

Transforma os guardrails do scenes/GUIA-DE-CENAS.md (descobertos em
revisão manual com o Pepper em 2026-12-11) em validação automática,
sem renderizar nada: análise estática (AST) dos .py das cenas.

Uso:
    python3 tools/lint_cenas.py [caminho ...] [--md relatorio.md] [--json]

Sem caminho, varre scenes/*/*.py a partir da raiz da série (pasta pai
de tools/) ou do diretório atual. Sai com código 1 se houver ERRO.

Regras (código: severidade):
  CFG001 erro   config 1080p60 ausente ou diferente de 1920x1080/60
  ABR001 erro   abertura() não definida ou sem FadeOut no corpo
  ABR002 aviso  abertura() definida mas nunca chamada na cena
  NOT001 erro   notação literal com ^ em texto (usar MathTex/unicode)
  NOT002 erro   subscrito literal tipo S_t/M_t em texto (usar Sₜ/MathTex)
  TRF001 erro   FadeTransform (deixa antigo+novo sobrepostos)
  TRF002 aviso  Transform envolvendo texto/legenda/nota (morph ilegível)
  SCL001 erro   .scale() dentro de loop (acumulativo: círculo gigante)
  SCL002 aviso  .scale() em .animate fora de loop (conferir teto)
  CAX001 erro   caixa()/chip() sem margem automática (texto.width + >=0.6)
  CAX002 erro   caixa()/chip() sem centrar o texto na caixa
  FNT001 aviso  fonte < 25 (font_size/fs/size/fonte)
  ROT001 aviso  rótulo de texto duplicado na mesma cena
  SET001 aviso  Arrow com buff < 0.25 (nasce/morre sobre ponto/rótulo)
  ROT002 aviso  next_to com buff < 0.15
  ANC001 aviso  move_to com coordenada solta (sem âncora nomeada nem
                relação com outro elemento): usar ESQ/MEIO_ESQ/CENTRO/
                MEIO_DIR/DIR, LINHA_TITULO/LINHA_BASE ou next_to/
                align_to/arrange — ver ancoras.py
  ANC002 erro   move_to para ponto fora da área segura das âncoras
                (|x| > AREA_X ou y fora de [AREA_BASE, AREA_TOPO]):
                o crop do reel corta ou a legenda cobre
  SYN001 erro   arquivo não parseia como Python
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

try:
    from ancoras import (AREA_BASE, AREA_TOPO, AREA_X, CENTRO, DIR, ESQ,
                         LINHA_BASE, LINHA_TITULO, MEIO_DIR, MEIO_ESQ,
                         eh_nome_ancora)
except ImportError:  # lint copiado sozinho, sem o módulo ao lado
    AREA_X, AREA_TOPO, AREA_BASE = 6.2, 3.35, -3.35
    ESQ, MEIO_ESQ, CENTRO, MEIO_DIR, DIR = -4.6, -2.3, 0.0, 2.3, 4.6
    LINHA_TITULO, LINHA_BASE = 3.0, -2.6

    def eh_nome_ancora(nome):
        return nome in {"ESQ", "MEIO_ESQ", "CENTRO", "MEIO_DIR", "DIR",
                        "LINHA_TITULO", "LINHA_BASE", "AREA_X",
                        "AREA_TOPO", "AREA_BASE"} \
            or nome.startswith("CENTRO_")

TEXT_CALLS = {"Text", "caixa", "chip", "nota", "legenda", "rotulo",
              "anotacao", "topo", "abertura", "titulo"}
# S_t, M_t, x_i, d_k, h_{t-1}: letra única + _ + alfanumérico/chave.
# Nomes de código com várias letras (ler_arquivo) são exceção do guia.
SUBSCRIPT_RE = re.compile(r"(?<![A-Za-zÀ-ÿ0-9_])[A-Za-z]_(?:[A-Za-z0-9]|\{)")


@dataclass
class Finding:
    file: str
    line: int
    code: str
    severity: str  # "erro" | "aviso"
    message: str


def call_name(node: ast.Call) -> str:
    f = node.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return ""


def strings_in(node: ast.AST):
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            yield sub


# ------------------------------------------------- âncoras (ANC001/002)
_DIRECOES = {"LEFT": (-1.0, 0.0), "RIGHT": (1.0, 0.0),
             "UP": (0.0, 1.0), "DOWN": (0.0, -1.0),
             "UL": (-1.0, 1.0), "UR": (1.0, 1.0),
             "DL": (-1.0, -1.0), "DR": (1.0, -1.0),
             "ORIGIN": (0.0, 0.0)}
# Na cena as colunas são vetores (ESQ = LEFT * 4.6); as linhas e a área
# são escalares usados como UP * LINHA_BASE. O avaliador distingue.
_ANCORA_VETOR = {"ESQ": (ESQ, 0.0), "MEIO_ESQ": (MEIO_ESQ, 0.0),
                 "CENTRO": (CENTRO, 0.0), "MEIO_DIR": (MEIO_DIR, 0.0),
                 "DIR": (DIR, 0.0)}
_ANCORA_ESCALAR = {"AREA_X": AREA_X, "AREA_TOPO": AREA_TOPO,
                   "AREA_BASE": AREA_BASE, "LINHA_TITULO": LINHA_TITULO,
                   "LINHA_BASE": LINHA_BASE}


def _avaliar_ponto(node):
    """Avalia estaticamente uma expressão de ponto do move_to.

    Devolve (x, y) quando a expressão é só números, direções do Manim e
    âncoras nomeadas; None quando depende de variável/objeto (relação,
    centro calculado etc.), caso em que o lint não julga o destino.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)  # escalar
    if isinstance(node, ast.Name):
        if node.id in _DIRECOES:
            return _DIRECOES[node.id]
        if node.id in _ANCORA_VETOR:
            return _ANCORA_VETOR[node.id]
        if node.id in _ANCORA_ESCALAR:
            return _ANCORA_ESCALAR[node.id]
        return None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _avaliar_ponto(node.operand)
        if v is None:
            return None
        sinal = -1.0 if isinstance(node.op, ast.USub) else 1.0
        return sinal * v if isinstance(v, float) else (sinal * v[0], sinal * v[1])
    if isinstance(node, ast.BinOp) and isinstance(
            node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        a, b = _avaliar_ponto(node.left), _avaliar_ponto(node.right)
        if a is None or b is None:
            return None
        if isinstance(node.op, (ast.Add, ast.Sub)):
            s = 1.0 if isinstance(node.op, ast.Add) else -1.0
            if isinstance(a, float) and isinstance(b, float):
                return a + s * b
            if isinstance(a, tuple) and isinstance(b, tuple):
                return (a[0] + s * b[0], a[1] + s * b[1])
            return None
        if isinstance(node.op, ast.Mult):
            if isinstance(a, float) and isinstance(b, float):
                return a * b
            if isinstance(a, float) and isinstance(b, tuple):
                return (a * b[0], a * b[1])
            if isinstance(a, tuple) and isinstance(b, float):
                return (a[0] * b, a[1] * b)
            return None
        # Div: só escalar/escalar ou vetor/escalar
        if isinstance(b, float) and b != 0:
            if isinstance(a, float):
                return a / b
            if isinstance(a, tuple):
                return (a[0] / b, a[1] / b)
        return None
    if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) >= 2:
        vals = [_avaliar_ponto(e) for e in node.elts[:2]]
        if all(isinstance(v, float) for v in vals):
            return (vals[0], vals[1])
        return None
    if isinstance(node, ast.Call) and call_name(node) == "array" and node.args:
        return _avaliar_ponto(node.args[0])  # np.array([x, y, 0])
    return None


def _coordenada_solta(node) -> bool:
    """True se o destino do move_to é coordenada chutada: só números e
    direções, sem âncora nomeada e sem relação com outro elemento
    (get_center(), variável calculada, centro nomeado etc.)."""
    nomes = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
    if any(eh_nome_ancora(n) for n in nomes):
        return False
    # relação ou cálculo com variável/objeto: não é coordenada solta
    # (np.array([...]) é só o embrulho da coordenada, não relação)
    for n in ast.walk(node):
        if isinstance(n, ast.Subscript):
            return False
        if isinstance(n, ast.Attribute) and not (
                n.attr == "array" and isinstance(n.value, ast.Name)
                and n.value.id == "np"):
            return False
    desconhecidos = nomes - set(_DIRECOES) - {"np", "array"}
    if desconhecidos:
        return False
    # sobrou só número/direção: solta, salvo ORIGIN puro (é o CENTRO)
    return not (isinstance(node, ast.Name) and node.id == "ORIGIN")


def lint_file(path: Path, root: Path) -> list[Finding]:
    rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    out: list[Finding] = []

    def add(line, code, severity, message):
        out.append(Finding(rel, line, code, severity, message))

    src = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        add(e.lineno or 1, "SYN001", "erro", f"sintaxe inválida: {e.msg}")
        return out

    # --- CFG001: config 1080p60 -------------------------------------------
    expected = {"pixel_width": 1920, "pixel_height": 1080, "frame_rate": 60}
    found: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if (isinstance(t, ast.Attribute) and t.attr in expected
                        and isinstance(t.value, ast.Name) and t.value.id == "config"
                        and isinstance(node.value, ast.Constant)):
                    found[t.attr] = node.value.value
    for attr, want in expected.items():
        if found.get(attr) != want:
            add(1, "CFG001", "erro",
                f"config.{attr} deveria ser {want} (achei {found.get(attr, 'ausente')})")

    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}

    # --- ABR001/ABR002: abertura com FadeOut, chamada ----------------------
    if "_template" not in path.name:
        ab = funcs.get("abertura")
        if ab is None:
            add(1, "ABR001", "erro", "abertura() não definida (título sem saída garantida)")
        else:
            body = ast.dump(ab)
            if "FadeOut" not in body:
                add(ab.lineno, "ABR001", "erro", "abertura() sem FadeOut: título fica sobre o conteúdo")
            called = any(isinstance(n, ast.Call) and call_name(n) == "abertura"
                         for n in ast.walk(tree)
                         if not (isinstance(n, ast.FunctionDef) and n.name == "abertura"))
            # a própria definição não conta; chamadas estão fora dela
            calls_outside = [
                n for n in ast.walk(tree)
                if isinstance(n, ast.Call) and call_name(n) == "abertura"
                and not (ab.lineno <= n.lineno <= (ab.end_lineno or ab.lineno))]
            if not calls_outside:
                add(ab.lineno, "ABR002", "aviso", "abertura() definida mas nunca chamada")

    # --- CAX001/CAX002: margem e centro em caixa/chip ----------------------
    for name in ("caixa", "chip"):
        fn = funcs.get(name)
        if fn is None:
            continue
        seg = ast.get_source_segment(src, fn) or ""
        if not re.search(r"\.width\s*\+\s*0\.[6-9]", seg):
            add(fn.lineno, "CAX001", "erro",
                f"{name}() sem margem automática (esperado texto.width + 0.7)")
        centered = ("get_center()" in seg
                    or re.search(r"\.move_to\(p\)", seg)  # variante caixa(p,...)
                    or "arrange" in seg and "move_to" in seg)
        if not centered:
            add(fn.lineno, "CAX002", "erro",
                f"{name}() sem centrar o texto (t.move_to(r.get_center()))")

    # --- regras por nó, com contexto de loop -------------------------------
    label_strings: Counter[str] = Counter()
    label_lines: dict[str, int] = {}

    def root_name(node):
        while isinstance(node, (ast.Attribute, ast.Call, ast.Subscript)):
            node = node.func if isinstance(node, ast.Call) else node.value
        return node.id if isinstance(node, ast.Name) else None

    def visit(node: ast.AST, in_loop: bool, loop_assigned=frozenset()):
        if isinstance(node, (ast.For, ast.While)):
            in_loop = True
            # objetos criados dentro do loop não acumulam scale entre voltas
            loop_assigned = loop_assigned | {
                t.id for n in ast.walk(node) if isinstance(n, ast.Assign)
                for t in n.targets if isinstance(t, ast.Name)}
        if isinstance(node, ast.Call):
            name = call_name(node)

            # NOT001/NOT002: notação literal em texto
            if name in TEXT_CALLS:
                for arg in list(node.args) + [k.value for k in node.keywords]:
                    for s in strings_in(arg):
                        if "^" in s.value:
                            add(s.lineno, "NOT001", "erro",
                                f"notação literal com ^ em texto: {s.value!r} (usar MathTex/unicode)")
                        m = SUBSCRIPT_RE.search(s.value)
                        if m:
                            add(s.lineno, "NOT002", "erro",
                                f"subscrito literal {m.group(0)!r} em texto: {s.value!r} (usar unicode/MathTex)")

            # TRF001/TRF002
            if name == "FadeTransform":
                add(node.lineno, "TRF001", "erro",
                    "FadeTransform deixa antigo+novo sobrepostos; usar FadeOut+FadeIn")
            if name == "Transform":
                seg = ast.get_source_segment(src, node) or ""
                if re.search(r"\b(msg|leg|legenda|nota|topo|Text|rotulo|titulo)\b", seg):
                    add(node.lineno, "TRF002", "aviso",
                        "Transform envolvendo texto (morph ilegível); usar FadeOut+FadeIn")

            # SCL001/SCL002
            if name == "scale":
                seg_scale = ast.get_source_segment(src, node) or ""
                fresh = (root_name(node.func) in loop_assigned or isinstance(node.func.value, ast.Call)) and ".animate" not in seg_scale
                fit = any(isinstance(a, ast.BinOp) and isinstance(a.op, ast.Div)
                          for a in node.args)
                if in_loop and not fresh and not fit:
                    add(node.lineno, "SCL001", "erro",
                        ".scale() dentro de loop é acumulativo; usar tamanho absoluto com teto")
                elif ".animate" in (ast.get_source_segment(src, node) or ""):
                    add(node.lineno, "SCL002", "aviso",
                        ".scale() em .animate: conferir teto de tamanho do destaque")

            # FNT001
            for kw in node.keywords:
                if kw.arg in ("font_size", "fs", "size", "fonte") \
                        and isinstance(kw.value, ast.Constant) \
                        and isinstance(kw.value.value, (int, float)) \
                        and kw.value.value < 25:
                    add(node.lineno, "FNT001", "aviso",
                        f"fonte {kw.value.value} < 25 (ilegível em 1080p)")

            # SET001 / ROT002: buffs
            for kw in node.keywords:
                if kw.arg == "buff" and isinstance(kw.value, ast.Constant) \
                        and isinstance(kw.value.value, (int, float)):
                    if name == "Arrow" and kw.value.value < 0.25:
                        add(node.lineno, "SET001", "aviso",
                            f"Arrow com buff={kw.value.value} < 0.25 (sobre ponto/rótulo)")
                    if name == "next_to" and kw.value.value < 0.15:
                        add(node.lineno, "ROT002", "aviso",
                            f"next_to com buff={kw.value.value} < 0.15 (rótulo colado)")

            # ANC001/ANC002: referência de pontos por âncoras nomeadas
            if name == "move_to" and node.args:
                destino = node.args[0]
                ponto = _avaliar_ponto(destino)
                if isinstance(ponto, tuple) and (
                        abs(ponto[0]) > AREA_X
                        or not AREA_BASE <= ponto[1] <= AREA_TOPO):
                    add(node.lineno, "ANC002", "erro",
                        f"move_to para ({ponto[0]:.2f}, {ponto[1]:.2f}) fora "
                        f"da área segura |x|<={AREA_X}, "
                        f"y em [{AREA_BASE}, {AREA_TOPO}] (crop/legenda do reel)")
                elif _coordenada_solta(destino):
                    seg = ast.get_source_segment(src, destino) or "?"
                    add(node.lineno, "ANC001", "aviso",
                        f"move_to({seg}) é coordenada solta; posicionar por "
                        "âncora (ESQ/MEIO_ESQ/CENTRO/MEIO_DIR/DIR, "
                        "LINHA_TITULO/LINHA_BASE) ou relação "
                        "(next_to/align_to/arrange)")

            # ROT001: coleta de rótulos
            if name in ("Text", "rotulo") and node.args:
                for s in strings_in(node.args[0]):
                    txt = s.value.strip()
                    if 1 < len(txt) <= 40:
                        label_strings[txt] += 1
                        label_lines.setdefault(txt, s.lineno)

        for child in ast.iter_child_nodes(node):
            visit(child, in_loop, loop_assigned)

    visit(tree, False)

    for txt, count in label_strings.items():
        if count > 1:
            add(label_lines[txt], "ROT001", "aviso",
                f"rótulo duplicado {count}x na cena: {txt!r}")

    return sorted(out, key=lambda f: (f.line, f.code))


def collect(paths: list[str]) -> tuple[list[Path], Path]:
    if paths:
        files: list[Path] = []
        for p in paths:
            pp = Path(p)
            files += sorted(pp.rglob("*.py")) if pp.is_dir() else [pp]
        return files, Path.cwd()
    # padrão: scenes/*/*.py ao lado de tools/ (raiz da série) ou no cwd
    for base in (Path(__file__).resolve().parent.parent, Path.cwd()):
        scenes = base / "scenes"
        if scenes.is_dir():
            return sorted(scenes.glob("*/*.py")), base
    return [], Path.cwd()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*", help="arquivos/pastas (padrão: scenes/*/*.py)")
    ap.add_argument("--md", metavar="ARQUIVO", help="grava relatório Markdown")
    ap.add_argument("--json", action="store_true", help="saída JSON")
    args = ap.parse_args()

    files, root = collect(args.paths)
    findings: list[Finding] = []
    for f in files:
        findings += lint_file(f, root)

    errors = [f for f in findings if f.severity == "erro"]
    warnings = [f for f in findings if f.severity == "aviso"]
    by_code = Counter(f.code for f in findings)
    dirty = {f.file for f in findings}

    if args.json:
        print(json.dumps({"files": len(files), "findings": [asdict(f) for f in findings]},
                         ensure_ascii=False, indent=2))
    else:
        for f in findings:
            print(f"{f.file}:{f.line}: {f.severity.upper()} {f.code} {f.message}")
        print(f"\n{len(files)} cenas, {len(dirty)} com achados: "
              f"{len(errors)} erros, {len(warnings)} avisos")
        for code, n in sorted(by_code.items()):
            print(f"  {code}: {n}")

    if args.md:
        lines = ["# Relatório do lint de cenas", "",
                 f"{len(files)} cenas analisadas, {len(dirty)} com achados: "
                 f"**{len(errors)} erros**, {len(warnings)} avisos.", "",
                 "| Código | Ocorrências |", "|---|---|"]
        lines += [f"| {c} | {n} |" for c, n in sorted(by_code.items())]
        lines += ["", "| Arquivo:linha | Severidade | Código | Mensagem |",
                  "|---|---|---|---|"]
        lines += [f"| `{f.file}:{f.line}` | {f.severity} | {f.code} | {f.message} |"
                  for f in findings]
        Path(args.md).write_text("\n".join(lines) + "\n", encoding="utf-8")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
