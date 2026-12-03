import tkinter as tk

TITLE = "Esta maquina esta sob controle remoto -- Trabalho de SO"
WAITING = "Aguardando conexao..."
POLL_MS = 200


class Indicator:
    def __init__(self, port, fingerprint, on_kill):
        self.waiting_text = f"agente escutando na porta {port}"
        # (texto, controlada?) -- trocado de uma vez so, entao a thread de rede pode escrever sem lock
        self.status = (self.waiting_text, False)
        self.fingerprint = fingerprint
        self.on_kill = on_kill

    def set_waiting(self):
        self.status = (self.waiting_text, False)
        print(f"[indicador] {WAITING} ({self.waiting_text})")

    def set_controlled(self, address):
        text = f"controlada por {address}"
        self.status = (text, True)
        print(f"*** ESTA MAQUINA ESTA SOB CONTROLE REMOTO -- {text} ***")

    def close_requested(self):
        # o X so fecha (e encerra o agente) quando ninguem esta controlando
        if not self.status[1]:
            self.on_kill()

    def run(self, stop_event):
        try:
            root = tk.Tk()
        except tk.TclError as e:
            print(f"[indicador] sem interface grafica ({e}), aviso apenas no console")
            stop_event.wait()
            return

        root.attributes("-topmost", True)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close_requested)

        frame = tk.Frame(root, padx=16, pady=10)
        frame.pack()
        headline = tk.Label(frame, font=("Segoe UI", 12, "bold"))
        headline.pack()
        status = tk.Label(frame, font=("Segoe UI", 11))
        status.pack(pady=(4, 0))
        hint = tk.Label(frame, font=("Segoe UI", 9))
        hint.pack(pady=(4, 0))
        tk.Button(frame, text="ENCERRAR AGENTE (kill switch)", command=self.on_kill,
                  font=("Segoe UI", 9, "bold")).pack(pady=(6, 0))
        widgets = [root, frame, headline, status, hint]
        shown = None

        def apply(controlled):
            if controlled:
                root.title(TITLE)
                headline.config(text=TITLE)
                hint.config(text=f"TLS {self.fingerprint}\nencerrar: Ctrl+Shift+F12")
                bg, fg = "#c62828", "white"
            else:
                root.title(f"{WAITING} -- Trabalho de SO")
                headline.config(text=WAITING)
                hint.config(text=f"TLS {self.fingerprint}\nencerrar: Ctrl+Shift+F12 ou fechar esta janela")
                bg, fg = "#fbc02d", "black"
            for widget in widgets:
                widget.config(bg=bg)
                if widget is not root and widget is not frame:
                    widget.config(fg=fg)
            # o tamanho muda com o texto: recentraliza no topo da tela
            root.update_idletasks()
            root.geometry(f"+{(root.winfo_screenwidth() - root.winfo_reqwidth()) // 2}+10")

        def refresh():
            nonlocal shown
            if stop_event.is_set():
                root.destroy()
                return
            if root.state() != "normal":
                root.deiconify()
                root.lift()
            text, controlled = self.status
            status.config(text=text)
            if shown != controlled:
                shown = controlled
                apply(controlled)
            root.after(POLL_MS, refresh)

        refresh()
        root.mainloop()
