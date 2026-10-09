from PIL import Image, ImageDraw, ImageFont

img = Image.open('testImg.png')
width, heigh = img.size

draw = ImageDraw.Draw(img)

text = "WATERMARK"

font = ImageFont.load_default()

left, top, right, bottom = draw.textbbox((0, 0), text, font=font)

width_txt = right-left
heigh_txt = bottom-top

margin = 10
x = width - width_txt - margin
y = heigh - heigh_txt - margin

draw.text((x,y), text, fill='blue', font=font)

img.show()

img.save('testImg_watermarked.png')