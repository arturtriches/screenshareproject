import hashlib, hmac, json, logging, os, secrets, uuid

HEADER_SIZE = 4
CHUNK_SIZE = 256 * 1024
MAX_MESSAGE = 64 * 1024 * 1024
PORT = 5000
QUIET_ACTIONS = {"SCREENSHOT", "MOUSE_MOVE"}  # acoes frequentes demais pra ir pro log


def send_message(sock, message):
    body = json.dumps(message).encode("utf-8")
    header = len(body).to_bytes(HEADER_SIZE, "big")
    sock.sendall(header + body)


def recv_exactly(sock, n):
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if chunk == b"":
            raise ConnectionError("fechou a conexao")
        data += chunk
    return data


def recv_message(sock):
    header = recv_exactly(sock, HEADER_SIZE)
    size = int.from_bytes(header, "big")
    if size > MAX_MESSAGE:
        raise ValueError(f"mensagem grande demais: {size} bytes")
    body = recv_exactly(sock, size)
    return json.loads(body.decode("utf-8"))


def make_command(action, args):
    return {"id": str(uuid.uuid4()), "tipo": "comando", "acao": action, "args": args}


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(CHUNK_SIZE)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def new_nonce():
    return secrets.token_hex(32)


def auth_proof(secret, nonce):
    return hmac.new(secret.encode("utf-8"), nonce.encode("ascii"), hashlib.sha256).hexdigest()


def check_proof(secret, nonce, proof):
    return hmac.compare_digest(auth_proof(secret, nonce), str(proof))


def cert_fingerprint(der_bytes):
    digest = hashlib.sha256(der_bytes).hexdigest().upper()
    return ":".join(digest[i:i + 2] for i in range(0, 32, 2)) + "..."


def setup_log(name):
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    handler = logging.FileHandler(os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{name}.log"), encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger
