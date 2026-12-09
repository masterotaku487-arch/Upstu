# UP DUB+ Trailer Maker

Recebe um vídeo longo e monta trailers automaticamente, com **análise e montagem próprias**. Sem editar cena por cena e
sem API paga. Use só vídeos que você tem autorização para editar.

## Instalar
```
pip install -r requirements.txt        # e instale o FFmpeg (ffmpeg e ffprobe no PATH)
pip install faster-whisper             # opcional: reconhece as falas sozinho
./build_engine.sh                      # recomendado: compila o motor Rust (precisa de cargo; no Termux: pkg install rust)
python3 -m trailer_maker engine        # mostra se está usando "rust" ou "python"
```

## Usar pela tela (envia, revisa e renderiza)
```
python3 server.py            # abre em http://127.0.0.1:8790 (só neste computador)
```
1. Envie o vídeo (e, se tiver, a legenda `.srt`). 2. Escolha duração, versões, estilo, título, qualidade e legendas.
3. **Analisar e planejar**. 4. Revise: desmarque trechos, mude início/fim, troque a ordem. 5. **Renderizar esta versão**.

## Trailer cinematográfico (padrão anime / Hollywood)
Os estilos **shonen** (ação frenética), **suspense** e **epic** montam o trailer em 3 atos, com cortes na batida:

| Parte | O que acontece |
|---|---|
| Ato 1 · gancho | cortes lentos (4 s → 2,5 s): paisagem, protagonista, uma fala curta e misteriosa. Cartela de abertura. |
| Ato 2 · escalada | os cortes aceleram de 2 s para 0,8 s, alternando ação e reação (close de rosto). Cada corte cai numa batida. |
| Ato 3 · clímax | *flash cuts* de 0,5 s a 0,2 s com 2 quadros brancos e um *hit* em cada corte. O ato começa no **drop** da música, se ela tiver um. |
| Fim | **silêncio total** (0,6 a 0,8 s), título com *boom*, 1 a 2 s de preto e uma última cena (stinger) de 1,5 s. |

Também: até 3 cartelas (preto, Montserrat ExtraBold, caixa alta, letras espaçadas, aproximação de 100% a 108%), efeitos
sonoros (`assets/sfx/boom|riser|whoosh|hit.wav`, o riser termina no quadro do clímax), música abaixando para 28% a cada
fala com fade de 0,2 s, barras 2.39:1 e gradação de cor por estilo. Troque os `.wav` de `assets/sfx` pelos seus que eles
substituem os gerados.
```
python3 -m trailer_maker run ep.mkv -d 60 --style shonen --title "NOME" --music trilha.mp3 --letterbox --sfx 1.2 \
        --cards "EM UM MUNDO..." "ONDE NADA É O QUE PARECE" "UMA ESCOLHA MUDARÁ TUDO" --srt ep.srt
```
`--cards` sem nada desliga as cartelas; sem `--cards` usa as frases prontas. `--no-stinger` tira a cena final.
Os estilos clássicos (`balanced`, `action`, `drama`, `mystery`) continuam como eram.

**Rosto (closes).** Usa o detector Haar do OpenCV. Para anime, coloque `lbpcascade_animeface.xml` em `trailer_maker/models/`
(ou aponte `TRAILER_FACE_CASCADE`). Sem detector, a cena de reação é escolhida por emoção e imagem.

## Usar pela linha de comando
```
python3 -m trailer_maker run episodio.mkv -d 60 -n 3 --title "NOME DO ANIME" --res 1080 --subs pt --srt episodio.srt
python3 -m trailer_maker run episodio.mkv -d 30 --review          # só gera os planos (.plan.json) para você editar
python3 -m trailer_maker render trailer_v1.plan.json -o trailer.mp4 --res 1080
```
Opções: `-d` 30/60/90/120 s · `-n` versões · `--style auto|balanced|action|drama|mystery` · `--res 720|1080|4k` ·
`--subs pt|orig|both|none` · `--no-burn` (só `.srt`, sem gravar no vídeo) · `--music arquivo` · `--music-vol` ·
`--lang ja|en|pt…` · `--model tiny|base|small|medium` · `--translate` · `--spoiler 0.12` (não usa os últimos 12% do vídeo).

## O motor Rust
`src/crates/capcraft-trailer` (workspace do Upstu) vira o binário `trailer-engine`, sem modelo e sem rede:
`beats` (golpes, andamento, grade e drop por fluxo espectral), `schedule` (o roteiro em 3 atos), `sfx` (boom, riser, whoosh e
hit feitos do zero) e `mix` (trilha com ducking, silêncio e efeitos). O Python chama o binário por JSON/WAV
(`trailer_maker/engine.py`); sem ele, `fallback.py` faz o mesmo em numpy, com o mesmo roteiro (o teste compara os dois).
O crate é Rust puro (só serde, serde_json, thiserror e clap), então o app Android pode usá-lo depois por `capcraft-android`; essa ligação ainda não foi feita.
`TRAILER_ENGINE=python` força o fallback; `TRAILER_ENGINE=/caminho/trailer-engine` escolhe o binário.

## Como funciona (os seis motores)
| Motor | Arquivo | O que faz |
|---|---|---|
| Análise e cenas | `analyze.py` | Lê o vídeo pequeno (4 quadros/s) e mede movimento, **fluxo óptico**, nitidez, cor, brilho, **contraste**, histograma e **rostos grandes (closes)**. Acha os cortes por limiar adaptativo. Mede o volume do áudio a cada 0,25 s. |
| Falas | `transcribe.py` | Legenda `--srt`, legenda embutida no arquivo ou Faster-Whisper (opcional). Traduz para português (LibreTranslate via `LIBRETRANSLATE_URL` ou MyMemory, que tem limite diário). |
| Pontuação | `scoring.py` | Dá a cada cena nota de **diálogo, ação, emoção, visual e áudio**. A fala conta mais com ênfase (`?` `!` `…`), tamanho certo e palavras fortes. Cena escura demais perde nota. |
| Seleção e arco | `plan.py` | Estilos cinematográficos: pede o roteiro em 3 atos ao motor Rust e põe em cada bloco a cena do papel certo (atmosfera, fala-gancho, ação, reação, clímax, stinger). Estilos clássicos: monta mistério → fala-gancho → construção → montagem de ação (cortes cada vez mais curtos) → momento dramático → título. Evita cenas parecidas, trechos colados e o final do vídeo. Cada versão usa outro estilo e evita as cenas das anteriores. |
| Renderização | `render.py` | FFmpeg: corta, legenda (gravada ou `.srt`), transições (fade, fade pelo preto), trilha e cartão de título. |
| Orquestração | `pipeline.py`, `server.py` | Cache da análise, tarefas com progresso, revisão e API. |

**Trilha.** Sem `--music`, o programa gera uma trilha própria (drone e pulso no tempo do estilo, mais forte a cada ato),
sem direitos autorais. Com `--music`, os cortes seguem as batidas dela. A trilha abaixa sozinha quando há fala, e o volume
final é normalizado em -14 LUFS.

**Cuidados e limites.** A detecção de cortes é feita a 4 quadros/s, então o início de cada trecho tem folga de 0,2 s
para não pegar o quadro da cena anterior. As notas são heurísticas, não IA de visão: ajuste os pesos em `scoring.py` e
`plan.py` com o seu material. Em 4K, vídeos de menor resolução são apenas ampliados.

## Teste
```
python3 tests/smoke_test.py
```
Gera um vídeo sintético e confere análise, planejamento, revisão, render e a API do servidor.

## Licenças
Código novo, sem trechos copiados de outros projetos. O VideoHighlighter (AGPL-3.0) não foi usado. Dependências:
FFmpeg (LGPL/GPL conforme a compilação, e o libx264 é GPL), OpenCV (Apache-2.0), NumPy (BSD), Pillow (HPND),
Faster-Whisper (MIT, opcional; confira a licença do modelo que você baixar). As fontes do cartão de título vêm de
`src/crates/concat-text/fonts` (cada uma com a sua licença em `LICENSE-*.txt`).
