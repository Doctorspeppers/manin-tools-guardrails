# manim-tools-guardrails

Guardrails automáticos para cenas Manim da série **Arquiteturas de
Aprendizado** (pepper.dev.br), nascidos dos erros caçados em revisão
visual em 2026-12-11: título sobreposto, rótulo sobre seta/ponto,
texto vazando da caixa, notação literal `S_t`, FadeTransform
sobrepondo textos, `.scale()` acumulativo, seta espremida.

Duas ferramentas complementares, **sem renderizar nada**:

## 1. `lint_cenas.py` — lint estático (AST)

Analisa o código-fonte: config 1080p60, abertura com FadeOut, notação
literal `^`/`S_t` em texto, FadeTransform/Transform de texto,
`.scale()` acumulativo em loop, caixa/chip sem margem automática ou
sem centrar o texto, fonte < 25, rótulo duplicado, buff pequeno.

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
```

Os testes reconstroem os três erros reais que motivaram a ferramenta
(contador da recursão, "equilíbrio" da GAN, rótulo do JEPA).

## Requisitos

Python 3.10+, numpy (as cenas importam), Pillow opcional (melhora a
medição de texto; sem ele usa aproximação por caractere).
