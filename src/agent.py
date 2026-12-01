import getpass, platform, socket, subprocess
import psutil
from protocol import send_message, recv_message

HOST = "127.0.0.1"
PORT = 5000
EXEC_TIMEOUT = 30
GB = 1024 ** 3

IS_WINDOWS = platform.system() == "Windows"
SHELL_NAME = "pwsh" if IS_WINDOWS else "sh"


def build_shell_command(cmd):
    if IS_WINDOWS:
        setup = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; $PSStyle.OutputRendering = 'PlainText'; "
        return ["pwsh", "-NoProfile", "-Command", setup + cmd]
    return ["sh", "-c", cmd]


def run_shell(cmd):
    if not cmd:
        return {"ok": False, "erro": "comando vazio"}
    try:
        proc = subprocess.run(
            build_shell_command(cmd),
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
    }


def handle_command(command):
    action = command.get("acao")
    args = command.get("args", {})

    try:
        match action:
            case "ECHO":
                result = {"ok": True, "texto": args.get("texto", "")}
            case "EXEC":
                result = run_shell(args.get("cmd", ""))
            case "SYSINFO":
                result = system_info()
            case _:
                result = {"ok": False, "erro": f"acao desconhecida: {action}"}
    except Exception as e:
        result = {"ok": False, "erro": f"falha interna: {e}"}

    return {
        "id": command.get("id"),
        "tipo": "resposta",
        "acao": action,
        "resultado": result,
    }

def serve_one_controller(conn, addr):
    print(f"*** ESSA MAQUINA ESTA SENDO CONTROLADA POR {addr[0]}:{addr[1]} ***")
    try:
        while True:
            command = recv_message(conn)
            print(f"recebeu: {command}")
            response = handle_command(command)
            send_message(conn, response)
    except (ConnectionError, ValueError) as e:
        print(f"sessao finalizada: {e}")
    finally:
        conn.close()

def main():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    server.bind((HOST, PORT))
    server.listen()
    print(f"escutando na porta {PORT} (Ctrl+C pra sair)")

    try:
        while True:
            conn, addr = server.accept()
            serve_one_controller(conn, addr)
            print("esperando proximo controlador")
    except KeyboardInterrupt:
        print("parou")
    finally:
        server.close()

if __name__ == "__main__":
    main()
