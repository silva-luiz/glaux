# Distribuição para a Hotmart — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Instalador 1.1.0 com termos de uso, guia de instalação em PDF e upload para o Cloudflare R2 com um comando.

**Architecture:** Mudanças só de build e entrega: `installer/glaux.iss` ganha `LicenseFile`, `scripts/build_windows.ps1` ganha `-Version` e SHA-256, o guia é um HTML convertido em PDF pelo Edge headless e `scripts/upload_release.ps1` envia o arquivo com `rclone` (S3 do R2) e confere pela URL pública.

**Tech Stack:** PowerShell 5.1, Inno Setup 6, PyInstaller, rclone, Microsoft Edge (headless print-to-pdf).

**Spec:** `docs/superpowers/specs/2026-12-05-distribution-design.md`

## Global Constraints

- Nenhuma credencial em arquivo do repositório. O rclone recebe a configuração por variáveis `RCLONE_CONFIG_R2_*` montadas a partir de `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID` e `R2_SECRET_ACCESS_KEY` (escopo User). Os scripts nunca imprimem esses valores.
- Bucket `glaux-downloads`. URL base padrão `https://pub-84298af65514464ab82a8a3940f3e940.r2.dev`.
- Textos para o comprador em PT-BR. Versão `1.1.0`.
- `pytest tests` continua verde.

## Review Focus

1. **Variáveis do R2 ausentes ou vazias:** o upload deve parar com uma mensagem clara, antes de chamar o rclone (Task 3, Step 3).
2. **rclone ausente:** o script orienta `winget install Rclone.Rclone` e para (Task 3, Step 3).
3. **Upload de 743 MB que cai no meio:** o rclone faz multipart com novas tentativas; a verificação final compara o tamanho remoto com o local e falha se for diferente (Task 3, Step 5).
4. **Instalação por cima da 1.0.0:** os termos aparecem e o `AppId` igual atualiza a versão anterior (Task 1, Step 4).
5. **Caminho do Edge diferente:** o script do guia procura o Edge e o Chrome nos caminhos padrão e falha com uma mensagem clara se não achar nenhum (Task 2, Step 2).

---

### Task 1: Termos de uso e versão 1.1.0 no instalador

**Files:**
- Create: `installer/termos-de-uso.txt` (UTF-8 com BOM, para o Inno exibir os acentos)
- Modify: `installer/glaux.iss` (`[Setup]`: `LicenseFile=termos-de-uso.txt`), `scripts/build_windows.ps1`

- [ ] **Step 1:** Escrever `termos-de-uso.txt`, curto, em PT-BR: licença de uso pessoal para quem comprou; proibido redistribuir ou revender o instalador; software fornecido "como está", sem garantia; processamento 100% local, nenhum áudio ou texto enviado; créditos e licenças de terceiros em `THIRD_PARTY_LICENSES.txt` na pasta do programa.
- [ ] **Step 2:** `build_windows.ps1`: `param([string]$Version = "1.1.0")`. No fim, imprimir `SHA-256: <hash>` (`Get-FileHash -Algorithm SHA256`) e gravar `dist\GlauxSetup-<versão>.exe.sha256.txt`.
- [ ] **Step 3:** Rodar `powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1`. Esperado: `dist\GlauxSetup-1.1.0.exe`, a linha `SHA-256:` e o arquivo `.sha256.txt`.
- [ ] **Step 4 (com o usuário):** Instalar por cima da 1.0.0. Esperado: a página "Termos de uso" exige aceite, e o Glaux abre e legenda.
- [ ] **Step 5:** Commit `build: 1.1.0 installer with terms of use and SHA-256`.

### Task 2: Guia de instalação em PDF

**Files:**
- Create: `docs/guia/guia-de-instalacao.html` (fonte, com CSS de impressão A4), `scripts/build_guide.ps1`

- [ ] **Step 1:** Escrever o guia com as seções do spec §3. Requisitos: Windows 10/11 64 bits, ~2 GB livres, 8 GB de RAM. O aviso do SmartScreen: "O Windows protegeu o computador" → **Mais informações** → **Executar assim mesmo**, só para o arquivo baixado pelo link da área de membros. Smart App Control: Segurança do Windows → Controle de aplicativos e navegador → Configurações do Smart App Control. O SHA-256 entra como `{{SHA256}}` e o contato de suporte como `{{SUPORTE}}`. As imagens ficam marcadas com um quadro "📷 imagem: …".
- [ ] **Step 2:** `build_guide.ps1 -Version 1.1.0 -Support <contato>`: troca `{{SHA256}}` (lido do `.sha256.txt`), `{{SUPORTE}}` e `{{VERSAO}}` num HTML temporário e roda `msedge --headless --disable-gpu --no-pdf-header-footer --print-to-pdf=dist\Glaux-Guia-de-Instalacao-<versão>.pdf`. Se não achar o Edge, usa o Chrome; se não achar nenhum, para com uma mensagem clara.
- [ ] **Step 3:** Rodar. Esperado: o PDF existe, tem menos de 100 MB e não contém `{{` (conferir no HTML temporário).
- [ ] **Step 4:** Commit `docs: customer installation guide (PDF)`.

### Task 3: Upload para o R2

**Files:**
- Create: `scripts/upload_release.ps1`
- Modify: `README.md` (seção de build: guia e upload)

- [ ] **Step 1:** `winget install Rclone.Rclone`, se faltar.
- [ ] **Step 2:** Antes do instalador, testar as credenciais com um arquivo de teste pequeno: enviar, baixar pela URL pública e apagar.
- [ ] **Step 3:** `upload_release.ps1 -Version 1.1.0 [-BaseUrl ...] [-File ...]`:
  - lê as variáveis `R2_*` do ambiente ou do escopo User e para se alguma faltar;
  - localiza o `rclone` (PATH ou pasta do winget) e, se faltar, orienta o `winget` e para;
  - define `RCLONE_CONFIG_R2_TYPE=s3`, `PROVIDER=Cloudflare`, as chaves, `ENDPOINT=https://<conta>.r2.cloudflarestorage.com` e `NO_CHECK_BUCKET=true`, só no processo;
  - roda `rclone copyto <arquivo> r2:glaux-downloads/<nome> --s3-upload-concurrency 4 --progress`.
  Por padrão, envia o instalador e o PDF do guia da versão.
- [ ] **Step 4:** Enviar a 1.1.0. Esperado: a URL pública impressa no fim.
- [ ] **Step 5:** Verificar: o `Content-Length` (requisição HEAD na URL pública) é igual ao tamanho local, e o script para com erro se não for. Uma vez, baixar o arquivo inteiro e conferir o SHA-256.
- [ ] **Step 6:** README: como gerar o guia e publicar (variáveis, `rclone`, comando, domínio próprio). Commit `build: one-command upload of releases to Cloudflare R2`.
