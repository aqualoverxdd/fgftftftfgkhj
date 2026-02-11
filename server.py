# server.py
import socket
import threading
import json
import hashlib
import os
from datetime import datetime

HOST = "0.0.0.0"
PORT = 55555
USERS_FILE = "users.json"
AVATARS_DIR = "avatars"

if not os.path.exists(AVATARS_DIR):
    os.makedirs(AVATARS_DIR)

stop_event = threading.Event()


def get_timestamp():
    return datetime.now().strftime("%H:%M:%S")


def hash_password(password):
    return hashlib.sha256(password.encode('utf-8')).hexdigest()


def load_users():
    if os.path.exists(USERS_FILE):
        with open(USERS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}


def save_users(users):
    with open(USERS_FILE, 'w', encoding='utf-8') as f:
        json.dump(users, f, ensure_ascii=False, indent=2)


users_db = load_users()  # {username: {"password_hash": "...", "displayname": "...", "avatar": "username.png"} }
online = {}              # {username: socket}


def start_server():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    try:
        server.bind((HOST, PORT))
        server.listen(10)
        print(f"[SERVER] Запущен на {HOST}:{PORT}")
    except Exception as e:
        print(f"[SERVER] Ошибка запуска: {e}")
        return

    def broadcast(msg, exclude_sock=None):
        for uname, sock in list(online.items()):
            if sock is not exclude_sock:
                try:
                    sock.send((msg + "\n").encode('utf-8'))
                except:
                    del online[uname]

    def send_private(from_user, to_user, msg):
        if to_user in online:
            try:
                online[to_user].send((f"[{get_timestamp()}] {users_db[from_user]['displayname']} → {msg}\n").encode('utf-8'))
            except:
                del online[to_user]

    def handle_client(client_sock, addr):
        username = None
        try:
            data = client_sock.recv(4096).decode('utf-8', errors='ignore').strip()

            if data.startswith("REGISTER:"):
                _, u, p, dn = data.split(":", 3)  # username:password:displayname
                u = u.strip()
                dn = dn.strip() or u
                if u in users_db:
                    client_sock.send("Логин занят\n".encode('utf-8'))
                else:
                    users_db[u] = {
                        "password_hash": hash_password(p),
                        "displayname": dn,
                        "avatar": ""
                    }
                    save_users(users_db)
                    client_sock.send("REG_OK\n".encode('utf-8'))
                client_sock.close()
                return

            elif data.startswith("AUTH:"):
                _, u, p = data.split(":", 2)
                u = u.strip()
                if u in users_db and users_db[u]["password_hash"] == hash_password(p):
                    username = u
                    online[username] = client_sock
                    client_sock.send(f"AUTH_OK:{users_db[u]['displayname']}\n".encode('utf-8'))
                    print(f"[SERVER] {username} вошёл")
                    broadcast(f"[{get_timestamp()}] {users_db[username]['displayname']} присоединился")
                else:
                    client_sock.send("Неверный логин или пароль\n".encode('utf-8'))
                    client_sock.close()
                    return

            elif data.startswith("SET_DISPLAYNAME:"):
                _, new_dn = data.split(":", 1)
                new_dn = new_dn.strip()
                if username and username in users_db:
                    users_db[username]["displayname"] = new_dn
                    save_users(users_db)
                    client_sock.send(f"DISPLAYNAME_OK:{new_dn}\n".encode('utf-8'))
                    broadcast(f"[{get_timestamp()}] {users_db[username]['displayname']} теперь отображается как {new_dn}")

            elif data.startswith("UPLOAD_AVATAR:"):
                # Ожидаем размер файла после :
                _, size_str = data.split(":", 1)
                size = int(size_str)
                avatar_data = client_sock.recv(size)
                if len(avatar_data) == size:
                    path = os.path.join(AVATARS_DIR, f"{username}.png")
                    with open(path, "wb") as f:
                        f.write(avatar_data)
                    users_db[username]["avatar"] = f"{username}.png"
                    save_users(users_db)
                    client_sock.send("AVATAR_OK\n".encode('utf-8'))
                else:
                    client_sock.send("AVATAR_ERROR\n".encode('utf-8'))

            # Сообщения
            while True:
                msg = client_sock.recv(4096).decode('utf-8', errors='ignore').rstrip()
                if not msg:
                    break

                if msg.startswith("MSG:"):
                    _, to_user, text = msg.split(":", 2)
                    to_user = to_user.strip()
                    if text.strip():
                        send_private(username, to_user, text)
                        client_sock.send(f"[{get_timestamp()}] Вы → {to_user}: {text}\n".encode('utf-8'))

                elif msg.strip():
                    dn = users_db[username]["displayname"]
                    broadcast(f"[{get_timestamp()}] {dn}: {msg}")

        except Exception as e:
            print(f"Ошибка клиента {addr}: {e}")
        finally:
            if username and username in online:
                del online[username]
                dn = users_db.get(username, {}).get("displayname", username)
                broadcast(f"[{get_timestamp()}] {dn} вышел")
            client_sock.close()

    print("[SERVER] Ожидание подключений...")
    while not stop_event.is_set():
        try:
            sock, addr = server.accept()
            threading.Thread(target=handle_client, args=(sock, addr), daemon=True).start()
        except:
            break

    save_users(users_db)
    server.close()
    print("[SERVER] Остановлен")


if __name__ == "__main__":
    start_server()
