import os
import pymupdf
import shutil
from io import BytesIO
from PIL import Image


def get_file_size_kb(file_path):
    size_kb = os.path.getsize(file_path) / 1024
    return size_kb


def get_pdf_info(file_path):
    size_kb = get_file_size_kb(file_path)

    with pymupdf.open(file_path) as document:
        pages = len(document)

    return size_kb, pages

def compress_once(input_path, output_path, quality, max_size):
    doc = pymupdf.open(input_path)

    for page in doc:
        images = page.get_images(full=True)

        for image in images:
            xref = image[0]

            image_info = doc.extract_image(xref)
            image_bytes = image_info["image"]

            image_file = BytesIO(image_bytes)
            pil_image = Image.open(image_file)

            if pil_image.width > max_size or pil_image.height > max_size:
                pil_image.thumbnail((max_size, max_size))

            # JPEG не поддерживает некоторые режимы Pillow,
            # например RGBA, поэтому переводим в RGB
            if pil_image.mode != "RGB":
                pil_image = pil_image.convert("RGB")

            output_image = BytesIO()

            pil_image.save(
                output_image,
                format="JPEG",
                quality=quality
            )

            compressed_bytes = output_image.getvalue()

            if len(compressed_bytes) < len(image_bytes):
                page.replace_image(
                    xref,
                    stream=compressed_bytes
                )

    doc.save(output_path)
    doc.close()

    return get_file_size_kb(output_path)

def compress_pdf(input_path, output_path, target_kb, log_callback=print):
    current_kb = get_file_size_kb(input_path)
    log_callback(f"Исходный размер: {current_kb:.0f} КБ")

    if current_kb <= target_kb:
        shutil.copy2(input_path, output_path)
        log_callback("✅ Файл уже соответствует целевому размеру.")
        return True, current_kb

    quality = 85
    max_size = 1600

    min_quality = 40
    min_size = 800

    success = False

    iteration = 0

    while True:
        iteration += 1
        new_size_kb = compress_once(
            input_path,
            output_path,
            quality,
            max_size
        )

        log_callback(
            f"Итерация {iteration}: "
            f"качество {quality}%, "
            f"разрешение до {max_size}px, "
            f"размер {new_size_kb:.0f} КБ"
        )

        if new_size_kb <= target_kb:
            success = True
            break

        if quality > min_quality:
            quality -= 5
            continue

        if max_size > min_size:
            max_size -= 200
            quality = 85
            continue

        break

    if success:
        log_callback(f"✅ Сжатие завершено: {new_size_kb:.0f} КБ")
    else:
        log_callback(f"❌ Не удалось достичь целевого размера. Получено {new_size_kb:.0f} КБ")
    return success, new_size_kb