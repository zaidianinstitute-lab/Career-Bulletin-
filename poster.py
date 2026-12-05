from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1350  # 4:5, accepted by Instagram

FONT_BOLD = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
FONT_REG = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def font(paths, size):
    for p in paths:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()


def wrap(draw, text, fnt, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=fnt) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def make_poster(title, group, source, out_path, handle="t.me/careerbulletincom"):
    img = Image.new("RGB", (W, H))
    px = img.load()
    c1, c2 = (11, 42, 91), (27, 111, 209)
    for y in range(H):
        t = y / (H - 1)
        row = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
        for x in range(W):
            px[x, y] = row
    d = ImageDraw.Draw(img)
    GOLD, WHITE = (255, 183, 3), (255, 255, 255)

    # header
    d.text((80, 90), "CAREER BULLETIN", font=font(FONT_BOLD, 46), fill=WHITE)
    d.text((80, 150), "Govt Job Alerts  |  Kerala + Central", font=font(FONT_REG, 30), fill=(190, 215, 250))
    d.rectangle([80, 205, 1000, 209], fill=GOLD)

    # category pill
    tag = f"{group.upper()}  |  {source.upper()}"
    ft = font(FONT_BOLD, 32)
    tw = d.textlength(tag, font=ft)
    d.rounded_rectangle([80, 270, 80 + tw + 60, 340], radius=35, fill=GOLD)
    d.text((110, 288), tag, font=ft, fill=(11, 42, 91))

    # title, shrink until it fits
    size = 76
    while size > 40:
        ftitle = font(FONT_BOLD, size)
        lines = wrap(d, title, ftitle, 920)
        if len(lines) * (size + 18) <= 640:
            break
        size -= 4
    y = 400
    for line in lines:
        d.text((80, y), line, font=ftitle, fill=WHITE)
        y += size + 18

    # footer
    d.rounded_rectangle([80, 1080, 1000, 1250], radius=28, fill=(255, 255, 255))
    d.text((120, 1105), "Official link & details on Telegram", font=font(FONT_BOLD, 38), fill=(11, 42, 91))
    d.text((120, 1170), handle, font=font(FONT_BOLD, 44), fill=(27, 111, 209))

    img.save(out_path, "JPEG", quality=90)


CHANNEL_LINK = "t.me/careerbulletincom"
HASHTAGS = "#GovtJobs #JobAlert #CareerBulletin #KeralaPSC #CentralGovtJobs #SarkariJob"


def build_caption(title, en, ml, group):
    tags = HASHTAGS if group == "Kerala" else HASHTAGS.replace("#KeralaPSC ", "")
    return (f"🔔 {title}\n\n"
            f"📖 {en}\n"
            f"📖 {ml}\n\n"
            f"🔗 Official link & daily alerts: {CHANNEL_LINK}\n"
            f"(Link in bio too)\n\n{tags}")


if __name__ == "__main__":
    make_poster("MANIT Recruitment of various Group 'B' & 'C' Non-Teaching Positions Registration From 13-Nov-2026",
                "Central", "MANIT", "sample_poster.jpg")
  
