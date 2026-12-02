# Ferramenta de Administracao Remota via Sockets -- Trabalho de SO

Controlador (cliente TCP) e agente (servidor TCP) em Python, conversando por um protocolo
proprio: JSON precedido de 4 bytes com o tamanho (length-prefixing). Uso apenas em maquinas
proprias/do laboratorio; o agente mostra um aviso visivel enquanto esta rodando.

## Instalacao

```
pip install -r requirements.txt
```

Requer Python 3.10+ (usa `match`). No Windows o agente executa comandos no `pwsh`;
no Linux, no `sh`. O aviso visivel usa `tkinter` (vem com o Python no Windows;
no Linux: `sudo apt install python3-tk`).

## Execucao

Na maquina administrada (inicio manual, aparece a janela de aviso):

```
cd src
python agent.py
```

Na maquina do operador:

```
cd src
python controller.py [endereco-do-agente]   # padrao 127.0.0.1
```

Para encerrar o agente: Ctrl+C no terminal dele.

> O agente escuta apenas em `127.0.0.1` ate a fase 5 (autenticacao + TLS) estar pronta.
> Para a demonstracao em duas maquinas, troque `HOST` em `src/agent.py` para `0.0.0.0`.

## Comandos do controlador

| Comando | Acao do protocolo | O que faz |
|---|---|---|
| `info` | SYSINFO | SO, usuario, hostname, CPU, memoria, discos |
| `ls [pasta]` / `cd <pasta>` | LS | lista/navega diretorios do agente |
| `get <arquivo>` / `put <arquivo>` | FILEINFO, GET, PUT | transfere arquivo em blocos de 256 KiB com SHA-256 |
| `mouse <x> <y>` | MOUSE_MOVE `abs:true` | posiciona o cursor (absoluto) |
| `mouse rel <dx> <dy>` | MOUSE_MOVE `abs:false` | move o cursor (relativo) |
| `clique [esq\|dir\|meio] [duplo]` | MOUSE_CLICK | clique simples ou duplo |
| `rolar <n> [h]` | MOUSE_SCROLL | rolagem vertical (e horizontal) |
| `digitar <texto>` | KEY `texto` | digita o texto |
| `tecla <combo>` | KEY `combo` | combinacao, ex.: `tecla ctrl+c`, `tecla alt+tab`, `tecla enter` |
| `sair` | -- | encerra a sessao |
| qualquer outra coisa | EXEC | roda no shell do agente, devolve stdout/stderr/codigo |

## Protocolo

```
[ 4 bytes big-endian: tamanho N ][ N bytes: JSON UTF-8 ]
{"id": "<uuid>", "tipo": "comando", "acao": "MOUSE_MOVE", "args": {"x": 840, "y": 410, "abs": true}}
{"id": "<mesmo uuid>", "tipo": "resposta", "acao": "MOUSE_MOVE", "resultado": {"ok": true, "x": 840, "y": 410}}
```

Toda resposta tem `resultado.ok`; quando `false`, `resultado.erro` explica o motivo.
