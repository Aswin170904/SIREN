import socket
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime
import json
import os
import csv


def send_packet(sock, header: dict, payload: bytes | None = None):
    data = json.dumps(header).encode("utf-8")
    header_len = len(data)
    sock.sendall(header_len.to_bytes(4, "big"))
    sock.sendall(data)
    if payload and header.get("payload_size", 0) > 0:
        sock.sendall(payload)


def append_csv(filename, row):
    file_exists = os.path.isfile(filename)
    with open(filename, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["timestamp", "sender", "type", "priority", "content_or_filename"])
        writer.writerow(row)


class AlertServer:
    def __init__(self):
        self.window = tk.Tk()
        self.window.title("Alert Server")
        self.window.geometry("1000x520")

        self.priority_var = tk.StringVar(value="normal")
        self.type_var = tk.StringVar(value="text")
        self.message_var = tk.StringVar()
        self.sender_var = tk.StringVar(value="Server-1")
        self.file_path = tk.StringVar(value="")

        self.clients_lock = threading.Lock()
        self.clients: list[socket.socket] = []

        self._build_ui()
        threading.Thread(target=self._start_server, daemon=True).start()
        self.window.mainloop()

    def _build_ui(self):
        top = tk.Frame(self.window)
        top.pack(side=tk.TOP, fill=tk.X, padx=8, pady=6)

        tk.Label(top, text="Sender:").pack(side=tk.LEFT, padx=(0, 4))
        tk.Entry(top, textvariable=self.sender_var, width=15).pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(top, text="Type:").pack(side=tk.LEFT, padx=(0, 4))
        ttk.Combobox(top, textvariable=self.type_var,
                     values=["text", "image", "sound"], width=10, state="readonly").pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(top, text="Priority:").pack(side=tk.LEFT, padx=(0, 4))
        ttk.Combobox(top, textvariable=self.priority_var,
                     values=["normal", "critical"], width=10, state="readonly").pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(top, text="Message:").pack(side=tk.LEFT, padx=(0, 4))
        tk.Entry(top, textvariable=self.message_var, width=40).pack(side=tk.LEFT, padx=(0, 10))

        tk.Button(top, text="Choose File…", command=self._choose_file).pack(side=tk.LEFT)
        tk.Label(top, textvariable=self.file_path, fg="#555").pack(side=tk.LEFT, padx=(6, 10))

        tk.Button(top, text="Send", command=self._send_clicked).pack(side=tk.LEFT, padx=(10, 0))

        main = tk.Frame(self.window)
        main.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

        self.tree = ttk.Treeview(main,
                                 columns=("Timestamp", "Sender", "Type", "Priority", "Content/Filename"),
                                 show="headings")
        for col, w in (("Timestamp", 160), ("Sender", 110), ("Type", 80),
                       ("Priority", 90), ("Content/Filename", 480)):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w, anchor="w")
        self.tree.tag_configure("normal", background="#d4fcd4")
        self.tree.tag_configure("critical", background="#fcd4d4")

        yscroll = ttk.Scrollbar(main, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.LEFT, fill=tk.Y)

        right = tk.Frame(main)
        right.pack(side=tk.LEFT, fill=tk.Y, padx=8)
        tk.Label(right, text="Connected Clients").pack()
        self.clients_list = tk.Listbox(right, width=28, height=20)
        self.clients_list.pack(fill=tk.Y, expand=True)

    def _choose_file(self):
        fpath = filedialog.askopenfilename(title="Select file",
                                           filetypes=[("Audio/Images", "*.wav;*.mp3;*.png;*.jpg;*.jpeg;*.gif;*.bmp"),
                                                      ("All files", ".*")])
        if fpath:
            self.file_path.set(fpath)

    def _start_server(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", 8000))
        srv.listen(10)
        try:
            ip = socket.gethostbyname(socket.gethostname())
        except:
            ip = "127.0.0.1"
        self.window.after(0, lambda: messagebox.showinfo("Server Started", f"Server running on {ip}:8000"))

        while True:
            cli, addr = srv.accept()
            with self.clients_lock:
                self.clients.append(cli)
            self.window.after(0, lambda a=addr: self.clients_list.insert(tk.END, str(a)))
            threading.Thread(target=self._client_thread, args=(cli, addr), daemon=True).start()

    def _client_thread(self, cli, addr):
        try:
            while True:
                if not cli.recv(1):
                    break
        finally:
            with self.clients_lock:
                if cli in self.clients:
                    self.clients.remove(cli)
            self.window.after(0, self._remove_client_from_listbox, addr)
            cli.close()

    def _remove_client_from_listbox(self, addr):
        saddr = str(addr)
        for i in range(self.clients_list.size()):
            if self.clients_list.get(i) == saddr:
                self.clients_list.delete(i)
                break

    def _send_clicked(self):
        mtype = self.type_var.get()
        prio = self.priority_var.get()
        sender = self.sender_var.get().strip() or "Server"
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        payload = b""
        filename = ""
        content = ""

        if mtype == "text":
            content = self.message_var.get().strip()
            if not content:
                messagebox.showwarning("Empty", "Please enter a message.")
                return
            header = {
                "version": 1, "type": mtype, "priority": prio, "timestamp": ts,
                "sender": sender, "content": content, "filename": "", "payload_size": 0
            }

        else:
            fpath = self.file_path.get()
            if not fpath or not os.path.isfile(fpath):
                messagebox.showwarning("Missing file", "Please choose a file for the alert.")
                return
            filename = os.path.basename(fpath)
            with open(fpath, "rb") as f:
                payload = f.read()
            header = {
                "version": 1, "type": mtype, "priority": prio, "timestamp": ts,
                "sender": sender, "content": "", "filename": filename, "payload_size": len(payload)
            }

        self.tree.insert("", tk.END, values=(ts, sender, mtype, prio, content or filename), tags=(prio,))
        append_csv("server_log.csv", [ts, sender, mtype, prio, content or filename])

        with self.clients_lock:
            clients_snapshot = list(self.clients)
        for c in clients_snapshot:
            try:
                send_packet(c, header, payload if header["payload_size"] else None)
            except:
                pass

        self.message_var.set("")
        self.file_path.set("")


if __name__ == "__main__":
    AlertServer()
