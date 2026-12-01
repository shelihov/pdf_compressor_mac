
import os
import sys
import shutil
from pathlib import Path
from io import BytesIO

import qrcode

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QLabel,
    QPushButton, QSpinBox, QTextEdit, QFileDialog,
    QListWidget, QListWidgetItem, QDialog, QMessageBox
)

from worker import CompressionWorker
from receiver import PDFReceiver


class CompressorWindow(QWidget):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("PDF Compressor")
        self.resize(760, 650)

        self.queue = []
        self.pending = []
        self.current = None
        self.worker = None
        self.processing = False

        self.receiver = None
        self.qr_dialog = None

        self.output_dir = None
        self.single_output = None
        self.done_count = 0
        self.total_count = 0

        layout = QVBoxLayout(self)

        self.file_label = QLabel("PDF-файлы не выбраны")
        layout.addWidget(self.file_label)

        self.choose_button = QPushButton(
            "📂 Выбрать PDF с компьютера"
        )
        self.choose_button.clicked.connect(self.choose_files)
        layout.addWidget(self.choose_button)

        self.iphone_button = QPushButton(
            "📱 Получить PDF с iPhone"
        )
        self.iphone_button.clicked.connect(
            self.receive_from_iphone
        )
        layout.addWidget(self.iphone_button)

        layout.addWidget(QLabel("Очередь файлов:"))

        self.file_list = QListWidget()
        layout.addWidget(self.file_list)

        layout.addWidget(QLabel("Целевой размер каждого PDF:"))

        self.size_input = QSpinBox()
        self.size_input.setRange(50, 50000)
        self.size_input.setValue(999)
        self.size_input.setSuffix(" КБ")
        layout.addWidget(self.size_input)

        layout.addWidget(QLabel("Журнал сжатия:"))

        self.logs = QTextEdit()
        self.logs.setReadOnly(True)
        layout.addWidget(self.logs)

        self.compress_button = QPushButton(
            "▶ Сжать все PDF"
        )
        self.compress_button.clicked.connect(self.start_batch)
        layout.addWidget(self.compress_button)

    def add_pdf(self, path, name=None, temporary=False):
        if self.processing:
            self.logs.append(
                "⚠️ Дождитесь окончания текущей обработки."
            )
            if temporary and os.path.exists(path):
                os.remove(path)
            return

        name = name or os.path.basename(path)

        item = QListWidgetItem(f"⏳ {name}")
        self.file_list.addItem(item)

        self.queue.append({
            "path": path,
            "name": name,
            "temporary": temporary,
            "item": item
        })

        self.file_label.setText(
            f"В очереди: {len(self.queue)} PDF"
        )
        self.logs.append(f"Добавлен: {name}")

    def choose_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Выберите PDF-файлы",
            "",
            "PDF Files (*.pdf)"
        )

        for path in paths:
            self.add_pdf(path)

    def stop_receiver(self, *args):
        if self.receiver is not None:
            self.receiver.stop()
            self.receiver = None

        if not self.processing:
            self.iphone_button.setEnabled(True)

    def iphone_pdf_received(self, path, name):
        self.add_pdf(path, name, temporary=True)
        self.logs.append(f"📱 Получен с iPhone: {name}")

    def receive_from_iphone(self):
        self.receiver = PDFReceiver()

        try:
            url = self.receiver.start()
        except Exception as error:
            self.logs.append(f"❌ Ошибка приёмника: {error}")
            self.receiver = None
            return

        self.receiver.received.connect(
            self.iphone_pdf_received
        )

        self.iphone_button.setEnabled(False)

        self.qr_dialog = QDialog(self)
        self.qr_dialog.setWindowTitle(
            "Отправка PDF с iPhone"
        )

        dialog_layout = QVBoxLayout(self.qr_dialog)

        instruction = QLabel(
            "Сканируйте QR-код камерой iPhone.\n"
            "Можно отправить несколько PDF.\n"
            "Закройте это окно после передачи."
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

        dialog_layout.addWidget(
            QLabel("Ожидание файлов с iPhone...")
        )

        self.qr_dialog.finished.connect(
            self.stop_receiver
        )
        self.qr_dialog.show()

    def unique_output_path(self, name):
        stem = Path(name).stem or "document"
        candidate = Path(self.output_dir) / (
            f"{stem}_compressed.pdf"
        )

        number = 2
        while candidate.exists():
            candidate = Path(self.output_dir) / (
                f"{stem}_compressed_{number}.pdf"
            )
            number += 1

        return str(candidate)

    def start_batch(self):
        if self.processing or not self.queue:
            if not self.processing:
                self.logs.append("❌ Добавьте хотя бы один PDF.")
            return

        self.single_output = None

        if len(self.queue) == 1:
            entry = self.queue[0]
            suggested = f"{Path(entry['name']).stem}_compressed.pdf"

            output, _ = QFileDialog.getSaveFileName(
                self,
                "Сохранить сжатый PDF",
                suggested,
                "PDF Files (*.pdf)"
            )
            if not output:
                return

            if not output.lower().endswith(".pdf"):
                output += ".pdf"

            if os.path.realpath(output) == os.path.realpath(
                entry["path"]
            ):
                self.logs.append(
                    "❌ Нельзя перезаписывать исходный PDF."
                )
                return

            self.single_output = output
            self.output_dir = os.path.dirname(
                os.path.abspath(output)
            )
        else:
            folder = QFileDialog.getExistingDirectory(
                self,
                "Выберите папку для готовых PDF"
            )
            if not folder:
                return
            self.output_dir = folder

        self.pending = self.queue.copy()
        self.queue.clear()

        self.processing = True
        self.total_count = len(self.pending)
        self.done_count = 0
        self.target_kb = self.size_input.value()

        if self.qr_dialog is not None:
            self.qr_dialog.close()
            self.qr_dialog = None

        self.choose_button.setEnabled(False)
        self.iphone_button.setEnabled(False)
        self.compress_button.setEnabled(False)
        self.size_input.setEnabled(False)

        self.logs.append(
            f"\n▶ Начинаю обработку {self.total_count} PDF"
        )
        self.run_next()

    def run_next(self):
        if not self.pending:
            self.processing = False

            self.choose_button.setEnabled(True)
            self.iphone_button.setEnabled(True)
            self.compress_button.setEnabled(True)
            self.size_input.setEnabled(True)

            self.file_label.setText("Обработка завершена")
            self.logs.append("\n✅ Очередь завершена!")
            self.logs.append(
                f"Папка сохранения: {self.output_dir}"
            )
            return

        self.current = self.pending.pop(0)

        if self.single_output is not None:
            output_path = self.single_output
            self.single_output = None
        else:
            output_path = self.unique_output_path(
                self.current["name"]
            )

        self.current_output = output_path

        name = self.current["name"]
        self.current["item"].setText(f"🔄 {name}")

        self.logs.append(
            f"\n--- Файл {self.done_count + 1} "
            f"из {self.total_count}: {name} ---"
        )

        self.worker = CompressionWorker(
            self.current["path"],
            output_path,
            self.target_kb
        )

        self.worker.log.connect(self.logs.append)
        self.worker.result.connect(self.on_result)
        self.worker.error.connect(self.on_error)
        self.worker.finished.connect(self.after_worker)
        self.worker.finished.connect(self.worker.deleteLater)

        self.worker.start()

    def on_result(self, success, size_kb):
        name = self.current["name"]

        try:
            # Защита для PDF, который уже меньше цели
            if success and not os.path.exists(
                self.current_output
            ):
                shutil.copy2(
                    self.current["path"],
                    self.current_output
                )

            if success:
                self.current["item"].setText(f"✅ {name}")
                self.logs.append(
                    f"✅ Сохранено: {self.current_output}"
                )
            else:
                self.current["item"].setText(f"⚠️ {name}")
                self.logs.append(
                    f"⚠️ Целевой размер не достигнут. "
                    f"Получено {size_kb:.0f} КБ."
                )
                self.logs.append(
                    f"Последний вариант: {self.current_output}"
                )

        except Exception as error:
            self.on_error(str(error))

    def on_error(self, error):
        self.current["item"].setText(
            f"❌ {self.current['name']}"
        )
        self.logs.append(f"❌ Ошибка: {error}")

        if os.path.exists(self.current_output):
            os.remove(self.current_output)

    def after_worker(self):
        if self.current["temporary"]:
            path = self.current["path"]
            if os.path.exists(path):
                os.remove(path)

        self.done_count += 1
        self.worker = None
        self.current = None

        QTimer.singleShot(0, self.run_next)

    def closeEvent(self, event):
        if self.processing:
            QMessageBox.information(
                self,
                "Сжатие выполняется",
                "Дождитесь окончания обработки PDF."
            )
            event.ignore()
            return

        if self.qr_dialog is not None:
            self.qr_dialog.close()

        self.stop_receiver()

        for entry in self.queue:
            if entry["temporary"]:
                path = entry["path"]
                if os.path.exists(path):
                    os.remove(path)

        super().closeEvent(event)


app = QApplication(sys.argv)
window = CompressorWindow()
window.show()

sys.exit(app.exec())
