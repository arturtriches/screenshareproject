import hashlib, json

HEADER_SIZE = 4
CHUNK_SIZE = 256 * 1024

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
    body = recv_exactly(sock, size)
    return json.loads(body.decode("utf-8"))

def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(CHUNK_SIZE)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()
