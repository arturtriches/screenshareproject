import base64, getpass, os, platform, signal, socket, ssl, stat, subprocess, sys, threading, time, uuid
from datetime import datetime
import psutil
from pynput import keyboard
import input_control, screen
from indicator import Indicator
from protocol import (send_message, recv_message, file_sha256, CHUNK_SIZE, PORT,
                      new_nonce, check_proof, cert_fingerprint, setup_log)
from tls_cert import ensure_certificate

HOST = "0.0.0.0"
EXEC_TIMEOUT = 30
AUTH_TIMEOUT = 10
AUTH_FAIL_DELAY = 2
MIN_SECRET = 8
KILL_SWITCH = "<ctrl>+<shift>+<f12>"
QUIET_ACTIONS = {"SCREENSHOT"}

log = setup_log("agent")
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
            case "SCREENSHOT":
                result = screen.screenshot(args.get("formato", "jpeg"), args.get("qualidade", 60),
                                           args.get("largura_max", 1280))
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

def record(text, console=True):
    log.info(text)
    if console:
        print(text)


def authenticate(conn, origin, secret):
    nonce = new_nonce()
    send_message(conn, {"id": str(uuid.uuid4()), "tipo": "evento", "acao": "AUTH_DESAFIO", "args": {"nonce": nonce}})
    reply = recv_message(conn)
    args = reply.get("args") if isinstance(reply, dict) else None
    ok = isinstance(args, dict) and reply.get("acao") == "AUTH" and check_proof(secret, nonce, args.get("hmac", ""))
    result = {"ok": True} if ok else {"ok": False, "erro": "autenticacao recusada"}
    send_message(conn, {"id": reply.get("id") if isinstance(reply, dict) else None,
                        "tipo": "resposta", "acao": "AUTH", "resultado": result})
    record(f"[{origin}] autenticacao {'aceita' if ok else 'RECUSADA'}")
    if not ok:
        time.sleep(AUTH_FAIL_DELAY)
    return ok


def serve_one_controller(raw_conn, addr, indicator, tls_context, secret):
    origin = f"{addr[0]}:{addr[1]}"
    record(f"[{origin}] conexao recebida")
    conn = raw_conn
    try:
        raw_conn.settimeout(AUTH_TIMEOUT)
        conn = tls_context.wrap_socket(raw_conn, server_side=True)
        record(f"[{origin}] canal {conn.version()} {conn.cipher()[0]}")
        if not authenticate(conn, origin, secret):
            return
        conn.settimeout(None)
        indicator.set_controlled(origin)
        while True:
            command = recv_message(conn)
            if not isinstance(command, dict) or not isinstance(command.get("args", {}), dict):
                raise ValueError("mensagem fora do formato do protocolo")
            action = command.get("acao")
            shown_args = {k: v for k, v in command.get("args", {}).items() if k != "dados"}
            record(f"[{origin}] {action} {shown_args}", console=action not in QUIET_ACTIONS)
            send_message(conn, handle_command(command))
    except (ConnectionError, OSError, ValueError) as e:
        record(f"[{origin}] sessao finalizada: {e}")
    finally:
        conn.close()


def serve_forever(server, indicator, stop_event, tls_context, secret):
    try:
        while not stop_event.is_set():
            try:
                conn, addr = server.accept()
            except socket.timeout:
                continue
            serve_one_controller(conn, addr, indicator, tls_context, secret)
            indicator.set_waiting(f"aguardando controlador na porta {PORT}")
    except OSError as e:
        if not stop_event.is_set():
            record(f"erro no servidor: {e}")
    finally:
        stop_event.set()


def read_secret():
    secret = os.environ.get("SO_SEGREDO") or getpass.getpass("segredo compartilhado da sessao: ")
    if len(secret) < MIN_SECRET:
        sys.exit(f"segredo precisa ter pelo menos {MIN_SECRET} caracteres")
    return secret


def main():
    secret = read_secret()
    cert_file, key_file = ensure_certificate()
    tls_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls_context.minimum_version = ssl.TLSVersion.TLSv1_3
    tls_context.load_cert_chain(cert_file, key_file)
    with open(cert_file) as f:
        fingerprint = cert_fingerprint(ssl.PEM_cert_to_DER_cert(f.read()))

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen()
    server.settimeout(0.5)
    record(f"agente iniciado, escutando em {HOST}:{PORT} (TLS, impressao digital {fingerprint})")
    print(f"kill switch: Ctrl+Shift+F12, botao na janela de aviso ou Ctrl+C aqui")

    stop_event = threading.Event()

    def kill_switch(reason):
        if not stop_event.is_set():
            record(f"kill switch acionado ({reason})")
        stop_event.set()

    signal.signal(signal.SIGINT, lambda *_: kill_switch("Ctrl+C"))
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, lambda *_: kill_switch("Ctrl+Break"))
    hotkey = keyboard.GlobalHotKeys({KILL_SWITCH: lambda: kill_switch("Ctrl+Shift+F12")})
    hotkey.start()
    indicator = Indicator(PORT, fingerprint, lambda: kill_switch("botao da janela"))

    network = threading.Thread(target=serve_forever, args=(server, indicator, stop_event, tls_context, secret), daemon=True)
    network.start()
    try:
        indicator.run(stop_event)
    finally:
        stop_event.set()
        hotkey.stop()
        server.close()
        record("agente encerrado")


if __name__ == "__main__":
    main()
