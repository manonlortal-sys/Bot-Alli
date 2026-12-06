import asyncio
import logging
from io import BytesIO
from functools import lru_cache
from urllib.request import urlopen, Request
import emoji

import discord
from discord.ext import commands
from discord import app_commands
from PIL import Image, ImageDraw, ImageFont, ImageOps

SERVEUR_1_ID = 1480943110929518605
SERVEUR_2_ID = 1029095704129454211
PARIS_CHANNEL_ID_SERVEUR_1 = 1480960334729842788
PARIS_CHANNEL_ID_SERVEUR_2 = 1510044180796407979
ADMIN_ROLE_NAME = 'ADMIN'
BDMIN_ROLE_ID = 1498777912718135457
DEV_PS_ROLE_ID = 1542570443054260405
BOOKMAKER_ROLE_ID = 1556348734260904016


def format_montant(amount, unite):
    if unite == 'EUR':
        return format(round(amount, 2), '.2f').rstrip('0').rstrip('.') + ' €'
    if amount >= 1_000_000_000:
        return f'{round(amount / 1_000_000_000, 2)} B'
    if amount >= 1_000_000:
        return f'{round(amount / 1_000_000, 2)} M'
    return format(round(amount / 1_000, 2), '.2f').rstrip('0').rstrip('.') + ' KK'


def parse_mise(mise_str, unite):
    amount = float(mise_str.replace(' ', '').replace(',', '.'))
    return amount * {'EUR': 1, 'M': 1_000_000, 'KK': 1_000}[unite]


def get_font(size, bold=False):
    name = 'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'
    for path in (name, f'/usr/share/fonts/truetype/dejavu/{name}', f'/usr/share/fonts/dejavu/{name}'):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def fit_font(draw, text, max_width, size):
    while size > 12:
        font = get_font(size, True)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size -= 2
    return get_font(12, True)


def paste_circle(image, data, x, y, size):
    if not data:
        return False
    try:
        avatar = ImageOps.fit(Image.open(BytesIO(data)).convert('RGBA'), (size, size), method=Image.Resampling.LANCZOS)
        mask = Image.new('L', (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size-1, size-1), fill=255)
        image.paste(avatar, (x, y), mask)
        return True
    except Exception:
        return False


@lru_cache(maxsize=256)
def load_emoji(symbol):
    # Twemoji: les images sont indépendantes des polices de Render.
    codes = '-'.join(f'{ord(c):x}' for c in symbol)
    simplified = '-'.join(f'{ord(c):x}' for c in symbol if ord(c) != 0xfe0f)
    for code in dict.fromkeys((simplified, codes)):
        try:
            url = f'https://cdn.jsdelivr.net/gh/jdecked/twemoji@latest/assets/72x72/{code}.png'
            with urlopen(Request(url, headers={'User-Agent': 'KamazonBot/1.0'}), timeout=1.5) as response:
                return Image.open(BytesIO(response.read(65536))).convert('RGBA')
        except Exception:
            continue
    raise RuntimeError(f'Emoji indisponible: {codes}')


def draw_player_name(image, draw, name, x, y):
    parts = []
    last = 0
    for match in emoji.emoji_list(name):
        start, end = match['match_start'], match['match_end']
        if start > last:
            parts.append((name[last:start], None))
        symbol = match['emoji']
        parts.append((symbol, True))
        last = end
    if last < len(name):
        parts.append((name[last:], None))
    def width(font):
        return sum(font.size if flag else draw.textlength(text, font=font) for text, flag in parts)
    font = get_font(52, True)
    while width(font) > 700 and font.size > 12:
        font = get_font(font.size - 2, True)
    for text, flag in parts:
        if not flag:
            draw.text((x, y), text, font=font, fill='white', anchor='lt')
            x += draw.textlength(text, font=font)
            continue
        try:
            icon = load_emoji(text).resize((font.size, font.size), Image.Resampling.LANCZOS)
            image.paste(icon, (round(x), y), icon)
        except Exception as exc:
            print(f'[pari] {exc}', flush=True)
            # Pas de carré illisible si le CDN est inaccessible.
            draw.ellipse((round(x)+4, y+4, round(x)+font.size-4, y+font.size-4), outline='#8EB4DC', width=2)
        x += font.size


def generate_kamazon_card(joueur_name, mise, cote_winamax, cote_kamazon, gain, avatar_data):
    image = Image.new('RGB', (1080, 855))
    draw = ImageDraw.Draw(image)
    white, orange, light_blue, muted_blue, border_blue = '#FFFFFF', '#FFAA00', '#A5C9ED', '#8EB4DC', '#286099'
    def center(text, x, y, font, color):
        draw.text((x, y), text, font=font, fill=color, anchor='mm')
    for y in range(855):
        ratio = y / 854
        color = tuple(int(a*(1-ratio)+b*ratio) for a,b in zip((16,45,85),(7,19,33)))
        draw.line((0,y,1080,y), fill=color)
    draw.rounded_rectangle((21,21,1059,834), radius=25, outline='#1688EF', width=2)
    for coords in ((0,150,150,0),(0,204,204,0),(930,855,1080,705),(876,855,1080,651)):
        draw.line(coords, fill='#174A80', width=5)
    for coords in ((0,105,105,0),(975,855,1080,750)):
        draw.line(coords, fill=orange, width=8)
    font = get_font(88, True)
    k_width = draw.textlength('K', font=font)
    rest_width = draw.textlength('amazon', font=font)
    left = (1080 - k_width - rest_width) / 2
    draw.text((left, 90), 'K', font=font, fill=orange, anchor='lm')
    draw.text((left + k_width, 90), 'amazon', font=font, fill=white, anchor='lm')
    scale = 4
    layer = Image.new('RGBA', (1080*scale, 200*scale))
    pen = ImageDraw.Draw(layer)
    start, end = left + 38, left + k_width + rest_width - 35
    def bezier(points):
        return [tuple(round(scale * sum(((1-t)**3, 3*(1-t)**2*t, 3*(1-t)*t*t, t**3)[j]*points[j][axis] for j in range(4))) for axis in (0,1)) for t in (i/160 for i in range(161))]
    def stroke(points):
        pts = bezier(points)
        pen.line(pts, fill=orange, width=4*scale, joint='curve')
        for px, py in (pts[0], pts[-1]):
            r=2*scale
            pen.ellipse((px-r,py-r,px+r,py+r), fill=orange)
    stroke([(start,132),(start+100,161),(end-95,161),(end,132)])
    stroke([(end-24,131),(end-13,127),(end+2,126),(end,132)])
    stroke([(end,132),(end-1,138),(end-5,144),(end-9,148)])
    layer = layer.resize((1080,200), Image.Resampling.LANCZOS)
    image.paste(layer,(0,0),layer)
    center('P A R I S   S P O R T I F S',540,180,get_font(28,True),light_blue)
    draw.line((75,220,1005,220), fill=border_blue,width=2)
    draw.ellipse((92,250,232,390),fill='#1688EF')
    if not paste_circle(image,avatar_data,98,256,128):
        draw.ellipse((98,256,226,384),fill='#5865F2')
        center(joueur_name[:1].upper(),162,320,get_font(58,True),white)
    draw.text((267,270),'J O U E U R',font=get_font(25),fill=muted_blue)
    draw_player_name(image, draw, joueur_name, 267, 310)
    for index,(label,value) in enumerate((('MISE',mise),('WINAMAX',cote_winamax),('KAMAZON',cote_kamazon))):
        x=51+index*336
        draw.rounded_rectangle((x,435,x+306,594),radius=18,fill='#102D4C',outline=border_blue,width=2)
        center(label,x+153,482,get_font(29,True),light_blue)
        center(value,x+153,547,fit_font(draw,value,276,60),white)
    draw.line((135,642,300,642),fill='#A87929',width=2)
    draw.line((780,642,945,642),fill='#A87929',width=2)
    center('G A I N   P O T E N T I E L',540,642,get_font(28,True),orange)
    center(gain,540,750,fit_font(draw,gain,900,110),orange)
    buffer=BytesIO()
    image.save(buffer,format='PNG',optimize=True)
    return buffer.getvalue()


async def read_asset(asset):
    if asset is None:
        return None
    try:
        return await asyncio.wait_for(asset.with_format('png').with_size(256).read(),timeout=5)
    except Exception:
        return None


class PariCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name='pari', description='Créer un pari sportif')
    @app_commands.choices(unite=[
        app_commands.Choice(name='€', value='EUR'),
        app_commands.Choice(name='M', value='M'),
        app_commands.Choice(name='KK', value='KK')
    ])
    async def pari(self, interaction: discord.Interaction, joueur: discord.Member, mise: str, unite: app_commands.Choice[str], cote_winamax: str):
        print('[pari] Commande reçue', flush=True)
        roles_names = [r.name for r in interaction.user.roles]
        roles_ids = [r.id for r in interaction.user.roles]
        guild_id = interaction.guild.id
        is_admin = ADMIN_ROLE_NAME in roles_names
        is_bdmin = guild_id == SERVEUR_1_ID and BDMIN_ROLE_ID in roles_ids
        is_dev_ps = guild_id == SERVEUR_2_ID and DEV_PS_ROLE_ID in roles_ids
        is_bookmaker = guild_id == SERVEUR_2_ID and BOOKMAKER_ROLE_ID in roles_ids
        if not (is_admin or is_bdmin or is_dev_ps or is_bookmaker):
            return await interaction.response.send_message('❌ Tu n’es pas autorisé.', ephemeral=True)
        try:
            mise_val = parse_mise(mise, unite.value)
        except Exception:
            return await interaction.response.send_message('❌ Mise invalide.', ephemeral=True)
        try:
            cote_winamax = float(cote_winamax.strip().replace(',', '.'))
        except (ValueError, TypeError):
            return await interaction.response.send_message('❌ Cote Winamax invalide.', ephemeral=True)
        cote_kamazone = round(cote_winamax * 0.8, 2)
        gain = round(mise_val * cote_kamazone, 2)
        nom_cote = 'Kamas Island' if guild_id == SERVEUR_2_ID else 'Kamazon'
        embed = discord.Embed(title='🎰 Pari Sportif', color=0xFFD700)
        embed.add_field(name='\u200b', value=f'''```
🎮 Joueur        │ {joueur.display_name}
💰 Mise          │ {format_montant(mise_val, unite.value)}
🎲 Winamax       │ {cote_winamax}
⚡ {nom_cote:<13} │ {cote_kamazone}
🏆 Gain          │ {format_montant(gain, unite.value)}
```''', inline=False)
        channel_id = {SERVEUR_1_ID: PARIS_CHANNEL_ID_SERVEUR_1, SERVEUR_2_ID: PARIS_CHANNEL_ID_SERVEUR_2}.get(guild_id)
        channel = self.bot.get_channel(channel_id) if channel_id else None
        if guild_id == SERVEUR_1_ID:
            await interaction.response.defer(thinking=True)
            print('[pari] Génération Kamazon', flush=True)
            image_data = None
            try:
                avatar_data = await read_asset(joueur.display_avatar)
                image_data = await asyncio.wait_for(asyncio.to_thread(generate_kamazon_card, joueur.display_name, format_montant(mise_val, unite.value), str(cote_winamax), str(cote_kamazone), format_montant(gain, unite.value), avatar_data), timeout=15)
            except Exception:
                logging.exception('[pari] Échec graphique : retour à l’embed')
            def payload():
                if image_data is not None:
                    return {'file': discord.File(BytesIO(image_data), filename='pari_kamazon.png')}
                return {'embed': embed}
            try:
                await interaction.followup.send(**payload())
            except discord.HTTPException:
                logging.exception('[pari] Échec envoi image dans le salon de commande')
                await interaction.followup.send(embed=embed)
            if channel:
                try:
                    await channel.send(**payload())
                except discord.HTTPException:
                    logging.exception('[pari] Échec envoi image dans le salon dédié')
                    await channel.send(embed=embed)
                await channel.send(f'Bonne chance {joueur.mention} 🍀')
            print('[pari] Publication terminée', flush=True)
            return
        await interaction.response.send_message(embed=embed)
        if channel:
            await channel.send(embed=embed)
            await channel.send(f'Bonne chance {joueur.mention} 🍀')

    @pari.error
    async def pari_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        logging.error('[pari] Erreur commande', exc_info=(type(error), error, error.__traceback__))
        try:
            if interaction.response.is_done():
                await interaction.followup.send('❌ Erreur lors du traitement du pari. Consulte les logs Render.', ephemeral=True)
            else:
                await interaction.response.send_message('❌ Erreur lors du traitement du pari. Consulte les logs Render.', ephemeral=True)
        except discord.HTTPException:
            logging.exception('[pari] Impossible de transmettre le message d’erreur')


async def setup(bot):
    await bot.add_cog(PariCog(bot))
    print('[pari] Cog chargé', flush=True)