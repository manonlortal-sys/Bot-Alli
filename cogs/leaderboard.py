"""Classement des parieurs.

Les paris sont enregistrés à la publication (/pari) puis mis à jour au clic Gagné / Perdu.
Le disque de Render est effacé à chaque redéploiement : les données sont donc sauvegardées
sous forme de fichier JSON dans un salon privé que le bot crée lui-même (un par serveur).
Au démarrage, le bot relit le dernier fichier posté dans ce salon.
"""
import asyncio
import json
import logging
import time
from datetime import datetime
from io import BytesIO

import discord
import pytz
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from cogs.pari import (
    ADMIN_ROLE_NAME, BDMIN_ROLE_ID, KAMAZON_BACKGROUND, SERVEUR_1_ID,
    draw_player_name, fit_font, get_font, peut_gerer_paris, read_asset,
)

# 1M de kamas = 1KK = 3,50 €.
EUROS_PAR_MILLION = 3.5

# Serveurs suivis. Kamas Island viendra plus tard avec son propre classement
# (les Perles n'ont pas de conversion) : il suffira d'ajouter une entrée ici.
SERVEURS = {
    SERVEUR_1_ID: {
        'nom': 'Kamazon',
        'roles_admin_ids': [BDMIN_ROLE_ID],
        'fond': KAMAZON_BACKGROUND,
    },
}

SALON_DONNEES = 'paris-donnees'
FICHIER_DONNEES = 'paris_{gid}.json'
TOP = 10
PARIS_TZ = pytz.timezone('Europe/Paris')


def en_euros(montant, unite):
    """Convertit une mise ou un gain (montant interne de /pari) en euros. None si impossible."""
    if unite == 'EUR':
        return montant
    if unite == 'M':
        return montant / 1_000_000 * EUROS_PAR_MILLION
    if unite == 'KK':
        # /pari stocke 1 KK = 1 000 unités ; 1KK vaut 1M de kamas.
        return montant / 1_000 * EUROS_PAR_MILLION
    return None


def format_euros(valeur, signe=False):
    texte = f'{abs(valeur):,.2f}'.replace(',', ' ').replace('.', ',')
    if signe:
        prefixe = '+' if valeur > 0.004 else ('−' if valeur < -0.004 else '')
    else:
        prefixe = '−' if valeur < -0.004 else ''
    return f'{prefixe}{texte} €'


# ---------------------------------------------------------------- statistiques

def calculer_classement(paris):
    """Agrège les paris clôturés par joueur, trie par bénéfice net décroissant."""
    joueurs = {}
    en_cours = 0
    for pari in paris.values():
        if pari['statut'] == 'en_cours':
            en_cours += 1
            continue
        mise = en_euros(pari['mise'], pari['unite'])
        gain = en_euros(pari['gain'], pari['unite'])
        if mise is None or gain is None:
            continue
        j = joueurs.setdefault(pari['joueur_id'], {
            'joueur_id': pari['joueur_id'], 'nom': pari['joueur_nom'],
            'mise': 0.0, 'net': 0.0, 'gagnes': 0, 'perdus': 0})
        j['nom'] = pari['joueur_nom']
        j['mise'] += mise
        if pari['statut'] == 'gagne':
            j['gagnes'] += 1
            j['net'] += gain - mise
        else:
            j['perdus'] += 1
            j['net'] -= mise
    classement = sorted(joueurs.values(), key=lambda j: (-round(j['net'], 2), -j['mise'], j['nom'].casefold()))
    for rang, j in enumerate(classement, 1):
        j['rang'] = rang
    return classement, en_cours


# ---------------------------------------------------------------- image

LARGEUR = 1536
HAUT_ENTETE = 300
HAUT_LIGNE = 96
ECART = 14
MARGE_X = 96
COULEURS_PODIUM = {1: '#F5C451', 2: '#C9D4DF', 3: '#D58A52'}
# Dégradés métalliques (clair, moyen, sombre) pour or, argent, bronze.
METAUX = {
    1: ('#FFF1B8', '#E9B437', '#8F5F0C'),
    2: ('#FFFFFF', '#BCC7D2', '#6C7A88'),
    3: ('#FFD3A8', '#C97A3E', '#6E3A16'),
}
VERT, ROUGE, BLEU_LABEL = '#3DDC84', '#FF5A5F', '#7FD3F0'


def _fond(source_path, hauteur):
    with Image.open(source_path) as src:
        src = src.convert('RGB')
    # Fond : stade flouté et assombri, sur toute la hauteur.
    fond = ImageOps.fit(src, (LARGEUR, hauteur), method=Image.Resampling.LANCZOS, centering=(0.5, 0.35))
    fond = fond.filter(ImageFilter.GaussianBlur(14))
    fond = Image.blend(fond, Image.new('RGB', fond.size, '#050B14'), 0.68)
    # Logo d'origine net en haut, fondu vers le bas.
    entete = src.crop((0, 0, LARGEUR, 215))
    masque = Image.new('L', entete.size, 255)
    pen = ImageDraw.Draw(masque)
    for y in range(150, 215):
        pen.line((0, y, LARGEUR, y), fill=round(255 * (215 - y) / 65))
    fond.paste(entete, (0, 0), masque)
    return fond.convert('RGBA')


def _titre_section(draw, texte, y):
    font = get_font(40, True)
    espace = ' '.join(texte)
    w = draw.textlength(espace, font=font)
    draw.text((LARGEUR / 2, y), espace, font=font, fill='white', anchor='mm')
    for x0, x1 in ((LARGEUR / 2 - w / 2 - 190, LARGEUR / 2 - w / 2 - 30), (LARGEUR / 2 + w / 2 + 30, LARGEUR / 2 + w / 2 + 190)):
        draw.line((x0, y, x1, y), fill='#FF8A1F', width=3)


def _rgb(c):
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _degrade(taille, couleurs, horizontal=False):
    """Dégradé linéaire entre plusieurs couleurs (RGBA)."""
    l, h = taille
    n = l if horizontal else h
    bande = Image.new('RGBA', (n, 1))
    pts = [_rgb(c) if isinstance(c, str) else c for c in couleurs]
    for i in range(n):
        t = i / max(n - 1, 1) * (len(pts) - 1)
        k = min(int(t), len(pts) - 2)
        f = t - k
        a, b = pts[k], pts[k + 1]
        a = a + (255,) * (4 - len(a))
        b = b + (255,) * (4 - len(b))
        bande.putpixel((i, 0), tuple(round(x * (1 - f) + y * f) for x, y in zip(a, b)))
    bande = bande.resize((n, 1))
    return bande.resize((l, h)) if horizontal else bande.transpose(Image.Transpose.ROTATE_270).resize((l, h)).transpose(Image.Transpose.FLIP_LEFT_RIGHT)


def _medaille(rang, diametre=64):
    """Médaille métallique dessinée en x4 puis réduite (bords lisses)."""
    clair, moyen, sombre = METAUX[rang]
    k = 4
    d = diametre * k
    medaille = Image.new('RGBA', (d, d), (0, 0, 0, 0))
    masque = Image.new('L', (d, d), 0)
    ImageDraw.Draw(masque).ellipse((0, 0, d - 1, d - 1), fill=255)
    medaille.paste(_degrade((d, d), (clair, moyen, sombre)), (0, 0), masque)
    m = round(d * 0.11)
    interieur = Image.new('L', (d, d), 0)
    ImageDraw.Draw(interieur).ellipse((m, m, d - 1 - m, d - 1 - m), fill=255)
    medaille.paste(_degrade((d, d), (sombre, moyen, clair)), (0, 0), interieur)
    m2 = round(d * 0.15)
    ImageDraw.Draw(medaille).ellipse((m2, m2, d - 1 - m2, d - 1 - m2), fill=_rgb(moyen))
    pen = ImageDraw.Draw(medaille)
    pen.text((d / 2, d / 2 + k), str(rang), font=get_font(round(d * 0.5), True), fill=_rgb(sombre), anchor='mm')
    pen.text((d / 2, d / 2), str(rang), font=get_font(round(d * 0.5), True), fill='#FFFBEA' if rang != 2 else '#FFFFFF', anchor='mm',
             stroke_width=k, stroke_fill=_rgb(sombre))
    return medaille.resize((diametre, diametre), Image.Resampling.LANCZOS)


def _ligne_podium(image, box, rang, rayon=22):
    """Fond de ligne du podium : teinte métallique à gauche, liseré fin, barre d'accent."""
    x0, y0, x1, y1 = box
    l, h = x1 - x0, y1 - y0
    clair, moyen, sombre = METAUX[rang]
    r, g, b = _rgb(moyen)
    fond = Image.new('RGBA', (l, h), (8, 18, 32, 232))
    teinte = _degrade((l, h), ((r, g, b, 70), (r, g, b, 18), (r, g, b, 0)), horizontal=True)
    fond.alpha_composite(teinte)
    masque = Image.new('L', (l, h), 0)
    ImageDraw.Draw(masque).rounded_rectangle((0, 0, l - 1, h - 1), rayon, fill=255)
    image.paste(fond, (x0, y0), masque)
    calque = Image.new('RGBA', image.size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(calque)
    pen.rounded_rectangle(box, rayon, outline=(r, g, b, 150), width=2)
    pen.rounded_rectangle((x0 + 10, y0 + 16, x0 + 16, y1 - 16), 3, fill=_rgb(clair))
    image.alpha_composite(calque)


def generer_image_classement(nom_serveur, classement, en_cours, avatars, fond_path, mis_a_jour=None):
    lignes = classement[:TOP]
    n = max(len(lignes), 1)
    hauteur = HAUT_ENTETE + 70 + n * (HAUT_LIGNE + ECART) + 120
    image = _fond(fond_path, hauteur)
    draw = ImageDraw.Draw(image)

    _titre_section(draw, 'CLASSEMENT DES PARIEURS', 245)

    # En-têtes de colonnes
    y_cols = HAUT_ENTETE + 32
    petit = get_font(22, True)
    x_mise, x_net = 1000, 1305
    draw.text((MARGE_X + 40, y_cols), 'RANG', font=petit, fill=BLEU_LABEL, anchor='lm')
    draw.text((MARGE_X + 190, y_cols), 'JOUEUR', font=petit, fill=BLEU_LABEL, anchor='lm')
    draw.text((x_mise, y_cols), 'TOTAL MISÉ', font=petit, fill=BLEU_LABEL, anchor='mm')
    draw.text((x_net, y_cols), 'BÉNÉFICE NET', font=petit, fill=BLEU_LABEL, anchor='mm')

    y = HAUT_ENTETE + 70
    if not lignes:
        box = (MARGE_X, y, LARGEUR - MARGE_X, y + HAUT_LIGNE)
        draw.rounded_rectangle(box, 22, fill=(8, 18, 32, 225), outline='#1F3B57', width=2)
        draw.text((LARGEUR / 2, y + HAUT_LIGNE / 2), 'Aucun pari clôturé pour le moment',
                  font=get_font(32, True), fill='#B8C7D9', anchor='mm')
    for j in lignes:
        box = (MARGE_X, y, LARGEUR - MARGE_X, y + HAUT_LIGNE)
        couleur = COULEURS_PODIUM.get(j['rang'])
        if couleur:
            _ligne_podium(image, box, j['rang'])
        else:
            draw.rounded_rectangle(box, 22, fill=(8, 18, 32, 228), outline='#1F3B57', width=2)
        cy = y + HAUT_LIGNE / 2

        # Rang : médaille pour le podium, numéro sinon.
        rx = MARGE_X + 78
        if couleur:
            badge = _medaille(j['rang'])
            image.alpha_composite(badge, (round(rx - badge.width / 2), round(cy - badge.height / 2)))
        else:
            draw.text((rx, cy), f"#{j['rang']}", font=get_font(30, True), fill='#9FB3C8', anchor='mm')

        # Avatar + nom + bilan
        ax = MARGE_X + 150
        taille = 64
        av = avatars.get(j['joueur_id'])
        ok = False
        if av:
            try:
                rond = ImageOps.fit(Image.open(BytesIO(av)).convert('RGBA'), (taille, taille), method=Image.Resampling.LANCZOS)
                masque = Image.new('L', (taille, taille), 0)
                ImageDraw.Draw(masque).ellipse((0, 0, taille - 1, taille - 1), fill=255)
                image.paste(rond, (ax, round(cy - taille / 2)), masque)
                ok = True
            except Exception:
                ok = False
        if not ok:
            draw.ellipse((ax, cy - taille / 2, ax + taille, cy + taille / 2), fill='#14283D')
            draw.text((ax + taille / 2, cy), j['nom'][:1].upper(), font=get_font(30, True), fill='white', anchor='mm')
        draw.ellipse((ax - 2, cy - taille / 2 - 2, ax + taille + 2, cy + taille / 2 + 2), outline=couleur or '#2A4A6B', width=3 if couleur else 2)
        nx = ax + taille + 24
        draw_player_name(image, draw, j['nom'], nx, round(cy - 34), max_width=470, font_size=34)
        nb = j['gagnes'] + j['perdus']
        bilan = f"{nb} pari{'s' if nb > 1 else ''}  ·  {j['gagnes']} gagné{'s' if j['gagnes'] > 1 else ''}  ·  {j['perdus']} perdu{'s' if j['perdus'] > 1 else ''}"
        draw.text((nx, cy + 22), bilan, font=get_font(21), fill='#8EA6BF', anchor='lm')

        # Séparateurs verticaux discrets
        for sx in (x_mise - 165, x_mise + 165):
            draw.line((sx, y + 20, sx, y + HAUT_LIGNE - 20), fill='#1F3B57', width=2)

        draw.text((x_mise, cy), format_euros(j['mise']), font=fit_font(draw, format_euros(j['mise']), 300, 34), fill='white', anchor='mm')
        net = j['net']
        teinte = VERT if net > 0.004 else (ROUGE if net < -0.004 else '#D0D8E2')
        texte_net = format_euros(net, signe=True)
        draw.text((x_net, cy), texte_net, font=fit_font(draw, texte_net, 250, 40), fill=teinte, anchor='mm',
                  stroke_width=1, stroke_fill='#04101C')
        y += HAUT_LIGNE + ECART

    # Pied de page
    total_mise = sum(j['mise'] for j in classement)
    infos = [f"{len(classement)} parieur{'s' if len(classement) > 1 else ''}",
             f'{format_euros(total_mise)} misés au total']
    if en_cours:
        infos.append(f"{en_cours} pari{'s' if en_cours > 1 else ''} en cours (non comptés)")
    draw.text((LARGEUR / 2, hauteur - 78), '   ·   '.join(infos), font=get_font(24, True), fill='#D7E2EE', anchor='mm')
    quand = (mis_a_jour or datetime.now(PARIS_TZ)).strftime('%d/%m/%Y à %Hh%M')
    draw.text((LARGEUR / 2, hauteur - 40), f'Mis à jour le {quand}',
              font=get_font(19), fill='#7F93A8', anchor='mm')

    buffer = BytesIO()
    image.convert('RGB').save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()


# ---------------------------------------------------------------- stockage

class StockageParis:
    """Paris par serveur : {guild_id: {message_id: pari}}, sauvegardés dans un salon privé."""

    def __init__(self, bot):
        self.bot = bot
        self.paris = {}
        self.charges = set()
        self.verrous = {gid: asyncio.Lock() for gid in SERVEURS}
        self.derniere_sauvegarde = {}
        self.salons = {}

    async def salon(self, guild):
        salon = self.salons.get(guild.id)
        if salon and guild.get_channel(salon.id) is not None:
            return salon
        salon = discord.utils.get(guild.text_channels, name=SALON_DONNEES)
        if salon:
            self.salons[guild.id] = salon
            return salon
        lecture = discord.PermissionOverwrite(view_channel=True, read_message_history=True, send_messages=False)
        acces = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, attach_files=True,
                                                  read_message_history=True, manage_messages=True),
        }
        roles = [discord.utils.get(guild.roles, name=ADMIN_ROLE_NAME)]
        roles += [guild.get_role(rid) for rid in SERVEURS[guild.id]['roles_admin_ids']]
        for role in filter(None, roles):
            acces[role] = lecture
        salon = await guild.create_text_channel(
            SALON_DONNEES, overwrites=acces,
            topic='Sauvegarde automatique des paris pour /leaderboard. Ne pas supprimer ni écrire ici.',
            reason='Stockage du classement des paris')
        logging.info('[leaderboard] Salon de données créé sur %s', guild.name)
        self.salons[guild.id] = salon
        return salon

    async def _charger(self, gid):
        """À appeler sous le verrou du serveur. Lève une exception si la lecture échoue."""
        if gid in self.charges:
            return
        guild = self.bot.get_guild(gid)
        if guild is None:
            raise RuntimeError(f'Serveur {gid} introuvable')
        salon = await self.salon(guild)
        nom = FICHIER_DONNEES.format(gid=gid)
        donnees = {}
        async for message in salon.history(limit=100):
            if message.author.id != self.bot.user.id:
                continue
            fichier = discord.utils.get(message.attachments, filename=nom)
            if fichier:
                donnees = json.loads(await fichier.read())['paris']
                self.derniere_sauvegarde[gid] = message
                break
        # Les paris enregistrés en mémoire avant la lecture ne sont pas perdus.
        donnees.update(self.paris.get(gid, {}))
        self.paris[gid] = donnees
        self.charges.add(gid)
        print(f'[leaderboard] {len(donnees)} paris chargés pour {guild.name}', flush=True)

    async def charger(self, gid):
        async with self.verrous[gid]:
            await self._charger(gid)

    async def _sauvegarder(self, gid):
        guild = self.bot.get_guild(gid)
        salon = await self.salon(guild)
        contenu = json.dumps({'version': 1, 'serveur': gid, 'paris': self.paris[gid]},
                             ensure_ascii=False, indent=1).encode()
        message = await salon.send(
            f'💾 Sauvegarde des paris · {len(self.paris[gid])} paris · <t:{int(time.time())}:f>',
            file=discord.File(BytesIO(contenu), filename=FICHIER_DONNEES.format(gid=gid)))
        ancien, self.derniere_sauvegarde[gid] = self.derniere_sauvegarde.get(gid), message
        if ancien:
            try:
                await ancien.delete()
            except discord.HTTPException:
                pass

    async def modifier(self, gid, message_id, changement):
        """Applique changement(paris_du_serveur, clé) puis sauvegarde. Renvoie False si rien n'a changé."""
        if gid not in SERVEURS:
            return False
        async with self.verrous[gid]:
            try:
                await self._charger(gid)
            except Exception:
                # On garde le pari en mémoire ; il sera fusionné au prochain chargement réussi.
                logging.exception('[leaderboard] Lecture des données impossible')
            paris = self.paris.setdefault(gid, {})
            if not changement(paris, str(message_id)):
                return False
            if gid not in self.charges:
                return True  # pas de sauvegarde tant que l'ancien fichier n'a pas été relu
            try:
                await self._sauvegarder(gid)
            except Exception:
                logging.exception('[leaderboard] Sauvegarde impossible')
            return True

    async def enregistrer_pari(self, gid, message_id, joueur, mise, unite, cote, gain, salon_id):
        def ajout(paris, cle):
            paris[cle] = {
                'joueur_id': joueur.id, 'joueur_nom': joueur.display_name,
                'mise': mise, 'unite': unite, 'cote': cote, 'gain': gain,
                'statut': 'en_cours', 'salon_id': salon_id,
                'cree_le': int(time.time()), 'clos_le': None, 'valide_par': None,
            }
            return True
        return await self.modifier(gid, message_id, ajout)

    async def cloturer_pari(self, gid, message_id, gagne, admin_id):
        def cloture(paris, cle):
            pari = paris.get(cle)
            if pari is None or pari['statut'] != 'en_cours':
                return False  # pari publié avant le classement : il n'est pas compté
            pari.update(statut='gagne' if gagne else 'perdu', clos_le=int(time.time()), valide_par=admin_id)
            return True
        return await self.modifier(gid, message_id, cloture)


# ---------------------------------------------------------------- cog

    async def reinitialiser(self, gid, admin):
        """Remet le classement à zéro : archive l'ancien fichier, garde les paris en cours.
        Renvoie (nombre de paris clôturés effacés, nombre de paris en cours gardés)."""
        async with self.verrous[gid]:
            await self._charger(gid)
            paris = self.paris.get(gid, {})
            salon = await self.salon(self.bot.get_guild(gid))
            date = datetime.now(PARIS_TZ)
            archive = json.dumps({'version': 1, 'serveur': gid, 'archive_le': int(time.time()), 'paris': paris},
                                 ensure_ascii=False, indent=1).encode()
            # Nom différent du fichier courant : l'archive n'est jamais relue au démarrage ni supprimée.
            await salon.send(
                f'🗄️ Archive avant remise à zéro du classement par {admin.mention} · {len(paris)} paris',
                file=discord.File(BytesIO(archive), filename=f"archive_paris_{gid}_{date:%Y-%m-%d_%Hh%M}.json"),
                allowed_mentions=discord.AllowedMentions.none())
            en_cours = {k: p for k, p in paris.items() if p['statut'] == 'en_cours'}
            effaces = len(paris) - len(en_cours)
            self.paris[gid] = en_cours
            await self._sauvegarder(gid)
            return effaces, len(en_cours)


class ConfirmationReset(discord.ui.View):
    def __init__(self, cog, admin_id):
        super().__init__(timeout=60)
        self.cog, self.admin_id = cog, admin_id

    async def interaction_check(self, interaction):
        return interaction.user.id == self.admin_id

    @discord.ui.button(label='Confirmer', emoji='🗑️', style=discord.ButtonStyle.danger)
    async def confirmer(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content='⏳ Remise à zéro en cours…', view=None)
        try:
            effaces, gardes = await self.cog.stockage.reinitialiser(interaction.guild_id, interaction.user)
        except Exception:
            logging.exception('[leaderboard] Échec de la remise à zéro')
            return await interaction.edit_original_response(content='❌ La remise à zéro a échoué, rien n’a été effacé. Consulte les logs Render.')
        texte = f'✅ Classement remis à zéro : {effaces} pari{"s" if effaces > 1 else ""} clôturé{"s" if effaces > 1 else ""} effacé{"s" if effaces > 1 else ""}.'
        if gardes:
            texte += f' {gardes} pari{"s" if gardes > 1 else ""} en cours conservé{"s" if gardes > 1 else ""} : ils compteront une fois clôturés.'
        texte += f' Une archive est gardée dans #{SALON_DONNEES}.'
        await interaction.edit_original_response(content=texte)

    @discord.ui.button(label='Annuler', style=discord.ButtonStyle.secondary)
    async def annuler(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content='Remise à zéro annulée.', view=None)


class LeaderboardCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.stockage = StockageParis(bot)

    @commands.Cog.listener()
    async def on_ready(self):
        for gid in SERVEURS:
            try:
                await self.stockage.charger(gid)
            except Exception:
                logging.exception('[leaderboard] Chargement initial impossible')

    @app_commands.command(name='leaderboard', description='Classement des parieurs par bénéfice net')
    async def leaderboard(self, interaction: discord.Interaction):
        config = SERVEURS.get(interaction.guild_id)
        if config is None:
            return await interaction.response.send_message('❌ Pas de classement sur ce serveur pour le moment.', ephemeral=True)
        await interaction.response.defer(thinking=True)
        gid = interaction.guild_id
        try:
            await self.stockage.charger(gid)
        except Exception:
            logging.exception('[leaderboard] Lecture des données impossible')
            return await interaction.followup.send('❌ Impossible de lire les données des paris. Réessaie dans un instant.')
        classement, en_cours = calculer_classement(self.stockage.paris.get(gid, {}))
        guild = interaction.guild
        # Nom et avatar à jour quand le joueur est encore sur le serveur.
        membres = [m for m in (guild.get_member(j['joueur_id']) for j in classement[:TOP]) if m]
        for j in classement[:TOP]:
            membre = guild.get_member(j['joueur_id'])
            if membre:
                j['nom'] = membre.display_name
        images = await asyncio.gather(*(read_asset(m.display_avatar) for m in membres))
        avatars = {m.id: data for m, data in zip(membres, images)}
        try:
            image = await asyncio.wait_for(asyncio.to_thread(
                generer_image_classement, config['nom'], classement, en_cours, avatars, config['fond']), timeout=30)
        except Exception:
            logging.exception('[leaderboard] Échec de l’image')
            lignes = [f"**{j['rang']}.** {j['nom']} · misé {format_euros(j['mise'])} · net **{format_euros(j['net'], True)}**"
                      for j in classement[:TOP]] or ['Aucun pari clôturé pour le moment.']
            embed = discord.Embed(title=f"🏆 Classement des parieurs · {config['nom']}", description='\n'.join(lignes), color=0xFF8A1F)
            return await interaction.followup.send(embed=embed)
        texte = None
        moi = next((j for j in classement if j['joueur_id'] == interaction.user.id), None)
        if moi and moi['rang'] > TOP:
            texte = f"Ta place : **#{moi['rang']}** · {format_euros(moi['net'], True)}"
        await interaction.followup.send(content=texte, file=discord.File(BytesIO(image), filename='classement_paris.png'))


    @app_commands.command(name='reset_leaderboard', description='Remettre le classement des parieurs à zéro (admins)')
    async def reset_leaderboard(self, interaction: discord.Interaction):
        if not peut_gerer_paris(interaction.user, interaction.guild_id):
            return await interaction.response.send_message('🔒 Réservé aux admins.', ephemeral=True)
        if interaction.guild_id not in SERVEURS:
            return await interaction.response.send_message('❌ Pas de classement sur ce serveur pour le moment.', ephemeral=True)
        await interaction.response.send_message(
            '⚠️ **Remettre le classement à zéro ?**\n'
            'Tous les paris clôturés seront retirés du classement. Les paris en cours sont conservés '
            'et compteront une fois clôturés. Une archive de l’ancien classement sera gardée.',
            view=ConfirmationReset(self, interaction.user.id), ephemeral=True)


async def setup(bot):
    await bot.add_cog(LeaderboardCog(bot))
    print('[leaderboard] Cog chargé', flush=True)
