import socket, sys, uuid
from protocol import send_message, recv_message

HOST = "127.0.0.1"
PORT = 5000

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

def main():
    host = HOST

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((host, PORT))
    print(f"conectou em {host}:{PORT}")

    try:
        info = request(sock, "SYSINFO", {})
        if info["ok"]:
            print(f"agente: {info['so']} {info['versao']} ({info['maquina']}), comandos vao pro {info['shell']}")
        print("digite um comando do shell, 'info' pra ver o sistema do agente ou 'sair'")
        while True:
            try:
                text = input("> ").strip()
            except EOFError:
                break
            if text == "":
                continue
            if text == "sair":
                break
            if text == "info":
                show_info(request(sock, "SYSINFO", {}))
            else:
                show_result(request(sock, "EXEC", {"cmd": text}))
    except ConnectionError as e:
        print(f"perdeu conexao: {e}")
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()

if __name__ == "__main__":
    main()
