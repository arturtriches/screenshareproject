import base64, getpass, io, queue, sys, threading, time
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk
import commands
from session import Session

DEFAULT_HOST = "127.0.0.1"
FRAME_PAUSE = 0.03
JPEG_QUALITY = 55

SPECIAL_KEYS = {
    "Return": "enter", "BackSpace": "backspace", "Tab": "tab", "Escape": "esc", "Delete": "delete",
    "Up": "up", "Down": "down", "Left": "left", "Right": "right", "Home": "home", "End": "end",
    "Prior": "page_up", "Next": "page_down", "space": "space",
    **{f"F{i}": f"f{i}" for i in range(1, 13)},
}
CTRL_MASK = 0x4
MODIFIERS = {"Control_L", "Control_R", "Shift_L", "Shift_R", "Alt_L", "Alt_R", "Win_L", "Win_R"}

BG, PANEL, FG, ACCENT = "#1e1e1e", "#252526", "#d4d4d4", "#4ec9b0"
MONO = ("Consolas", 10)


class App:
    def __init__(self, root, host):
        self.root = root
        self.sessions = {}
        self.active = None
        self.tasks = queue.Queue()
        self.ui = queue.Queue()
        self.latest = None
        self.view = None
        self.canvas_size = (960, 600)
        self.fps = 0.0
        self.streaming = True
        self.pending_move = None
        self.move_lock = threading.Lock()

        root.title("Controlador -- Trabalho de SO")
        root.configure(bg=BG)
        root.geometry("1400x820")
        self._build(host)

        threading.Thread(target=self._command_loop, daemon=True).start()
        threading.Thread(target=self._screen_loop, daemon=True).start()
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self._pump()
        self._refresh_loop()

    def _build(self, host):
        bar = tk.Frame(self.root, bg=BG, pady=6, padx=8)
        bar.pack(fill="x")
        label = dict(bg=BG, fg=FG, font=("Segoe UI", 10))
        tk.Label(bar, text="Agente:", **label).pack(side="left")
        self.host_entry = tk.Entry(bar, width=16, font=MONO)
        self.host_entry.insert(0, host)
        self.host_entry.pack(side="left", padx=4)
        tk.Label(bar, text="Segredo:", **label).pack(side="left")
        self.secret_entry = tk.Entry(bar, width=14, show="*", font=MONO)
        self.secret_entry.pack(side="left", padx=4)
        self.secret_entry.bind("<Return>", lambda e: self.connect())
        tk.Button(bar, text="Conectar", command=self.connect).pack(side="left", padx=4)
        tk.Label(bar, text="   Agente ativo:", **label).pack(side="left")
        self.agent_combo = ttk.Combobox(bar, state="readonly", width=32)
        self.agent_combo.pack(side="left", padx=4)
        self.agent_combo.bind("<<ComboboxSelected>>", lambda e: self.select(self.agent_combo.get()))
        tk.Button(bar, text="Desconectar", command=lambda: self.drop(self.active, "desconectado pelo operador")).pack(side="left", padx=4)
        stream_var = tk.BooleanVar(value=True)
        tk.Checkbutton(bar, text="transmitir tela", variable=stream_var, bg=BG, fg=FG,
                       command=lambda: setattr(self, "streaming", stream_var.get()),
                       selectcolor=PANEL, activebackground=BG).pack(side="left", padx=8)

        body = tk.Frame(self.root, bg=BG, padx=8, pady=8)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)

        self.canvas = tk.Canvas(body, bg="black", highlightthickness=2, highlightbackground="#444",
                                highlightcolor=ACCENT, cursor="crosshair")
        self.canvas.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.canvas.bind("<Configure>", lambda e: setattr(self, "canvas_size", (e.width, e.height)))
        self.canvas.bind("<Button-1>", lambda e: self.left(e, True))
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", lambda e: self.left(e, False))
        self.canvas.bind("<Button-2>", lambda e: self.click(e, "meio"))
        self.canvas.bind("<Button-3>", lambda e: self.click(e, "dir"))
        self.canvas.bind("<MouseWheel>", self.scroll)
        self.canvas.bind("<Key>", self.key)

        side = tk.Frame(body, bg=BG, width=420)
        side.grid(row=0, column=1, sticky="ns")
        side.grid_propagate(False)
        side.rowconfigure(1, weight=1)
        side.columnconfigure(0, weight=1)

        box = dict(bg=PANEL, fg=ACCENT, font=("Segoe UI", 10, "bold"), bd=2, relief="groove", padx=6, pady=4)
        security = tk.LabelFrame(side, text=" Seguranca ", **box)
        security.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.security_label = tk.Label(security, bg=PANEL, fg=FG, font=("Consolas", 9), justify="left", anchor="w")
        self.security_label.pack(fill="x")

        bash = tk.LabelFrame(side, text=" Bash ", **box)
        bash.grid(row=1, column=0, sticky="nsew")
        self.output = tk.Text(bash, bg="#0c0c0c", fg=FG, font=MONO, wrap="char", insertbackground=FG, bd=0)
        self.output.pack(fill="both", expand=True)
        self.output.bind("<Key>", lambda e: None if e.state & CTRL_MASK else "break")
        self.prompt = tk.Label(bash, bg=PANEL, fg=ACCENT, font=MONO, anchor="w")
        self.prompt.pack(fill="x", pady=(4, 0))
        self.entry = tk.Entry(bash, bg="#0c0c0c", fg=FG, font=MONO, insertbackground=FG)
        self.entry.pack(fill="x")
        self.entry.bind("<Return>", self.submit)

        self.write("Informe o endereco e o segredo do agente e clique em Conectar.\n"
                   "Na tela: clique/role com o mouse; clique nela e digite pra mandar teclas.\n")
        self.refresh_panels()

    def connect(self):
        host, secret = self.host_entry.get().strip(), self.secret_entry.get()
        self.write(f"conectando em {host}...\n")

        def work():
            try:
                session = Session(host, secret)
            except Exception as e:
                self.ui.put(lambda: self.write(f"falha ao conectar em {host}: {e}\n"))
                return
            self.ui.put(lambda: self.add(session))
        threading.Thread(target=work, daemon=True).start()

    def add(self, session):
        self.sessions[session.name] = session
        self.write(f"conectado a {session.name} -- {session.tls}, autenticado\n{commands.HELP}\n")
        self.select(session.name)

    def select(self, name):
        self.active = self.sessions.get(name)
        self.latest, self.view = None, None
        with self.move_lock:
            self.pending_move = None
        self.canvas.delete("all")
        self.refresh_panels()

    def drop(self, session, reason):
        if session is None or session.name not in self.sessions:
            return
        del self.sessions[session.name]
        session.close()
        self.write(f"sessao com {session.name} encerrada: {reason}\n")
        if self.active is session:
            self.select(next(iter(self.sessions), None))

    def write(self, text):
        self.output.insert("end", text)
        self.output.see("end")

    def out(self, *parts, end="\n"):
        if end == "\r":
            return
        text = " ".join(str(p) for p in parts).replace("\r", "") + end
        self.ui.put(lambda: self.write(text))

    def submit(self, event):
        text = self.entry.get().strip()
        self.entry.delete(0, "end")
        if not text:
            return
        if self.active is None:
            self.write("nenhum agente conectado\n")
            return
        self.write(f"{self.active.folder}> {text}\n")

        def work(s):
            if not commands.run(s, text, self.out):
                self.ui.put(lambda: self.drop(s, "sair"))
            self.ui.put(self.refresh_panels)
        self.tasks.put((self.active, work))

    def to_remote(self, event):
        if self.view is None:
            return None
        ox, oy, w, h, meta = self.view
        x, y = (event.x - ox) / w, (event.y - oy) / h
        if not (0 <= x <= 1 and 0 <= y <= 1):
            return None
        return (meta["tela_x"] + int(x * meta["tela_largura"]), meta["tela_y"] + int(y * meta["tela_altura"]))

    def click(self, event, button):
        self.canvas.focus_set()
        point = self.to_remote(event)
        if point:
            self.send_input(lambda s: (s.request("MOUSE_MOVE", {"x": point[0], "y": point[1], "abs": True}),
                                       s.request("MOUSE_CLICK", {"botao": button, "duplo": False})))

    def left(self, event, down):
        # botao esquerdo: pressiona/solta de verdade, entao arrastar funciona
        self.canvas.focus_set()
        point = self.to_remote(event)
        if down and point is None:
            return  # clicou fora da imagem; soltar sempre vai, pra o botao nao ficar preso

        def act(s):
            if point:
                s.request("MOUSE_MOVE", {"x": point[0], "y": point[1], "abs": True})
            s.request("MOUSE_BUTTON", {"botao": "esq", "pressionado": down})
        self.send_input(act)

    def drag(self, event):
        point = self.to_remote(event)
        if point is None:
            return
        # agrupa os movimentos: so um MOUSE_MOVE na fila por vez, sempre com a posicao mais recente
        with self.move_lock:
            queued = self.pending_move is not None
            self.pending_move = point
        if not queued:
            self.send_input(self._flush_move)

    def _flush_move(self, session):
        with self.move_lock:
            point, self.pending_move = self.pending_move, None
        if point:
            session.request("MOUSE_MOVE", {"x": point[0], "y": point[1], "abs": True})

    def scroll(self, event):
        steps = 1 if event.delta > 0 else -1
        self.send_input(lambda s: s.request("MOUSE_SCROLL", {"dx": 0, "dy": steps}))

    def key(self, event):
        if event.keysym in MODIFIERS:
            return "break"
        ctrl = bool(event.state & CTRL_MASK)
        if event.keysym in SPECIAL_KEYS or (ctrl and len(event.keysym) == 1):
            combo = (["ctrl"] if ctrl else []) + [SPECIAL_KEYS.get(event.keysym, event.keysym.lower())]
            self.send_input(lambda s: s.request("KEY", {"combo": combo}))
        elif event.char and event.char.isprintable():
            char = event.char
            self.send_input(lambda s: s.request("KEY", {"texto": char}))
        return "break"

    def send_input(self, action):
        if self.active is not None:
            self.tasks.put((self.active, action))

    def _command_loop(self):
        while True:
            session, action = self.tasks.get()
            if session.name not in self.sessions:
                continue
            try:
                action(session)
            except Exception as e:
                self.ui.put(lambda s=session, e=e: self.drop(s, e))

    def _screen_loop(self):
        last = time.time()
        while True:
            session = self.active
            if session is None or not self.streaming:
                time.sleep(0.2)
                continue
            width, height = self.canvas_size
            try:
                shot = session.request("SCREENSHOT", {"formato": "jpeg", "qualidade": JPEG_QUALITY,
                                                      "largura_max": max(width, 320)})
            except Exception as e:
                self.ui.put(lambda s=session, e=e: self.drop(s, e))
                continue
            if shot["ok"] and session is self.active:
                image = Image.open(io.BytesIO(base64.b64decode(shot["dados"])))
                image.thumbnail((width - 4, height - 4))
                self.latest = (image, shot)
                now = time.time()
                self.fps = 0.8 * self.fps + 0.2 / max(now - last, 1e-3)
                last = now
            time.sleep(FRAME_PAUSE)

    def _pump(self):
        while not self.ui.empty():
            self.ui.get()()
        if self.latest is not None:
            image, meta = self.latest
            self.latest = None
            self.photo = ImageTk.PhotoImage(image)
            width, height = self.canvas_size
            ox, oy = (width - image.width) // 2, (height - image.height) // 2
            self.canvas.delete("all")
            self.canvas.create_image(ox, oy, image=self.photo, anchor="nw")
            self.view = (ox, oy, image.width, image.height, meta)
        self.root.after(30, self._pump)

    def _refresh_loop(self):
        self.refresh_panels()
        self.root.after(1000, self._refresh_loop)

    def refresh_panels(self):
        names = list(self.sessions)
        self.agent_combo["values"] = names
        s = self.active
        if s is None:
            self.agent_combo.set("")
            self.security_label.config(text="sem agente conectado\n\nCanal: TLS 1.3 + autenticacao\nHMAC-SHA256 desafio-resposta")
            self.prompt.config(text="(desconectado)")
            return
        self.agent_combo.set(s.name)
        info = s.info
        screen = f"{self.view[4]['tela_largura']}x{self.view[4]['tela_altura']}" if self.view else "-"
        self.security_label.config(text=(
            f"Agente     : {info.get('maquina')} ({s.host}:{s.port})\n"
            f"Sistema    : {info.get('so')} {info.get('versao')}, usuario {info.get('usuario')}\n"
            f"Canal      : {s.tls}\n"
            f"Certificado: {s.fingerprint}\n"
            f"Pinning    : {s.pinning}\n"
            f"Autentic.  : HMAC-SHA256 desafio-resposta OK\n"
            f"Conectado  : desde {s.since}\n"
            f"Tela       : {screen}  ~{self.fps:.1f} fps\n"
            f"Agentes    : {len(names)} conectado(s)\n"
            f"Log        : src/controller.log"))
        self.prompt.config(text=f"{s.folder}>")

    def quit(self):
        for session in list(self.sessions.values()):
            session.close()
        self.root.destroy()


def text_mode(host):
    session = Session(host, getpass.getpass("segredo compartilhado: "))
    print(f"conectado a {session.name} -- {session.tls}, certificado {session.fingerprint} ({session.pinning})")
    print(commands.HELP)
    try:
        while True:
            text = input(f"{session.folder}> ").strip()
            if text and not commands.run(session, text, print):
                break
    except (EOFError, KeyboardInterrupt):
        pass
    except ConnectionError as e:
        print(f"perdeu conexao: {e}")
    finally:
        session.close()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    host = args[0] if args else DEFAULT_HOST
    if "--texto" in sys.argv:
        text_mode(host)
        return
    root = tk.Tk()
    App(root, host)
    root.mainloop()


if __name__ == "__main__":
    main()
