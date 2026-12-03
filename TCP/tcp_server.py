"""Kich ban DOC LAP de kiem tra hai laptop co ket noi mang duoc voi nhau qua TCP Socket hay khong, khi cung bat chung mot mang Wi-Fi Hotspot di dong - chay tren MAY HA."""
import socket
import sys
import threading

DEFAULT_PORT = 5000


def prompt_bind_address():
    """Hoi dia chi IP de lang nghe va cong TCP, cho phep bo trong de dung gia tri mac dinh."""
    ip = input("Nhap dia chi IP de lang nghe (Enter de dung 0.0.0.0 - moi card mang): ").strip()
    if not ip:
        ip = "0.0.0.0"

    port_raw = input(f"Nhap cong TCP (Enter de dung mac dinh {DEFAULT_PORT}): ").strip()
    if not port_raw:
        port = DEFAULT_PORT
    else:
        try:
            port = int(port_raw)
            if not (0 < port < 65536):
                raise ValueError
        except ValueError:
            print(f"Cong '{port_raw}' khong hop le (phai la so nguyen 1-65535), dung mac dinh {DEFAULT_PORT}.")
            port = DEFAULT_PORT

    return ip, port


def receive_loop(conn: socket.socket, stop_event: threading.Event):
    while not stop_event.is_set():
        try:
            data = conn.recv(4096)
        except OSError:
            if not stop_event.is_set():
                print("\n[Mất kết nối] Đối phương đã ngắt hoặc cáp mạng/Wi-Fi bị gián đoạn đột ngột.")
            stop_event.set()
            break

        if not data:
            print("\n[Đã ngắt kết nối] Đối phương đã chủ động đóng kết nối.")
            stop_event.set()
            break

        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = repr(data)

        print(f"\n[Máy Sơn]: {text}")
        print("Bạn: ", end="", flush=True)


def send_loop(conn: socket.socket, stop_event: threading.Event):
    """Doc tu ban phim va gui di lien tuc, cho toi khi go 'exit' hoac mat ket noi."""
    while not stop_event.is_set():
        try:
            message = input("Bạn: ")
        except (EOFError, KeyboardInterrupt):
            message = "exit"

        if stop_event.is_set():
            break

        if message.strip().lower() == "exit":
            print("Đang thoát...")
            stop_event.set()
            break

        try:
            conn.sendall(message.encode("utf-8"))
        except OSError:
            print("\n[Lỗi gửi] Mất kết nối khi đang gửi tin nhắn - đối phương có thể đã ngắt.")
            stop_event.set()
            break


def main():
    bind_ip, port = prompt_bind_address()

    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    try:
        server_sock.bind((bind_ip, port))
    except OSError as e:
        print(f"Không thể mở cổng {port} trên {bind_ip}: {e}")
        print("Kiểm tra: địa chỉ IP có đúng của máy này không, cổng có đang bị chương trình khác chiếm không.")
        sys.exit(1)

    server_sock.listen(1)
    print(f"Đang chờ kết nối trên {bind_ip}:{port} ...")
    print("(Máy Sơn cần chạy tcp_client.py và nhập đúng địa chỉ IP của Máy Hà trong cùng mạng Hotspot)")

    try:
        conn, addr = server_sock.accept()
    except KeyboardInterrupt:
        print("\nĐã huỷ chờ kết nối.")
        server_sock.close()
        sys.exit(0)

    print(f"Đã kết nối với Máy Sơn tại {addr[0]}:{addr[1]}")
    print("Gõ tin nhắn rồi Enter để gửi. Gõ 'exit' để thoát.\n")

    stop_event = threading.Event()

    receiver = threading.Thread(target=receive_loop, args=(conn, stop_event), daemon=True)
    receiver.start()

    send_loop(conn, stop_event)

    conn.close()
    server_sock.close()
    print("Đã đóng kết nối.")


if __name__ == "__main__":
    main()
