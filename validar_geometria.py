#!/usr/bin/env python3
"""Validação geométrica de cenas Manim por proporção da tela.

Complemento ao lint estático (lint_cenas.py): aqui a cena é EXECUTADA
com um stub leve do manim (sem renderizar), registrando a bounding box
de cada elemento visível a cada beat (play/wait). Sobre essas caixas,
em unidades da tela (14,222 x 8,0; x em [-7,111, 7,111], y em [-4, 4]),
checa os guardrails geométricos do GUIA-DE-CENAS.md que o lint não vê:

  GEO001 erro   texto sobre texto (sobreposição substancial)
  GEO002 aviso  texto encostando em texto (sobreposição menor)
  GEO003 erro   texto cruzando a borda de uma caixa (straddle) ou
                vazando dela — ex.: "equilíbrio" sobre o gerador (GAN)
  GEO004 aviso  texto dentro de caixa mas sem margem interna
  GEO005 erro   rótulo sobre ponto (ponto dentro da caixa do texto)
                — ex.: "imagem-objetivo" sobre o marcador (JEPA)
  GEO006 erro   elemento fora da tela
  GEO007 aviso  texto colado na borda da tela (margem < 0,10)
  GEO008 erro   caixas sobrepostas
  GEO009 aviso  respiro entre caixas vizinhas < 0,25
  GEO010 erro   seta curta demais (< 0,18: só a ponta)
  GEO011 aviso  seta curta (< 0,32)
  GEO012 aviso  rótulo cruzado por seta
  GEO013 erro   elemento fora da área segura das âncoras nomeadas
                (|x| > AREA_X ou y fora de [AREA_BASE, AREA_TOPO]),
                mas ainda dentro da tela: o crop lateral do reel
                corta ou título/legenda cobre — ver ancoras.py
  GEO014 aviso  elemento encostando no limite da área segura
                (margem < 0,10 para AREA_X/AREA_TOPO/AREA_BASE)
  GEO099 info   cena não avaliável pelo stub (exceção ao executar)

Uso como função:
    from validar_geometria import validar_cena
    achados = validar_cena("scenes/vaes-e-gans/05-o-jogo-da-gan.py")
    achados = validar_cena(codigo_fonte_str)

Uso como CLI:
    python3 tools/validar_geometria.py [caminho ...] [--md rel.md] [--json]

Sem caminho, varre scenes/*/*.py a partir da raiz da série.
Sai com código 1 se houver achado de severidade "erro".

IMPORTANTE (Pepper, 2026-12-11): achado não é veredito. O código pode
estar "errado" e a cena certa (sobreposição intencional, elemento que
sai antes, aproximação de fonte do stub). Analise caso a caso e
confirme no frame renderizado antes de corrigir.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import re
import sys
import types
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- tela
FRAME_W = 14.2222          # 1920x1080 em unidades manim (16:9, altura 8)
FRAME_H = 8.0
HX, HY = FRAME_W / 2, FRAME_H / 2

# Área segura das âncoras nomeadas (referência de pontos, 2026-12-14):
# dentro da tela não basta, o diagrama vive em |x| <= AREA_X e
# y em [AREA_BASE, AREA_TOPO] por causa do crop e das faixas do reel.
try:
    from ancoras import AREA_BASE, AREA_TOPO, AREA_X
except ImportError:  # validador copiado sozinho, sem o módulo ao lado
    AREA_X, AREA_TOPO, AREA_BASE = 6.2, 3.35, -3.35


# ---------------------------------------------------------------- vetor
class Vec:
    """Vetor 3D mínimo compatível com o uso das cenas (LEFT*3 + UP*2,
    soma com np.array, indexação, iteração)."""
    __slots__ = ("x", "y", "z")

    def __init__(self, x=0.0, y=0.0, z=0.0):
        if isinstance(x, Vec):
            x, y, z = x.x, x.y, x.z
        elif isinstance(x, (list, tuple)) or hasattr(x, "__len__") and not isinstance(x, str):
            v = list(x)
            x, y, z = (v + [0.0, 0.0, 0.0])[:3]
        self.x, self.y, self.z = float(x), float(y), float(z)

    def __add__(self, o):
        o = Vec(o)
        return Vec(self.x + o.x, self.y + o.y, self.z + o.z)

    __radd__ = __add__

    def __sub__(self, o):
        o = Vec(o)
        return Vec(self.x - o.x, self.y - o.y, self.z - o.z)

    def __rsub__(self, o):
        return Vec(o) - self

    def __mul__(self, k):
        return Vec(self.x * k, self.y * k, self.z * k)

    __rmul__ = __mul__

    def __truediv__(self, k):
        return Vec(self.x / k, self.y / k, self.z / k)

    def __neg__(self):
        return Vec(-self.x, -self.y, -self.z)

    def __getitem__(self, i):
        return (self.x, self.y, self.z)[i]

    def __iter__(self):
        return iter((self.x, self.y, self.z))

    def __len__(self):
        return 3

    def __array__(self, dtype=None):
        import numpy as np
        return np.array([self.x, self.y, self.z], dtype=dtype)

    def __repr__(self):
        return f"Vec({self.x:.2f},{self.y:.2f})"


def _vec(p):
    if isinstance(p, Mobject):
        return p.get_center()
    return Vec(p)


# ------------------------------------------------------- medição de texto
_FONT_CACHE = {}


def _medir_texto(texto, fs):
    """Largura/altura aproximadas de um Text do manim, em unidades.

    Calibrado contra frames 1080p das cenas reais: o Pango do manim
    rende ~1,4x a largura do DejaVuSans no mesmo font_size, e
    1 unidade = 135 px. Altura de linha ~0,0135*fs."""
    linhas = str(texto).split("\n") or [""]
    try:
        from PIL import ImageFont
        fonte = _FONT_CACHE.get(int(fs))
        if fonte is None:
            fonte = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", int(fs))
            _FONT_CACHE[int(fs)] = fonte
        largura = max(fonte.getlength(l) for l in linhas) * 1.4 / 135.0
    except Exception:
        largura = max(len(l) for l in linhas) * fs * 0.0088
    altura = len(linhas) * fs * 0.0135
    if len(linhas) > 1:
        altura *= 1.12
    return largura, altura


def _medir_mathtex(tex, fs=48):
    limpo = re.sub(r"\\[a-zA-Z]+", "x", str(tex))
    limpo = re.sub(r"[{}$^_\\]", "", limpo)
    return max(0.3, len(limpo) * 0.16 * (fs / 48.0)), 0.45 * (fs / 48.0)


# ---------------------------------------------------------------- mobject
class _Animate:
    """Proxy de .animate: aplica o método já (estado final do beat)."""
    def __init__(self, obj):
        self._obj = obj

    def __getattr__(self, nome):
        def aplicar(*a, **kw):
            metodo = getattr(self._obj, nome, None)
            if callable(metodo):
                metodo(*a, **kw)
            return Anim("animate", self._obj)
        return aplicar


class Mobject:
    def __init__(self, kind="forma", label="", cx=0.0, cy=0.0, w=0.0, h=0.0):
        self.kind = kind
        self.label = label
        self.cx, self.cy, self.w, self.h = float(cx), float(cy), float(w), float(h)
        self.children = []
        self.parent = None
        self.seg = None          # (Vec, Vec) para linha/seta
        self.points = []         # pontos de curva/polígono

    # -- geometria derivada
    @property
    def width(self):
        if self.children:
            bb = self._bbox()
            return bb[2] - bb[0]
        return self.w

    @property
    def height(self):
        if self.children:
            bb = self._bbox()
            return bb[3] - bb[1]
        return self.h

    def _bbox(self):
        if self.children:
            bbs = [c._bbox() for c in self.children]
            return (min(b[0] for b in bbs), min(b[1] for b in bbs),
                    max(b[2] for b in bbs), max(b[3] for b in bbs))
        if self.points:
            xs = [p.x for p in self.points]
            ys = [p.y for p in self.points]
            return min(xs), min(ys), max(xs), max(ys)
        if self.seg:
            (a, b) = self.seg
            return (min(a.x, b.x), min(a.y, b.y),
                    max(a.x, b.x), max(a.y, b.y))
        return (self.cx - self.w / 2, self.cy - self.h / 2,
                self.cx + self.w / 2, self.cy + self.h / 2)

    def get_center(self):
        bb = self._bbox()
        return Vec((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)

    def get_left(self):
        bb = self._bbox()
        return Vec(bb[0], (bb[1] + bb[3]) / 2)

    def get_right(self):
        bb = self._bbox()
        return Vec(bb[2], (bb[1] + bb[3]) / 2)

    def get_top(self):
        bb = self._bbox()
        return Vec((bb[0] + bb[2]) / 2, bb[3])

    def get_bottom(self):
        bb = self._bbox()
        return Vec((bb[0] + bb[2]) / 2, bb[1])

    def get_x(self):
        return self.get_center().x

    def get_y(self):
        return self.get_center().y

    def get_start(self):
        return self.seg[0] if self.seg else self.get_left()

    def get_end(self):
        return self.seg[1] if self.seg else self.get_right()

    def get_corner(self, direcao):
        bb = self._bbox()
        d = Vec(direcao)
        return Vec(bb[2] if d.x > 0 else bb[0], bb[3] if d.y > 0 else bb[1])

    # -- transformações
    def _deslocar(self, dx, dy):
        if self.children:
            for c in self.children:
                c._deslocar(dx, dy)
        self.cx += dx
        self.cy += dy
        if self.seg:
            self.seg = (self.seg[0] + Vec(dx, dy), self.seg[1] + Vec(dx, dy))
        self.points = [p + Vec(dx, dy) for p in self.points]

    def move_to(self, ponto, aligned_edge=None):
        alvo = _vec(ponto)
        centro = self.get_center()
        dx, dy = alvo.x - centro.x, alvo.y - centro.y
        if aligned_edge is not None:
            d = Vec(aligned_edge)
            bb = self._bbox()
            if d.x < 0:
                dx = alvo.x - bb[0]
            elif d.x > 0:
                dx = alvo.x - bb[2]
            if d.y < 0:
                dy = alvo.y - bb[1]
            elif d.y > 0:
                dy = alvo.y - bb[3]
        self._deslocar(dx, dy)
        return self

    def shift(self, *deltas):
        for d in deltas:
            v = Vec(d)
            self._deslocar(v.x, v.y)
        return self

    def next_to(self, outro, direcao=None, buff=0.25, aligned_edge=None, **kw):
        d = Vec(direcao) if direcao is not None else Vec(1, 0)
        ob = outro._bbox() if isinstance(outro, Mobject) else None
        oc = _vec(outro)
        ow = (ob[2] - ob[0]) if ob else 0.0
        oh = (ob[3] - ob[1]) if ob else 0.0
        alvo = Vec(oc.x + d.x * (ow / 2 + buff + self.width / 2),
                   oc.y + d.y * (oh / 2 + buff + self.height / 2))
        if aligned_edge is not None:
            e = Vec(aligned_edge)
            if e.x:
                alvo.x = oc.x + e.x * (ow / 2 - self.width / 2)
            if e.y:
                alvo.y = oc.y + e.y * (oh / 2 - self.height / 2)
        return self.move_to(alvo)

    def to_edge(self, edge, buff=0.5):
        d = Vec(edge)
        centro = self.get_center()
        alvo = Vec(centro.x, centro.y)
        if d.x:
            alvo.x = d.x * (HX - buff - self.width / 2)
        if d.y:
            alvo.y = d.y * (HY - buff - self.height / 2)
        return self.move_to(alvo)

    def to_corner(self, corner, buff=0.5):
        d = Vec(corner)
        return self.move_to(Vec(d.x * (HX - buff - self.width / 2),
                                d.y * (HY - buff - self.height / 2)))

    def align_to(self, outro, direcao):
        d = Vec(direcao)
        bb, ob = self._bbox(), outro._bbox()
        dx = dy = 0.0
        if d.x < 0:
            dx = ob[0] - bb[0]
        elif d.x > 0:
            dx = ob[2] - bb[2]
        if d.y < 0:
            dy = ob[1] - bb[1]
        elif d.y > 0:
            dy = ob[3] - bb[3]
        self._deslocar(dx, dy)
        return self

    def scale(self, fator, about_point=None, **kw):
        if isinstance(fator, (list, tuple)):
            fx, fy = fator[0], fator[1] if len(fator) > 1 else fator[0]
        else:
            fx = fy = float(fator)
        centro = _vec(about_point) if about_point is not None else self.get_center()
        if self.children:
            for c in self.children:
                cc = c.get_center()
                c.scale((fx, fy))
                c.move_to(Vec(centro.x + (cc.x - centro.x) * fx,
                              centro.y + (cc.y - centro.y) * fy))
        self.w *= fx
        self.h *= fy
        if self.seg:
            self.seg = tuple(Vec(centro.x + (p.x - centro.x) * fx,
                                 centro.y + (p.y - centro.y) * fy)
                             for p in self.seg)
        self.points = [Vec(centro.x + (p.x - centro.x) * fx,
                           centro.y + (p.y - centro.y) * fy)
                       for p in self.points]
        if not self.children and not self.seg and not self.points:
            self.cx = centro.x + (self.cx - centro.x) * fx
            self.cy = centro.y + (self.cy - centro.y) * fy
        return self

    def stretch_to_fit_width(self, w):
        if self.width:
            self.scale((w / self.width, 1.0))
        return self

    def stretch_to_fit_height(self, h):
        if self.height:
            self.scale((1.0, h / self.height))
        return self

    def set_width(self, w):
        return self.stretch_to_fit_width(w)

    def set_height(self, h):
        return self.stretch_to_fit_height(h)

    def rotate(self, angulo, **kw):
        if abs(math.sin(angulo)) > 0.7:
            self.w, self.h = self.h, self.w
        return self

    def put_start_and_end_on(self, a, b):
        self.seg = (Vec(a), Vec(b))
        self.points = []
        return self

    def set_points_smoothly(self, pontos):
        self.points = [Vec(p) for p in pontos]
        if self.kind == "forma":
            self.kind = "curva"
        return self

    def set_points_as_corners(self, pontos):
        return self.set_points_smoothly(pontos)

    def set_points(self, pontos):
        return self.set_points_smoothly(pontos)

    # -- grupo
    def add(self, *objs):
        for o in objs:
            if isinstance(o, Mobject):
                o.parent = self
                if o not in self.children:
                    self.children.append(o)
        return self

    def remove(self, *objs):
        for o in objs:
            if o in self.children:
                self.children.remove(o)
        return self

    def arrange(self, direcao=None, buff=0.25, aligned_edge=None, **kw):
        d = Vec(direcao) if direcao is not None else Vec(1, 0)
        if not self.children:
            return self
        centro = self.get_center()
        # posiciona em sequência a partir da origem, depois recentra
        cursor = 0.0
        for c in self.children:
            tamanho = c.width if abs(d.x) >= abs(d.y) else c.height
            pos = cursor + tamanho / 2
            c.move_to(Vec(d.x * pos, d.y * pos))
            cursor += tamanho + buff
        bb = self._bbox()
        self._deslocar(centro.x - (bb[0] + bb[2]) / 2,
                       centro.y - (bb[1] + bb[3]) / 2)
        return self

    def arrange_in_grid(self, rows=None, cols=None, buff=0.25, **kw):
        n = len(self.children)
        cols = cols or math.ceil(math.sqrt(n)) or 1
        rows = rows or math.ceil(n / cols)
        centro = self.get_center()
        cw = max([c.width for c in self.children] + [0.1])
        ch = max([c.height for c in self.children] + [0.1])
        bx = buff[0] if isinstance(buff, (list, tuple)) else buff
        by = buff[1] if isinstance(buff, (list, tuple)) and len(buff) > 1 else bx
        for i, c in enumerate(self.children):
            r, col = divmod(i, cols)
            c.move_to(Vec((col - (cols - 1) / 2) * (cw + bx),
                          ((rows - 1) / 2 - r) * (ch + by)))
        bb = self._bbox()
        self._deslocar(centro.x - (bb[0] + bb[2]) / 2,
                       centro.y - (bb[1] + bb[3]) / 2)
        return self

    def copy(self):
        novo = copy.deepcopy(self)
        novo.parent = None
        return novo

    @property
    def animate(self):
        return _Animate(self)

    def __getitem__(self, i):
        if isinstance(i, slice):
            g = VGroup(*self.children[i])
            return g
        return self.children[i]

    def __setitem__(self, i, obj):
        obj.parent = self
        self.children[i] = obj

    def c2p(self, x, y=0, z=0):
        centro = self.get_center()
        return Vec(centro.x + x, centro.y + y)

    coords_to_point = c2p

    def __iter__(self):
        return iter(self.children)

    def __len__(self):
        return len(self.children)

    # -- cosméticos / genéricos: não afetam geometria
    def set_color(self, *a, **kw):
        return self

    def set_fill(self, *a, **kw):
        return self

    def set_stroke(self, *a, **kw):
        return self

    def set_opacity(self, *a, **kw):
        return self

    def set_z_index(self, *a, **kw):
        return self

    def __repr__(self):
        return f"<{self.kind}:{self.label[:24]}>"


class VGroup(Mobject):
    def __init__(self, *objs, **kw):
        super().__init__(kind="grupo")
        self.add(*objs)


# ---------------------------------------------------------------- animação
class Anim:
    def __init__(self, tipo, obj=None, outro=None, filhos=None):
        self.tipo, self.obj, self.outro = tipo, obj, outro
        self.filhos = filhos or []

    def __getattr__(self, nome):
        # encadeamento cosmético: FadeIn(x).set_color(...) etc.
        return lambda *a, **kw: self

    def aplicar(self, scene):
        if self.tipo == "grupo":
            for f in self.filhos:
                if isinstance(f, Anim):
                    f.aplicar(scene)
            return
        if self.obj is None:
            return
        if self.tipo in ("entra", "animate", "indica"):
            scene._mostrar(self.obj)
        elif self.tipo == "sai":
            scene._esconder(self.obj)
        elif self.tipo == "transforma" and self.outro is not None:
            _adotar(self.obj, self.outro)
            scene._mostrar(self.obj)
        elif self.tipo == "move_along" and self.outro is not None:
            fim = self.outro.get_end()
            self.obj.move_to(fim)
            scene._mostrar(self.obj)


def _adotar(destino, fonte):
    """Transform: destino assume a geometria/rótulo da fonte."""
    destino.kind, destino.label = fonte.kind, fonte.label
    destino.cx, destino.cy = fonte.cx, fonte.cy
    destino.w, destino.h = fonte.w, fonte.h
    destino.seg = copy.deepcopy(fonte.seg)
    destino.points = copy.deepcopy(fonte.points)
    destino.children = copy.deepcopy(fonte.children)
    for c in destino.children:
        c.parent = destino


def _anim_entra(obj=None, *a, **kw):
    return Anim("entra", obj)


def _anim_sai(obj=None, *a, **kw):
    return Anim("sai", obj)


def _anim_transforma(a=None, b=None, *args, **kw):
    return Anim("transforma", a, b)


def _anim_grupo(*anims, **kw):
    filhos = []
    for a in anims:
        if isinstance(a, (list, tuple)):
            filhos.extend(a)
        else:
            filhos.append(a)
    return Anim("grupo", filhos=filhos)


# ---------------------------------------------------------------- cena
@dataclass
class Achado:
    tipo: str
    severidade: str            # erro | aviso | info
    elementos: list
    beat: int = 0
    tempo: float = 0.0
    detalhe: str = ""
    ocorrencias: int = 1
    arquivo: str = ""


class Scene:
    def __init__(self, *a, **kw):
        self._visiveis = []        # mobjects de topo visíveis
        self._ocultos = set()      # ids escondidos explicitamente
        self._beat = 0
        self._tempo = 0.0
        self.achados = []
        self._vistos = {}

    # visibilidade
    def _mostrar(self, obj):
        if not isinstance(obj, Mobject):
            return
        def desocultar(o):
            self._ocultos.discard(id(o))
            for c in o.children:
                desocultar(c)
        desocultar(obj)
        if obj not in self._visiveis and obj.parent is None:
            self._visiveis.append(obj)
        elif obj.parent is not None:
            raiz = obj
            while raiz.parent is not None:
                raiz = raiz.parent
            if raiz not in self._visiveis:
                self._visiveis.append(raiz)

    def _esconder(self, obj):
        if not isinstance(obj, Mobject):
            return
        def ocultar(o):
            self._ocultos.add(id(o))
            for c in o.children:
                ocultar(c)
        ocultar(obj)
        if obj in self._visiveis:
            self._visiveis.remove(obj)

    def add(self, *objs):
        for o in objs:
            self._mostrar(o)
        return self

    def remove(self, *objs):
        for o in objs:
            self._esconder(o)
        return self

    def add_fixed_in_frame_mobjects(self, *objs):
        return self.add(*objs)

    def remove_fixed_in_frame_mobjects(self, *objs):
        return self.remove(*objs)

    def set_camera_orientation(self, *a, **kw):
        pass

    def play(self, *anims, run_time=1.0, **kw):
        for a in anims:
            if isinstance(a, Anim):
                a.aplicar(self)
            elif isinstance(a, Mobject):
                self._mostrar(a)
        self._beat += 1
        self._tempo += float(run_time or 1.0)
        self._checar()
        return self

    def wait(self, tempo=1.0, **kw):
        self._tempo += float(tempo or 0.0)
        self._checar()
        return self

    # coleta de folhas visíveis
    def _folhas(self):
        folhas = []

        def descer(obj, ancestrais):
            if id(obj) in self._ocultos:
                return
            if obj.children:
                for c in obj.children:
                    descer(c, ancestrais + (obj,))
            else:
                folhas.append((obj, ancestrais))

        for o in self._visiveis:
            descer(o, ())
        return folhas

    def _registrar(self, tipo, severidade, elementos, detalhe):
        chave = (tipo, tuple(sorted(elementos)))
        if chave in self._vistos:
            self._vistos[chave].ocorrencias += 1
            return
        achado = Achado(tipo, severidade, list(elementos),
                        beat=self._beat, tempo=round(self._tempo, 1),
                        detalhe=detalhe)
        self._vistos[chave] = achado
        self.achados.append(achado)

    def _checar(self):
        folhas = self._folhas()
        itens = []
        for obj, anc in folhas:
            bb = obj._bbox()
            if bb[2] - bb[0] <= 0 and bb[3] - bb[1] <= 0:
                continue
            itens.append((obj, anc, bb))

        def rotulo(obj):
            return obj.label or obj.kind

        def parentes(a, anc_a, b, anc_b):
            """True se o par é estrutural (texto da própria caixa etc.)."""
            if a is b:
                return True
            if a in anc_b or b in anc_a:
                return True
            # irmãos num grupo pequeno = caixa+texto, chip, etc.
            if a.parent is not None and a.parent is b.parent \
                    and len(a.parent.children) <= 3:
                return True
            return False

        def inter(bb1, bb2):
            ox = min(bb1[2], bb2[2]) - max(bb1[0], bb2[0])
            oy = min(bb1[3], bb2[3]) - max(bb1[1], bb2[1])
            return ox, oy

        # -- fora da tela / colado na borda
        for obj, anc, bb in itens:
            if obj.kind in ("decorativo", "eixos", "3d"):
                continue
            if bb[0] < -HX - 0.03 or bb[2] > HX + 0.03 or \
                    bb[1] < -HY - 0.03 or bb[3] > HY + 0.03:
                self._registrar(
                    "GEO006", "erro", [rotulo(obj)],
                    f"bbox x[{bb[0]:.2f},{bb[2]:.2f}] y[{bb[1]:.2f},{bb[3]:.2f}] "
                    f"fora da tela x[-{HX:.2f},{HX:.2f}] y[-{HY:.0f},{HY:.0f}]")
            elif obj.kind == "texto" and (bb[0] < -HX + 0.10 or bb[2] > HX - 0.10
                                          or bb[1] < -HY + 0.10 or bb[3] > HY - 0.10):
                self._registrar("GEO007", "aviso", [rotulo(obj)],
                                "texto a menos de 0,10 da borda da tela")
            # -- área segura das âncoras (dentro da tela não basta)
            if obj.kind not in ("decorativo", "eixos", "3d"):
                fora_tela = (bb[0] < -HX - 0.03 or bb[2] > HX + 0.03
                             or bb[1] < -HY - 0.03 or bb[3] > HY + 0.03)
                if not fora_tela and (bb[0] < -AREA_X - 0.03
                                      or bb[2] > AREA_X + 0.03
                                      or bb[1] < AREA_BASE - 0.03
                                      or bb[3] > AREA_TOPO + 0.03):
                    self._registrar(
                        "GEO013", "erro", [rotulo(obj)],
                        f"bbox x[{bb[0]:.2f},{bb[2]:.2f}] "
                        f"y[{bb[1]:.2f},{bb[3]:.2f}] fora da área segura "
                        f"|x|<={AREA_X}, y em [{AREA_BASE}, {AREA_TOPO}] "
                        f"(crop/faixas do reel)")
                elif not fora_tela and obj.kind == "texto" and (
                        bb[0] < -AREA_X + 0.10 or bb[2] > AREA_X - 0.10
                        or bb[1] < AREA_BASE + 0.10
                        or bb[3] > AREA_TOPO - 0.10):
                    self._registrar(
                        "GEO014", "aviso", [rotulo(obj)],
                        "texto a menos de 0,10 do limite da área segura "
                        "das âncoras")

        textos = [(o, a, bb) for o, a, bb in itens if o.kind == "texto"]
        caixas = [(o, a, bb) for o, a, bb in itens if o.kind == "caixa"]
        pontos = [(o, a, bb) for o, a, bb in itens if o.kind == "ponto"]
        setas = [(o, a, bb) for o, a, bb in itens if o.kind == "seta"]

        # -- texto x texto
        for i in range(len(textos)):
            for j in range(i + 1, len(textos)):
                (o1, a1, bb1), (o2, a2, bb2) = textos[i], textos[j]
                if parentes(o1, a1, o2, a2):
                    continue
                ox, oy = inter(bb1, bb2)
                if ox <= 0.05 or oy <= 0.05:
                    continue
                if o1.label == o2.label and \
                        abs((bb1[0]+bb1[2]-bb2[0]-bb2[2])/2) < 0.2 and \
                        abs((bb1[1]+bb1[3]-bb2[1]-bb2[3])/2) < 0.2:
                    continue  # cópias de borrão/sombra, intencionais
                menor_h = min(bb1[3] - bb1[1], bb2[3] - bb2[1])
                if ox > 0.15 and oy > 0.45 * menor_h:
                    self._registrar(
                        "GEO001", "erro", [rotulo(o1), rotulo(o2)],
                        f"sobreposição de {ox:.2f}x{oy:.2f} unidades")
                elif ox > 0.10 and oy > 0.25 * menor_h:
                    self._registrar(
                        "GEO002", "aviso", [rotulo(o1), rotulo(o2)],
                        f"encostando: {ox:.2f}x{oy:.2f} unidades")

        # -- texto x caixa
        for o, anc, bb in textos:
            for c, anc_c, cb in caixas:
                if parentes(o, anc, c, anc_c):
                    continue
                ox, oy = inter(bb, cb)
                if ox <= 0.03 or oy <= 0.03:
                    continue
                area_texto = max(0.01, (bb[2] - bb[0]) * (bb[3] - bb[1]))
                dentro = bb[0] >= cb[0] and bb[2] <= cb[2] and \
                    bb[1] >= cb[1] and bb[3] <= cb[3]
                if dentro:
                    margem = min(bb[0] - cb[0], cb[2] - bb[2],
                                 bb[1] - cb[1], cb[3] - bb[3])
                    if margem < 0.08:
                        self._registrar(
                            "GEO004", "aviso", [rotulo(o), rotulo(c)],
                            f"texto dentro da caixa com margem de {margem:.2f}")
                    continue
                if ox * oy > 0.18 * area_texto:
                    self._registrar(
                        "GEO003", "erro", [rotulo(o), rotulo(c)],
                        f"texto cruza a borda da caixa "
                        f"({ox:.2f}x{oy:.2f} de interseção)")

        # -- texto x ponto
        for o, anc, bb in textos:
            for p, anc_p, pb in pontos:
                if parentes(o, anc, p, anc_p):
                    continue
                cx, cy = (pb[0] + pb[2]) / 2, (pb[1] + pb[3]) / 2
                if bb[0] < cx < bb[2] and bb[1] < cy < bb[3]:
                    raio = (pb[2] - pb[0]) / 2
                    em_caixa = o.parent is not None and any(
                        c.kind == "caixa" for c in o.parent.children)
                    self._registrar(
                        "GEO005",
                        "erro" if raio >= 0.09 and not em_caixa else "aviso",
                        [rotulo(o), rotulo(p)],
                        "ponto/marcador dentro da caixa do rótulo")

        # -- caixa x caixa (sobreposição e respiro)
        for i in range(len(caixas)):
            for j in range(i + 1, len(caixas)):
                (o1, a1, bb1), (o2, a2, bb2) = caixas[i], caixas[j]
                if parentes(o1, a1, o2, a2):
                    continue
                ox, oy = inter(bb1, bb2)
                contem = (bb1[0] <= bb2[0] and bb1[2] >= bb2[2] and
                          bb1[1] <= bb2[1] and bb1[3] >= bb2[3]) or \
                         (bb2[0] <= bb1[0] and bb2[2] >= bb1[2] and
                          bb2[1] <= bb1[1] and bb2[3] >= bb1[3])
                if contem:
                    continue  # moldura/painel contendo o chip: intencional
                if ox > 0.03 and oy > 0.03:
                    self._registrar(
                        "GEO008", "erro", [rotulo(o1), rotulo(o2)],
                        f"caixas sobrepostas {ox:.2f}x{oy:.2f}")
                elif oy > 0.10 and -0.25 < ox <= 0.03:
                    self._registrar(
                        "GEO009", "aviso", [rotulo(o1), rotulo(o2)],
                        f"respiro horizontal de {-ox:.2f} (< 0,25)")
                elif ox > 0.10 and -0.25 < oy <= 0.03:
                    self._registrar(
                        "GEO009", "aviso", [rotulo(o1), rotulo(o2)],
                        f"respiro vertical de {-oy:.2f} (< 0,25)")

        # -- setas curtas e rótulo cruzado por seta
        for s, anc_s, sb in setas:
            if s.seg:
                comprimento = math.hypot(s.seg[1].x - s.seg[0].x,
                                         s.seg[1].y - s.seg[0].y)
                if comprimento < 0.18:
                    self._registrar("GEO010", "erro", [rotulo(s)],
                                    f"seta com {comprimento:.2f} de comprimento")
                elif comprimento < 0.32:
                    self._registrar("GEO011", "aviso", [rotulo(s)],
                                    f"seta com {comprimento:.2f} de comprimento")
                for o, anc, bb in textos:
                    if parentes(o, anc, s, anc_s):
                        continue
                    # caixa do texto encolhida: só cruza se passar pelo miolo
                    mx = (bb[2] - bb[0]) * 0.15
                    my = (bb[3] - bb[1]) * 0.25
                    dentro = 0
                    for k in range(21):
                        t = k / 20
                        px = s.seg[0].x + (s.seg[1].x - s.seg[0].x) * t
                        py = s.seg[0].y + (s.seg[1].y - s.seg[0].y) * t
                        if bb[0] + mx < px < bb[2] - mx and \
                                bb[1] + my < py < bb[3] - my:
                            dentro += 1
                    if dentro >= 3:
                        self._registrar(
                            "GEO012", "aviso", [rotulo(o), rotulo(s)],
                            "seta atravessa o rótulo")


class ThreeDScene(Scene):
    pass


# ------------------------------------------------------- construtores stub
def Text(texto="", font_size=48, **kw):
    fs = kw.pop("size", font_size) or 48
    w, h = _medir_texto(texto, fs)
    return Mobject("texto", str(texto).replace("\n", " / ")[:48], w=w, h=h)


def MarkupText(texto="", font_size=48, **kw):
    limpo = re.sub(r"<[^>]+>", "", str(texto))
    return Text(limpo, font_size=font_size, **kw)


def Paragraph(*linhas, font_size=48, **kw):
    return Text("\n".join(str(l) for l in linhas), font_size=font_size)


def MathTex(*partes, font_size=48, **kw):
    w, h = _medir_mathtex("".join(str(p) for p in partes), font_size)
    return Mobject("texto", "MathTex:" + "".join(str(p) for p in partes)[:40],
                   w=w, h=h)


Tex = MathTex


def DecimalNumber(valor=0, num_decimal_places=2, **kw):
    return Text(f"{valor:.{num_decimal_places}f}", font_size=36)


def Integer(valor=0, **kw):
    return Text(str(int(valor)), font_size=36)


def Dot(ponto=None, radius=0.08, **kw):
    p = _vec(ponto) if ponto is not None else Vec()
    return Mobject("ponto", "ponto", p.x, p.y, 2 * radius, 2 * radius)


def _segmento(a, b, buff, kind, label):
    va, vb = _vec(a), _vec(b)
    d = vb - va
    comp = math.hypot(d.x, d.y)
    if comp > 0 and buff:
        corte = min(buff, comp / 2)
        u = d / comp
        va, vb = va + u * corte, vb - u * corte
    obj = Mobject(kind, label)
    obj.seg = (va, vb)
    return obj


def Arrow(a=None, b=None, buff=0.25, **kw):
    if a is None:
        a, b = Vec(-1, 0), Vec(1, 0)
    return _segmento(a, b, buff or 0, "seta", "seta")


def CurvedArrow(a=None, b=None, buff=0.0, **kw):
    return _segmento(Vec(-1, 0) if a is None else a,
                     Vec(1, 0) if b is None else b, buff or 0, "seta", "seta curva")


def Line(a=None, b=None, buff=0.0, **kw):
    return _segmento(Vec(-1, 0) if a is None else a,
                     Vec(1, 0) if b is None else b, buff or 0, "linha", "linha")


DashedLine = Line


def RoundedRectangle(width=2.0, height=1.0, **kw):
    return Mobject("caixa", "caixa", w=width, h=height)


def Rectangle(width=2.0, height=1.0, **kw):
    return Mobject("forma", "retângulo", w=width, h=height)


def Square(side_length=1.0, **kw):
    return Mobject("forma", "quadrado", w=side_length, h=side_length)


def Circle(radius=1.0, **kw):
    return Mobject("forma", "círculo", w=2 * radius, h=2 * radius)


def Ellipse(width=2.0, height=1.0, **kw):
    return Mobject("forma", "elipse", w=width, h=height)


def _poligono(pontos, label):
    obj = Mobject("forma", label)
    obj.points = [Vec(p) for p in pontos]
    return obj


def Polygon(*pontos, **kw):
    return _poligono(pontos, "polígono")


def Triangle(**kw):
    return _poligono([Vec(0, 0.6), Vec(-0.6, -0.4), Vec(0.6, -0.4)], "triângulo")


def RegularPolygon(n=6, radius=1.0, **kw):
    return _poligono([Vec(radius * math.cos(2 * math.pi * i / n),
                          radius * math.sin(2 * math.pi * i / n))
                      for i in range(n)], "polígono")


def Arc(radius=1.0, **kw):
    return Mobject("curva", "arco", w=2 * radius, h=radius)


def CubicBezier(a, b, c, d, **kw):
    obj = Mobject("curva", "curva")
    obj.points = [Vec(a), Vec(b), Vec(c), Vec(d)]
    return obj


def VMobject(**kw):
    return Mobject("curva", "curva")


def DashedVMobject(obj, **kw):
    novo = obj.copy()
    novo.kind = "linha"
    return novo


def SurroundingRectangle(obj, buff=0.1, **kw):
    bb = obj._bbox()
    return Mobject("decorativo", "destaque",
                   (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2,
                   bb[2] - bb[0] + 2 * buff, bb[3] - bb[1] + 2 * buff)


BackgroundRectangle = SurroundingRectangle


def Sphere(**kw):
    return Mobject("3d", "esfera", w=2, h=2)


def Surface(*a, **kw):
    return Mobject("3d", "superfície", w=4, h=3)


def ThreeDAxes(**kw):
    return Mobject("3d", "eixos3d", w=6, h=4)


class Axes(Mobject):
    def __init__(self, x_range=(-1, 1, 1), y_range=(-1, 1, 1),
                 x_length=6.0, y_length=4.0, **kw):
        super().__init__("eixos", "eixos", w=x_length, h=y_length)
        self.x_range, self.y_range = x_range, y_range
        self.x_length, self.y_length = x_length, y_length

    def c2p(self, x, y=0, z=0):
        centro = self.get_center()
        fx = (x - self.x_range[0]) / max(1e-9, self.x_range[1] - self.x_range[0])
        fy = (y - self.y_range[0]) / max(1e-9, self.y_range[1] - self.y_range[0])
        return Vec(centro.x + (fx - 0.5) * self.x_length,
                   centro.y + (fy - 0.5) * self.y_length)

    coords_to_point = c2p

    def plot(self, fn, x_range=None, **kw):
        xr = x_range or self.x_range
        obj = Mobject("curva", "curva do gráfico")
        obj.points = []
        for i in range(41):
            x = xr[0] + (xr[1] - xr[0]) * i / 40
            try:
                obj.points.append(self.c2p(x, fn(x)))
            except Exception:
                pass
        return obj

    def get_axis_labels(self, *a, **kw):
        return VGroup(Text("x", font_size=28), Text("y", font_size=28))

    def add_coordinates(self, *a, **kw):
        return self

    @property
    def x_axis(self):
        return self.get_x_axis()

    @property
    def y_axis(self):
        return self.get_y_axis()

    def get_x_axis(self):
        return Line(self.c2p(self.x_range[0], 0), self.c2p(self.x_range[1], 0))

    def get_y_axis(self):
        return Line(self.c2p(0, self.y_range[0]), self.c2p(0, self.y_range[1]))


class NumberLine(Mobject):
    def __init__(self, x_range=(-1, 1, 1), length=8.0, **kw):
        super().__init__("eixos", "reta numérica", w=length, h=0.3)
        self.x_range, self.length = x_range, length

    def n2p(self, x):
        centro = self.get_center()
        fx = (x - self.x_range[0]) / max(1e-9, self.x_range[1] - self.x_range[0])
        return Vec(centro.x + (fx - 0.5) * self.length, centro.y)

    c2p = n2p

    def add_numbers(self, *a, **kw):
        return self


class ValueTracker:
    def __init__(self, valor=0.0):
        self._v = float(valor)

    def get_value(self):
        return self._v

    def set_value(self, v):
        self._v = float(v)
        return self

    @property
    def animate(self):
        tracker = self

        class _A:
            def set_value(self, v):
                tracker.set_value(v)
                return Anim("indica", None)
        return _A()


class ManimColor:
    def __init__(self, *a, **kw):
        pass

    @classmethod
    def from_rgb(cls, rgb):
        return cls()

    @classmethod
    def from_hex(cls, h):
        return cls()


def interpolate_color(a, b, t):
    return a


def always_redraw(fn):
    try:
        return fn()
    except Exception:
        return Mobject("forma", "redraw")


def _generico(*a, **kw):
    """Fallback para construtores não modelados: forma de tamanho 1."""
    obj = Mobject("forma", "genérico", w=1.0, h=1.0)
    for arg in a:
        if isinstance(arg, Mobject):
            bb = arg._bbox()
            obj.cx, obj.cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
            obj.w, obj.h = bb[2] - bb[0], bb[3] - bb[1]
            break
    return obj


# ------------------------------------------------------------- módulo stub
_CORES = ["WHITE", "BLACK", "GREY", "GREY_A", "GREY_B", "GREY_C", "GREY_D",
          "GREY_E", "GRAY", "BLUE", "BLUE_A", "BLUE_B", "BLUE_C", "BLUE_D",
          "BLUE_E", "GREEN", "GREEN_A", "GREEN_B", "GREEN_C", "GREEN_D",
          "GREEN_E", "RED", "RED_A", "RED_B", "RED_C", "RED_D", "RED_E",
          "YELLOW", "YELLOW_A", "YELLOW_B", "YELLOW_C", "YELLOW_D",
          "YELLOW_E", "ORANGE", "PINK", "PURPLE", "PURPLE_A", "PURPLE_B",
          "PURPLE_C", "PURPLE_D", "PURPLE_E", "TEAL", "TEAL_A", "TEAL_B",
          "TEAL_C", "TEAL_D", "TEAL_E", "GOLD", "MAROON", "LIGHT_GREY",
          "DARK_GREY", "LIGHT_BROWN", "DARK_BROWN"]


def _modulo_manim_stub():
    mod = types.ModuleType("manim")
    simbolos = {
        "Scene": Scene, "ThreeDScene": ThreeDScene, "Mobject": Mobject,
        "VMobject": VMobject, "VGroup": VGroup, "Text": Text,
        "MarkupText": MarkupText, "Paragraph": Paragraph,
        "MathTex": MathTex, "Tex": Tex, "DecimalNumber": DecimalNumber,
        "Integer": Integer, "Dot": Dot, "Arrow": Arrow,
        "CurvedArrow": CurvedArrow, "Line": Line, "DashedLine": DashedLine,
        "RoundedRectangle": RoundedRectangle, "Rectangle": Rectangle,
        "Square": Square, "Circle": Circle, "Ellipse": Ellipse,
        "Polygon": Polygon, "Triangle": Triangle,
        "RegularPolygon": RegularPolygon, "Arc": Arc,
        "CubicBezier": CubicBezier, "DashedVMobject": DashedVMobject,
        "SurroundingRectangle": SurroundingRectangle,
        "BackgroundRectangle": BackgroundRectangle, "Sphere": Sphere,
        "Surface": Surface, "ThreeDAxes": ThreeDAxes, "Axes": Axes,
        "NumberLine": NumberLine, "ValueTracker": ValueTracker,
        "ManimColor": ManimColor, "interpolate_color": interpolate_color,
        "always_redraw": always_redraw,
        "FadeIn": _anim_entra, "Create": _anim_entra, "Write": _anim_entra,
        "GrowArrow": _anim_entra, "GrowFromEdge": _anim_entra,
        "DrawBorderThenFill": _anim_entra, "FadeOut": _anim_sai,
        "Transform": _anim_transforma, "FadeTransform": _anim_transforma,
        "ReplacementTransform": _anim_transforma,
        "TransformFromCopy": _anim_transforma,
        "Indicate": lambda o=None, *a, **kw: Anim("indica", o),
        "Circumscribe": lambda o=None, *a, **kw: Anim("indica", o),
        "Flash": lambda o=None, *a, **kw: Anim("indica", o),
        "Wiggle": lambda o=None, *a, **kw: Anim("indica", o),
        "LaggedStart": _anim_grupo, "Succession": _anim_grupo,
        "AnimationGroup": _anim_grupo,
        "MoveAlongPath": lambda o=None, p=None, *a, **kw: Anim("move_along", o, p),
        "Rotate": lambda o=None, *a, **kw: Anim("indica", o),
        "ORIGIN": Vec(0, 0), "UP": Vec(0, 1), "DOWN": Vec(0, -1),
        "LEFT": Vec(-1, 0), "RIGHT": Vec(1, 0), "OUT": Vec(0, 0, 1),
        "IN": Vec(0, 0, -1), "UL": Vec(-1, 1), "UR": Vec(1, 1),
        "DL": Vec(-1, -1), "DR": Vec(1, -1),
        "PI": math.pi, "TAU": math.tau, "DEGREES": math.pi / 180,
        "config": types.SimpleNamespace(pixel_width=1920, pixel_height=1080,
                                        frame_rate=60),
        "smooth": lambda t: t, "linear": lambda t: t,
        "there_and_back": lambda t: t,
    }
    for cor in _CORES:
        simbolos[cor] = cor
    for nome, valor in simbolos.items():
        setattr(mod, nome, valor)
    mod.__all__ = list(simbolos)
    return mod


# ------------------------------------------------------------- API pública
def validar_cena(caminho_ou_codigo) -> list:
    """Valida uma cena (caminho .py ou código-fonte) e devolve a lista
    de achados como dicts: tipo, severidade, elementos, beat, tempo,
    detalhe, ocorrencias, arquivo."""
    arquivo = ""
    if isinstance(caminho_ou_codigo, Path) or (
            isinstance(caminho_ou_codigo, str)
            and "\n" not in caminho_ou_codigo
            and len(caminho_ou_codigo) < 300
            and Path(caminho_ou_codigo).is_file()):
        arquivo = str(caminho_ou_codigo)
        codigo = Path(arquivo).read_text(encoding="utf-8")
    else:
        codigo = str(caminho_ou_codigo)

    stub = _modulo_manim_stub()
    anterior = sys.modules.get("manim")
    sys.modules["manim"] = stub
    try:
        ns = {"__name__": "cena_sob_validacao"}
        exec(compile(codigo, arquivo or "<cena>", "exec"), ns)
        classes = [v for v in ns.values()
                   if isinstance(v, type) and issubclass(v, Scene)
                   and v not in (Scene, ThreeDScene)]
        if not classes:
            raise RuntimeError("nenhuma classe Scene encontrada")
        achados = []
        for cls in classes:
            cena = cls()
            cena.construct()
            cena._checar()
            achados.extend(cena.achados)
    except Exception as exc:  # stub frágil p/ esta cena: não é erro da cena
        achados = [Achado("GEO099", "info", [],
                          detalhe=f"não avaliável pelo stub: "
                                  f"{type(exc).__name__}: {exc}")]
    finally:
        if anterior is not None:
            sys.modules["manim"] = anterior
        else:
            sys.modules.pop("manim", None)

    for a in achados:
        a.arquivo = arquivo
    ordem = {"erro": 0, "aviso": 1, "info": 2}
    achados.sort(key=lambda a: (ordem.get(a.severidade, 3), a.beat, a.tipo))
    return [asdict(a) for a in achados]


def validar_caminhos(caminhos) -> dict:
    """{arquivo: [achados]} para arquivos/diretórios."""
    arquivos = []
    for c in caminhos:
        p = Path(c)
        if p.is_dir():
            arquivos.extend(sorted(p.rglob("*.py")))
        elif p.is_file():
            arquivos.append(p)
    return {str(a): validar_cena(a) for a in arquivos
            if "__pycache__" not in a.parts}


def _relatorio_md(resultados, titulo="Relatório de validação geométrica"):
    total = Counter()
    for achados in resultados.values():
        total.update(a["severidade"] for a in achados)
    linhas = [f"# {titulo}", "",
              f"Cenas avaliadas: {len(resultados)} · "
              f"erros: {total.get('erro', 0)} · avisos: {total.get('aviso', 0)} · "
              f"não avaliáveis: {total.get('info', 0)}", "",
              "> Achado não é veredito: confirme no frame renderizado "
              "(sobreposição intencional e aproximação de fonte geram "
              "falso positivo).", ""]
    por_tipo = Counter(a["tipo"] for achados in resultados.values()
                       for a in achados)
    if por_tipo:
        linhas += ["## Por tipo", ""]
        linhas += [f"- {t}: {n}" for t, n in sorted(por_tipo.items())]
        linhas.append("")
    for arquivo, achados in resultados.items():
        if not achados:
            continue
        linhas += [f"## {arquivo}", ""]
        for a in achados:
            els = " × ".join(a["elementos"]) or "—"
            linhas.append(
                f"- **{a['tipo']}** ({a['severidade']}) beat {a['beat']} "
                f"~{a['tempo']}s · {els} · {a['detalhe']}"
                + (f" · x{a['ocorrencias']}" if a["ocorrencias"] > 1 else ""))
        linhas.append("")
    limpas = [a for a, ach in resultados.items() if not ach]
    linhas += [f"## Sem achados ({len(limpas)})", ""]
    linhas += [f"- {a}" for a in limpas]
    return "\n".join(linhas) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("caminhos", nargs="*", help="arquivos ou diretórios")
    parser.add_argument("--md", help="grava relatório markdown neste caminho")
    parser.add_argument("--json", action="store_true", help="saída JSON")
    args = parser.parse_args(argv)

    caminhos = args.caminhos
    if not caminhos:
        raiz = Path(__file__).resolve().parent.parent
        padrao = raiz / "scenes"
        caminhos = [str(padrao)] if padrao.is_dir() else ["."]

    resultados = validar_caminhos(caminhos)
    if args.md:
        Path(args.md).write_text(_relatorio_md(resultados), encoding="utf-8")
    if args.json:
        print(json.dumps(resultados, ensure_ascii=False, indent=1))
    else:
        total = Counter()
        for arquivo, achados in resultados.items():
            for a in achados:
                total[a["severidade"]] += 1
                els = " × ".join(a["elementos"]) or "—"
                print(f"{arquivo}: {a['tipo']} [{a['severidade']}] "
                      f"beat {a['beat']} ~{a['tempo']}s {els} — {a['detalhe']}")
        print(f"\n{len(resultados)} cenas · {total.get('erro', 0)} erros · "
              f"{total.get('aviso', 0)} avisos · "
              f"{total.get('info', 0)} não avaliáveis")
    return 1 if any(a["severidade"] == "erro"
                    for achados in resultados.values() for a in achados) else 0


if __name__ == "__main__":
    sys.exit(main())
