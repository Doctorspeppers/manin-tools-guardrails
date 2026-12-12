"""Testes do validador geométrico com os erros reais caçados em revisão
(Pepper, 2026-12-11) reconstruídos, mais uma cena limpa.

Rodar: python3 -m pytest tests/  (ou python3 tests/test_validar_geometria.py)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from validar_geometria import validar_cena  # noqa: E402

CAB = "from manim import *\nimport numpy as np\n"

RECURSAO_ANTIGA = CAB + '''
class R(Scene):
    def construct(self):
        cont = Text("agentes: 4", font_size=40).move_to(DOWN * 1.2)
        self.play(FadeIn(cont))
        novo = Text("agentes: 13 · próximo nível: 40",
                    font_size=40, color=RED).move_to(DOWN * 1.2)
        self.play(FadeIn(novo))
        self.wait(1)
'''

GAN_ANTIGA = CAB + '''
def caixa(texto, cor=BLUE, largura=3.2, altura=1.6, fs=30):
    t = Text(texto, font_size=fs)
    r = RoundedRectangle(width=max(largura, t.width + 0.7),
                         height=altura, color=cor)
    t.move_to(r.get_center())
    return VGroup(r, t)

class G(Scene):
    def construct(self):
        gerador = caixa("gerador G\\n(o falsificador)", cor=RED)
        gerador.move_to(LEFT * 2.2 + DOWN * 0.9)
        trilho = Rectangle(width=5.2, height=0.42)
        trilho.move_to(LEFT * 2.6 + DOWN * 2.45)
        marca = Dot(trilho.get_left() + RIGHT * 2.6, radius=0.16)
        self.play(FadeIn(gerador), FadeIn(trilho), FadeIn(marca))
        t_meio = Text("equilíbrio: D = 1/2", font_size=32, color=GREEN)
        t_meio.next_to(marca, UP, buff=0.35)  # cai sobre o gerador
        self.play(FadeIn(t_meio))
        self.wait(1)
'''

JEPA_ANTIGA = CAB + '''
class J(Scene):
    def construct(self):
        objetivo = Dot(RIGHT * 4.8 + UP * 1.75, radius=0.16)
        olab = Text("imagem-objetivo", font_size=30, color=GREEN)
        olab.move_to(RIGHT * 4.8 + UP * 1.75)  # sobre o ponto
        self.play(FadeIn(objetivo), FadeIn(olab))
        self.wait(1)
'''

CENA_LIMPA = CAB + '''
class L(Scene):
    def construct(self):
        t = Text("título limpo", font_size=36).move_to(UP * 2)
        p = Dot(LEFT * 2, radius=0.1)
        rot = Text("ponto", font_size=28).next_to(p, UP, buff=0.3)
        s = Arrow(LEFT * 1, RIGHT * 2, buff=0.1)
        self.play(FadeIn(t), FadeIn(p), FadeIn(rot), FadeIn(s))
        self.wait(1)
'''


def _tipos(codigo):
    return {a["tipo"] for a in validar_cena(codigo)}


def test_recursao_contador_sobreposto():
    assert "GEO001" in _tipos(RECURSAO_ANTIGA)


def test_gan_equilibrio_sobre_caixa():
    assert "GEO003" in _tipos(GAN_ANTIGA)


def test_jepa_rotulo_sobre_ponto():
    assert "GEO005" in _tipos(JEPA_ANTIGA)


def test_cena_limpa_sem_erros():
    achados = validar_cena(CENA_LIMPA)
    assert [a for a in achados if a["severidade"] == "erro"] == []


def test_fora_da_tela_e_seta_curta():
    codigo = CAB + '''
class F(Scene):
    def construct(self):
        fora = Text("vazando da tela para a direita",
                    font_size=34).move_to(RIGHT * 6.2)
        s = Arrow(LEFT * 2, LEFT * 1.85, buff=0.0)
        self.play(FadeIn(fora), FadeIn(s))
        self.wait(1)
'''
    tipos = _tipos(codigo)
    assert "GEO006" in tipos and "GEO010" in tipos


if __name__ == "__main__":
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_"):
            fn()
            print("ok", nome)
