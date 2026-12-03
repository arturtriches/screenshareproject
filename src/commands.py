import base64, os, time
from protocol import file_sha256, CHUNK_SIZE

DOWNLOAD_FOLDER = "downloads"

HELP = """comandos: ls [pasta], cd <pasta>, get <arquivo>, put <arquivo>, info, print, ajuda, sair
entrada : mouse <x> <y>, mouse rel <dx> <dy>, clique [esq|dir|meio] [duplo],
          rolar <n>, digitar <texto>, tecla <combo ex: ctrl+c>
qualquer outra coisa e executada no shell do agente"""


def show_result(result, out):
    if not result["ok"]:
        out(f"erro: {result['erro']}")
        return
    out(result["stdout"], end="")
    if result["stderr"]:
        out(result["stderr"], end="")
    out(f"[codigo de saida: {result['codigo']}]")


def show_info(info, out):
    if not info["ok"]:
        out(f"erro: {info['erro']}")
        return
    out(f"maquina : {info['maquina']} (usuario {info['usuario']})")
    out(f"sistema : {info['so']} {info['versao']}, shell {info['shell']}")
    out(f"cpu     : {info['cpu_nucleos']} nucleos, {info['cpu_pct']}% em uso")
    out(f"memoria : {info['mem_total_gb']} GB, {info['mem_uso_pct']}% em uso")
    for disk in info["discos"]:
        out(f"disco   : {disk['ponto']} {disk['livre_gb']} GB livres de {disk['total_gb']} GB ({disk['uso_pct']}% usado)")


def show_listing(listing, out):
    if not listing["ok"]:
        out(f"erro: {listing['erro']}")
        return
    out(f"conteudo de {listing['caminho']}:")
    for item in listing["itens"]:
        size = "<DIR>" if item["tipo"] == "dir" else str(item["tamanho"])
        out(f"{item['modo']}  {item['modificado']}  {size:>12}  {item['nome']}")
    out(f"[{len(listing['itens'])} itens]")


def show_ok(result, out):
    if not result["ok"]:
        out(f"erro: {result['erro']}")
    elif "x" in result:
        out(f"ok, cursor em ({result['x']}, {result['y']})")
    else:
        out("ok")


def download(s, remote_path, out):
    meta = s.request("FILEINFO", {"base": s.folder, "caminho": remote_path})
    if not meta["ok"]:
        out(f"erro: {meta['erro']}")
        return

    os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)
    name = os.path.basename(meta["nome"].replace("\\", "/"))
    if name in ("", ".", ".."):
        out(f"erro: nome de arquivo invalido: {meta['nome']}")
        return
    local_path = os.path.join(DOWNLOAD_FOLDER, name)
    total = meta["tamanho"]
    offset = 0
    with open(local_path, "wb") as f:
        while offset < total:
            chunk = s.request("GET", {"base": s.folder, "caminho": remote_path, "offset": offset})
            if not chunk["ok"]:
                out(f"erro: {chunk['erro']}")
                return
            data = base64.b64decode(chunk["dados"])
            if not data:
                break
            f.write(data)
            offset += len(data)
            out(f"\rbaixando {meta['nome']}: {offset}/{total} bytes", end="")
    out(f"\nbaixou {offset} bytes")

    if file_sha256(local_path) == meta["sha256"]:
        out(f"ok, salvo em {os.path.abspath(local_path)} (sha256 confere)")
    else:
        out("ATENCAO: sha256 nao confere, o arquivo veio corrompido")


def upload(s, local_path, out):
    if not os.path.isfile(local_path):
        out(f"erro: arquivo local nao existe: {local_path}")
        return

    name = os.path.basename(local_path)
    total = os.path.getsize(local_path)
    offset = 0
    with open(local_path, "rb") as f:
        while True:
            data = f.read(CHUNK_SIZE)
            args = {"base": s.folder, "caminho": name, "offset": offset,
                    "dados": base64.b64encode(data).decode("ascii")}
            answer = s.request("PUT", args)
            if not answer["ok"]:
                out(f"erro: {answer['erro']}")
                return
            offset += len(data)
            out(f"\renviando {name}: {offset}/{total} bytes", end="")
            if offset >= total:
                break
    out(f"\nenviou {offset} bytes")

    meta = s.request("FILEINFO", {"base": s.folder, "caminho": name})
    if meta["ok"] and meta["sha256"] == file_sha256(local_path):
        out(f"ok, salvo no agente em {answer['caminho']} (sha256 confere)")
    else:
        out("ATENCAO: sha256 nao confere, o arquivo chegou corrompido")


def save_screenshot(s, out):
    shot = s.request("SCREENSHOT", {"formato": "png", "largura_max": 0})
    if not shot["ok"]:
        out(f"erro: {shot['erro']}")
        return
    os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)
    path = os.path.join(DOWNLOAD_FOLDER, f"tela_{time.strftime('%Y%m%d_%H%M%S')}.png")
    with open(path, "wb") as f:
        f.write(base64.b64decode(shot["dados"]))
    out(f"captura salva em {os.path.abspath(path)}")


def mouse_command(s, rest, out):
    parts = rest.split()
    absolute = True
    if parts and parts[0] == "rel":
        absolute = False
        parts = parts[1:]
    if len(parts) != 2:
        out("uso: mouse <x> <y>  |  mouse rel <dx> <dy>")
        return
    try:
        x, y = int(parts[0]), int(parts[1])
    except ValueError:
        out("erro: coordenadas precisam ser inteiras")
        return
    show_ok(s.request("MOUSE_MOVE", {"x": x, "y": y, "abs": absolute}), out)


def click_command(s, rest, out):
    button = "esq"
    double = False
    for part in rest.split():
        if part in ("esq", "dir", "meio"):
            button = part
        elif part == "duplo":
            double = True
        else:
            out("uso: clique [esq|dir|meio] [duplo]")
            return
    show_ok(s.request("MOUSE_CLICK", {"botao": button, "duplo": double}), out)


def scroll_command(s, rest, out):
    parts = rest.split()
    try:
        dy = int(parts[0]) if parts else 0
        dx = int(parts[1]) if len(parts) > 1 else 0
    except ValueError:
        out("uso: rolar <linhas> [horizontal]  (positivo = pra cima)")
        return
    show_ok(s.request("MOUSE_SCROLL", {"dx": dx, "dy": dy}), out)


def run(s, text, out):
    name, _, raw_rest = text.partition(" ")
    rest = raw_rest.strip().strip('"')

    match name:
        case "sair":
            return False
        case "ajuda":
            out(HELP)
        case "info":
            show_info(s.request("SYSINFO", {}), out)
        case "ls":
            show_listing(s.request("LS", {"base": s.folder, "caminho": rest or "."}), out)
        case "cd":
            listing = s.request("LS", {"base": s.folder, "caminho": rest or "."})
            if listing["ok"]:
                s.folder = listing["caminho"]
            else:
                out(f"erro: {listing['erro']}")
        case "get":
            download(s, rest, out)
        case "put":
            upload(s, rest, out)
        case "print":
            save_screenshot(s, out)
        case "mouse":
            mouse_command(s, rest, out)
        case "clique":
            click_command(s, rest, out)
        case "rolar":
            scroll_command(s, rest, out)
        case "digitar":
            show_ok(s.request("KEY", {"texto": raw_rest}), out)
        case "tecla":
            if rest:
                show_ok(s.request("KEY", {"combo": rest.lower().split("+")}), out)
            else:
                out("uso: tecla ctrl+c  |  tecla enter")
        case _:
            show_result(s.request("EXEC", {"cmd": text, "base": s.folder}), out)
    return True
