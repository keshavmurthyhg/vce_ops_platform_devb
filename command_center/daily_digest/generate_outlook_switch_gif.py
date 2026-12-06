"""Generate the inline help animation used by the daily digest email."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


OUTPUT = Path(__file__).with_name("assets") / "digest-switch-new-outlook.gif"
WIDTH, HEIGHT = 640, 220
FONT_PATH = Path("C:/Windows/Fonts/segoeui.ttf")
SEMIBOLD_PATH = Path("C:/Windows/Fonts/seguisb.ttf")


def _font(size, semibold=False):
    path = SEMIBOLD_PATH if semibold else FONT_PATH
    return ImageFont.truetype(str(path), size) if path.exists() else ImageFont.load_default()


def _frame(progress, switched=False):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#f4f7fb")
    draw = ImageDraw.Draw(image)

    # Simplified Outlook window. The instruction remains understandable even
    # when an email client displays only the GIF's first frame.
    draw.rounded_rectangle((16, 14, 624, 206), 12, fill="#ffffff", outline="#b8c6d4", width=2)
    draw.rounded_rectangle((16, 14, 624, 62), 12, fill="#0f6cbd")
    draw.rectangle((16, 49, 624, 62), fill="#0f6cbd")
    draw.rounded_rectangle((32, 27, 60, 51), 5, fill="#ffffff")
    draw.text((39, 27), "O", font=_font(17, True), fill="#0f6cbd")
    draw.text((70, 28), "Outlook", font=_font(17, True), fill="#ffffff")

    toggle_x = 438
    label = "New Outlook" if switched else "Try the new Outlook"
    draw.text((toggle_x - 118, 31), label, font=_font(13, True), fill="#ffffff")
    draw.rounded_rectangle((toggle_x, 27, toggle_x + 48, 51), 12, fill="#e8f3fc" if not switched else "#65d1a5")
    knob_x = toggle_x + 4 + int((20 * progress) if switched else 0)
    draw.ellipse((knob_x, 31, knob_x + 16, 47), fill="#0f6cbd" if not switched else "#ffffff")

    draw.rectangle((32, 78, 165, 188), fill="#eef3f8")
    for y in (91, 113, 135, 157):
        draw.rounded_rectangle((45, y, 146, y + 8), 4, fill="#b7c8d9")
    draw.text((190, 84), "Switch to new Outlook", font=_font(22, True), fill="#17324d")
    message = "Turn on the toggle in the upper-right corner."
    draw.text((190, 120), message, font=_font(16), fill="#536b80")
    if switched:
        draw.rounded_rectangle((190, 154, 386, 183), 14, fill="#dff6eb")
        draw.text((207, 159), "New Outlook is on", font=_font(14, True), fill="#176b4d")
    else:
        radius = 14 + int(6 * progress)
        center = (toggle_x + 24, 39)
        draw.ellipse((center[0] - radius, center[1] - radius, center[0] + radius, center[1] + radius), outline="#ffd166", width=4)
        # Cursor-like pointer aimed at the toggle.
        draw.polygon([(510, 73), (510, 43), (532, 63), (521, 64), (527, 77), (519, 81)], fill="#17324d")
    return image


def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    frames = []
    durations = []
    for progress in (0.0, 0.35, 0.7, 1.0):
        frames.append(_frame(progress))
        durations.append(220)
    for progress in (0.0, 0.35, 0.7, 1.0):
        frames.append(_frame(progress, switched=True))
        durations.append(220)
    durations[-1] = 1600
    frames[0].save(
        OUTPUT,
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
    )
    print(OUTPUT)


if __name__ == "__main__":
    main()
