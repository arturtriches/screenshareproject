import base64, os, socket, sys, uuid
from protocol import send_message, recv_message, file_sha256, CHUNK_SIZE

HOST = "127.0.0.1"
PORT = 5000
DOWNLOAD_FOLDER = "downloads"

sys.stdout.reconfigure(errors="replace")

def make_command(action, args):
    return {
        "id": str(uuid.uuid4()),
        "tipo": "comando",
        "acao": action,
        "args": args,
    }

def request(sock, action, args):
    send_message(sock, make_command(action, args))
    return recv_message(sock)["resultado"]

def show_result(result):
    if not result["ok"]:
        print(f"erro: {result['erro']}")
        return
    print(result["stdout"], end="")
    if result["stderr"]:
        print(result["stderr"], end="")
    print(f"[codigo de saida: {result['codigo']}]")

def show_info(info):
    if not info["ok"]:
        print(f"erro: {info['erro']}")
        return
    print(f"maquina : {info['maquina']} (usuario {info['usuario']})")
    print(f"sistema : {info['so']} {info['versao']}, shell {info['shell']}")
    print(f"cpu     : {info['cpu_nucleos']} nucleos, {info['cpu_pct']}% em uso")
    print(f"memoria : {info['mem_total_gb']} GB, {info['mem_uso_pct']}% em uso")
    for disk in info["discos"]:
        print(f"disco   : {disk['ponto']} {disk['livre_gb']} GB livres de {disk['total_gb']} GB ({disk['uso_pct']}% usado)")

def show_listing(listing):
    if not listing["ok"]:
        print(f"erro: {listing['erro']}")
        return
    print(f"conteudo de {listing['caminho']}:")
    for item in listing["itens"]:
        size = "<DIR>" if item["tipo"] == "dir" else str(item["tamanho"])
        print(f"{item['modo']}  {item['modificado']}  {size:>12}  {item['nome']}")
    print(f"[{len(listing['itens'])} itens]")

def download(sock, folder, remote_path):
    meta = request(sock, "FILEINFO", {"base": folder, "caminho": remote_path})
    if not meta["ok"]:
        print(f"erro: {meta['erro']}")
        return

    os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)
    local_path = os.path.join(DOWNLOAD_FOLDER, meta["nome"])
    total = meta["tamanho"]
    offset = 0
    with open(local_path, "wb") as f:
        while offset < total:
            chunk = request(sock, "GET", {"base": folder, "caminho": remote_path, "offset": offset})
            if not chunk["ok"]:
                print(f"\nerro: {chunk['erro']}")
                return
            data = base64.b64decode(chunk["dados"])
            if not data:
                break
            f.write(data)
            offset += len(data)
            print(f"\rbaixando {meta['nome']}: {offset}/{total} bytes", end="")
    print()

    if file_sha256(local_path) == meta["sha256"]:
        print(f"ok, salvo em {os.path.abspath(local_path)} (sha256 confere)")
    else:
        print("ATENCAO: sha256 nao confere, o arquivo veio corrompido")

def upload(sock, folder, local_path):
    if not os.path.isfile(local_path):
        print(f"erro: arquivo local nao existe: {local_path}")
        return

    name = os.path.basename(local_path)
    total = os.path.getsize(local_path)
    offset = 0
    with open(local_path, "rb") as f:
        while True:
            data = f.read(CHUNK_SIZE)
            args = {"base": folder, "caminho": name, "offset": offset,
                    "dados": base64.b64encode(data).decode("ascii")}
            answer = request(sock, "PUT", args)
            if not answer["ok"]:
                print(f"\nerro: {answer['erro']}")
                return
            offset += len(data)
            print(f"\renviando {name}: {offset}/{total} bytes", end="")
            if offset >= total:
                break
    print()

    meta = request(sock, "FILEINFO", {"base": folder, "caminho": name})
    if meta["ok"] and meta["sha256"] == file_sha256(local_path):
        print(f"ok, salvo no agente em {answer['caminho']} (sha256 confere)")
    else:
        print("ATENCAO: sha256 nao confere, o arquivo chegou corrompido")

def main():
    host = HOST

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((host, PORT))
    print(f"conectou em {host}:{PORT}")

    try:
        info = request(sock, "SYSINFO", {})
        folder = info.get("pasta", "")
        if info["ok"]:
            print(f"agente: {info['so']} {info['versao']} ({info['maquina']}), comandos vao pro {info['shell']}")
        print("comandos: ls [pasta], cd <pasta>, get <arquivo>, put <arquivo>, info, sair")
        print("qualquer outra coisa e executada no shell do agente")
        while True:
            try:
                text = input(f"{folder}> ").strip()
            except EOFError:
                break
            if text == "":
                continue

            name, _, rest = text.partition(" ")
            rest = rest.strip().strip('"')

            match name:
                case "sair":
                    break
                case "info":
                    show_info(request(sock, "SYSINFO", {}))
                case "ls":
                    show_listing(request(sock, "LS", {"base": folder, "caminho": rest or "."}))
                case "cd":
                    listing = request(sock, "LS", {"base": folder, "caminho": rest or "."})
                    if listing["ok"]:
                        folder = listing["caminho"]
                    else:
                        print(f"erro: {listing['erro']}")
                case "get":
                    download(sock, folder, rest)
                case "put":
                    upload(sock, folder, rest)
                case _:
                    show_result(request(sock, "EXEC", {"cmd": text, "base": folder}))
    except ConnectionError as e:
        print(f"perdeu conexao: {e}")
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()

if __name__ == "__main__":
    main()
