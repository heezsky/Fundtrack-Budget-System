"""Soft drop shadow for a rounded card, drawn with Pillow (no Tk imports).

Tk cannot blur, so the shadow is rendered once as a picture the size of the
card plus its margin, filled with the page colour, and shown behind the card.
"""

from PIL import Image, ImageDraw, ImageFilter


def shadow_image(size, card_box, page, tint, alpha, radius, offset, blur):
    """Return ``(image, corner_colour)``.

    size      (width, height) of the whole picture in pixels
    card_box  (x, y, width, height) of the card inside it
    page      page background colour (hex) the shadow fades into
    tint      shadow colour (hex)
    alpha     peak opacity of the shadow, 0-255
    radius    corner radius of the card in pixels
    offset    how far the shadow sits below the card
    blur      Gaussian blur radius
    corner_colour is the hex colour just inside the card's corners, for the
    card's own ``bg_color`` so its rounded corners blend into the shadow.
    """

    width, height = size
    x, y, card_w, card_h = card_box

    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (x, y + offset, x + card_w - 1, y + card_h - 1 + offset),
        radius=radius,
        fill=alpha,
    )
    mask = mask.filter(ImageFilter.GaussianBlur(blur))

    image = Image.new("RGB", (width, height), page)
    image.paste(Image.new("RGB", (width, height), tint), (0, 0), mask)

    inset = max(int(radius * 0.2), 2)
    points = [
        (x + inset, y + inset),
        (x + card_w - 1 - inset, y + inset),
        (x + inset, y + card_h - 1 - inset),
        (x + card_w - 1 - inset, y + card_h - 1 - inset),
    ]
    samples = [image.getpixel(p) for p in points]
    mean = tuple(sum(channel) // len(samples) for channel in zip(*samples))

    return image, "#%02x%02x%02x" % mean
