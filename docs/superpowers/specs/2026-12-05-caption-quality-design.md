# Qualidade das legendas — design

## Intenção

Antes de colocar o Glaux à venda (Hotmart), as legendas precisam parar de perder conteúdo.
O usuário relatou dois problemas:

1. **"Às vezes tem cortes ou algumas frases ficam de fora da tradução."**
2. **"Se o volume estiver muito baixo, não pega nada."**

O Glaux continua com a prioridade de ser rápido (legenda ~0,5 s após a pausa). Nenhuma das mudanças
pode deixar a legenda de uma frase normal chegar perceptivelmente mais tarde.

## Diagnóstico (evidências do `glaux.log` / `glaux.prev.log`)

- **Frases descartadas pelo filtro de ruído.** `engine._transcribe` descarta um trecho se
  *qualquer* um destes falhar: `no_speech_prob < 0.6`, `avg_logprob > -1.0`, `compression_ratio <= 2.4`.
  Na última sessão, 2 de 22 frases finais viraram vazias. Exemplo: *"John, I glanced at your laptop
  for two seconds and got dizzy…"* com `logprob=-0.11` (confiança alta) foi descartada só porque
  `no_speech=0.65`. O próprio Whisper só trata como silêncio quando `no_speech > 0.6` **e**
  `logprob < -1.0`.
- **Volume baixo.** `audio.Segmenter` detecta fala por energia com piso absoluto fixo
  (`rms > max(0.006, noise*3)`). Com o vídeo baixo, o RMS nunca passa de 0,006 e nenhum segmento é criado.
  Além disso, o áudio chega ao Whisper sem normalização.
- **Cortes.** Uma pausa de 0,5 s fecha a frase (`silence_end=0.5`). Ex.: *"your cozy little place to"*
  virou legenda isolada; o tradutor recebe pedaços sem sentido completo.

## Objetivos

- Frases reconhecidas com confiança nunca são descartadas.
- Fala com o volume do vídeo/chamada baixo (≈ −20 dB do normal) é legendada como no volume normal.
- Frases cortadas por uma pausa curta são retraduzidas juntas, e a legenda anterior é substituída
  pela versão completa.
- Latência de uma frase normal continua ~0,5 s após a pausa.

## Não-objetivos

- Trocar o modelo Whisper (`base`) ou o tradutor.
- Mudar o idioma detectado / modo automático.
- Mudanças visuais na janela além da substituição da linha.

## Anti-objetivos (seria fracasso mesmo funcionando)

- Legendas inventadas em silêncio ou ruído (alucinações do Whisper voltando) por afrouxar demais
  o filtro ou o detector de voz.
- Linha já mostrada mudando de forma confusa: a substituição só pode acontecer na **última** legenda
  e logo após ela aparecer.
- Uma linha que cresce sem fim (juntar indefinidamente).

## Abordagens consideradas para os cortes

- **A. Pausa maior** (0,5 → ~0,8 s): simples, mas +0,3 s em toda legenda. Rejeitada: o Glaux foi
  ajustado para velocidade.
- **B. Manter 0,5 s e juntar depois** — **escolhida pelo usuário.** Rápido e se corrige sozinho;
  custa mais código e a última linha às vezes muda.
- **C. Modelo maior / mais contexto no Whisper**: não ataca o corte em si. Fora do escopo.

## Design

### 1. Filtro de descarte (`engine._transcribe`)

Descartar um trecho só quando:
- `compression_ratio > 2.4` (laço de repetição), **ou**
- `no_speech_prob > 0.6` **e** `avg_logprob < -1.0` (regra do Whisper), **ou**
- `avg_logprob < -1.5` (confiança muito baixa, mesmo com fala).

*Decisão minha:* a prioridade do usuário é não perder frases, então o corte fica em −1,5 e trechos como
*"Totally my sling."* (`logprob=-1.27`, uma prévia) passam a aparecer. A proteção contra lixo em música
e ruído passa a vir do detector de voz (seção 2), não deste filtro. "Confiança alta" nos testes
= `avg_logprob ≥ -1.0`: nenhuma final assim pode ser descartada, salvo laço de repetição.

A lista `_HALLUCINATIONS` continua.

### 2. Volume baixo (`audio.Segmenter`)

- **Detector de voz relativo ao ruído:** o piso absoluto de 0,006 cai para um valor bem menor
  (~0,0008, a calibrar), mantendo `noise * 3.0`. No loopback, silêncio digital é 0, então o piso baixo
  não dispara sozinho; o ruído de fundo continua sendo acompanhado.
- **Normalização do áudio para o Whisper:** antes de `on_segment`, cada segmento (parcial e final)
  é escalado para um RMS alvo (~0,1), com ganho máximo limitado (~30×) para não amplificar chiado.
- O medidor de nível da janela continua mostrando o volume real.
- **Barreira contra música e ruído** (*decisão minha*): piso baixo + ganho de até 30× fariam música
  baixa ou chiado virar "fala" amplificada, e o ruído de fundo só é aprendido em quadros tidos como
  silêncio, então música contínua nunca vira "ruído". Por isso cada segmento passa pelo detector de voz
  Silero que já vem com o faster-whisper (e já está no instalador) antes do Whisper: segmento sem fala
  detectada é descartado (final vazia, limpa a prévia). O detector de energia continua decidindo
  *quando* cortar; o Silero decide *se é fala*. Custo esperado: poucos ms por segmento — medir.
  Letras de música cantadas podem ou não ser legendadas; não há tratamento especial.

### 3. Junção de frases cortadas (`engine` + `app`)

No `Engine`, guardar a última final emitida: `seg_id`, idioma, texto original, quando foi fechada e
quantos pedaços já foram juntados.

Quando chega uma nova final com texto, ela é **juntada** à anterior se todos valerem:
- mesmo idioma;
- há sinal de corte: o texto anterior não termina em `. ! ?` (nem `…`), **ou** o novo começa com
  letra minúscula (exceto o "I" isolado do inglês) — *decisão minha*: o Whisper costuma pôr ponto
  num pedaço cortado; nos logs, *"…del español."* + *"hablado."* e *"…el mejor método?"* +
  *"para aprender estas palabras."* só são pegos pela minúscula;
- a nova fala começou até ~1,5 s depois de a anterior fechar (início ≈ momento do envio − duração do áudio);
- a linha juntada tem no máximo 3 pedaços e ~40 palavras.

**Cortes pelo tamanho máximo (12 s)** (*decisão minha*): o `Segmenter` passa a informar ao `Engine`
como o segmento terminou (pausa ou tamanho máximo). Um pedaço cortado pelo tamanho máximo sempre
conta como cortado e se junta ao seguinte, com o limite ampliado para ~70 palavras nesse caso
(um pedaço de 12 s já tem ~35). Isso muda a interface `on_segment`/`submit` e o `test_pipeline.py`.

Juntando: o original vira `anterior + " " + novo`, é traduzido de novo inteiro e emitido como
`final` com um sinal de substituição (`replaces=<seg_id anterior>`). Só o texto é juntado; o áudio
não é transcrito de novo (custaria uma passada do Whisper a mais). Na `app`, um resultado com
`replaces` substitui a última entrada do histórico (a hora original fica) em vez de adicionar uma nova.
"Salvar" grava a versão juntada.

Se a anterior foi descartada/vazia, não há junção.

## Testes e medição

- **Testes automáticos (pytest):** regra do filtro (casos do log acima), normalização (ganho e limite),
  detector de voz em áudio −20 dB, regras de junção (pontuação, intervalo, limite de pedaços,
  idioma diferente) e a substituição no histórico da `app`.
- **Trechos de áudio reais** para comparar antes/depois com `test_pipeline.py`: 4 gravações curtas
  (fala normal em inglês, em espanhol, fala com pausas no meio das frases, e música/ruído sem fala),
  capturadas do loopback
  com um pequeno script de gravação; a versão "volume baixo" é gerada escalando o arquivo (−20 dB).
  Os arquivos ficam locais (fora do git: conteúdo de terceiros).
- Critério: no volume baixo, mesmo número de legendas que no normal; nenhuma final de confiança alta
  descartada; nenhuma legenda no trecho de música/ruído (inclusive na versão −20 dB); latência mediana da final ≤ ~0,6 s.

## Deixado para quem implementar

Os valores exatos (piso do detector, RMS alvo, ganho máximo, limite de `logprob`, janela de 1,5 s),
calibrados com os trechos gravados; a forma de passar `replaces` pelo `on_result` mantendo
`test_pipeline.py` funcionando.
