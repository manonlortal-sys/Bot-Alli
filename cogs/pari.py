import asyncio
import logging
from io import BytesIO

import discord
from discord.ext import commands
from discord import app_commands

from PIL import Image, ImageDraw, ImageFont, ImageOps
from pilmoji import Pilmoji


# ==================================================
# CONFIGURATION EXISTANTE
# ==================================================

SERVEUR_1_ID = 1480943110929518605
SERVEUR_2_ID = 1029095704129454211

PARIS_CHANNEL_ID_SERVEUR_1 = 1480960334729842788
PARIS_CHANNEL_ID_SERVEUR_2 = 1510044180796407979

ADMIN_ROLE_NAME = "ADMIN"
BDMIN_ROLE_ID = 1498777912718135457
DEV_PS_ROLE_ID = 1542570443054260405
BOOKMAKER_ROLE_ID = 1556348734260904016

logger = logging.getLogger(__name__)


# ==================================================
# FORMAT DES KAMAS
# ==================================================

def format_kamas(amount):
    if amount >= 1_000_000_000:
        return f"{round(amount / 1_000_000_000, 2)}B"
    if amount >= 1_000_000:
        return f"{round(amount / 1_000_000, 2)}M"
    if amount >= 1_000:
        return f"{round(amount / 1_000, 2)}K"
    return str(round(amount, 2))


def parse_mise(mise_str):
    s = mise_str.replace(" ", "").lower()

    if s.endswith("m"):
        return float(s[:-1]) * 1_000_000

    if s.endswith("k"):
        return float(s[:-1]) * 1_000

    return float(s)


# ==================================================
# OUTILS GRAPHIQUES
# ==================================================

def get_font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"

    paths = [
        name,
        f"/usr/share/fonts/truetype/dejavu/{name}",
        f"/usr/share/fonts/dejavu/{name}"
    ]

    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue

    return ImageFont.load_default(size=size)


def centered_text(draw, text, x, y, font, color):
    draw.text(
        (x, y),
        str(text),
        font=font,
        fill=color,
        anchor="mm"
    )


def fit_font(draw, text, max_width, size, bold=True):
    while size > 12:
        font = get_font(size, bold)

        if draw.textlength(str(text), font=font) <= max_width:
            return font

        size -= 2

    return get_font(12, bold)


def paste_circle(image, data, x, y, size):
    if not data:
        return False

    try:
        avatar = Image.open(BytesIO(data)).convert("RGBA")

        avatar = ImageOps.fit(
            avatar,
            (size, size),
            method=Image.Resampling.LANCZOS
        )

        mask = Image.new("L", (size, size), 0)
        mask_draw = ImageDraw.Draw(mask)

        mask_draw.ellipse(
            (0, 0, size - 1, size - 1),
            fill=255
        )

        image.paste(avatar, (x, y), mask)
        return True

    except Exception:
        return False


# ==================================================
# GENERATION DE LA CARTE KAMAZON
# ==================================================

def generate_kamazon_card(
    joueur_name,
    mise,
    cote_winamax,
    cote_kamazon,
    gain,
    avatar_data,
    logo_data
):

    width = 1080
    height = 855

    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)

    # Couleurs
    white = "#FFFFFF"
    orange = "#FFAA00"
    light_blue = "#A5C9ED"
    muted_blue = "#8EB4DC"
    border_blue = "#286099"

    # Fond dégradé bleu nuit
    top = (16, 45, 85)
    bottom = (7, 19, 33)

    for y in range(height):
        ratio = y / (height - 1)

        color = tuple(
            int(top[i] * (1 - ratio) + bottom[i] * ratio)
            for i in range(3)
        )

        draw.line(
            (0, y, width, y),
            fill=color
        )

    # Cadre extérieur
    draw.rounded_rectangle(
        (21, 21, 1059, 834),
        radius=25,
        outline="#1688EF",
        width=2
    )

    # Décorations graphiques
    draw.line(
        (0, 150, 150, 0),
        fill="#174A80",
        width=5
    )

    draw.line(
        (0, 204, 204, 0),
        fill="#174A80",
        width=5
    )

    draw.line(
        (0, 105, 105, 0),
        fill=orange,
        width=8
    )

    draw.line(
        (930, 855, 1080, 705),
        fill="#174A80",
        width=5
    )

    draw.line(
        (876, 855, 1080, 651),
        fill="#174A80",
        width=5
    )

    draw.line(
        (975, 855, 1080, 750),
        fill=orange,
        width=8
    )

    # Logo du serveur
    logo_ok = paste_circle(
        image,
        logo_data,
        486,
        35,
        108
    )

    if not logo_ok:
        centered_text(
            draw,
            "KAMAZON",
            540,
            90,
            get_font(64, True),
            orange
        )

    # Titre
    centered_text(
        draw,
        "P A R I S   S P O R T I F S",
        540,
        180,
        get_font(28, True),
        light_blue
    )

    draw.line(
        (75, 220, 1005, 220),
        fill=border_blue,
        width=2
    )

    # Avatar du joueur
    draw.ellipse(
        (92, 250, 232, 390),
        fill="#1688EF"
    )

    avatar_ok = paste_circle(
        image,
        avatar_data,
        98,
        256,
        128
    )

    if not avatar_ok:
        draw.ellipse(
            (98, 256, 226, 384),
            fill="#5865F2"
        )

        centered_text(
            draw,
            joueur_name[:1].upper(),
            162,
            320,
            get_font(58, True),
            white
        )

    # Libellé joueur
    draw.text(
        (267, 270),
        "J O U E U R",
        font=get_font(25),
        fill=muted_blue
    )

    # Pseudo avec gestion des emojis
    name_font = fit_font(
        draw,
        joueur_name,
        700,
        52
    )

    try:
        with Pilmoji(image) as pilmoji:

            while (
                pilmoji.getsize(
                    joueur_name,
                    font=name_font
                )[0] > 700
                and name_font.size > 12
            ):
                name_font = get_font(
                    name_font.size - 2,
                    True
                )

            pilmoji.text(
                (267, 310),
                joueur_name,
                font=name_font,
                fill=white
            )

    except Exception:
        draw.text(
            (267, 310),
            joueur_name,
            font=name_font,
            fill=white
        )

    # Trois encarts
    items = [
        ("MISE", mise),
        ("WINAMAX", cote_winamax),
        ("KAMAZON", cote_kamazon)
    ]

    box_width = 306
    box_height = 159
    box_y = 435

    for index, (label, value) in enumerate(items):

        x = 51 + index * 336

        draw.rounded_rectangle(
            (
                x,
                box_y,
                x + box_width,
                box_y + box_height
            ),
            radius=18,
            fill="#102D4C",
            outline=border_blue,
            width=2
        )

        centered_text(
            draw,
            label,
            x + box_width // 2,
            box_y + 47,
            get_font(29, True),
            light_blue
        )

        value_font = fit_font(
            draw,
            value,
            box_width - 30,
            60
        )

        centered_text(
            draw,
            value,
            x + box_width // 2,
            box_y + 112,
            value_font,
            white
        )

    # Gain potentiel
    draw.line(
        (135, 642, 300, 642),
        fill="#A87929",
        width=2
    )

    draw.line(
        (780, 642, 945, 642),
        fill="#A87929",
        width=2
    )

    centered_text(
        draw,
        "G A I N   P O T E N T I E L",
        540,
        642,
        get_font(28, True),
        orange
    )

    gain_font = fit_font(
        draw,
        gain,
        900,
        110
    )

    centered_text(
        draw,
        gain,
        540,
        750,
        gain_font,
        orange
    )

    # Export en mémoire
    buffer = BytesIO()

    image.save(
        buffer,
        format="PNG",
        optimize=True
    )

    return buffer.getvalue()


# ==================================================
# RECUPERATION DES IMAGES DISCORD
# ==================================================

async def read_asset(asset):
    if asset is None:
        return None

    try:
        return await asyncio.wait_for(
            asset.with_format("png").with_size(256).read(),
            timeout=5
        )

    except Exception:
        return None


# ==================================================
# COG PARIS SPORTIFS
# ==================================================

class PariCog(commands.Cog):

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="pari",
        description="Créer un pari sportif"
    )
    async def pari(
        self,
        interaction: discord.Interaction,
        joueur: discord.Member,
        mise: str,
        cote_winamax: float
    ):

        roles_names = [
            r.name for r in interaction.user.roles
        ]

        roles_ids = [
            r.id for r in interaction.user.roles
        ]

        # Permissions existantes
        is_admin = ADMIN_ROLE_NAME in roles_names

        is_bdmin = (
            interaction.guild.id == SERVEUR_1_ID
            and BDMIN_ROLE_ID in roles_ids
        )

        is_dev_ps = (
            interaction.guild.id == SERVEUR_2_ID
            and DEV_PS_ROLE_ID in roles_ids
        )

        is_bookmaker = (
            interaction.guild.id == SERVEUR_2_ID
            and BOOKMAKER_ROLE_ID in roles_ids
        )

        if not (
            is_admin
            or is_bdmin
            or is_dev_ps
            or is_bookmaker
        ):
            return await interaction.response.send_message(
                "❌ Tu n’es pas autorisé.",
                ephemeral=True
            )

        try:
            mise_val = parse_mise(mise)

        except Exception:
            return await interaction.response.send_message(
                "❌ Mise invalide.",
                ephemeral=True
            )

        # Calculs existants
        cote_kamazone = round(
            cote_winamax * 0.8,
            2
        )

        gain = round(
            mise_val * cote_kamazone,
            2
        )

        if interaction.guild.id == SERVEUR_2_ID:
            nom_cote = "Kamas Island"
        else:
            nom_cote = "Kamazon"

        # Embed classique conservé
        embed = discord.Embed(
            title="🎰 Pari Sportif",
            color=0xFFD700
        )

        embed.add_field(
            name="\u200b",
            value=f"""```
🎮 Joueur        │ {joueur.display_name}
💰 Mise          │ {format_kamas(mise_val)}
🎲 Winamax       │ {cote_winamax}
⚡ {nom_cote:<13} │ {cote_kamazone}
🏆 Gain          │ {format_kamas(gain)}
```""",
            inline=False
        )

        # Salon de destination
        if interaction.guild.id == SERVEUR_1_ID:

            channel = self.bot.get_channel(
                PARIS_CHANNEL_ID_SERVEUR_1
            )

        elif interaction.guild.id == SERVEUR_2_ID:

            channel = self.bot.get_channel(
                PARIS_CHANNEL_ID_SERVEUR_2
            )

        else:
            channel = None

        # ==========================================
        # NOUVEL AFFICHAGE : KAMAZON UNIQUEMENT
        # ==========================================

        if interaction.guild.id == SERVEUR_1_ID:

            await interaction.response.defer(
                thinking=True
            )

            image_data = None

            try:
                avatar_data, logo_data = await asyncio.gather(
                    read_asset(joueur.display_avatar),
                    read_asset(interaction.guild.icon)
                )

                image_data = await asyncio.to_thread(
                    generate_kamazon_card,
                    joueur.display_name,
                    format_kamas(mise_val),
                    str(cote_winamax),
                    str(cote_kamazone),
                    format_kamas(gain),
                    avatar_data,
                    logo_data
                )

            except Exception:
                logger.exception(
                    "Erreur génération carte Kamazon"
                )

            if image_data is not None:

                # Publication dans le salon de commande
                await interaction.followup.send(
                    file=discord.File(
                        BytesIO(image_data),
                        filename="pari_kamazon.png"
                    )
                )

                # Publication dans le salon dédié
                if channel:

                    await channel.send(
                        file=discord.File(
                            BytesIO(image_data),
                            filename="pari_kamazon.png"
                        )
                    )

                    await channel.send(
                        f"Bonne chance {joueur.mention} 🍀"
                    )

            else:

                # Secours : ancien affichage
                await interaction.followup.send(
                    embed=embed
                )

                if channel:

                    await channel.send(embed=embed)

                    await channel.send(
                        f"Bonne chance {joueur.mention} 🍀"
                    )

            return

        # ==========================================
        # AFFICHAGE EXISTANT : AUTRES SERVEURS
        # ==========================================

        await interaction.response.send_message(
            embed=embed
        )

        if channel:

            await channel.send(embed=embed)

            await channel.send(
                f"Bonne chance {joueur.mention} 🍀"
            )


async def setup(bot):
    await bot.add_cog(PariCog(bot))
