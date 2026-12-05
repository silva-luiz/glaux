# Instalador Windows do Glaux — design

## Intenção
Vender o Glaux na Hotmart para pessoas sem conhecimento técnico. O comprador baixa um único
`GlauxSetup.exe`, instala com um assistente em português e usa o app sem Python, sem PowerShell,
sem conversão de modelos e sem internet.

## Objetivos
- `GlauxSetup.exe` (assistente em PT-BR, atalhos na Área de Trabalho e Menu Iniciar, desinstalador).
- App 100% offline desde a primeira abertura: modelos Whisper `base` e `base.en` e os dois
  modelos OPUS-MT já convertidos vão dentro do instalador.
- Instala sem exigir administrador (instalação por usuário), para evitar prompts de UAC.
- Um comando de build (`scripts\build_windows.ps1`) gera o instalador a partir do repositório.

## Não-objetivos (agora)
- Licença / bloqueio por reembolso (próxima etapa; pode trocar PyInstaller por Nuitka).
- macOS.
- Assinatura de código (certificado). O instalador vai mostrar o aviso do SmartScreen.
- Atualização automática.

## Anti-objetivos
- O comprador ter que instalar Python ou rodar script.
- App que baixa algo na primeira abertura (com o `base` padrão).

## Abordagens consideradas
1. **PyInstaller (onedir) + Inno Setup — escolhida.** Mais testada, compatível com
   faster-whisper/ctranslate2. Código Python é fácil de extrair (revisitar na etapa de licença).
2. Nuitka + Inno Setup — protege melhor o código, mas build lento e frágil com libs nativas.
3. Python embutido + scripts (pynsist) — código totalmente exposto; descartada.

## Design
- **Caminhos** (novo módulo `paths.py`):
  - Recursos somente-leitura (`assets/`, `models/`): ao lado do código em desenvolvimento;
    em `sys._MEIPASS`/pasta do exe quando empacotado.
  - Dados graváveis (`glaux.log`, `glaux.prev.log`): `%LOCALAPPDATA%\Glaux` quando empacotado;
    pasta do projeto em desenvolvimento (comportamento atual mantido).
- **Whisper:** se existir `models\faster-whisper-<nome>` (ex. `faster-whisper-base.en`),
  carregar dessa pasta; senão manter o download automático atual (vale para `--model small`).
- **Modelos incluídos:** `opus-mt-en-ptbr`, `opus-mt-itc-ptbr`, `faster-whisper-base`,
  `faster-whisper-base.en`. A pasta Argos (`translate-en_pt-1_9`) fica de fora.
- **Build (`scripts\build_windows.ps1`):** garante os modelos (copia os Whisper do cache do
  Hugging Face ou baixa), roda PyInstaller com `glaux.spec` (sem console, ícone `glaux.ico`),
  depois roda o Inno Setup (`installer\glaux.iss`). Saída em `dist\GlauxSetup-<versão>.exe`.
- **Créditos/licenças:** `THIRD_PARTY_LICENSES.txt` instalado junto (MIT do Whisper,
  faster-whisper, CTranslate2; CC-BY 4.0 dos modelos OPUS-MT com atribuição ao Helsinki-NLP).
- **Ferramentas de build:** PyInstaller no `.venv`; Inno Setup 6 instalado via winget.

## Verificação
- Rodar o `Glaux.exe` gerado pelo PyInstaller e o app instalado: chega em "Pronto" sem
  internet de download, legendas aparecem com áudio do sistema, log vai para `%LOCALAPPDATA%\Glaux`.
- `test_pipeline.py` / `test_translator.py` continuam passando em modo desenvolvimento.

## Deixado para o implementador
- Nome/versão exibidos no assistente, texto da tela final, compressão do Inno (lzma2).
