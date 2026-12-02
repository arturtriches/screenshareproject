import base64, getpass, os, platform, signal, socket, stat, subprocess, sys, threading
from datetime import datetime
import psutil
import input_control
from indicator import Indicator
from protocol import send_message, recv_message, file_sha256, CHUNK_SIZE

HOST = "127.0.0.1"
PORT = 5000
EXEC_TIMEOUT = 30
GB = 1024 ** 3

IS_WINDOWS = platform.system() == "Windows"
sys.stdout.reconfigure(line_buffering=True, errors="replace")
SHELL_NAME = "pwsh" if IS_WINDOWS else "sh"


def build_shell_command(cmd):
    if IS_WINDOWS:
        setup = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; $PSStyle.OutputRendering = 'PlainText'; "
        return ["pwsh", "-NoProfile", "-Command", setup + cmd]
    return ["sh", "-c", cmd]


def resolve_path(args):
    base = args.get("base") or os.getcwd()
    return os.path.abspath(os.path.join(base, args.get("caminho", ".")))


def run_shell(cmd, folder):
    if not cmd:
        return {"ok": False, "erro": "comando vazio"}
    if not os.path.isdir(folder):
        return {"ok": False, "erro": f"pasta nao existe: {folder}"}
    try:
        proc = subprocess.run(
            build_shell_command(cmd),
            cwd=folder,
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=EXEC_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "erro": f"comando passou de {EXEC_TIMEOUT}s e foi cancelado"}
    except FileNotFoundError:
        return {"ok": False, "erro": f"shell '{SHELL_NAME}' nao encontrado no agente"}

    return {"ok": True, "stdout": proc.stdout, "stderr": proc.stderr, "codigo": proc.returncode}


def list_disks():
    disks = []
    for part in psutil.disk_partitions():
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        disks.append({
            "ponto": part.mountpoint,
            "total_gb": round(usage.total / GB, 1),
            "livre_gb": round(usage.free / GB, 1),
            "uso_pct": usage.percent,
        })
    return disks


def system_info():
    mem = psutil.virtual_memory()
    return {
        "ok": True,
        "so": platform.system(),
        "versao": platform.release(),
        "maquina": socket.gethostname(),
        "usuario": getpass.getuser(),
        "shell": SHELL_NAME,
        "cpu_nucleos": psutil.cpu_count(),
        "cpu_pct": psutil.cpu_percent(interval=0.5),
        "mem_total_gb": round(mem.total / GB, 1),
        "mem_uso_pct": mem.percent,
        "discos": list_disks(),
        "pasta": os.getcwd(),
    }


def list_dir(path):
    items = []
    with os.scandir(path) as entries:
        for entry in entries:
            try:
                info = entry.stat()
                is_dir = entry.is_dir()
            except OSError:
                continue
            items.append({
                "nome": entry.name,
                "tipo": "dir" if is_dir else "arquivo",
                "tamanho": 0 if is_dir else info.st_size,
                "modo": stat.filemode(info.st_mode),
                "modificado": datetime.fromtimestamp(info.st_mtime).strftime("%Y-%m-%d %H:%M"),
            })
    items.sort(key=lambda item: (item["tipo"] != "dir", item["nome"].lower()))
    return {"ok": True, "caminho": path, "itens": items}


def file_info(path):
    if not os.path.isfile(path):
        return {"ok": False, "erro": f"nao e um arquivo: {path}"}
    return {
        "ok": True,
        "nome": os.path.basename(path),
        "tamanho": os.path.getsize(path),
        "sha256": file_sha256(path),
    }


def read_chunk(path, offset):
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read(CHUNK_SIZE)
    return {"ok": True, "dados": base64.b64encode(data).decode("ascii")}


def write_chunk(path, offset, encoded):
    data = base64.b64decode(encoded)
    mode = "xb" if offset == 0 else "r+b"
    with open(path, mode) as f:
        f.seek(offset)
        f.write(data)
    return {"ok": True, "caminho": path}


def handle_command(command):
    action = command.get("acao")
    args = command.get("args", {})

    try:
        match action:
            case "ECHO":
                result = {"ok": True, "texto": args.get("texto", "")}
            case "EXEC":
                result = run_shell(args.get("cmd", ""), resolve_path(args))
            case "SYSINFO":
                result = system_info()
            case "LS":
                result = list_dir(resolve_path(args))
            case "FILEINFO":
                result = file_info(resolve_path(args))
            case "GET":
                result = read_chunk(resolve_path(args), args.get("offset", 0))
            case "PUT":
                result = write_chunk(resolve_path(args), args.get("offset", 0), args.get("dados", ""))
            case "MOUSE_MOVE":
                result = input_control.mouse_move(args["x"], args["y"], args.get("abs", True))
            case "MOUSE_CLICK":
                result = input_control.mouse_click(args.get("botao", "esq"), args.get("duplo", False))
            case "MOUSE_SCROLL":
                result = input_control.mouse_scroll(args.get("dx", 0), args.get("dy", 0))
            case "KEY":
                if "combo" in args:
                    result = input_control.key_combo(args["combo"])
                else:
                    result = input_control.key_text(args.get("texto", ""))
            case _:
                result = {"ok": False, "erro": f"acao desconhecida: {action}"}
    except KeyError as e:
        result = {"ok": False, "erro": f"argumento faltando: {e}"}
    except (TypeError, ValueError) as e:
        result = {"ok": False, "erro": f"argumento invalido: {e}"}
    except OSError as e:
        result = {"ok": False, "erro": str(e)}
    except Exception as e:
        result = {"ok": False, "erro": f"falha interna: {e}"}

    return {
        "id": command.get("id"),
        "tipo": "resposta",
        "acao": action,
        "resultado": result,
    }

def serve_one_controller(conn, addr, indicator):
    indicator.set_controlled(f"{addr[0]}:{addr[1]}")
    try:
        while True:
            command = recv_message(conn)
            if not isinstance(command, dict):
                raise ValueError("mensagem nao e um objeto JSON")
            shown_args = {k: v for k, v in command.get("args", {}).items() if k != "dados"}
            print(f"recebeu: {command.get('acao')} {shown_args}")
            response = handle_command(command)
            send_message(conn, response)
    except (ConnectionError, OSError, ValueError) as e:
        print(f"sessao finalizada: {e}")
    finally:
        conn.close()


def serve_forever(server, indicator, stop_event):
    try:
        while not stop_event.is_set():
            try:
                conn, addr = server.accept()
            except socket.timeout:
                continue
            serve_one_controller(conn, addr, indicator)
            indicator.set_waiting(f"aguardando controlador na porta {PORT}")
    except OSError as e:
        if not stop_event.is_set():
            print(f"erro no servidor: {e}")
    finally:
        stop_event.set()


def main():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen()
    server.settimeout(0.5)
    print(f"escutando na porta {PORT} (Ctrl+C pra sair)")

    stop_event = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop_event.set())
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, lambda *_: stop_event.set())
    indicator = Indicator(PORT)

    network = threading.Thread(target=serve_forever, args=(server, indicator, stop_event), daemon=True)
    network.start()
    try:
        indicator.run(stop_event)
    finally:
        stop_event.set()
        server.close()
        print("parou")


if __name__ == "__main__":
    main()
