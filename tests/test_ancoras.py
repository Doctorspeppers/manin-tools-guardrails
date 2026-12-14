"""Testes do sistema de âncoras nomeadas (referência de pontos,
2026-12-14): módulo ancoras.py, regras ANC001/ANC002 do lint e
GEO013/GEO014 do validador geométrico.

Rodar: python3 -m pytest tests/  (ou python3 tests/test_ancoras.py)
"""
import math
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ancoras  # noqa: E402
from lint_cenas import lint_file  # noqa: E402
from validar_geometria import validar_cena  # noqa: E402

CAB = "from manim import *\nimport numpy as np\n"

# Cena mínima que passa nas outras regras do lint, para isolar ANC*.
CENA_BASE = '''
from manim import *
import numpy as np
config.pixel_width = 1920
config.pixel_height = 1080
config.frame_rate = 60

AREA_X = 6.2
AREA_TOPO = 3.35
AREA_BASE = -3.35
CENTRO = ORIGIN
ESQ = LEFT * 4.6
MEIO_ESQ = LEFT * 2.3
MEIO_DIR = RIGHT * 2.3
DIR = RIGHT * 4.6
LINHA_TITULO = 3.0
LINHA_BASE = -2.6

def abertura(scene, titulo, subtitulo=None):
    t = Text(titulo, font_size=44)
    scene.play(FadeIn(t))
    scene.play(FadeOut(t))

class C(Scene):
    def construct(self):
        abertura(self, "título")
        CORPO
'''


def _lint(corpo):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "cena.py"
        p.write_text(CENA_BASE.replace("CORPO", corpo), encoding="utf-8")
        return lint_file(p, Path(tmp))


def _codigos(corpo):
    return {f.code for f in _lint(corpo)}


# ------------------------------------------------------------- módulo
def test_constantes_iguais_ao_guia():
    assert ancoras.AREA_X == 6.2
    assert ancoras.AREA_TOPO == 3.35
    assert ancoras.AREA_BASE == -3.35
    assert ancoras.ESQ == -4.6
    assert ancoras.MEIO_ESQ == -2.3
    assert ancoras.CENTRO == 0.0
    assert ancoras.MEIO_DIR == 2.3
    assert ancoras.DIR == 4.6
    assert ancoras.LINHA_TITULO == 3.0
    assert ancoras.LINHA_BASE == -2.6


def test_area_segura_e_ponto():
    assert ancoras.dentro_area_segura(ancoras.ESQ, ancoras.LINHA_TITULO)
    assert not ancoras.dentro_area_segura(6.5, 0)
    assert not ancoras.dentro_area_segura(0, 3.6)
    assert ancoras.bbox_dentro_area_segura((-6.2, -3.35, 6.2, 3.35))
    assert not ancoras.bbox_dentro_area_segura((-6.3, -1, 0, 1))
    assert ancoras.ponto(ancoras.DIR, ancoras.LINHA_BASE) == (4.6, -2.6, 0.0)


def test_circulo_derivado_de_centro_e_raio():
    pts = ancoras.pontos_circulo((1.0, -0.5), raio=2.0, n=8)
    assert len(pts) == 8
    for x, y, z in pts:
        assert math.isclose(math.hypot(x - 1.0, y + 0.5), 2.0, abs_tol=1e-9)
        assert ancoras.dentro_area_segura(x, y)
    # ângulos uniformes: vizinhos equidistantes
    dists = [math.hypot(pts[i][0] - pts[i - 1][0],
                        pts[i][1] - pts[i - 1][1]) for i in range(8)]
    assert all(math.isclose(d, dists[0], abs_tol=1e-9) for d in dists)


def test_bloco_manim_tem_os_mesmos_valores():
    bloco = ancoras.bloco_ancoras_manim()
    for trecho in ("AREA_X = 6.2", "AREA_TOPO = 3.35", "AREA_BASE = -3.35",
                   "ESQ = LEFT * 4.6", "MEIO_ESQ = LEFT * 2.3",
                   "MEIO_DIR = RIGHT * 2.3", "DIR = RIGHT * 4.6",
                   "LINHA_TITULO = 3.0", "LINHA_BASE = -2.6"):
        assert trecho in bloco, trecho


def test_eh_nome_ancora():
    assert ancoras.eh_nome_ancora("ESQ")
    assert ancoras.eh_nome_ancora("CENTRO_FAIRCHILD")
    assert not ancoras.eh_nome_ancora("centro_y")
    assert not ancoras.eh_nome_ancora("LEFT")


# ------------------------------------------------------------- lint
def test_anc001_coordenada_solta_avisa():
    assert "ANC001" in _codigos(
        'x = Text("oi", font_size=30).move_to([-4.9, -0.55, 0])')
    assert "ANC001" in _codigos(
        'x = Text("oi", font_size=30).move_to(LEFT * 3.1 + UP * 0.7)')
    assert "ANC001" in _codigos(
        'x = Text("oi", font_size=30).move_to(np.array([1.0, 2.0, 0]))')


def test_anc001_nao_acusa_ancora_nem_relacao():
    limpos = [
        'x = Text("oi", font_size=30).move_to(ESQ + UP * 1.2)',
        'x = Text("oi", font_size=30).move_to(DIR + UP * LINHA_BASE)',
        'x = Text("oi", font_size=30).move_to(CENTRO)',
        'x = Text("oi", font_size=30).move_to(ORIGIN)',
        'y = Text("a", font_size=30)\n        x = Text("oi", font_size=30).move_to(y.get_center())',
        'x = Text("oi", font_size=30).move_to(destino_calculado)',
        'x = Text("oi", font_size=30).move_to(CENTRO_CIRCULO + RIGHT * raio)',
    ]
    for corpo in limpos:
        assert "ANC001" not in _codigos(corpo), corpo
        assert "ANC002" not in _codigos(corpo), corpo


def test_anc002_fora_da_area_segura_e_erro():
    achados = _lint('x = Text("oi", font_size=30).move_to([6.8, 0, 0])')
    anc002 = [f for f in achados if f.code == "ANC002"]
    assert anc002 and anc002[0].severity == "erro"
    assert "ANC002" in _codigos(
        'x = Text("oi", font_size=30).move_to(UP * 3.8)')
    # âncora derivada que sai da área também é erro, não só solta
    assert "ANC002" in _codigos(
        'x = Text("oi", font_size=30).move_to(DIR + RIGHT * 2.0)')


def test_anc001_e_aviso_nao_erro():
    achados = _lint('x = Text("oi", font_size=30).move_to([1.0, 1.0, 0])')
    anc001 = [f for f in achados if f.code == "ANC001"]
    assert anc001 and anc001[0].severity == "aviso"


# ------------------------------------------------------------- validador
def test_geo013_fora_da_area_segura_dentro_da_tela():
    codigo = CAB + '''
class F(Scene):
    def construct(self):
        # x=6,6 está dentro da tela (7,11) mas fora da área segura (6,2)
        t = Text("na faixa do crop", font_size=30).move_to(RIGHT * 5.6)
        self.play(FadeIn(t))
        self.wait(1)
'''
    tipos = {a["tipo"] for a in validar_cena(codigo)}
    assert "GEO013" in tipos
    assert "GEO006" not in tipos


def test_geo014_encostando_no_limite_da_area():
    codigo = CAB + '''
class F(Scene):
    def construct(self):
        t = Text("perto do limite", font_size=30)
        t.move_to(RIGHT * (6.2 - t.width / 2 - 0.05))
        self.play(FadeIn(t))
        self.wait(1)
'''
    tipos = {a["tipo"] for a in validar_cena(codigo)}
    assert "GEO014" in tipos
    assert "GEO013" not in tipos


def test_cena_ancorada_sem_geo013_geo014():
    codigo = CAB + '''
ESQ = LEFT * 4.6
DIR = RIGHT * 4.6
LINHA_TITULO = 3.0
LINHA_BASE = -2.6

class F(Scene):
    def construct(self):
        a = Text("esquerda", font_size=30).move_to(ESQ + UP * LINHA_TITULO)
        b = Text("direita", font_size=30).move_to(DIR + UP * LINHA_BASE)
        self.play(FadeIn(a), FadeIn(b))
        self.wait(1)
'''
    tipos = {a["tipo"] for a in validar_cena(codigo)}
    assert "GEO013" not in tipos and "GEO014" not in tipos


if __name__ == "__main__":
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_"):
            fn()
            print("ok", nome)
