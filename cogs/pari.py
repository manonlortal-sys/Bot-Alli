import asyncio
import logging
import re
from pathlib import Path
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


KAMAZON_BACKGROUND = Path(__file__).resolve().parent.parent / 'assets' / 'kamazon.png'


def format_montant(amount, unite):
    if unite == 'PERLES':
        return format(round(amount, 2), '.2f').rstrip('0').rstrip('.') + ' Perles'
    if unite == 'EUR':
        return format(round(amount, 2), '.2f').rstrip('0').rstrip('.') + ' €'
    if amount >= 1_000_000_000:
        return f'{round(amount / 1_000_000_000, 2)} B'
    if amount >= 1_000_000:
        return f'{round(amount / 1_000_000, 2)} M'
    return format(round(amount / 1_000, 2), '.2f').rstrip('0').rstrip('.') + ' KK'


def parse_mise(mise_str, unite):
    amount = float(mise_str.replace(' ', '').replace(',', '.'))
    return amount * {'EUR': 1, 'PERLES': 1, 'M': 1_000_000, 'KK': 1_000}[unite]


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


def draw_player_name(image, draw, name, x, y, max_width=700, font_size=60):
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
    font = get_font(font_size, True)
    while width(font) > max_width and font.size > 12:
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
    with Image.open(KAMAZON_BACKGROUND) as source:
        image = source.convert('RGB')
    draw = ImageDraw.Draw(image)
    if not paste_circle(image, avatar_data, 276, 201, 180):
        draw.ellipse((276, 201, 455, 380), fill='#14283D')
        draw.text((366, 291), joueur_name[:1].upper(), font=get_font(76, True), fill='white', anchor='mm')
    draw_player_name(image, draw, joueur_name, 505, 283)
    for x, value in ((342, mise), (768, cote_winamax), (1195, cote_kamazon)):
        font = fit_font(draw, value, 340, 76)
        draw.text((x, 537), value, font=font, fill='white', anchor='mm', stroke_width=1, stroke_fill='#07131F')
    font = fit_font(draw, gain, 620, 132)
    # Dégradé doré et contour lumineux, sans modifier le fond.
    mask = Image.new('L', image.size)
    ImageDraw.Draw(mask).text((768, 798), gain, font=font, fill=255, anchor='mm')
    draw.text((768, 802), gain, font=font, fill='#6B2900', anchor='mm', stroke_width=4, stroke_fill='#6B2900')
    draw.text((768, 798), gain, font=font, fill='#FFCC55', anchor='mm', stroke_width=2, stroke_fill='#FFF0A0')
    gradient = Image.new('RGB', image.size)
    pen = ImageDraw.Draw(gradient)
    for y in range(720, 880):
        t = (y-720)/159
        color = tuple(round(a*(1-t)+b*t) for a,b in zip((255,249,190),(255,145,12)))
        pen.line((0,y,image.width,y), fill=color)
    image.paste(gradient, (0,0), mask)
    buffer = BytesIO()
    image.save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()


def generate_island_card(joueur_name, mise, cote_winamax, cote_kamazon, gain, avatar_data, pearl_data=None):
    with Image.open(KAMAZON_BACKGROUND.with_name('kamas_island.png')) as source:
        image = source.convert('RGB')
    draw = ImageDraw.Draw(image)
    if not paste_circle(image, avatar_data, 84, 499, 137):
        draw.ellipse((84, 499, 220, 635), fill='#14282B')
        draw.text((152, 567), joueur_name[:1].upper(), font=get_font(64, True), fill='white', anchor='mm')
    draw_player_name(image, draw, joueur_name, 260, 585, max_width=850, font_size=48)
    pearl = None
    if pearl_data:
        try:
            pearl = Image.open(BytesIO(pearl_data)).convert('RGBA')
        except Exception:
            logging.exception('[pari] Emoji perle illisible')
    def pearl_amount(value, width, size):
        if pearl is None or not value.endswith(' Perles'):
            return value, fit_font(draw, value, width, size), None
        value = value.removesuffix(' Perles')
        font = fit_font(draw, value, width - size - 12, size)
        icon = ImageOps.contain(pearl, (font.size, font.size), Image.Resampling.LANCZOS)
        return value, font, icon
    for x, value in ((227, mise), (622, cote_winamax), (1020, cote_kamazon)):
        value, font, icon = pearl_amount(value, 320, 70)
        text_x = x - (icon.width + 12)/2 if icon else x
        draw.text((text_x, 778), value, font=font, fill='white', anchor='mm', stroke_width=1, stroke_fill='#071719')
        if icon:
            image.paste(icon, (round(text_x + draw.textlength(value, font=font)/2 + 12), 778-icon.height//2), icon)
    gain, font, gain_icon = pearl_amount(gain, 510, 120)
    gain_x = 622 - (gain_icon.width + 12)/2 if gain_icon else 622
    mask = Image.new('L', image.size)
    ImageDraw.Draw(mask).text((gain_x, 1035), gain, font=font, fill=255, anchor='mm')
    draw.text((gain_x, 1039), gain, font=font, fill='#6B2900', anchor='mm', stroke_width=4, stroke_fill='#6B2900')
    draw.text((gain_x, 1035), gain, font=font, fill='#FFCC55', anchor='mm', stroke_width=2, stroke_fill='#FFF0A0')
    gradient = Image.new('RGB', image.size)
    pen = ImageDraw.Draw(gradient)
    for y in range(960, 1110):
        t = (y-960)/149
        color = tuple(round(a*(1-t)+b*t) for a,b in zip((255,249,190),(255,145,12)))
        pen.line((0,y,image.width,y), fill=color)
    image.paste(gradient, (0,0), mask)
    if gain_icon:
        image.paste(gain_icon, (round(gain_x + draw.textlength(gain, font=font)/2 + 12), 1035-gain_icon.height//2), gain_icon)
    buffer = BytesIO()
    image.save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()


async def read_asset(asset):
    if asset is None:
        return None
    try:
        return await asyncio.wait_for(asset.with_format('png').with_size(256).read(),timeout=5)
    except Exception:
        return None


def peut_gerer_paris(member, guild_id):
    roles_names = [r.name for r in getattr(member, 'roles', [])]
    roles_ids = [r.id for r in getattr(member, 'roles', [])]
    return (ADMIN_ROLE_NAME in roles_names
            or (guild_id == SERVEUR_1_ID and BDMIN_ROLE_ID in roles_ids)
            or (guild_id == SERVEUR_2_ID and (DEV_PS_ROLE_ID in roles_ids or BOOKMAKER_ROLE_ID in roles_ids)))


PARIS_CHANNEL_IDS = {SERVEUR_1_ID: PARIS_CHANNEL_ID_SERVEUR_1, SERVEUR_2_ID: PARIS_CHANNEL_ID_SERVEUR_2}

# Messages déjà traités depuis le démarrage : évite deux annonces si deux admins cliquent en même temps.
_paris_clotures = set()


def _montant_id(gain):
    return format(gain, '.2f').rstrip('0').rstrip('.')


def vue_cloturee(gagne, admin_name):
    """Bouton public grisé une fois le pari clôturé."""
    vue = discord.ui.View(timeout=None)
    vue.add_item(discord.ui.Button(
        label=f"{'Gagné' if gagne else 'Perdu'} · validé par {admin_name}"[:80],
        emoji='✅' if gagne else '❌',
        style=discord.ButtonStyle.success if gagne else discord.ButtonStyle.danger,
        disabled=True))
    return vue


async def cloturer_pari(interaction, message_public, gagne, uid, gain, unite):
    """Clôture commune : bouton public grisé, sauvegarde pour le classement, message de victoire.
    Renvoie False si le pari était déjà clôturé ou si le message n'a pas pu être modifié."""
    if message_public.id in _paris_clotures:
        return False
    # Après un redémarrage : un pari dont tous les boutons sont grisés est déjà clôturé.
    boutons = [c for ligne in message_public.components for c in getattr(ligne, 'children', [])]
    if boutons and all(getattr(c, 'disabled', False) for c in boutons):
        return False
    _paris_clotures.add(message_public.id)
    try:
        await message_public.edit(view=vue_cloturee(gagne, interaction.user.display_name))
    except discord.HTTPException:
        _paris_clotures.discard(message_public.id)
        logging.exception('[pari] Impossible de clôturer le pari')
        return False
    classement = interaction.client.get_cog('LeaderboardCog')
    if classement:
        try:
            await classement.stockage.cloturer_pari(interaction.guild_id, message_public.id, gagne, interaction.user.id)
        except Exception:
            logging.exception('[pari] Échec enregistrement du résultat pour le classement')
    if gagne:
        channel = interaction.client.get_channel(PARIS_CHANNEL_IDS.get(interaction.guild_id, 0)) or message_public.channel
        try:
            await channel.send(
                f'🏆 Pari gagné ! Félicitations <@{uid}> 🎉\n'
                f'Tu remportes **{format_montant(gain, unite)}** 💰',
                allowed_mentions=discord.AllowedMentions(users=True))
        except discord.HTTPException:
            logging.exception('[pari] Échec envoi message de victoire')
    return True


class PariAttenteButton(discord.ui.DynamicItem[discord.ui.Button], template=r'pari:a:(?P<uid>\d+):(?P<gain>[0-9.]+):(?P<unite>[A-Z]+)'):
    """Bouton public « En attente » : seul un admin peut ouvrir les choix Gagné / Perdu (en éphémère).
    Toutes les infos sont dans le custom_id : il fonctionne après un redémarrage."""

    def __init__(self, uid, gain, unite):
        self.uid, self.gain, self.unite = uid, gain, unite
        super().__init__(discord.ui.Button(
            label='En attente', emoji='⏳', style=discord.ButtonStyle.secondary,
            custom_id=f'pari:a:{uid}:{_montant_id(gain)}:{unite}'))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match['uid']), float(match['gain']), match['unite'])

    async def callback(self, interaction: discord.Interaction):
        if not peut_gerer_paris(interaction.user, interaction.guild_id):
            return await interaction.response.send_message('🔒 Réservé aux admins.', ephemeral=True)
        if interaction.message.id in _paris_clotures:
            return await interaction.response.send_message('Ce pari a déjà été clôturé.', ephemeral=True)
        vue = discord.ui.View(timeout=None)
        for res in ('w', 'l'):
            vue.add_item(PariChoixButton(res, interaction.message.id, self.uid, self.gain, self.unite))
        await interaction.response.send_message(
            f'Résultat du pari de <@{self.uid}> :', view=vue, ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none())


class PariChoixButton(discord.ui.DynamicItem[discord.ui.Button], template=r'pari:c:(?P<res>[wl]):(?P<mid>\d+):(?P<uid>\d+):(?P<gain>[0-9.]+):(?P<unite>[A-Z]+)'):
    """Gagné / Perdu dans le message éphémère de l'admin. L'id du message public est dans le custom_id."""

    def __init__(self, res, mid, uid, gain, unite):
        self.res, self.mid, self.uid, self.gain, self.unite = res, mid, uid, gain, unite
        gagne = res == 'w'
        super().__init__(discord.ui.Button(
            label='Gagné' if gagne else 'Perdu',
            emoji='✅' if gagne else '❌',
            style=discord.ButtonStyle.success if gagne else discord.ButtonStyle.danger,
            custom_id=f'pari:c:{res}:{mid}:{uid}:{_montant_id(gain)}:{unite}'))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['res'], int(match['mid']), int(match['uid']), float(match['gain']), match['unite'])

    async def callback(self, interaction: discord.Interaction):
        if not peut_gerer_paris(interaction.user, interaction.guild_id):
            return await interaction.response.send_message('🔒 Réservé aux admins.', ephemeral=True)
        await interaction.response.defer()
        try:
            message_public = await interaction.channel.fetch_message(self.mid)
        except discord.HTTPException:
            return await interaction.edit_original_response(content='❌ Message du pari introuvable.', view=None)
        gagne = self.res == 'w'
        if not await cloturer_pari(interaction, message_public, gagne, self.uid, self.gain, self.unite):
            return await interaction.edit_original_response(content='Ce pari a déjà été clôturé.', view=None)
        await interaction.edit_original_response(
            content=f"{'✅ Pari gagné' if gagne else '❌ Pari perdu'}, c'est enregistré.", view=None)


class PariResultButton(discord.ui.DynamicItem[discord.ui.Button], template=r'pari:(?P<res>[wl]):(?P<uid>\d+):(?P<gain>[0-9.]+):(?P<unite>[A-Z]+)'):
    """Anciens boutons publics Gagné / Perdu : gardés pour clôturer les paris déjà publiés."""

    def __init__(self, res, uid, gain, unite):
        self.res, self.uid, self.gain, self.unite = res, uid, gain, unite
        gagne = res == 'w'
        super().__init__(discord.ui.Button(
            label='Gagné' if gagne else 'Perdu',
            emoji='✅' if gagne else '❌',
            style=discord.ButtonStyle.success if gagne else discord.ButtonStyle.danger,
            custom_id=f'pari:{res}:{uid}:{_montant_id(gain)}:{unite}'))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['res'], int(match['uid']), float(match['gain']), match['unite'])

    async def callback(self, interaction: discord.Interaction):
        if not peut_gerer_paris(interaction.user, interaction.guild_id):
            return await interaction.response.send_message('🔒 Réservé aux admins.', ephemeral=True)
        await interaction.response.defer()
        if not await cloturer_pari(interaction, interaction.message, self.res == 'w', self.uid, self.gain, self.unite):
            await interaction.followup.send('Ce pari a déjà été clôturé.', ephemeral=True)


def vue_attente(joueur_id, gain, unite):
    view = discord.ui.View(timeout=None)
    view.add_item(PariAttenteButton(joueur_id, round(gain, 2), unite))
    return view


class PariCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name='pari', description='Créer un pari sportif')
    async def pari(self, interaction: discord.Interaction, joueur: discord.Member, mise: str, unite: str, cote_winamax: str):
        print('[pari] Commande reçue', flush=True)
        guild_id = interaction.guild.id
        if not peut_gerer_paris(interaction.user, guild_id):
            return await interaction.response.send_message('❌ Tu n’es pas autorisé.', ephemeral=True)
        unite = {'€': 'EUR', 'PERLES': 'PERLES'}.get(unite.strip().upper(), unite.strip().upper())
        allowed = {'EUR', 'M', 'KK'} | ({'PERLES'} if guild_id == SERVEUR_2_ID else set())
        if unite not in allowed:
            return await interaction.response.send_message('❌ Unité invalide pour ce serveur.', ephemeral=True)
        try:
            mise_val = parse_mise(mise, unite)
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
💰 Mise          │ {format_montant(mise_val, unite)}
🎲 Winamax       │ {cote_winamax}
⚡ {nom_cote:<13} │ {cote_kamazone}
🏆 Gain          │ {format_montant(gain, unite)}
```''', inline=False)
        channel_id = PARIS_CHANNEL_IDS.get(guild_id)
        channel = self.bot.get_channel(channel_id) if channel_id else None
        # Bouton « En attente » (Gagné / Perdu pour les admins) : sous l'image du salon des paris,
        # ou sous la réponse si ce salon est introuvable.
        boutons = lambda: vue_attente(joueur.id, gain, unite)
        if guild_id in (SERVEUR_1_ID, SERVEUR_2_ID):
            generator = generate_kamazon_card if guild_id == SERVEUR_1_ID else generate_island_card
            filename = 'pari_kamazon.png' if guild_id == SERVEUR_1_ID else 'pari_kamas_island.png'
            await interaction.response.defer(thinking=True)
            print(f'[pari] Génération {nom_cote}', flush=True)
            image_data = None
            try:
                avatar_data = await read_asset(joueur.display_avatar)
                extra = ()
                if guild_id == SERVEUR_2_ID:
                    pearl_data = None
                    if unite == 'PERLES':
                        pearl_emoji = discord.utils.get(interaction.guild.emojis, name='perle')
                        if pearl_emoji:
                            try:
                                pearl_data = await asyncio.wait_for(pearl_emoji.read(), timeout=5)
                            except Exception:
                                logging.exception('[pari] Emoji perle indisponible')
                    extra = (pearl_data,)
                image_data = await asyncio.wait_for(asyncio.to_thread(generator, joueur.display_name, format_montant(mise_val, unite), str(cote_winamax), str(cote_kamazone), format_montant(gain, unite), avatar_data, *extra), timeout=15)
            except Exception:
                logging.exception('[pari] Échec graphique : retour à l’embed')
            def payload():
                if image_data is not None:
                    return {'file': discord.File(BytesIO(image_data), filename=filename)}
                return {'embed': embed}
            reponse_extra = {} if channel else {'view': boutons()}
            try:
                message_pari = await interaction.followup.send(**payload(), **reponse_extra)
            except discord.HTTPException:
                logging.exception('[pari] Échec envoi image dans le salon de commande')
                message_pari = await interaction.followup.send(embed=embed, **reponse_extra)
            if channel:
                try:
                    message_pari = await channel.send(**payload(), view=boutons())
                except discord.HTTPException:
                    logging.exception('[pari] Échec envoi image dans le salon dédié')
                    message_pari = await channel.send(embed=embed, view=boutons())
            # Le pari est lié au message qui porte le bouton « En attente ».
            classement = self.bot.get_cog('LeaderboardCog')
            if classement and message_pari:
                try:
                    await classement.stockage.enregistrer_pari(
                        guild_id, message_pari.id, joueur, mise_val, unite, cote_kamazone, gain, message_pari.channel.id)
                except Exception:
                    logging.exception('[pari] Échec enregistrement du pari pour le classement')
            if channel:
                await channel.send(f'Bonne chance {joueur.mention} 🍀')
            print('[pari] Publication terminée', flush=True)
            return
        if not channel:
            return await interaction.response.send_message(embed=embed, view=boutons())
        await interaction.response.send_message(embed=embed)
        await channel.send(embed=embed, view=boutons())
        await channel.send(f'Bonne chance {joueur.mention} 🍀')

    @pari.autocomplete('unite')
    async def unite_autocomplete(self, interaction: discord.Interaction, current: str):
        choices = [('€', 'EUR'), ('M', 'M'), ('KK', 'KK')]
        if interaction.guild_id == SERVEUR_2_ID:
            choices.append(('Perles', 'PERLES'))
        return [app_commands.Choice(name=name, value=value) for name, value in choices
                if current.casefold() in name.casefold() or current.casefold() in value.casefold()]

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
    # Rend les boutons actifs même après un redémarrage du bot (Render).
    bot.add_dynamic_items(PariAttenteButton, PariChoixButton, PariResultButton)
    await bot.add_cog(PariCog(bot))
    print('[pari] Cog chargé', flush=True)
