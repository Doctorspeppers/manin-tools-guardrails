# manim-tools-guardrails

Guardrails automáticos para cenas Manim da série **Arquiteturas de
Aprendizado** (pepper.dev.br), nascidos dos erros caçados em revisão
visual em 2026-12-11: título sobreposto, rótulo sobre seta/ponto,
texto vazando da caixa, notação literal `S_t`, FadeTransform
sobrepondo textos, `.scale()` acumulativo, seta espremida.

Duas ferramentas complementares, **sem renderizar nada**, mais o módulo
de âncoras que as duas compartilham:

## 0. `ancoras.py` — referência de pontos por âncoras nomeadas

Sistema criado em 2026-12-14 depois que conflitos de posicionamento
(elemento solto, chip sobre rótulo, círculo fora do lugar) foram
rastreados até coordenadas chutadas cena a cena. Regra: **posicionar
por âncora nomeada e relação entre elementos, nunca por coordenada
solta.**

A cena é 1920×1080 (x −7,11..7,11, y −4..4) e no reel é escalada para
1152×648 com crop lateral: a faixa visível é x ≈ −6,67..6,67, com
título acima e legenda/barra abaixo. O diagrama vive na área segura:

| Âncora | Valor | Uso |
|---|---|---|
| `AREA_X` | 6.2 | \|x\| máximo de qualquer bounding box |
| `AREA_TOPO` / `AREA_BASE` | 3.35 / −3.35 | y máximo/mínimo do diagrama |
| `ESQ` / `MEIO_ESQ` | −4.6 / −2.3 | colunas da esquerda |
| `CENTRO` | 0.0 | coluna central |
| `MEIO_DIR` / `DIR` | 2.3 / 4.6 | colunas da direita |
| `LINHA_TITULO` | 3.0 | y dos rótulos de coluna |
| `LINHA_BASE` | −2.6 | y da fileira de resultados/guardados |

Este módulo é a fonte única dos valores para o lint e o validador.
Como cada cena roda isolada no render (só o `sceneCode`, sem imports
locais), a cena declara as âncoras no topo copiando o bloco de
`ancoras.bloco_ancoras_manim()` — mesmos nomes e valores, com as
colunas como vetores (`ESQ = LEFT * 4.6`). Elemento novo entra por
referência: `move_to(ESQ + UP*1.2)`, `next_to(outro, DOWN, buff=0.3)`,
`align_to(...)`, `arrange(...)`. Círculos e grades derivam de centro
nomeado + raio com ângulos calculados (`ancoras.pontos_circulo` mostra
a conta), nunca item posicionado à mão. Token que viaja pousa em
ponto derivado da caixa de destino sem cobrir o texto dela.

## 1. `lint_cenas.py` — lint estático (AST)

Analisa o código-fonte: config 1080p60, abertura com FadeOut, notação
literal `^`/`S_t` em texto, FadeTransform/Transform de texto,
`.scale()` acumulativo em loop, caixa/chip sem margem automática ou
sem centrar o texto, fonte < 25, rótulo duplicado, buff pequeno e a
referência de pontos: `ANC001` (aviso) para `move_to` com coordenada
solta, sem âncora nem relação, e `ANC002` (erro) para `move_to` para
ponto fora da área segura das âncoras.

```sh
python3 lint_cenas.py [caminho ...] [--md relatorio.md] [--json]
```

## 2. `validar_geometria.py` — validação geométrica por proporção da tela

Executa a cena com um **stub leve do manim**, registrando a bounding
box de cada elemento visível a cada beat (play/wait), em unidades da
tela (14,222 × 8,0). Checa o que o lint não vê:

- texto sobre texto / encostando (GEO001/002)
- texto cruzando a borda de caixa ou sem margem interna (GEO003/004)
- rótulo sobre ponto/marcador (GEO005)
- elemento fora da tela / colado na borda (GEO006/007)
- caixas sobrepostas / respiro < 0,25 (GEO008/009)
- seta curta demais, só a ponta (GEO010/011)
- seta atravessando rótulo (GEO012)
- elemento fora da área segura das âncoras, mesmo dentro da tela
  (GEO013, erro) ou encostando no limite dela (GEO014, aviso)
- cena não avaliável pelo stub (GEO099, info — não é erro da cena)

```sh
python3 validar_geometria.py [caminho ...] [--md relatorio.md] [--json]
```

Como função:

```python
from validar_geometria import validar_cena
achados = validar_cena("scenes/vaes-e-gans/05-o-jogo-da-gan.py")
# [{'tipo': 'GEO003', 'severidade': 'erro', 'elementos': [...],
#   'beat': 9, 'tempo': 14.2, 'detalhe': '...', ...}]
```

## Achado não é veredito

O código pode estar "errado" e a cena certa: sobreposição intencional
(carimbo sobre painel, cópias de borrão, convergência animada),
elemento transitório e a aproximação de fonte do stub geram falso
positivo. O validador já ignora moldura contendo chip, borrão/sombra
e token atravessando bloco (vira aviso). Confirme sempre no frame
renderizado — a revisão por frames continua obrigatória.

## Testes

```sh
python3 tests/test_validar_geometria.py   # ou: python3 -m pytest tests/
python3 tests/test_ancoras.py
```

Os testes reconstroem os três erros reais que motivaram a ferramenta
(contador da recursão, "equilíbrio" da GAN, rótulo do JEPA) e cobrem o
sistema de âncoras: constantes iguais às do guia, círculo derivado de
centro e raio, ANC001/ANC002 no lint e GEO013/GEO014 no validador.

## Requisitos

Python 3.10+, numpy (as cenas importam), Pillow opcional (melhora a
medição de texto; sem ele usa aproximação por caractere).
