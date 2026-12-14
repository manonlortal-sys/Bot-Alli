from __future__ import annotations

import time
import discord
from discord.ext import commands
from discord import app_commands

# =============================
# CONFIG PAR SERVEUR
# =============================
GUILDS_CONFIG = {

    # =============================
    # SERVEUR 1
    # =============================
    1139550147190214727: {
        "ALERT_CHANNEL_ID": 1488527268287610964,
        "PANEL_CHANNEL_ID": None,

        "BUTTONS": [
    ("Wanted 1", discord.PartialEmoji(name="wanted", id=1555659816435716187), discord.ButtonStyle.primary, "ROLE_WANTED_1"),
    ("Wanted 2", discord.PartialEmoji(name="wanted", id=1555659816435716187), discord.ButtonStyle.primary, "ROLE_WANTED_2"),
    ("Rhumerie", discord.PartialEmoji(name="rhumerie", id=1565409655033831464), discord.ButtonStyle.primary, "ROLE_RHUMERIE"),
    ("Lost Memory", discord.PartialEmoji(name="lost2", id=1571677107128500240), discord.ButtonStyle.primary, "ROLE_LOST_MEMORY"),
    ("Insolence", discord.PartialEmoji(name="inso", id=1582068356188737627), discord.ButtonStyle.primary, "ROLE_INSOLENCE"),
    ("S13 2", discord.PartialEmoji(name="s132", id=1571675524609081354), discord.ButtonStyle.primary, "ROLE_SECTION_13_2"),
    ("S13", discord.PartialEmoji(name="s13", id=1571675441260011683), discord.ButtonStyle.primary, "ROLE_SECTION_13"),
    ("Rush", "🚨", discord.ButtonStyle.danger, "RUSH"),
    ("Test", "⚠️", discord.ButtonStyle.secondary, "ROLE_TEST"),
],

        "ROLES": {
            "ROLE_WANTED_1": 1419320456263237663,
            "ROLE_WANTED_2": 1421860260377006295,
            "ROLE_TEST": 1421867268421320844,
            "ROLE_RHUMERIE": 1421927858967810110,
            "ROLE_LOST_MEMORY": 1519049947809321092,
            "ROLE_SECTION_13_2": 1437841408856948776,
            "ROLE_SECTION_13": 1519049377325387878,
            "ROLE_INSOLENCE": 1421859079755927682,
        }
    },

    # =============================
    # SERVEUR 2
    # =============================
    1280234399610179634: {
        "ALERT_CHANNEL_ID": 1327548733398843413,
        "PANEL_CHANNEL_ID": 1358772372831994040,

        "BUTTONS": [
            ("GUILDE 1", "1️⃣", discord.ButtonStyle.primary, "ROLE_WANTED_1"),
            ("GUILDE 2", "2️⃣", discord.ButtonStyle.success, "ROLE_WANTED_2"),
            ("Rush", "🚨", discord.ButtonStyle.danger, "RUSH"),
            ("Test", "⚠️", discord.ButtonStyle.secondary, "ROLE_TEST"),
        ],

        "ROLES": {
            "ROLE_WANTED_1": 1326671483455537172,
            "ROLE_WANTED_2": 1564035779024396460,
            "ROLE_TEST": 1358771105980088390,
        }
    }
}

COOLDOWN = 30

last_ping = {}
alerts_data = {}


def get_config(guild_id):
    return GUILDS_CONFIG.get(guild_id)


def check_cd(key):
    now = time.time()

    if key in last_ping and now - last_ping[key] < COOLDOWN:
        return False

    last_ping[key] = now
    return True


# =============================
# MODAL GUILDE ATTAQUANTE
# =============================
class AttackerModal(discord.ui.Modal, title="Guilde attaquante"):

    guild_name = discord.ui.TextInput(
        label="Nom de la guilde",
        placeholder="Ex : Wanted",
        required=True,
        max_length=100
    )

    def __init__(self, bot, alert_id):
        super().__init__()
        self.bot = bot
        self.alert_id = alert_id

    async def on_submit(self, interaction: discord.Interaction):
        data = alerts_data.get(self.alert_id)

        if not data:
            return await interaction.response.send_message(
                "Cette alerte n'existe plus.",
                ephemeral=True
            )

        data["attacker_guild"] = self.guild_name.value.strip()

        cog = self.bot.get_cog("AlertsCog")

        if cog:
            await cog.update_msg(self.alert_id)

        await interaction.response.send_message(
            f"Guilde attaquante enregistrée : **{self.guild_name.value.strip()}**",
            ephemeral=True
        )


# =============================
# ALERT VIEW
# =============================
class AlertView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    # =============================
    # BOUTON ATTAQUANT
    # =============================
    @discord.ui.button(
        label="Attaquant",
        style=discord.ButtonStyle.primary,
        custom_id="alert_attacker"
    )
    async def attacker_button(self, interaction: discord.Interaction, _):
        alert_id = interaction.message.id

        if alert_id not in alerts_data:
            return await interaction.response.send_message(
                "Cette alerte n'existe plus.",
                ephemeral=True
            )

        await interaction.response.send_modal(
            AttackerModal(
                self.bot,
                alert_id
            )
        )

    # =============================
    # BOUTON SOLO
    # =============================
    @discord.ui.button(
        label="Solo",
        style=discord.ButtonStyle.danger,
        custom_id="alert_solo"
    )
    async def solo_button(self, interaction: discord.Interaction, _):
        config = get_config(interaction.guild.id)

        alert_id = interaction.message.id
        alerts_data.pop(alert_id, None)

        try:
            await interaction.message.delete()
        except:
            pass

        if config:
            channel = interaction.guild.get_channel(
                config["ALERT_CHANNEL_ID"]
            )

            if channel:
                await channel.send(
                    f"⚠️ Alerte supprimée par **{interaction.user.display_name}** : "
                    f"il n’y a qu’un seul attaquant."
                )

        await interaction.response.defer()


# =============================
# COG
# =============================
class AlertsCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.view = AlertView(bot)
        bot.add_view(self.view)

    # =============================
    # CONSTRUCTION EMBED
    # =============================
    def build_embed(self, data):
        color = discord.Color.blurple()

        if data["result"] == "win":
            color = discord.Color.green()

        elif data["result"] == "lose":
            color = discord.Color.red()

        state = "⏳ En cours"

        if data["result"] == "win":
            state = "🏆 Victoire"

        elif data["result"] == "lose":
            state = "❌ Défaite"

        embed = discord.Embed(
            title="⚠️ Percepteur attaqué",
            description="🗡️ Un percepteur est en cours d’attaque !",
            color=color
        )

        embed.add_field(
            name="🔔 Déclenché par",
            value=f"<@{data['author']}>",
            inline=False
        )

        if data.get("attacker_guild"):
            embed.add_field(
                name="⚔️ Guilde attaquante",
                value=data["attacker_guild"],
                inline=False
            )

        embed.add_field(
            name="📊 État de l’attaque",
            value=state,
            inline=False
        )

        embed.set_footer(
            text="🏆 victoire • ❌ défaite"
        )

        return embed

    # =============================
    # UPDATE EMBED
    # =============================
    async def update_msg(self, message_id):
        data = alerts_data.get(message_id)

        if not data:
            return

        channel = self.bot.get_channel(
            data["channel_id"]
        )

        msg = await channel.fetch_message(
            message_id
        )

        await msg.edit(
            embed=self.build_embed(data),
            view=self.view
        )

    # =============================
    # API RÉACTIONS
    # =============================
    async def mark_defense_won(self, alert_id):
        if alert_id in alerts_data:
            alerts_data[alert_id]["result"] = "win"
            await self.update_msg(alert_id)

    async def mark_defense_lost(self, alert_id):
        if alert_id in alerts_data:
            alerts_data[alert_id]["result"] = "lose"
            await self.update_msg(alert_id)

    # =============================
    # ALERTE CLASSIQUE
    # =============================
    async def send_alert(self, interaction, role_id):
        config = get_config(interaction.guild.id)

        if not config:
            return

        if not check_cd(role_id):
            return await interaction.response.send_message(
                "Cooldown",
                ephemeral=True
            )

        channel = interaction.guild.get_channel(
            config["ALERT_CHANNEL_ID"]
        )

        await interaction.response.send_message(
            "Alerte envoyée",
            ephemeral=True
        )

        await channel.send(
            f"<@&{role_id}>"
        )

        data = {
            "author": interaction.user.id,
            "result": None,
            "attacker_guild": None,
            "channel_id": channel.id
        }

        msg = await channel.send(
            embed=self.build_embed(data),
            view=self.view
        )

        alerts_data[msg.id] = data

        for e in ("🏆", "❌"):
            await msg.add_reaction(e)

    # =============================
    # RUSH
    # =============================
    async def send_rush(self, interaction):
        config = get_config(interaction.guild.id)

        if not config:
            return

        if not check_cd("RUSH"):
            return await interaction.response.send_message(
                "Cooldown",
                ephemeral=True
            )

        channel = interaction.guild.get_channel(
            config["ALERT_CHANNEL_ID"]
        )

        await interaction.response.send_message(
            "Rush envoyé",
            ephemeral=True
        )

        await channel.send(
            "@everyone"
        )

        data = {
            "author": interaction.user.id,
            "result": None,
            "attacker_guild": None,
            "channel_id": channel.id
        }

        msg = await channel.send(
            embed=self.build_embed(data),
            view=self.view
        )

        alerts_data[msg.id] = data

        for e in ("🏆", "❌"):
            await msg.add_reaction(e)

    # =============================
    # TEST
    # =============================
    async def send_test(self, interaction):
        config = get_config(interaction.guild.id)

        channel = interaction.guild.get_channel(
            config["ALERT_CHANNEL_ID"]
        )

        await interaction.response.send_message(
            "Test envoyé",
            ephemeral=True
        )

        await channel.send(
            f"<@&{config['ROLES']['ROLE_TEST']}>"
        )

        data = {
            "author": interaction.user.id,
            "result": None,
            "attacker_guild": None,
            "channel_id": channel.id
        }

        msg = await channel.send(
            embed=self.build_embed(data),
            view=self.view
        )

        alerts_data[msg.id] = data

        for e in ("🏆", "❌"):
            await msg.add_reaction(e)

    # =============================
    # PANEL
    # =============================
    @app_commands.command(
        name="pingpanel",
        description="Panel alertes"
    )
    async def pingpanel(
        self,
        interaction: discord.Interaction
    ):
        config = get_config(
            interaction.guild.id
        )

        if not config:
            return await interaction.response.send_message(
                "Serveur non configuré.",
                ephemeral=True
            )

        if (
            config["PANEL_CHANNEL_ID"]
            and interaction.channel.id != config["PANEL_CHANNEL_ID"]
        ):
            return await interaction.response.send_message(
                "Commande interdite ici.",
                ephemeral=True
            )

        view = discord.ui.View(
            timeout=None
        )

        for label, emoji, style, action in config["BUTTONS"]:

            async def callback(
                i,
                action=action
            ):
                if action == "RUSH":
                    await self.send_rush(i)

                else:
                    role_id = config["ROLES"][action]

                    await self.send_alert(
                        i,
                        role_id
                    )

            b = discord.ui.Button(
                label=label,
                emoji=emoji,
                style=style
            )

            b.callback = callback

            view.add_item(b)

        await interaction.response.send_message(
            "⚔️ Panel de défense percepteurs\n"
            "Clique sur un bouton pour envoyer une alerte.",
            view=view
        )


async def setup(bot):
    await bot.add_cog(
        AlertsCog(bot)
    )
