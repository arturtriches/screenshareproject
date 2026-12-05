import hashlib, json, os, socket, ssl, threading, time
from protocol import (send_message, recv_message, make_command, auth_proof, cert_fingerprint,
                      setup_log, PORT, QUIET_ACTIONS)

log = setup_log("controller")
KNOWN_AGENTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "known_agents.json")


def check_pinned(address, der_cert):
    digest = hashlib.sha256(der_cert).hexdigest()
    known = {}
    if os.path.isfile(KNOWN_AGENTS):
        with open(KNOWN_AGENTS, encoding="utf-8") as f:
            known = json.load(f)
    if address not in known:
        known[address] = digest
        with open(KNOWN_AGENTS, "w", encoding="utf-8") as f:
            json.dump(known, f, indent=2)
        return "novo (registrado em known_agents.json)"
    if known[address] != digest:
        raise ssl.SSLError(f"certificado de {address} mudou! possivel man-in-the-middle "
                           f"(se o agente gerou certificado novo, apague a linha em known_agents.json)")
    return "confere com o registrado"


class Session:
    def __init__(self, host, secret, port=PORT):
        self.host, self.port = host, port
        self.lock = threading.Lock()
        self.request_lock = threading.Lock()

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        raw = socket.create_connection((host, port), timeout=10)
        try:
            self.sock = context.wrap_socket(raw)
            self.tls = f"{self.sock.version()} / {self.sock.cipher()[0]}"
            der_cert = self.sock.getpeercert(binary_form=True)
            self.fingerprint = cert_fingerprint(der_cert)
            self.pinning = check_pinned(f"{host}:{port}", der_cert)
            self._authenticate(secret)
        except Exception:
            raw.close()
            raise
        self.sock.settimeout(60)
        self.since = time.strftime("%H:%M:%S")
        self.info = self.request("SYSINFO", {})
        self.folder = self.info.get("pasta", "")
        self.name = f"{self.info.get('maquina', host)} ({host})"
        log.info(f"[{host}:{port}] conectado e autenticado, {self.tls}, cert {self.fingerprint}")

    def _authenticate(self, secret):
        challenge = recv_message(self.sock)
        if challenge.get("acao") != "AUTH_DESAFIO":
            raise ConnectionError("agente nao iniciou o handshake")
        send_message(self.sock, make_command("AUTH", {"hmac": auth_proof(secret, challenge["args"]["nonce"])}))
        try:
            answer = recv_message(self.sock)["resultado"]
        except ConnectionError:
            answer = {"ok": False}
        if not answer.get("ok"):
            log.info(f"[{self.host}:{self.port}] autenticacao recusada")
            raise PermissionError("autenticacao recusada (segredo incorreto)")

    def request(self, action, args):
        command = make_command(action, args)
        with self.request_lock:
            if action not in QUIET_ACTIONS:
                log.info(
                    f"[{self.host}:{self.port}] {action} "
                    f"{ {k: v for k, v in args.items() if k != 'dados'} }"
                )
            send_message(self.sock, command)
            answer = recv_message(self.sock)
            if answer.get("id") != command["id"]:
                raise ConnectionError("resposta fora de ordem")
            return answer["resultado"]

    def close(self):
        log.info(f"[{self.host}:{self.port}] sessao encerrada")
        try:
            self.sock.close()
        except OSError:
            pass
