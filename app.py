from receiver import PDFReceiver
from PySide6.QtWidgets import QDialog
from PySide6.QtGui import QPixmap
from PySide6.QtCore import Qt

from io import BytesIO
import qrcode
from worker import CompressionWorker
import os
import sys
from compressor import get_pdf_info
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QPushButton,
    QLabel,
    QFileDialog,
    QSpinBox,
    QTextEdit,
)

app = QApplication(sys.argv)

window = QWidget()
window.setWindowTitle("PDF Compressor")
window.resize(700, 500)

layout = QVBoxLayout()
size_label = QLabel("Целевой размер PDF (КБ):")

size_input = QSpinBox()
size_input.setRange(50, 50000)
size_input.setValue(999)
size_input.setSuffix(" КБ")

logs_label = QLabel("Журнал сжатия:")

logs = QTextEdit()
logs.setReadOnly(True)
logs.setPlaceholderText("Здесь будут отображаться итерации сжатия...")

file_label = QLabel("PDF-файл не выбран")

selected_file = None
worker = None
receiver = None
qr_dialog = None
def choose_pdf():
    global selected_file

    path, _ = QFileDialog.getOpenFileName(
        window,
        "Выберите PDF-файл",
        "",
        "PDF Files (*.pdf)")

    if path:
        selected_file = path
        file_label.setText(path)
        logs.append(f"Выбран файл: {path}")
    

    if path:
        file_label.setText(path)

def compression_finished(success, size_kb):
    if success:
        logs.append("------------------------------")
        logs.append(f"✅ Готово! Размер: {size_kb:.0f} КБ")
        logs.append("PDF сохранён.")
    else:
        logs.append("------------------------------")
        logs.append("⚠️ Целевой размер не достигнут.")
        logs.append(f"Полученный размер: {size_kb:.0f} КБ")

def start_compression():
    global worker

    if selected_file is None:
        logs.append("❌ Сначала выберите PDF!")
        return

    target_size = size_input.value()

    # Спрашиваем, куда сохранить готовый PDF
    output_path, _ = QFileDialog.getSaveFileName(
        window,
        "Сохранить сжатый PDF",
        "compressed.pdf",
        "PDF Files (*.pdf)"
    )

    if not output_path:
        return

    if not output_path.lower().endswith(".pdf"):
        output_path += ".pdf"

    # Запрещаем перезаписывать исходный файл
    if os.path.realpath(selected_file) == os.path.realpath(output_path):
        logs.append("❌ Выберите другое имя для готового PDF.")
        return

    logs.clear()
    logs.append(f"Исходный файл: {selected_file}")
    logs.append(f"Целевой размер: {target_size} КБ")
    logs.append("Начинаю сжатие...")

    compress_button.setEnabled(False)

    worker = CompressionWorker(
        selected_file,
        output_path,
        target_size
    )

    worker.log.connect(logs.append)
    worker.result.connect(compression_finished)
    worker.error.connect(compression_error)

    worker.finished.connect(
        lambda: compress_button.setEnabled(True)
    )
    worker.finished.connect(worker.deleteLater)

    worker.start()

def compression_error(error):
    logs.append(f"❌ Ошибка сжатия: {error}")

# Инициализация PDFReceiver и отображение QR-кода для передачи PDF на Mac

def stop_iphone_receiver(*args):
    global receiver

    if receiver is not None:
        receiver.stop()
        receiver = None

    iphone_button.setEnabled(True)


def iphone_pdf_received(path):
    global selected_file

    selected_file = path

    file_label.setText("PDF получен с iPhone ✅")
    logs.append(f"📱 Получен PDF с iPhone: {path}")
    logs.append("Можно начинать сжатие!")

    if qr_dialog is not None:
        qr_dialog.accept()


def receive_from_iphone():
    global receiver, qr_dialog

    receiver = PDFReceiver()

    try:
        url = receiver.start()
    except Exception as error:
        logs.append(f"❌ Ошибка приёмника: {error}")
        receiver = None
        return

    receiver.received.connect(iphone_pdf_received)
    receiver.error.connect(
        lambda error: logs.append(f"❌ {error}")
    )

    iphone_button.setEnabled(False)

    qr_dialog = QDialog(window)
    qr_dialog.setWindowTitle("Получить PDF с iPhone")

    dialog_layout = QVBoxLayout(qr_dialog)

    instruction = QLabel(
        "Сканируйте QR-код камерой iPhone.\n"
        "Mac и iPhone должны быть в одной Wi-Fi сети."
    )
    instruction.setWordWrap(True)
    dialog_layout.addWidget(instruction)

    qr_image = qrcode.make(url)

    buffer = BytesIO()
    qr_image.save(buffer, format="PNG")

    pixmap = QPixmap()
    pixmap.loadFromData(buffer.getvalue())

    qr_label = QLabel()
    qr_label.setAlignment(Qt.AlignCenter)
    qr_label.setPixmap(
        pixmap.scaled(
            260, 260,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation
        )
    )

    dialog_layout.addWidget(qr_label)

    status = QLabel("Ожидание файла с iPhone...")
    status.setAlignment(Qt.AlignCenter)
    dialog_layout.addWidget(status)

    qr_dialog.finished.connect(stop_iphone_receiver)
    qr_dialog.show()

# Кнопки и элементы интерфейса
button = QPushButton("Выбрать PDF")
button.clicked.connect(choose_pdf)
compress_button = QPushButton("Сжать PDF")
compress_button.clicked.connect(start_compression)
button = QPushButton("Выбрать PDF")
button.clicked.connect(choose_pdf)
iphone_button = QPushButton("📱 Получить PDF с iPhone")
iphone_button.clicked.connect(receive_from_iphone)

layout.addWidget(file_label)
layout.addWidget(button)
layout.addWidget(iphone_button)

layout.addWidget(size_label)
layout.addWidget(size_input)
layout.addWidget(logs_label)
layout.addWidget(logs)
layout.addWidget(compress_button)
window.setLayout(layout)
window.show()

# Остановка приёмника при закрытии приложения
app.aboutToQuit.connect(stop_iphone_receiver)
sys.exit(app.exec())
