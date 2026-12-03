# screenshareproject - Sistemas operacionais

Controlador (cliente TCP) e agente (servidor TCP) em Python, conversando por um protocolo
proprio: JSON precedido de 4 bytes com o tamanho (length-prefixing). Uso apenas em maquinas
proprias; o agente mostra um aviso visivel enquanto esta rodando.

## Instalacao

```
pip install -r requirements.txt
```

Requer Python 3.10+ (usa `match`). Dependencias: `psutil`, `pynput`, `mss`, `pillow` e
`cryptography`. No Windows o agente executa comandos no `pwsh`; no Linux, no `sh`. A janela
de aviso do agente e a interface do controlador usam `tkinter` (vem com o Python no Windows;
no Linux precisa instalar a parte: `sudo apt install python3-tk`, `sudo pacman -S tk`, `sudo dnf install tk` e similares).

## Execucao

Na maquina administrada (inicio manual; pede o segredo da sessao, minimo 6 caracteres, e mostra
a janela de aviso):

```
cd src
python agent.py
```

Na primeira execucao o agente gera um certificado TLS autoassinado em `src/certs/`. A janela
de aviso fica sempre no topo da tela e mostra a impressao digital (SHA-256) dele: amarela
("Aguardando conexao...") enquanto ninguem esta conectado, vermelha ("Esta maquina esta sob
controle remoto", com o endereco do controlador) durante uma sessao. No Windows, aceite o aviso do firewall pra
liberar a porta 5000.

Na maquina do operador:

```
cd src
python controller.py [endereco-do-agente]           # interface grafica
python controller.py [endereco-do-agente] --texto   # plano B: so terminal
```

Na interface: digite endereco e segredo, clique **Conectar**. Pode conectar varios agentes e
trocar entre eles na lista "Agente ativo".

| Area | O que faz |
|---|---|
| Tela | imagem ao vivo do agente (~10 fps em LAN). Clique esquerdo/direito/meio, arrastar (botao esquerdo segurado: MOUSE_BUTTON pressiona/solta e os movimentos sao agrupados, sem gerar varios cliques) e roda do mouse vao pro agente; clique na tela e digite pra mandar teclas (Ctrl+letra vira combinacao). O checkbox "transmitir tela" pausa a transmissao |
| Seguranca | agente, versao TLS e cifra, impressao digital do certificado, pinning, autenticacao, fps |
| Bash | os comandos da tabela abaixo; saida do shell do agente |

### Seguranca (fase 5)

- **TLS 1.3** em todo o canal (`ssl`), certificado autoassinado do agente.
- **Autenticacao** (segredo de 6+ caracteres; 2 s de espera apos cada erro) antes de qualquer comando: o agente manda um nonce aleatorio, o controlador
  responde `HMAC-SHA256(segredo, nonce)`. O segredo nunca trafega; errou, a conexao cai.
- **Kill switch** no agente: `Ctrl+Shift+F12` (atalho global; teclas injetadas pelo controlador sao
  ignoradas, so a tecla fisica conta), botao **ENCERRAR AGENTE** na janela de aviso, fechar a
  janela de aviso (so quando nenhum controlador esta conectado), ou `Ctrl+C`.
- **Logs:** `src/agent.log` e `src/controller.log`, com data/hora, origem e cada comando
  (`SCREENSHOT` e `MOUSE_MOVE` ficam fora do log, por serem frequentes demais).

## Comandos do controlador

| Comando | Acao do protocolo | O que faz |
|---|---|---|
| `info` | SYSINFO | SO, usuario, hostname, CPU, memoria, discos |
| `ls [pasta]` / `cd <pasta>` | LS | lista/navega diretorios do agente |
| `get <arquivo>` / `put <arquivo>` | FILEINFO, GET, PUT | transfere arquivo em blocos de 256 KiB com SHA-256 |
| `clique [esq\|dir\|meio] [duplo]` | MOUSE_CLICK | clique simples ou duplo |
| `rolar <n> [h]` | MOUSE_SCROLL | rolagem vertical (e horizontal) |
| `digitar <texto>` | KEY `texto` | digita o texto |
| `tecla <combo>` | KEY `combo` | combinacao, ex.: `tecla ctrl+c`, `tecla alt+tab`, `tecla enter` |
| `print` | SCREENSHOT `png` | salva a tela inteira do agente em `downloads/` |
| `ajuda` | -- | lista os comandos |
| `sair` | -- | encerra a sessao |
| qualquer outra coisa | EXEC | roda no shell do agente, devolve stdout/stderr/codigo |

## Protocolo

```
[ 4 bytes big-endian: tamanho N ][ N bytes: JSON UTF-8 ]
{"id": "<uuid>", "tipo": "comando", "acao": "MOUSE_MOVE", "args": {"x": 840, "y": 410}}
{"id": "<mesmo uuid>", "tipo": "resposta", "acao": "MOUSE_MOVE", "resultado": {"ok": true, "x": 840, "y": 410}}
```

Handshake (dentro do TLS, antes de qualquer comando):

```
agente      -> {"tipo": "evento",   "acao": "AUTH_DESAFIO", "args": {"nonce": "<64 hex>"}}
controlador -> {"tipo": "comando",  "acao": "AUTH", "args": {"hmac": "<HMAC-SHA256(segredo, nonce)>"}}
agente      -> {"tipo": "resposta", "acao": "AUTH", "resultado": {"ok": true}}   (ou ok:false e fecha)
```

Tela: `SCREENSHOT {"formato": "jpeg"|"png", "qualidade": 55, "largura_max": 1280}` devolve
`dados` (base64) e `tela_x/tela_y/tela_largura/tela_altura`, usados pra converter o clique na
imagem em coordenada real do agente. A tela continua e uma sequencia de SCREENSHOTs.

Mouse: `MOUSE_MOVE {"x", "y"}` posiciona o cursor em coordenada absoluta (no Windows via
`SendInput`/`SetCursorPos`, cobrindo a area de todos os monitores; no Linux via `pynput`).
`MOUSE_BUTTON {"botao": "esq"|"dir"|"meio", "pressionado": true|false}` pressiona ou solta
um botao (usado no arrastar); `MOUSE_CLICK {"botao", "duplo"}` faz o clique completo.

Toda resposta tem `resultado.ok`; quando `false`, `resultado.erro` explica o motivo.
