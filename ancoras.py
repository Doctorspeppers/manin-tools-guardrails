"""Referência de pontos: âncoras nomeadas das cenas Manim da série.

Sistema criado em 2026-12-14 (feedback do Pepper) depois que conflitos
de posicionamento (elemento solto, chip sobre rótulo, círculo fora do
lugar) foram rastreados até coordenadas chutadas cena a cena, sem
referência comum. Regra: posicionar por âncora nomeada e relação entre
elementos, nunca por coordenada solta.

A cena é 1920x1080 (Manim x -7,11..7,11, y -4..4) e no reel ela é
escalada para 1152x648 com crop lateral de 36px/lado: a faixa visível
é x ≈ -6,67..6,67. Título do reel fica acima da cena e legenda/barra
abaixo, então o diagrama vive dentro da área segura definida aqui.

Este módulo é a fonte única dos valores: o lint (lint_cenas.py) e o
validador geométrico (validar_geometria.py) importam daqui. Como cada
cena roda isolada no serviço de render (só o sceneCode, sem imports
locais), a cena declara as âncoras no topo copiando o bloco de
``bloco_ancoras_manim()`` — os nomes e valores são os mesmos daqui,
com as colunas como vetores (ESQ = LEFT * 4.6) em vez de escalares.

Uso nas ferramentas:

    from ancoras import AREA_X, AREA_TOPO, AREA_BASE, dentro_area_segura

Uso numa cena (copiar o bloco, não importar):

    ESQ = LEFT * 4.6
    elemento.move_to(ESQ + UP * 1.2)
    rotulo.next_to(elemento, DOWN, buff=0.3)
"""
from __future__ import annotations

import math

# ------------------------------------------------------------ área segura
AREA_X = 6.2            # |x| máximo de qualquer bounding box do diagrama
AREA_TOPO = 3.35        # y máximo do diagrama
AREA_BASE = -3.35       # y mínimo do diagrama

# ------------------------------------------------------------ colunas (x)
ESQ = -4.6              # coluna esquerda   (na cena: LEFT * 4.6)
MEIO_ESQ = -2.3         #                   (na cena: LEFT * 2.3)
CENTRO = 0.0            #                   (na cena: ORIGIN)
MEIO_DIR = 2.3          #                   (na cena: RIGHT * 2.3)
DIR = 4.6               # coluna direita    (na cena: RIGHT * 4.6)

# ------------------------------------------------------------ linhas (y)
LINHA_TITULO = 3.0      # y dos rótulos de coluna
LINHA_BASE = -2.6       # y da fileira de resultados/guardados

COLUNAS = {
    "ESQ": ESQ,
    "MEIO_ESQ": MEIO_ESQ,
    "CENTRO": CENTRO,
    "MEIO_DIR": MEIO_DIR,
    "DIR": DIR,
}

LINHAS = {
    "LINHA_TITULO": LINHA_TITULO,
    "LINHA_BASE": LINHA_BASE,
}

# Nomes que, aparecendo numa expressão de posicionamento, contam como
# referência de âncora (o lint usa isto para não acusar coordenada solta).
# CENTRO_* cobre centros nomeados derivados, ex.: CENTRO_FAIRCHILD.
NOMES_ANCORA = frozenset(
    list(COLUNAS) + list(LINHAS) + ["AREA_X", "AREA_TOPO", "AREA_BASE"]
)


def eh_nome_ancora(nome: str) -> bool:
    """True se o identificador é uma âncora ou centro nomeado derivado."""
    return nome in NOMES_ANCORA or nome.startswith("CENTRO_")


def dentro_area_segura(x: float, y: float, margem: float = 0.0) -> bool:
    """True se o ponto (x, y) está na área segura do diagrama."""
    return (abs(x) <= AREA_X - margem
            and AREA_BASE + margem <= y <= AREA_TOPO - margem)


def bbox_dentro_area_segura(bb, margem: float = 0.0) -> bool:
    """True se a bounding box (x0, y0, x1, y1) cabe na área segura."""
    x0, y0, x1, y1 = bb
    return (x0 >= -AREA_X + margem and x1 <= AREA_X - margem
            and y0 >= AREA_BASE + margem and y1 <= AREA_TOPO - margem)


def ponto(coluna: float, linha: float) -> tuple:
    """Ponto 3D a partir de uma coluna e uma linha âncora.

    Ex.: ponto(ESQ, LINHA_TITULO) -> (-4.6, 3.0, 0.0)
    """
    return (float(coluna), float(linha), 0.0)


def pontos_circulo(centro, raio: float, n: int, fase: float = 0.0) -> list:
    """n pontos em ângulos uniformes ao redor de um centro nomeado.

    Círculo se deriva de centro + raio com ângulos calculados, nunca
    posicionando item à mão um a um (foi assim que os oito e o círculo
    da Fairchild saíram do lugar no HIS 04).

    ``centro`` é (x, y) ou (x, y, z); ``fase`` é o ângulo inicial em
    radianos. Devolve lista de tuplas (x, y, 0.0).
    """
    cx, cy = float(centro[0]), float(centro[1])
    return [
        (cx + raio * math.cos(fase + 2 * math.pi * i / n),
         cy + raio * math.sin(fase + 2 * math.pi * i / n),
         0.0)
        for i in range(n)
    ]


def bloco_ancoras_manim() -> str:
    """Bloco para copiar no topo da cena (após os helpers).

    Na cena as colunas são vetores do Manim; os valores são os mesmos
    deste módulo. Manter os dois em sincronia é o que o lint cobra.
    """
    return (
        "# Âncoras nomeadas (referência de pontos, GUIA-DE-CENAS.md):\n"
        "# posicionar por âncora e relação, nunca por coordenada solta.\n"
        f"AREA_X = {AREA_X}          # |x| máximo de qualquer bounding box\n"
        f"AREA_TOPO = {AREA_TOPO}      # y máximo do diagrama\n"
        f"AREA_BASE = {AREA_BASE}     # y mínimo do diagrama\n"
        "CENTRO = ORIGIN\n"
        f"ESQ = LEFT * {abs(ESQ)}      # coluna esquerda\n"
        f"MEIO_ESQ = LEFT * {abs(MEIO_ESQ)}\n"
        f"MEIO_DIR = RIGHT * {MEIO_DIR}\n"
        f"DIR = RIGHT * {DIR}     # coluna direita\n"
        f"LINHA_TITULO = {LINHA_TITULO}    # y dos rótulos de coluna\n"
        f"LINHA_BASE = {LINHA_BASE}     # y da fileira de resultados/guardados\n"
    )
