# Distribuição para venda na Hotmart — design

## Intenção

Vender o Glaux na Hotmart por **R$ 20–30**. Quem compra é um usuário comum de Windows. Ele
precisa baixar, instalar sem se assustar e usar. O produto é a conveniência: um instalador
pronto, sem Python nem terminal. O repositório no GitHub passou a ser **privado** (decisão do
usuário em 2026-12-05).

## Decisões do usuário

- **Sem proteção contra cópia.** O preço é baixo e não compensa chave de licença nem ativação.
  O instalador é vendido como está.
- **Sem assinatura de código por enquanto.** O comprador vê o aviso do SmartScreen, e um guia
  explica "Mais informações → Executar assim mesmo". A assinatura volta a ser avaliada quando
  as vendas justificarem um certificado.
- **Entrega:** o instalador completo (~743 MB) fica no **Cloudflare R2**, e o link vai na área
  de membros da Hotmart. A Hotmart aceita no máximo ~100 MB por arquivo.

## Abordagens consideradas

- **Assinatura:**
  - *Sem assinatura, com guia* (escolhida): custo zero.
  - *Microsoft Store:* assinatura grátis, mas a venda teria que sair da Hotmart.
  - *Certificado pago:* algumas centenas de US$ por ano. A opção barata da Microsoft não
    aceita pessoa física no Brasil.
- **Entrega:**
  - *Instalador completo no R2* (escolhida): zero código, offline desde a instalação.
  - *Instalador pequeno que baixa os modelos na 1ª abertura:* exige código novo e internet
    na primeira abertura.
  - *Google Drive:* mostra aviso de vírus em arquivos grandes e limita downloads.

## Objetivos

1. **Instalador 1.1.0** com as melhorias de legenda.
2. **Termos de uso** exibidos no instalador, em português.
3. **Guia de instalação em PDF** (PT-BR), que cabe como material extra na Hotmart.
4. **Upload para o R2 com um comando**, com um link estável para colar na Hotmart.

## Não-objetivos

- Página de vendas da Hotmart (texto e imagens) e cadastro do produto na Hotmart: o usuário
  faz. Posso escrever o texto num projeto à parte, se ele quiser.
- Assinatura de código, chave de licença, atualização automática, macOS.

## Anti-objetivos

- Credenciais do Cloudflare no git ou em qualquer arquivo do repositório.
- Um guia que mande o comprador desligar o antivírus ou o SmartScreen de forma geral. O guia
  só ensina a liberar o instalador do Glaux, e só se ele foi baixado pelo link da área de membros.

## Design

### 1. Versão 1.1.0
`scripts/build_windows.ps1` passa a aceitar `-Version`, com padrão `1.1.0`. A saída fica em
`dist\GlauxSetup-1.1.0.exe`. O script também imprime o **SHA-256** do instalador, que vai
para o guia.

### 2. Termos de uso no instalador
- *Decisão minha:* o Inno Setup exibe uma página "Termos de uso" que o comprador precisa
  aceitar (`LicenseFile`).
- *Decisão minha:* o texto é curto, em PT-BR:
  - licença de uso pessoal;
  - não redistribuir nem revender o instalador;
  - o software é fornecido "como está";
  - processamento 100% local, nenhum áudio sai do computador;
  - os créditos de terceiros ficam no `THIRD_PARTY_LICENSES.txt`, que já é instalado.
- O usuário revisa o texto antes do lançamento. Não é assessoria jurídica.
- `AppPublisher` continua "Glaux".

### 3. Guia de instalação (PDF)
- `docs/guia/guia-de-instalacao.md` é a fonte, e o PDF é gerado a partir dela.
- Seções:
  1. requisitos (Windows 10/11, 64 bits, ~2 GB livres, 8 GB de RAM);
  2. download pelo link da área de membros e o SHA-256 para conferir (opcional);
  3. o aviso "O Windows protegeu o computador", com o passo a passo;
  4. o caso do Smart App Control, que bloqueia sem botão e precisa ser liberado nas
     configurações;
  5. instalação e primeira abertura (esperar "Pronto");
  6. como usar (idioma, pausar, salvar, tamanho da fonte);
  7. problemas comuns (sem legenda, antivírus, áudio pelo fone certo);
  8. contato de suporte.
- *Decisão minha:* as imagens das telas do Windows são capturadas pelo usuário. Até lá, o
  guia descreve os cliques em texto e deixa marcado onde entra cada imagem.

### 4. Upload para o Cloudflare R2
- O usuário cria a conta, o bucket (`glaux-downloads`) e um token de API com acesso só a
  esse bucket. Ele também ativa o acesso público, pelo domínio `r2.dev` ou por um domínio próprio.
- `scripts/upload_release.ps1 -Version 1.1.0` envia o instalador com `rclone`, porque o
  painel e o `wrangler` não aceitam arquivos desse tamanho de uma vez. As credenciais vêm de
  variáveis de ambiente (`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`), nunca
  de arquivo do repositório.
- *Decisão minha:* o arquivo vai com o nome versionado (`GlauxSetup-1.1.0.exe`) e o script
  imprime a URL pública. A cada versão nova, o usuário troca o link na Hotmart, e as versões
  antigas continuam lá até serem apagadas.
- No fim, o script baixa os primeiros bytes pela URL pública para confirmar que o link funciona.
- **Endereço público:** `-BaseUrl` com padrão `https://pub-84298af65514464ab82a8a3940f3e940.r2.dev`.
  A Cloudflare recomenda o `r2.dev` só para testes, porque ele tem limite de velocidade. O usuário tem o
  domínio `luizera.com.br`. Quando ele estiver gerenciado nesta conta da Cloudflare, o bucket ganha um
  domínio próprio (ex.: `download.luizera.com.br`, ligado no painel do R2) e passa a ser usado com
  `-BaseUrl https://download.luizera.com.br`.

## Testes e verificação

- O build gera `GlauxSetup-1.1.0.exe`. Instalar mostra a página de termos, e o app abre e
  legenda (como no plano do instalador).
- O upload foi verificado pela URL pública: tamanho igual ao do arquivo local e SHA-256
  conferido baixando o arquivo inteiro uma vez.
- O PDF do guia abre e tem menos de 100 MB.
- Os testes existentes continuam passando (`pytest tests`).

## Deixado para quem implementar

A ferramenta que gera o PDF a partir do Markdown, a formatação do guia, e a instalação do
`rclone` (por winget) com o script orientando quando ele faltar.
