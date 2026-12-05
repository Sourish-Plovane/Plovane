"""Captioned storyboard sheet for v3 (frames rendered from the film and the room shot)."""
import os
from PIL import Image, ImageDraw, ImageFont
R = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'render')
F = lambda s, w='SemiBold': ImageFont.truetype(f'/usr/share/fonts/opentype/inter/Inter-{w}.otf', s)
FR = [('v3_01.60', '0:00', 'The rush', 'Ship with AI, at full speed.'),
      ('v3_03.70', '0:03', 'The doubt', 'And actually trust what it built.'),
      ('v3_06.20', '0:05.5', 'Blocks assemble', '(blocks spiral in to form the logo)'),
      ('v3_07.40', '0:06.7', 'The reveal', 'Meet Plovane.'),
      ('v3_10.40', '0:09', 'Just ask', 'Describe what you need.'),
      ('room_f1', '0:11', 'The room (GPU, photoreal)', 'Plovane plans it, builds it,'),
      ('room_f80', '0:13.5', 'Pushing in', '…and shows you every piece.'),
      ('room_f150b', '0:16', 'Into the screen', '(the room dissolves to glass)'),
      ('v3_19.20', '0:18', 'Checked work', 'Agents build, review, and test each other\'s work.'),
      ('v3_22.90', '0:21', 'Safe', 'Every connection, clear. Every secret, safe.'),
      ('v3_25.50', '0:25', 'The range', 'A payments platform.'),
      ('v3_28.90', '0:28.4', 'Phones', 'A mobile app.'),
      ('v3_29.70', '0:29.5', 'Faster cuts', '(cuts every half beat)'),
      ('v3_32.20', '0:31', 'Anything', 'Whatever you\'re building,'),
      ('v3_35.00', '0:33.6', 'It grows', 'as it grows, dozens of agents,'),
      ('v3_38.20', '0:37', 'Still clear', 'hundreds of folders, it stays reliable, and easy to maintain.'),
      ('v3_41.80', '0:41', 'Split it', 'Split it up.'),
      ('v3_45.50', '0:43', 'Share it', 'Give every team their part, wherever they are.'),
      ('v3_48.00', '0:47.4', 'Together', 'Built together. Understood by everyone.'),
      ('v3_52.80', '0:51', 'The promise', 'Plovane. Know what your AI built.')]
TW, TH, C, PAD, CAP = 720, 405, 4, 30, 96
rows = (len(FR) + C - 1) // C; W = C * TW + (C + 1) * PAD; H = 150 + rows * (TH + CAP + PAD)
S = Image.new('RGB', (W, H), (246, 246, 250)); d = ImageDraw.Draw(S)
d.text((PAD, 40), 'Plovane teaser v3: storyboard', font=F(46), fill=(17, 19, 26))
d.text((PAD, 100), 'For founders and senior developers: move at AI speed without losing control. About 58 s. Frames rendered from the film itself.', font=F(24, 'Regular'), fill=(110, 116, 130))
for i, (f, tm, beat, vo) in enumerate(FR):
    x = PAD + (i % C) * (TW + PAD); y = 150 + (i // C) * (TH + CAP + PAD)
    im = Image.open(os.path.join(R, f + '.png')).convert('RGB').resize((TW, TH), Image.LANCZOS); S.paste(im, (x, y))
    d.text((x, y + TH + 14), f'{tm}  ·  {beat}', font=F(24), fill=(109, 93, 252))
    d.text((x, y + TH + 50), vo if len(vo) < 62 else vo[:60] + '…', font=F(21, 'Regular'), fill=(40, 44, 56))
out = os.path.join(os.path.dirname(R), 'storyboard_v3.png'); S.save(out); print(out, S.size)
