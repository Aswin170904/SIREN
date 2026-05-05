import socket
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime
import json
import os
import csv
import io
import tempfile

# Optional imports
try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

try:
    import pygame
    PYGAME_AVAILABLE = True
except ImportError:
    PYGAME_AVAILABLE = False


def recv_exact(sock, n):
    """Receive exactly n bytes from socket."""
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError
        buf += chunk
    return buf


def recv_packet(sock):
    """Receive one length-prefixed packet."""
    raw_len = recv_exact(sock, 4)
    header_len = int.from_bytes(raw_len, "big")
    header = json.loads(recv_exact(sock, header_len).decode("utf-8"))
    payload = b""
    if header.get("payload_size", 0) > 0:
        payload = recv_exact(sock, header["payload_size"])
    return header, payload


def append_csv(filename, row):
    """Append a row to CSV with headers if file is new."""
    file_exists = os.path.isfile(filename)
    with open(filename, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["timestamp", "sender", "type", "priority", "content_or_filename"])
        writer.writerow(row)


class AlertClient:
    def __init__(self):
        self.window = tk.Tk()
        self.window.title("Alert Client")
        self.window.geometry("900x520")

        self.server_ip = tk.StringVar(value="127.0.0.1")
        self.port = 8000
        self.sock = None

        self._build_ui()
        self.window.protocol("WM_DELETE_WINDOW", self._on_close)
        self.window.mainloop()

    def _build_ui(self):
        top = tk.Frame(self.window)
        top.pack(side=tk.TOP, fill=tk.X, padx=8, pady=6)

        tk.Label(top, text="Server IP:").pack(side=tk.LEFT)
        tk.Entry(top, textvariable=self.server_ip, width=18).pack(side=tk.LEFT, padx=(4, 8))
        tk.Button(top, text="Connect", command=self._connect).pack(side=tk.LEFT, padx=(0, 10))

        self.tree = ttk.Treeview(
            self.window,
            columns=("Timestamp", "Sender", "Type", "Priority", "Content/Filename"),
            show="headings",
        )
        for col, w in (("Timestamp", 160), ("Sender", 110), ("Type", 80),
                       ("Priority", 90), ("Content/Filename", 440)):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w, anchor="w")

        self.tree.tag_configure("normal", background="#d4fcd4")
        self.tree.tag_configure("critical", background="#fcd4d4")

        yscroll = ttk.Scrollbar(self.window, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=6)
        yscroll.pack(side=tk.LEFT, fill=tk.Y, pady=6)

    def _connect(self):
        if self.sock:
            messagebox.showinfo("Connected", "Already connected.")
            return
        ip = self.server_ip.get().strip()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.sock.connect((ip, self.port))
        except Exception as e:
            self.sock = None
            messagebox.showerror("Connection Error", str(e))
            return
        threading.Thread(target=self._receiver_loop, daemon=True).start()
        messagebox.showinfo("Connected", f"Connected to {ip}:{self.port}")

    def _receiver_loop(self):
        try:
            while True:
                header, payload = recv_packet(self.sock)
                ts = header.get("timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                sender = header.get("sender", "Server")
                mtype = header.get("type", "text")
                prio = header.get("priority", "normal")
                content = header.get("content", "") or header.get("filename", "")

                # Log in table
                self.window.after(0, self._log_row, ts, sender, mtype, prio, content)
                append_csv("client_log.csv", [ts, sender, mtype, prio, content])

                # Handle alert types
                if mtype == "text":
                    self.window.after(0, lambda: self._popup_text(content, prio, sender))
                elif mtype == "image":
                    self.window.after(0, lambda: self._popup_image(payload, prio, sender, content))
                elif mtype == "sound":
                    self.window.after(0, lambda: self._popup_sound(payload, prio, sender, content))
        except:
            pass
        finally:
            if self.sock:
                self.sock.close()
            self.sock = None

    def _log_row(self, ts, sender, mtype, prio, text):
        self.tree.insert("", tk.END, values=(ts, sender, mtype, prio, text), tags=(prio,))

    def _popup_text(self, message, prio, sender):
        if prio == "critical":
            messagebox.showwarning("Critical Alert", message)
        win = tk.Toplevel(self.window)
        win.title(f"{prio.upper()} TEXT from {sender}")
        bg = "#fff5f5" if prio == "critical" else "white"
        fg = "red" if prio == "critical" else "black"
        win.configure(bg=bg)
        tk.Label(win, text=f"From: {sender}", bg=bg).pack(pady=(10, 0))
        tk.Label(win, text=message, bg=bg, fg=fg, font=("Arial", 14, "bold"),
                 wraplength=460, justify="left").pack(padx=12, pady=12)
        tk.Button(win, text="OK", command=win.destroy).pack(pady=(0, 12))

    def _popup_image(self, payload, prio, sender, fname):
        win = tk.Toplevel(self.window)
        win.title(f"{prio.upper()} IMAGE from {sender} - {fname}")
        bg = "#fff5f5" if prio == "critical" else "white"
        win.configure(bg=bg)
        if PIL_AVAILABLE:
            try:
                img = Image.open(io.BytesIO(payload))
                img.thumbnail((800, 600))
                photo = ImageTk.PhotoImage(img)
                lbl = tk.Label(win, image=photo, bg=bg)
                lbl.image = photo
                lbl.pack(padx=10, pady=10)
            except Exception as e:
                tk.Label(win, text=f"Image error: {e}", bg=bg, fg="red").pack()
        else:
            tk.Label(win, text="Pillow not installed. Cannot render image.", bg=bg, fg="red").pack()
        tk.Button(win, text="Close", command=win.destroy).pack(pady=(0, 12))
        if prio == "critical":
            messagebox.showwarning("Critical Image Alert", f"Incoming image: {fname}")

    def _popup_sound(self, payload, prio, sender, fname):
        win = tk.Toplevel(self.window)
        win.title(f"{prio.upper()} SOUND from {sender} - {fname}")
        bg = "#fff5f5" if prio == "critical" else "white"
        win.configure(bg=bg)
        tk.Label(win, text=f"From: {sender}\n{fname}", bg=bg).pack(padx=10, pady=10)

        played = False
        if payload:
            ext = os.path.splitext(fname)[1].lower() or ".wav"
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
            tmp.write(payload)
            tmp.close()
            try:
                if PYGAME_AVAILABLE:
                    pygame.mixer.init()
                    pygame.mixer.music.load(tmp.name)
                    pygame.mixer.music.play()
                    played = True
            except Exception as e:
                print("Playback error:", e)
                played = False

        if not played:
            tk.Label(win, text="(Could not auto-play sound. Save and open manually.)",
                     bg=bg, fg="red").pack()

        def save_sound():
            fpath = filedialog.asksaveasfilename(defaultextension=ext,
                                                 initialfile=fname or "alert.wav",
                                                 filetypes=[("Audio", "*.wav;*.mp3"), ("All", "*.*")])
            if fpath:
                with open(fpath, "wb") as f:
                    f.write(payload)
                messagebox.showinfo("Saved", f"Saved to {fpath}")

        tk.Button(win, text="Save Sound", command=save_sound).pack(pady=6)
        tk.Button(win, text="Close", command=win.destroy).pack(pady=6)

        if prio == "critical":
            messagebox.showwarning("Critical Sound Alert", f"Incoming sound: {fname}")

    def _on_close(self):
        if self.sock:
            self.sock.close()
        self.window.destroy()


if __name__ == "__main__":
    AlertClient()
