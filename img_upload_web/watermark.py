from PIL import Image, ImageDraw, ImageFont


def embed_watermark(input_path, output_path):
    with Image.open(input_path) as source:
        img = source.convert("RGB")

    draw = ImageDraw.Draw(img)
    text = "WATERMARK"
    font = ImageFont.load_default()

    left, top, right, bottom = draw.textbbox(
        (0, 0), text, font=font
    )

    text_width = right - left
    text_height = bottom - top
    margin = 10

    x = img.width - text_width - margin - left
    y = img.height - text_height - margin - top

    draw.text((x, y), text, fill="blue", font=font)
    img.save(output_path, format="PNG")