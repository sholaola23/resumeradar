import socket, threading, time
def drip(c):
    c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100000000\r\n\r\n")
    while True:
        c.sendall(b"x"); time.sleep(5)
s = socket.create_server(("127.0.0.1", 9999))
while True:
    threading.Thread(target=drip, args=(s.accept()[0],), daemon=True).start()
