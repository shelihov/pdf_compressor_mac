import os
import secrets
import subprocess
import tempfile
import threading
from urllib.parse import unquote

import pymupdf

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from PySide6.QtCore import QObject, Signal


MAX_FILE_SIZE = 50 * 1024 * 1024

HTML_PAGE = """
<!doctype html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Отправить PDF</title>
<style>
body {
    font-family: -apple-system, sans-serif;
    background: #f5f5f7;
    padding: 25px;
    text-align: center;
}
main {
    background: white;
    padding: 25px;
    border-radius: 20px;
    max-width: 420px;
    margin: 40px auto;
}
input { margin: 20px 0; max-width: 100%; }
button {
    background: #007aff;
    color: white;
    border: 0;
    border-radius: 10px;
    padding: 14px 25px;
    font-size: 16px;
}
#status { margin-top: 20px; }
</style>
</head>
<body>
<main>
<h2>PDF Compressor</h2>
<p>Выберите PDF для передачи на Mac</p>

<form id="upload-form">
<input id="pdf" type="file"
       accept=".pdf,application/pdf" multiple required>
<br>
<button type="submit">Отправить на Mac</button>
</form>

<p id="status"></p>
</main>


<script>
document.getElementById("upload-form")
    .addEventListener("submit", async function(event) {
        event.preventDefault();

        const files = Array.from(
            document.getElementById("pdf").files
        );

        const status = document.getElementById("status");
        const button = this.querySelector("button");

        button.disabled = true;

        let sent = 0;
        let failed = 0;

        for (const file of files) {
            status.textContent =
                `Отправка ${sent + failed + 1} из ${files.length}: ${file.name}`;

            if (file.size > 50 * 1024 * 1024) {
                failed++;
                continue;
            }

            try {
                const response = await fetch(
                    "/upload" + window.location.search,
                    {
                        method: "POST",
                        headers: {
                            "Content-Type": "application/pdf",
                            "X-Filename": encodeURIComponent(file.name)
                        },
                        body: file
                    }
                );

                if (response.ok) {
                    sent++;
                } else {
                    failed++;
                }
            } catch (error) {
                failed++;
            }
        }

        status.textContent =
            `Готово! Отправлено: ${sent}. Ошибок: ${failed}.`;

        button.disabled = false;
    });
</script>
</body>
</html>
"""


def get_mac_ip():
    for interface in ("en0", "en1", "en2", "en3", "en4", "en5"):
        result = subprocess.run(
            ["ipconfig", "getifaddr", interface],
            capture_output=True,
            text=True
        )

        ip = result.stdout.strip()

        if ip and not ip.startswith(("127.", "169.254.")):
            return ip

    raise RuntimeError(
        "Не удалось определить IP Mac. Проверьте подключение к Wi-Fi."
    )


class PDFReceiver(QObject):
    received = Signal(str, str)
    error = Signal(str)

    def __init__(self):
        super().__init__()

        self.token = secrets.token_urlsafe(20)
        self.server = None
        self.upload_count = 0
        self.lock = threading.Lock()

    def start(self):
        ip = get_mac_ip()
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def respond(self, code, message, content_type="text/plain"):
                data = message.encode("utf-8")

                self.send_response(code)
                self.send_header(
                    "Content-Type",
                    content_type + "; charset=utf-8"
                )
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def authorized(self):
                query = parse_qs(urlsplit(self.path).query)
                token = query.get("key", [""])[0]

                return secrets.compare_digest(token, receiver.token)

            def do_GET(self):
                if urlsplit(self.path).path != "/" or not self.authorized():
                    self.respond(403, "Доступ запрещён")
                    return

                self.respond(200, HTML_PAGE, "text/html")

            def do_POST(self):
                if urlsplit(self.path).path != "/upload" or not self.authorized():
                    self.respond(403, "Доступ запрещён")
                    return

                if self.headers.get("Content-Type") != "application/pdf":
                    self.respond(415, "Можно отправлять только PDF")
                    return

                try:
                    size = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    self.respond(400, "Неверный размер файла")
                    return

                if size <= 0 or size > MAX_FILE_SIZE:
                    self.respond(413, "Максимальный размер — 50 МБ")
                    return

                data = self.rfile.read(size)

                if len(data) != size or not data.startswith(b"%PDF-"):
                    self.respond(400, "Некорректный PDF")
                    return

                try:
                    with pymupdf.open(stream=data, filetype="pdf") as doc:
                        if doc.page_count == 0 or doc.needs_pass:
                            raise ValueError("Пустой или защищённый PDF")
                except Exception:
                    self.respond(400, "Не удалось открыть PDF")
                    return

                
                with receiver.lock:
                    if receiver.upload_count >= 20:
                        self.respond(
                            429,
                            "Лимит: 20 PDF за одну сессию"
                        )
                        return

                    raw_name = unquote(
                        self.headers.get(
                            "X-Filename",
                            "document.pdf"
                        )
                    )

                    safe_name = os.path.basename(
                        raw_name.replace("\\", "/")
                    )

                    stem = os.path.splitext(safe_name)[0]
                    stem = "".join(
                        char for char in stem
                        if char.isprintable()
                    )[:100].strip() or "document"

                    original_name = f"{stem}.pdf"

                    try:
                        with tempfile.NamedTemporaryFile(
                            prefix="iphone_pdf_",
                            suffix=".pdf",
                            delete=False
                        ) as temp:
                            temp.write(data)
                            path = temp.name
                    except OSError:
                        self.respond(
                            500,
                            "Ошибка сохранения на Mac"
                        )
                        return

                    receiver.upload_count += 1

                self.respond(
                    200,
                    "✅ PDF успешно отправлен на Mac"
                )

                receiver.received.emit(
                    path,
                    original_name
                )

        self.server = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
        self.server.daemon_threads = True

        threading.Thread(
            target=self.server.serve_forever,
            daemon=True
        ).start()

        port = self.server.server_port
        return f"https://{ip}:{port}/?key={self.token}"

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
