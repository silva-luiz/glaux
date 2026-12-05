# Qualidade das legendas — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Parar de perder frases (filtro, volume baixo) e juntar frases cortadas por pausas curtas, sem atrasar a legenda.

**Architecture:** Filtro de descarte com a regra do Whisper em `engine.py`; normalização de volume, piso de detecção baixo e sinal de "cortado pelo tamanho máximo" em `audio.Segmenter`; barreira Silero (do faster-whisper) antes do Whisper; lógica pura de junção em `merge.py`, usada pelo `Engine`, que emite `replaces` para a `app` substituir a última legenda.

**Tech Stack:** Python 3.13, faster-whisper 1.2.1 (`faster_whisper.vad`), CTranslate2, numpy, Tkinter, pytest.

**Spec:** `docs/superpowers/specs/2026-12-05-caption-quality-design.md`

## Global Constraints

- Nenhuma dependência nova. Silero vem de `faster_whisper.vad` (já empacotado pelo `glaux.spec`).
- Latência mediana da final ≤ ~0,6 s após a pausa (`test_pipeline.py`).
- Textos de interface em português; código e comentários em inglês (padrão do repo).
- Testes: `.venv\Scripts\python -m pytest tests -v`. Gravações em `recordings/` (já ignoradas: `*.wav`).
- Branch: `caption-quality`.

## Review Focus

1. **"Limpar" entre um pedaço e a junção dele:** o resultado com `replaces` não acha a linha → deve ser adicionado como linha nova, sem erro (teste na Task 6).
2. **Pausar/trocar idioma no meio de uma frase:** a junção não pode atravessar uma troca de idioma nem uma pausa do app → `Merger.reset()` em `set_language` e quando há final vazia (teste na Task 5).
3. **Segmento só de silêncio digital (zeros) com ganho:** a normalização não pode dividir por zero nem gerar NaN (teste na Task 3).
4. **Frase começando com pontuação espanhola (`¿hablado?`, `¡vale!`):** a regra da minúscula olha a primeira letra, não o primeiro caractere (teste na Task 5).
5. **Música contínua acima do piso:** gera segmentos de 12 s seguidos; o Silero tem que barrar todos e a junção não pode acontecer depois de final vazia (teste na Task 4 com ruído/tom; medição na Task 7).

---

### Task 1: Gravador e medição de referência (antes)

**Files:**
- Create: `scripts/record_loopback.py`
- Modify: `test_pipeline.py`

**Interfaces:**
- Produces: `python scripts/record_loopback.py <saida.wav> --seconds N` (16 kHz, mono, PCM 16-bit, usa `audio.AudioCapture`). `python test_pipeline.py audio.wav [auto|en|es] [--gain-db X]`; o resumo final imprime também `empty finals: N`.

- [ ] **Step 1:** `record_loopback.py`: `AudioCapture().start()`, junta os chunks de `capture.out` por N s, grava com `wave` (int16 = clip(-1,1)·32767). Imprime o dispositivo e o tamanho.
- [ ] **Step 2:** `test_pipeline.py`: `argparse` (posicionais `path`, `language` opcional; `--gain-db` float, padrão 0 → multiplica o áudio por `10**(db/20)`); contar finais com `orig` vazio e imprimir `empty finals: N` no resumo.
- [ ] **Step 3 (com o usuário):** gravar `recordings/en.wav`, `es.wav`, `pausas.wav`, `musica.wav` (~60 s cada; o usuário dá play nos vídeos).
- [ ] **Step 4:** Rodar `test_pipeline.py` em cada arquivo com `--gain-db 0` e `--gain-db -20`; salvar a saída em `recordings/baseline-*.txt`. Anotar no PR: legendas, finais vazias, latência mediana, legendas no `musica.wav`.
- [ ] **Step 5:** Commit `test: loopback recorder and pipeline gain option`.

### Task 2: Filtro de descarte

**Files:**
- Modify: `engine.py` (`_transcribe`, linhas do `if s.no_speech_prob < 0.6 ...`)
- Test: `tests/test_caption_quality.py`

**Interfaces:**
- Produces: `engine.keep_segment(no_speech: float, logprob: float, compression: float) -> bool`.

- [ ] **Step 1: Testes que falham**

```python
from engine import keep_segment

def test_confident_text_kept_even_if_no_speech_high():   # "John, I glanced..." do log
    assert keep_segment(0.65, -0.11, 1.0)

def test_whisper_silence_rule_drops():
    assert not keep_segment(0.61, -1.01, 1.0)

def test_low_confidence_with_speech_kept():               # "Totally my sling." agora passa
    assert keep_segment(0.11, -1.27, 0.7)

def test_very_low_confidence_dropped():
    assert not keep_segment(0.10, -1.51, 0.8)

def test_repetition_loop_dropped():
    assert not keep_segment(0.38, -0.52, 3.7)
```

- [ ] **Step 2:** `pytest tests/test_caption_quality.py -v` → FAIL (ImportError).
- [ ] **Step 3:** Implementar: descarta se `compression > 2.4`, ou `no_speech > 0.6 and logprob < -1.0`, ou `logprob < -1.5`. Usar em `_transcribe` (o log de "dropped" continua).
- [ ] **Step 4:** `pytest tests -v` → PASS.
- [ ] **Step 5:** Commit `fix: only drop segments Whisper itself would treat as silence`.

### Task 3: Volume baixo e sinal de corte no Segmenter

**Files:**
- Modify: `audio.py` (`Segmenter`), `engine.py` (`submit`), `test_pipeline.py` (`submit` repassa `cut`)
- Test: `tests/test_caption_quality.py`

**Interfaces:**
- Produces: `audio.normalize(audio: np.ndarray, target_rms: float = 0.1, max_gain: float = 30.0) -> np.ndarray` (float32; nunca reduz volume: ganho em `[1, max_gain]`; RMS 0 → devolve igual). `audio.VAD_FLOOR = 0.0008`. `on_segment(kind, seg_id, audio, cut=False)` — `cut=True` só em final fechada pelo tamanho máximo. `Engine.submit(kind, seg_id, audio, cut=False)`; a fila de finais guarda `cut`.

- [ ] **Step 1: Testes que falham**

```python
import numpy as np, queue
from audio import normalize, Segmenter, SR

def _speechlike(db, secs=2.0):          # tom de 220 Hz modulado, nível ~0.05 RMS em 0 dB
    t = np.arange(int(SR * secs)) / SR
    return (0.07 * 10 ** (db / 20) * np.sin(2*np.pi*220*t) * (0.6 + 0.4*np.sin(2*np.pi*3*t))).astype(np.float32)

def test_normalize_reaches_target():
    out = normalize(_speechlike(-20))
    assert abs(np.sqrt(np.mean(out**2)) - 0.1) < 0.01

def test_normalize_caps_gain():
    a = np.full(16000, 1e-4, np.float32)
    assert np.max(np.abs(normalize(a))) <= 1e-4 * 30 + 1e-9

def test_normalize_silence_no_nan():
    out = normalize(np.zeros(16000, np.float32))
    assert not np.isnan(out).any() and not out.any()

def _run(audio, **kw):
    src, got = queue.Queue(), []
    seg = Segmenter(src, lambda kind, i, a, cut=False: got.append((kind, cut, a)), **kw)
    seg.start()
    silence = np.zeros(SR, np.float32)
    for block in (silence, audio, silence, silence):
        for i in range(0, len(block), 800):
            src.put(block[i:i+800])
    import time; time.sleep(1.5); seg.stop(); seg.join()
    return [g for g in got if g[0] == "final"]

def test_quiet_speech_detected_and_normalized():
    finals = _run(_speechlike(-20))
    assert len(finals) == 1
    assert abs(np.sqrt(np.mean(finals[0][2]**2)) - 0.1) < 0.03

def test_max_length_cut_flagged():
    finals = _run(_speechlike(0, secs=14), max_len=12.0)
    assert [f[1] for f in finals] == [True, False]
```

(`Segmenter.run` consome a fila sem tempo real, então o teste roda rápido; se o `get(timeout=0.1)` vazio inserir silêncio extra, não muda o resultado.)

- [ ] **Step 2:** `pytest tests/test_caption_quality.py -v` → FAIL.
- [ ] **Step 3:** Implementar: `is_speech = rms > max(VAD_FLOOR, noise * 3.0)` (atualizar o heartbeat); `normalize` aplicado ao áudio de parciais e finais antes de `on_segment`; passar `cut=not ended` na final. `self.level` continua o RMS bruto. `Engine.submit` guarda `(seg_id, audio, submitted, cut)`; ajustar o desempacotamento em `run`.
- [ ] **Step 4:** `pytest tests -v` → PASS.
- [ ] **Step 5:** Commit `feat: catch quiet audio (relative voice threshold, gain normalization)`.

### Task 4: Barreira Silero contra música e ruído

**Files:**
- Modify: `engine.py` (`_process`)
- Test: `tests/test_caption_quality.py`

**Interfaces:**
- Produces: `engine.has_speech(audio: np.ndarray) -> bool` — `faster_whisper.vad.get_speech_timestamps(audio, VadOptions(threshold=0.5, min_speech_duration_ms=250, min_silence_duration_ms=100, speech_pad_ms=0))` não vazio.

- [ ] **Step 1: Testes que falham**

```python
from engine import has_speech

def test_white_noise_is_not_speech():
    rng = np.random.default_rng(0)
    assert not has_speech((rng.standard_normal(SR*3) * 0.1).astype(np.float32))

def test_pure_tone_is_not_speech():
    t = np.arange(SR*3) / SR
    assert not has_speech((0.1*np.sin(2*np.pi*440*t)).astype(np.float32))

@pytest.mark.skipif(not Path("recordings/en.wav").exists(), reason="gravação local")
def test_recorded_speech_is_speech():
    # primeiros 5 s de recordings/en.wav, lido como em test_pipeline.py
    assert has_speech(load_wav("recordings/en.wav")[: SR*5])
```

(`load_wav` = helper no próprio arquivo de teste, mesma leitura do `test_pipeline.py`.)

- [ ] **Step 2:** `pytest tests/test_caption_quality.py -v` → FAIL.
- [ ] **Step 3:** Implementar `has_speech`. Em `_process`, antes de detectar idioma/transcrever: se `not has_speech(audio)`, logar `"  no speech (silero)"`, e para final fazer o mesmo que a final vazia de hoje (`_last_final_id`, `on_result` vazio); para parcial, só retornar.
- [ ] **Step 4:** `pytest tests -v` → PASS. Logar o tempo do `has_speech` uma vez em `test_pipeline` (esperado poucos ms).
- [ ] **Step 5:** Commit `feat: skip non-speech segments with Silero VAD before Whisper`.

### Task 5: Junção de frases cortadas (lógica + Engine)

**Files:**
- Create: `merge.py`
- Modify: `engine.py` (`_process`, `set_language`, chamadas de `on_result`)
- Test: `tests/test_merge.py`

**Interfaces:**
- Produces:
  - `merge.Merger()` com `offer(seg_id: int, lang: str, text: str, start: float, end: float, cut: bool) -> tuple[str, int | None]` → (texto da linha, `seg_id` substituído ou `None`) e `reset()`.
    `start` = início da fala (`submitted − duração`), `end` = fechamento (`submitted`), em `time.perf_counter()`.
  - Regras: junta à linha atual se mesmo idioma; e (`linha anterior não termina em . ! ? …` **ou** primeira letra do novo é minúscula **ou** último pedaço foi `cut`); e `start − end_anterior ≤ 1.5`; e pedaços ≤ 3; e palavras ≤ 40 (≤ 70 se algum pedaço da linha foi `cut`). Constantes: `MAX_GAP = 1.5`, `MAX_PIECES = 3`, `MAX_WORDS = 40`, `MAX_WORDS_CUT = 70`.
  - `on_result(kind, seg_id, lang, orig, pt, secs, replaces)` — 7º argumento posicional, sempre passado (`None` em parciais e finais sem junção).

- [ ] **Step 1: Testes que falham** (`tests/test_merge.py`)

```python
from merge import Merger

def m(*pieces):                 # pieces: (text, start, end, cut, lang="en")
    mg, out = Merger(), []
    for i, p in enumerate(pieces, 1):
        text, s, e, cut, *lang = p
        out.append(mg.offer(i, (lang or ["en"])[0], text, s, e, cut))
    return out

def test_no_final_punctuation_merges():
    assert m(("your cozy little place to", 0, 2, False), ("learn English.", 2.5, 4, False))[1] == \
        ("your cozy little place to learn English.", 1)

def test_lowercase_start_merges_even_after_period():
    assert m(("para entender el 95% del español.", 0, 2, False), ("hablado.", 2.4, 3, False), )[1][1] == 1

def test_spanish_punctuation_before_lowercase():
    assert m(("¿Cuál es el mejor método?", 0, 2, False), ("¿para qué sirve?", 2.4, 3, False))[1][1] == 1

def test_complete_sentence_not_merged():
    assert m(("Welcome back.", 0, 2, False), ("Your cozy place.", 2.4, 3, False))[1] == ("Your cozy place.", None)

def test_long_gap_not_merged():
    assert m(("your cozy little", 0, 2, False), ("place to learn.", 4.0, 5, False))[1][1] is None

def test_language_change_not_merged():
    assert m(("so we", 0, 2, False, "en"), ("hablamos.", 2.2, 3, False, "es"))[1][1] is None

def test_max_three_pieces():
    r = m(("a b", 0, 1, False), ("c d", 1.2, 2, False), ("e f", 2.2, 3, False), ("g h", 3.2, 4, False))
    assert [x[1] for x in r] == [None, 1, 2, None]

def test_word_cap():
    long = " ".join(["word"] * 35)
    assert m((long, 0, 2, False), ("and more words here now ok", 2.2, 3, False))[1][1] is None   # 41 palavras

def test_max_length_cut_merges_with_bigger_cap():
    long = " ".join(["word"] * 35)
    assert m((long + ".", 0, 12, True), ("browser tabs do you have open?", 12.0, 14, False))[1][1] == 1

def test_reset_breaks_line():
    mg = Merger(); mg.offer(1, "en", "so we", 0, 1, False); mg.reset()
    assert mg.offer(2, "en", "went home.", 1.2, 2, False) == ("went home.", None)
```

- [ ] **Step 2:** `pytest tests/test_merge.py -v` → FAIL.
- [ ] **Step 3:** Implementar `merge.py`. No `Engine`: um `Merger`; em `_process` (só finais com texto), `line, replaces = self._merger.offer(seg_id, lang, text, submitted - len(audio)/16000, submitted, cut)`, traduzir `line` e emitir com `replaces`; final vazia/sem fala → `reset()`; `set_language` → `reset()`. `_process` recebe `cut`.
- [ ] **Step 4:** Atualizar `test_pipeline.on_result` para 7 argumentos; quando `replaces` não é `None`, imprimir `[seg N replaces M]` e contar `merged lines: N` no resumo. `tests/test_review_fixes.py` (lambda `*a`) continua válido.
- [ ] **Step 5:** `pytest tests -v` → PASS.
- [ ] **Step 6:** Commit `feat: merge sentences cut by short pauses and retranslate them whole`.

### Task 6: Substituição da última legenda na janela

**Files:**
- Modify: `app.py` (`on_result`, `poll`, `redraw`, `save`, histórico)
- Test: `tests/test_caption_quality.py`

**Interfaces:**
- Consumes: `on_result(..., replaces)` da Task 5.
- Produces: `app.apply_final(history: list, entry: tuple, replaces: int | None) -> list` — `entry = (hora, lang, orig, pt, seg_id)`; se `replaces` é o `seg_id` da última entrada, troca essa entrada mantendo a hora dela; senão adiciona. Mantém só as últimas 500.

- [ ] **Step 1: Testes que falham**

```python
from app import apply_final

def test_replace_last_keeps_time():
    h = [("10:00:00", "en", "so we", "então nós", 1)]
    assert apply_final(h, ("10:00:02", "en", "so we went", "então fomos", 2), 1) == \
        [("10:00:00", "en", "so we went", "então fomos", 2)]

def test_replace_after_clear_appends():           # Review Focus 1
    assert apply_final([], ("10:00:02", "en", "x", "y", 2), 1) == [("10:00:02", "en", "x", "y", 2)]

def test_replace_only_last_entry():
    h = [("1", "en", "a", "a", 1), ("2", "en", "b", "b", 2)]
    assert len(apply_final(h, ("3", "en", "c", "c", 3), 1)) == 3
```

- [ ] **Step 2:** `pytest tests -v` → FAIL.
- [ ] **Step 3:** Implementar `apply_final`; `on_result`/fila carregam `seg_id` e `replaces`; `poll` usa `apply_final`; `redraw` e `save` desempacotam 5 campos.
- [ ] **Step 4:** `pytest tests -v` → PASS. Abrir o app (`.venv\Scripts\python app.py`) com um vídeo tocando: a última linha se completa quando a frase continua.
- [ ] **Step 5:** Commit `feat: replace the last caption when a sentence is merged`.

### Task 7: Medição depois, calibração e README

**Files:**
- Modify: constantes em `audio.py`/`engine.py`/`merge.py` se a calibração pedir; `README.md` (seção "How it works": segmentação e junção)

- [ ] **Step 1:** Repetir a Task 1 Step 4 (mesmos arquivos, 0 e −20 dB), salvar em `recordings/after-*.txt`.
- [ ] **Step 2:** Critérios do spec: no −20 dB, mesmo número de legendas que no 0 dB (±1); `empty finals` só onde não havia fala; nenhuma legenda em `musica.wav` (0 e −20 dB); latência mediana ≤ 0,6 s; `merged lines` > 0 em `pausas.wav`. Se algum falhar, ajustar `VAD_FLOOR`, alvo/ganho de `normalize`, `threshold` do Silero ou `MAX_GAP` e repetir.
- [ ] **Step 3:** README: a frase de "Segmentation" passa a citar o ajuste automático de volume, o detector Silero e a junção de frases cortadas.
- [ ] **Step 4:** `pytest tests -v` → PASS.
- [ ] **Step 5:** Commit `docs: caption quality changes; tuned thresholds`. Tabela antes/depois no texto do PR.
