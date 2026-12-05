# Instalador Windows do Glaux — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Gerar `dist\GlauxSetup-<versão>.exe`, um instalador que deixa o Glaux pronto para uso offline, sem Python.

**Architecture:** Um módulo `paths.py` separa recursos somente-leitura (código/`sys._MEIPASS`) de dados graváveis (`%LOCALAPPDATA%\Glaux` quando empacotado). O Whisper carrega de `models\faster-whisper-<nome>` se existir. PyInstaller (onedir, sem console) empacota o app; Inno Setup 6 gera o instalador por usuário.

**Tech Stack:** Python 3.13 (.venv), PyInstaller, Inno Setup 6 (winget `JRSoftware.InnoSetup`), huggingface_hub (já vem com faster-whisper), pytest.

**Spec:** `docs/superpowers/specs/2026-12-05-windows-installer-design.md`

## Global Constraints
- Modelos incluídos: `opus-mt-en-ptbr`, `opus-mt-itc-ptbr`, `faster-whisper-base`, `faster-whisper-base.en`. `translate-en_pt-1_9` fica de fora.
- Modo desenvolvimento (rodar `python app.py`) mantém o comportamento atual: log ao lado do código, modelos em `models/`.
- Instalação por usuário (`PrivilegesRequired=lowest`), sem admin; assistente em português.
- `--model small` etc. continua baixando do Hugging Face como hoje.
- `models/` continua fora do git.

## Review Focus
- Pasta de instalação só-leitura (Program Files ou usuário sem permissão): o app não pode tentar gravar nela → teste `test_data_dir_frozen_uses_localappdata`.
- `LOCALAPPDATA` ausente: cair em `~/AppData/Local/Glaux` → teste `test_data_dir_frozen_without_localappdata`.
- Modelo Whisper local ausente/incompleto (sem `model.bin`): usar o nome (download) em vez de quebrar → teste `test_whisper_source_falls_back_to_name`.
- Usuário com nome/caminho com acento ou espaço (`C:\Users\João Silva`): instalação e log funcionam → verificação manual no Task 4 com `{userappdata}` padrão; `paths` usa `Path`, nunca concatenação de string.
- Build rodado sem os modelos de tradução convertidos: o script deve falhar com mensagem clara, não gerar instalador sem tradução → verificação no Task 3, Step 2.

---

### Task 1: `paths.py` e uso dele no app

**Files:**
- Create: `paths.py`, `tests/test_paths.py`, `requirements-dev.txt`
- Modify: `app.py:22` (ASSETS), `app.py:241` (log_file), `translator.py:16` (MODELS), `engine.py:93-99` (`_get_whisper`)

**Interfaces:**
- Produces (`paths.py`):
  - `is_frozen() -> bool` — `getattr(sys, "frozen", False)`
  - `resource_dir() -> Path` — `Path(sys._MEIPASS)` se empacotado, senão pasta de `paths.py`
  - `data_dir() -> Path` — empacotado: `Path(os.environ.get("LOCALAPPDATA", Path.home()/"AppData"/"Local")) / "Glaux"`, criada (`mkdir(parents=True, exist_ok=True)`); senão pasta de `paths.py`
  - `ASSETS = resource_dir() / "assets"`, `MODELS = resource_dir() / "models"`
  - `whisper_source(name: str) -> str` — `str(MODELS / f"faster-whisper-{name}")` se esse diretório contém `model.bin`, senão `name`

- [ ] **Step 1:** Criar `requirements-dev.txt` com `-r requirements.txt`, `pyinstaller>=6.11`, `pytest>=8`; instalar: `.venv\Scripts\python -m pip install -r requirements-dev.txt`.
- [ ] **Step 2: Testes que falham** em `tests/test_paths.py` (usar `monkeypatch` em `sys.frozen`, `sys._MEIPASS`, `LOCALAPPDATA`, e `importlib.reload(paths)` ou chamar as funções direto):
  - `test_dev_mode_uses_project_dir`: sem `frozen`, `resource_dir() == data_dir() == Path(paths.__file__).parent`
  - `test_resource_dir_frozen_uses_meipass`: `frozen=True`, `_MEIPASS=tmp_path` → `resource_dir() == tmp_path`
  - `test_data_dir_frozen_uses_localappdata`: `LOCALAPPDATA=tmp_path` → `data_dir() == tmp_path/"Glaux"` e existe
  - `test_data_dir_frozen_without_localappdata`: sem `LOCALAPPDATA`, `Path.home` → `tmp_path` → `tmp_path/"AppData"/"Local"/"Glaux"`
  - `test_whisper_source_uses_local_dir`: com `paths.MODELS` → `tmp_path` e `tmp_path/"faster-whisper-base.en"/"model.bin"` criado → retorna esse caminho
  - `test_whisper_source_falls_back_to_name`: diretório existe sem `model.bin` → retorna `"base.en"`
  (`whisper_source` deve ler `MODELS` do módulo em tempo de chamada para o monkeypatch funcionar.)
- [ ] **Step 3:** `.venv\Scripts\python -m pytest tests -v` → FAIL (ModuleNotFoundError: paths).
- [ ] **Step 4:** Implementar `paths.py`. Trocar `app.py` `ASSETS` por `from paths import ASSETS, data_dir` e log em `data_dir() / "glaux.log"`; `translator.py` `MODELS` por `from paths import MODELS`; `engine.py` `WhisperModel(name, ...)` → `WhisperModel(whisper_source(name), ...)`.
- [ ] **Step 5:** `pytest tests -v` → 6 passed. `python test_translator.py` continua traduzindo.
- [ ] **Step 6:** Commit `feat: centralize resource/data paths for packaged builds`.

### Task 2: Build do app com PyInstaller

**Files:**
- Create: `glaux.spec`, `scripts/fetch_models.py`
- Modify: `.gitignore` (adicionar `build/`, `dist/`)

**Interfaces:**
- Consumes: `paths.MODELS` layout (Task 1).
- Produces: `dist\Glaux\Glaux.exe` (onedir) com `assets\` e `models\` ao lado (em `_internal`, que é `sys._MEIPASS`).

- [ ] **Step 1:** `scripts/fetch_models.py`: para `base` e `base.en`, `huggingface_hub.snapshot_download("Systran/faster-whisper-<n>", local_dir=MODELS/"faster-whisper-<n>")` (cópias reais, sem symlinks; usa o cache se já existir; `HF_HUB_DISABLE_XET=1`). Depois verifica `model.bin` em `opus-mt-en-ptbr` e `opus-mt-itc-ptbr`; se faltar, sai com código 1 e mensagem "Rode scripts\\setup_windows.ps1 primeiro para converter os modelos de tradução."
- [ ] **Step 2:** `glaux.spec`: `Analysis(["app.py"])`, `datas` = `assets/*` → `assets`, e cada uma das 4 pastas de modelo → `models/<pasta>`; `collect_data_files`/`collect_dynamic_libs` para `faster_whisper` (inclui `assets/silero_vad*.onnx`), `ctranslate2`, `sentencepiece`; `hiddenimports` gerados por `collect_submodules("pyaudiowpatch")` se preciso. `EXE(name="Glaux", console=False, icon="assets/glaux.ico")`, `COLLECT(name="Glaux")`. `excludes=["torch","matplotlib","pytest"]`.
- [ ] **Step 3:** `.venv\Scripts\python scripts\fetch_models.py` e depois `.venv\Scripts\pyinstaller glaux.spec --noconfirm`. Esperado: `dist\Glaux\Glaux.exe` existe.
- [ ] **Step 4:** Verificar: desconectar acesso ao HF (`$env:HF_HUB_OFFLINE=1`) e abrir `dist\Glaux\Glaux.exe`; `%LOCALAPPDATA%\Glaux\glaux.log` mostra modelos carregados de `...\_internal\models\faster-whisper-base*`, status "Pronto", e legenda aparece tocando um vídeo em inglês. Sem erro de import no log.
- [ ] **Step 5:** Commit `build: PyInstaller spec and model fetch script`.

### Task 3: Instalador Inno Setup e script de build

**Files:**
- Create: `installer/glaux.iss`, `scripts/build_windows.ps1`, `THIRD_PARTY_LICENSES.txt`

**Interfaces:**
- Consumes: `dist\Glaux\` (Task 2).
- Produces: `dist\GlauxSetup-<versão>.exe`. Versão definida uma vez em `build_windows.ps1` (`$Version = "1.0.0"`) e passada ao ISCC com `/DAppVersion=$Version`.

- [ ] **Step 1:** `installer/glaux.iss`: `AppName=Glaux`, `AppVersion={#AppVersion}`, `AppId` com GUID fixo novo, `DefaultDirName={localappdata}\Programs\Glaux`, `PrivilegesRequired=lowest`, `OutputDir=..\dist`, `OutputBaseFilename=GlauxSetup-{#AppVersion}`, `SetupIconFile=..\assets\glaux.ico`, `Compression=lzma2/max`, `SolidCompression=yes`, `DiskSpanning=no`, `ArchitecturesInstallIn64BitMode=x64compatible`, `[Languages]` `BrazilianPortuguese` (`compiler:Languages\BrazilianPortuguese.isl`); `[Files]` `..\dist\Glaux\*` recursivo e `..\THIRD_PARTY_LICENSES.txt`; `[Icons]` Menu Iniciar e Área de Trabalho (tarefa marcada por padrão); `[Run]` "Abrir o Glaux" ao final (`postinstall nowait skipifsilent`); `[UninstallDelete]` `{localappdata}\Glaux`.
- [ ] **Step 2:** `scripts/build_windows.ps1`: `$ErrorActionPreference="Stop"`; localiza `ISCC.exe` (Program Files (x86)/Program Files/`%LOCALAPPDATA%\Programs\Inno Setup 6`), se ausente orienta `winget install JRSoftware.InnoSetup`; roda `fetch_models.py` (para se falhar), `pytest tests`, `pyinstaller glaux.spec --noconfirm`, `ISCC /DAppVersion=$Version installer\glaux.iss`; imprime caminho e tamanho do instalador. Verificar a falha clara renomeando temporariamente `models\opus-mt-itc-ptbr\model.bin`.
- [ ] **Step 3:** `THIRD_PARTY_LICENSES.txt`: textos/avisos MIT de OpenAI Whisper, faster-whisper (SYSTRAN), CTranslate2 (OpenNMT); Apache-2.0 de sentencepiece; BSD-3 de numpy; MIT de PyAudioWPatch/PortAudio; Python (PSF) e Tcl/Tk; e atribuição CC-BY 4.0: "Modelos de tradução OPUS-MT (Helsinki-NLP/opus-mt-tc-big-en-pt e Helsinki-NLP/opus-mt-tc-big-itc-itc), Language Technology Research Group, Universidade de Helsinque — CC BY 4.0 — convertidos para CTranslate2 int8 e quantizados." Conferir a licença de cada modelo no cartão do Hugging Face.
- [ ] **Step 4:** `winget install JRSoftware.InnoSetup` (se faltar) e `powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1` → `dist\GlauxSetup-1.0.0.exe`.
- [ ] **Step 5:** Commit `build: Inno Setup installer and one-command build script`.

### Task 4: Verificação ponta a ponta e README

**Files:**
- Modify: `README.md` (seção "Gerar o instalador (Windows)")

- [ ] **Step 1:** Instalar com `dist\GlauxSetup-1.0.0.exe` sem admin; confere atalhos no Menu Iniciar e Área de Trabalho, ícone do Glaux, assistente em português.
- [ ] **Step 2:** Abrir pelo atalho com `HF_HUB_OFFLINE=1` definido no usuário (ou rede desligada): chega em "Pronto", legenda EN e ES aparecem; log em `%LOCALAPPDATA%\Glaux\glaux.log`; nada gravado em `%LOCALAPPDATA%\Programs\Glaux`.
- [ ] **Step 3:** Desinstalar pelo Painel: remove pasta do programa, atalhos e `%LOCALAPPDATA%\Glaux`.
- [ ] **Step 4:** README: pré-requisitos do build (setup_windows.ps1 já rodado, Inno Setup), comando único, onde sai o instalador, aviso do SmartScreen sem certificado.
- [ ] **Step 5:** Commit `docs: how to build the Windows installer`.
