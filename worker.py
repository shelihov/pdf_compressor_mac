from PySide6.QtCore import QThread, Signal
from compressor import compress_pdf


class CompressionWorker(QThread):
    log = Signal(str)
    result = Signal(bool, float)
    error = Signal(str)

    def __init__(self, input_path, output_path, target_kb):
        super().__init__()

        self.input_path = input_path
        self.output_path = output_path
        self.target_kb = target_kb

    def run(self):
        try:
            success, size_kb = compress_pdf(
                self.input_path,
                self.output_path,
                self.target_kb,
                log_callback=self.log.emit
            )

            self.result.emit(success, size_kb)

        except Exception as error:
            self.error.emit(str(error))
