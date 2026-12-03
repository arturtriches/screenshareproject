import tkinter as tk

TITLE = "Esta maquina esta sob controle remoto -- Trabalho de SO"
POLL_MS = 200


class Indicator:

    def __init__(self, port, fingerprint, on_kill):
        # (texto, controlada?) -- trocado de uma vez so, entao a thread de rede pode escrever sem lock
        self.status = (f"aguardando controlador na porta {port}", False)
        self.fingerprint = fingerprint
        self.on_kill = on_kill

    def set_waiting(self, text):
        self.status = (text, False)
        print(f"[indicador] {text}")

    def set_controlled(self, address):
        text = f"controlada por {address}"
        self.status = (text, True)
        print(f"*** ESTA MAQUINA ESTA SOB CONTROLE REMOTO -- {text} ***")

    def run(self, stop_event):
        try:
            root = tk.Tk()
        except tk.TclError as e:
            print(f"[indicador] sem interface grafica ({e}), aviso apenas no console")
            stop_event.wait()
            return

        root.title(TITLE)
        root.attributes("-topmost", True)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", lambda: None)

        frame = tk.Frame(root, padx=16, pady=10)
        frame.pack()
        headline = tk.Label(frame, text=TITLE, font=("Segoe UI", 12, "bold"))
        headline.pack()
        status = tk.Label(frame, font=("Segoe UI", 11))
        status.pack(pady=(4, 0))
        hint = tk.Label(frame, text=f"TLS {self.fingerprint}   |   encerrar: Ctrl+Shift+F12",
                        font=("Segoe UI", 9))
        hint.pack(pady=(4, 0))
        tk.Button(frame, text="ENCERRAR AGENTE (kill switch)", command=self.on_kill,
                  font=("Segoe UI", 9, "bold")).pack(pady=(6, 0))
        widgets = [root, frame, headline, status, hint]

        root.update_idletasks()
        root.geometry(f"+{(root.winfo_screenwidth() - root.winfo_width()) // 2}+10")

        def refresh():
            if stop_event.is_set():
                root.destroy()
                return
            if root.state() != "normal":
                root.deiconify()
                root.lift()
            text, controlled = self.status
            bg, fg = ("#c62828", "white") if controlled else ("#fbc02d", "black")
            status.config(text=text)
            for widget in widgets:
                widget.config(bg=bg)
                if widget is not root and widget is not frame:
                    widget.config(fg=fg)
            root.after(POLL_MS, refresh)

        refresh()
        root.mainloop()
