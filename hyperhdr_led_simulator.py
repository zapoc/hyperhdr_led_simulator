#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Simulateur de matériel LED pour HyperHDR.
Reçoit les trames couleurs via UDP (protocoles udpraw ou WLED DRGB)
et affiche un dégradé fluide en fenêtre ou en plein écran pour X LED.
"""

import argparse
import socket
import threading
import time
import pygame


class RecepteurUDP:
    """Serveur d'écoute UDP asynchrone compatible avec HyperHDR."""

    def __init__(self, hote: str, port: int, nb_leds_initial: int, protocole: str):
        # Paramètres réseau et état initial des LED
        self.hote = hote
        self.port = port
        self.protocole = protocole.lower()
        self.nb_leds = max(1, nb_leds_initial)
        self.couleurs = [(15, 20, 35)] * self.nb_leds
        self.verrou = threading.Lock()
        self.actif = False
        self.thread = None
        self.sock = None

        # Statistiques de réception en temps réel
        self.fps_reception = 0.0
        self.derniere_trame = 0.0
        self._compteur_trames = 0
        self._debut_chrono = time.monotonic()

    def demarrer(self):
        """Initialise le socket UDP et lance le thread d'écoute."""
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((self.hote, self.port))
        self.sock.settimeout(0.5)

        self.actif = True
        self.thread = threading.Thread(target=self._boucle_ecoute, daemon=True)
        self.thread.start()

    def arreter(self):
        """Arrête proprement le thread d'écoute et ferme le socket."""
        self.actif = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.0)
        if self.sock:
            self.sock.close()

    def _decoder_paquet(self, donnees: bytes):
        """Extrait la liste des tuples (R, G, B) selon le protocole configuré."""
        charge_utile = donnees

        # Gestion de l'en-tête WLED UDP Realtime (2 octets : [protocole, timeout])
        if self.protocole == "wled" and len(donnees) >= 5:
            type_paquet = donnees[0]
            # Mode DRGB (2) : 2 octets d'en-tête suivis de R, G, B par LED
            if type_paquet == 2:
                charge_utile = donnees[2:]
            # Mode DNRGB (4) : 4 octets d'en-tête suivis de R, G, B
            elif type_paquet == 4 and len(donnees) >= 7:
                charge_utile = donnees[4:]

        # Chaque LED occupe exactement 3 octets (Rouge, Vert, Bleu)
        nb_leds_paquet = len(charge_utile) // 3
        if nb_leds_paquet <= 0:
            return None

        nouvelles_couleurs = [
            (
                charge_utile[i * 3],
                charge_utile[i * 3 + 1],
                charge_utile[i * 3 + 2],
            )
            for i in range(nb_leds_paquet)
        ]
        return nouvelles_couleurs

    def _boucle_ecoute(self):
        """Boucle principale de réception des paquets UDP."""
        while self.actif:
            try:
                donnees, _ = self.sock.recvfrom(65535)
                nouvelles_couleurs = self._decoder_paquet(donnees)
                if nouvelles_couleurs:
                    with self.verrou:
                        self.couleurs = nouvelles_couleurs
                        self.nb_leds = len(nouvelles_couleurs)
                        self.derniere_trame = time.monotonic()

                    # Calcul du taux de rafraîchissement des paquets reçus
                    self._compteur_trames += 1
                    maintenant = time.monotonic()
                    ecoule = maintenant - self._debut_chrono
                    if ecoule >= 1.0:
                        self.fps_reception = self._compteur_trames / ecoule
                        self._compteur_trames = 0
                        self._debut_chrono = maintenant
            except socket.timeout:
                continue
            except OSError:
                break

    def obtenir_etat(self):
        """Retourne une copie synchronisée des couleurs et métriques."""
        with self.verrou:
            connecte = (time.monotonic() - self.derniere_trame) < 2.0 and self.derniere_trame > 0
            return list(self.couleurs), self.nb_leds, self.fps_reception, connecte


def interpoler_couleurs(
    couleurs_actuelles: list,
    couleurs_cibles: list,
    lissage: float,
    dt: float,
) -> list:
    """
    Interpole progressivement les couleurs affichées vers les couleurs cibles
    en fonction du temps écoulé (dt) pour garantir une transition fluide à 60 FPS.
    """
    nb_cibles = len(couleurs_cibles)
    if nb_cibles == 0:
        return []

    # Réinitialisation si le nombre de LED a changé dans HyperHDR
    if len(couleurs_actuelles) != nb_cibles:
        return [(float(r), float(g), float(b)) for r, g, b in couleurs_cibles]

    # Sans lissage, affichage direct des valeurs reçues
    if lissage <= 0.001:
        return [(float(r), float(g), float(b)) for r, g, b in couleurs_cibles]

    # Facteur d'amortissement exponentiel indépendant de la fréquence d'images
    constante_temps = max(0.005, lissage * 0.25)
    facteur = 1.0 - pow(2.718281828, -dt / constante_temps)
    facteur = min(1.0, max(0.0, facteur))

    resultat = []
    for (r_act, g_act, b_act), (r_cib, g_cib, b_cib) in zip(
        couleurs_actuelles, couleurs_cibles
    ):
        r_nouv = r_act + (r_cib - r_act) * facteur
        g_nouv = g_act + (g_cib - g_act) * facteur
        b_nouv = b_act + (b_cib - b_act) * facteur
        resultat.append((r_nouv, g_nouv, b_nouv))
    return resultat


def creer_fenetre_avec_vsync(taille: tuple, plein_ecran: bool) -> pygame.Surface:
    """Initialise la surface d'affichage en activant la VSync si supportée."""
    drapeaux = pygame.FULLSCREEN if plein_ecran else pygame.RESIZABLE
    dimensions = (0, 0) if plein_ecran else taille
    try:
        return pygame.display.set_mode(dimensions, drapeaux, vsync=1)
    except (TypeError, pygame.error):
        # Repli automatique si le pilote graphique ne supporte pas vsync=1
        return pygame.display.set_mode(dimensions, drapeaux)


def creer_surface_degrade(couleurs: list, lisse: bool) -> pygame.Surface:
    """
    Génère une surface contenant les X couleurs.
    En mode lissé, l'étirement matériel de Pygame produit un dégradé linéaire continu.
    """
    nb = max(1, len(couleurs))
    surface_base = pygame.Surface((nb, 1))
    for index, couleur in enumerate(couleurs):
        r, g, b = int(round(couleur[0])), int(round(couleur[1])), int(round(couleur[2]))
        surface_base.set_at((index, 0), (r, g, b))
    return surface_base


def creer_masque_noir(
    taille: tuple,
    orientation: str,
    opacite: float,
    etendue: float,
) -> pygame.Surface:
    """
    Génère un calque transparent (SRCALPHA) formant un dégradé linéaire
    du noir opaque (opacite) vers la transparence totale sur une fraction (etendue)
    de la fenêtre selon l'orientation choisie ('haut', 'bas', 'gauche', 'droite').
    """
    largeur, hauteur = max(1, taille[0]), max(1, taille[1])
    masque = pygame.Surface((largeur, hauteur), pygame.SRCALPHA)

    if orientation == "desactive" or opacite <= 0.001 or etendue <= 0.001:
        return masque

    alpha_max = min(255, max(0, int(round(opacite * 255))))

    if orientation in ("haut", "bas"):
        limite_px = max(1, int(round(hauteur * etendue)))
        for y in range(limite_px):
            # Progression de 1.0 au bord de départ jusqu'à 0.0 à la fin de l'étendue
            progression = 1.0 - (y / limite_px)
            alpha = int(round(alpha_max * progression))
            pos_y = y if orientation == "haut" else (hauteur - 1 - y)
            pygame.draw.line(masque, (0, 0, 0, alpha), (0, pos_y), (largeur - 1, pos_y))

    elif orientation in ("gauche", "droite"):
        limite_px = max(1, int(round(largeur * etendue)))
        for x in range(limite_px):
            progression = 1.0 - (x / limite_px)
            alpha = int(round(alpha_max * progression))
            pos_x = x if orientation == "gauche" else (largeur - 1 - x)
            pygame.draw.line(masque, (0, 0, 0, alpha), (pos_x, 0), (pos_x, hauteur - 1))

    return masque


def dessiner_hud(ecran: pygame.Surface, police: pygame.font.Font, infos: dict):
    """Affiche un bandeau discret avec l'état de connexion et les raccourcis."""
    statut = "CONNECTÉ" if infos["connecte"] else "EN ATTENTE DE HYPERHDR"
    couleur_statut = (80, 220, 120) if infos["connecte"] else (240, 180, 60)
    mode_rendu = "Dégradé lissé" if infos["lisse"] else "Segments LED"

    pourcentage_lissage = int(round(infos["lissage"] * 100))
    orientation_txt = infos["masque_dir"].capitalize()
    opacite_txt = int(round(infos["masque_opacite"] * 100))
    etendue_txt = int(round(infos["masque_etendue"] * 100))
    lignes = [
        f"Statut : {statut} ({infos['protocole'].upper()} sur {infos['hote']}:{infos['port']})",
        f"LED : {infos['nb_leds']} | Réception : {infos['fps']:.1f} FPS | Lissage : {pourcentage_lissage}% | Rendu : {mode_rendu}",
        f"Filtre noir : {orientation_txt} | Opacité : {opacite_txt}% | Étendue : {etendue_txt}%",
        "Raccourcis : [O] Orientation | [Haut/Bas] Opacité | [Gauche/Droite] Étendue | [+/-] Lissage",
        "Affichage : [F11/F] Plein écran | [G] Dégradé/Segments | [H] Masquer infos | [Échap] Quitter",
    ]

    marge = 14
    hauteur_ligne = police.get_height() + 4
    largeur_boite = max(police.size(ligne)[0] for ligne in lignes) + marge * 2
    hauteur_boite = hauteur_ligne * len(lignes) + marge * 2

    # Fond semi-transparent pour garantir la lisibilité sur n'importe quelle couleur
    panneau = pygame.Surface((largeur_boite, hauteur_boite), pygame.SRCALPHA)
    panneau.fill((10, 12, 18, 185))
    ecran.blit(panneau, (20, 20))

    for idx, texte in enumerate(lignes):
        couleur_texte = couleur_statut if idx == 0 else (230, 235, 245)
        rendu_texte = police.render(texte, True, couleur_texte)
        ecran.blit(rendu_texte, (20 + marge, 20 + marge + idx * hauteur_ligne))


def lancer_interface(
    recepteur: RecepteurUDP,
    plein_ecran_initial: bool,
    facteur_lissage_initial: float,
    masque_dir_initial: str,
    masque_opacite_initial: float,
    masque_etendue_initial: float,
):
    """Initialise la fenêtre Pygame et exécute la boucle d'affichage."""
    pygame.init()
    pygame.display.set_caption("Simulateur Matériel LED - HyperHDR")

    taille_fenetre = (1280, 720)
    plein_ecran = plein_ecran_initial
    ecran = creer_fenetre_avec_vsync(taille_fenetre, plein_ecran)

    horloge = pygame.time.Clock()
    police = pygame.font.SysFont("Consolas,DejaVu Sans Mono,monospace", 16)

    mode_lisse = True
    afficher_hud = True
    facteur_lissage = min(0.95, max(0.0, facteur_lissage_initial))

    # Paramètres et cache du masque de dégradé noir
    orientations_disponibles = ["desactive", "bas", "haut", "gauche", "droite"]
    masque_dir = masque_dir_initial if masque_dir_initial in orientations_disponibles else "bas"
    masque_opacite = min(1.0, max(0.0, masque_opacite_initial))
    masque_etendue = min(1.0, max(0.05, masque_etendue_initial))
    cle_cache_masque = None
    surface_masque = None

    couleurs_affichees = []
    dernier_temps = time.monotonic()
    en_cours = True

    while en_cours:
        maintenant = time.monotonic()
        dt = min(0.1, max(0.001, maintenant - dernier_temps))
        dernier_temps = maintenant

        for evenement in pygame.event.get():
            if evenement.type == pygame.QUIT:
                en_cours = False

            elif evenement.type == pygame.VIDEORESIZE and not plein_ecran:
                taille_fenetre = (evenement.w, evenement.h)
                ecran = creer_fenetre_avec_vsync(taille_fenetre, False)

            elif evenement.type == pygame.KEYDOWN:
                # Bascule plein écran / fenêtré avec F11, F ou Alt+Entrée
                if evenement.key in (pygame.K_F11, pygame.K_f) or (
                    evenement.key == pygame.K_RETURN and (evenement.mod & pygame.KMOD_ALT)
                ):
                    plein_ecran = not plein_ecran
                    ecran = creer_fenetre_avec_vsync(taille_fenetre, plein_ecran)

                # Rotation de l'orientation du filtre noir (O)
                elif evenement.key == pygame.K_o:
                    idx_actuel = orientations_disponibles.index(masque_dir)
                    masque_dir = orientations_disponibles[(idx_actuel + 1) % len(orientations_disponibles)]

                # Réglage de l'opacité du filtre noir (Flèches Haut / Bas)
                elif evenement.key == pygame.K_UP:
                    masque_opacite = min(1.0, round(masque_opacite + 0.05, 2))
                elif evenement.key == pygame.K_DOWN:
                    masque_opacite = max(0.0, round(masque_opacite - 0.05, 2))

                # Réglage de l'étendue du dégradé noir (Flèches Gauche / Droite)
                elif evenement.key == pygame.K_RIGHT:
                    masque_etendue = min(1.0, round(masque_etendue + 0.05, 2))
                elif evenement.key == pygame.K_LEFT:
                    masque_etendue = max(0.05, round(masque_etendue - 0.05, 2))

                # Augmentation du lissage temporel (+ ou =)
                elif evenement.key in (pygame.K_PLUS, pygame.K_KP_PLUS, pygame.K_EQUALS):
                    facteur_lissage = min(0.95, round(facteur_lissage + 0.05, 2))

                # Diminution du lissage temporel (- ou pavé numérique)
                elif evenement.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    facteur_lissage = max(0.0, round(facteur_lissage - 0.05, 2))

                # Bascule entre dégradé interpolé et blocs discrets par LED
                elif evenement.key == pygame.K_g:
                    mode_lisse = not mode_lisse

                # Affichage ou masquage des informations de diagnostic
                elif evenement.key == pygame.K_h:
                    afficher_hud = not afficher_hud

                # Fermeture propre avec Échap
                elif evenement.key == pygame.K_ESCAPE:
                    en_cours = False

        couleurs_cibles, nb_leds, fps_rx, connecte = recepteur.obtenir_etat()
        couleurs_affichees = interpoler_couleurs(
            couleurs_affichees, couleurs_cibles, facteur_lissage, dt
        )
        largeur_ecran, hauteur_ecran = ecran.get_size()

        # Création de la texture 1xN puis mise à l'échelle sur tout l'écran
        surface_leds = creer_surface_degrade(couleurs_affichees, mode_lisse)
        if mode_lisse:
            surface_etiree = pygame.transform.smoothscale(surface_leds, (largeur_ecran, hauteur_ecran))
        else:
            surface_etiree = pygame.transform.scale(surface_leds, (largeur_ecran, hauteur_ecran))

        ecran.blit(surface_etiree, (0, 0))

        # Recalcul du masque noir uniquement si un paramètre ou la taille a changé
        nouvelle_cle = (largeur_ecran, hauteur_ecran, masque_dir, masque_opacite, masque_etendue)
        if nouvelle_cle != cle_cache_masque:
            surface_masque = creer_masque_noir(
                (largeur_ecran, hauteur_ecran),
                masque_dir,
                masque_opacite,
                masque_etendue,
            )
            cle_cache_masque = nouvelle_cle

        if masque_dir != "desactive" and masque_opacite > 0.001 and surface_masque is not None:
            ecran.blit(surface_masque, (0, 0))

        if afficher_hud:
            dessiner_hud(
                ecran,
                police,
                {
                    "connecte": connecte,
                    "protocole": recepteur.protocole,
                    "hote": recepteur.hote,
                    "port": recepteur.port,
                    "nb_leds": nb_leds,
                    "fps": fps_rx,
                    "lisse": mode_lisse,
                    "lissage": facteur_lissage,
                    "masque_dir": masque_dir,
                    "masque_opacite": masque_opacite,
                    "masque_etendue": masque_etendue,
                },
            )

        pygame.display.flip()
        horloge.tick(60)

    pygame.quit()


def main():
    """Point d'entrée principal avec analyse des arguments CLI."""
    analyseur = argparse.ArgumentParser(
        description="Simulateur de ruban LED en dégradé plein écran pour HyperHDR."
    )
    analyseur.add_argument(
        "--host",
        default="0.0.0.0",
        help="Adresse IP d'écoute (défaut : 0.0.0.0)",
    )
    analyseur.add_argument(
        "--port",
        type=int,
        default=19446,
        help="Port UDP d'écoute (défaut : 19446 pour udpraw, 21324 pour wled)",
    )
    analyseur.add_argument(
        "--leds",
        type=int,
        default=60,
        help="Nombre initial de LED avant réception des premières trames (défaut : 60)",
    )
    analyseur.add_argument(
        "--protocol",
        choices=["udpraw", "wled"],
        default="udpraw",
        help="Protocole HyperHDR attendu : 'udpraw' ou 'wled' (défaut : udpraw)",
    )
    analyseur.add_argument(
        "--fullscreen",
        action="store_true",
        help="Démarrer directement en mode plein écran",
    )
    analyseur.add_argument(
        "--smoothing",
        type=float,
        default=0.75,
        help="Facteur de lissage temporel entre 0.0 (brut) et 0.95 (très doux) (défaut : 0.75)",
    )
    analyseur.add_argument(
        "--mask-dir",
        choices=["desactive", "haut", "bas", "gauche", "droite"],
        default="bas",
        help="Orientation du dégradé vers le noir opaque (défaut : bas)",
    )
    analyseur.add_argument(
        "--mask-opacity",
        type=float,
        default=100.0,
        help="Opacité maximale du noir en pourcentage de 0 à 100 (défaut : 100)",
    )
    analyseur.add_argument(
        "--mask-extent",
        type=float,
        default=50.0,
        help="Étendue du dégradé noir en pourcentage de l'écran de 5 à 100 (défaut : 50)",
    )

    args = analyseur.parse_args()

    recepteur = RecepteurUDP(
        hote=args.host,
        port=args.port,
        nb_leds_initial=args.leds,
        protocole=args.protocol,
    )

    try:
        recepteur.demarrer()
        print(f"[INFO] Écoute HyperHDR ({args.protocol}) démarrée sur {args.host}:{args.port}")
        lancer_interface(
            recepteur,
            plein_ecran_initial=args.fullscreen,
            facteur_lissage_initial=args.smoothing,
            masque_dir_initial=args.mask_dir,
            masque_opacite_initial=args.mask_opacity / 100.0,
            masque_etendue_initial=args.mask_extent / 100.0,
        )
    except OSError as erreur:
        print(f"[ERREUR] Impossible d'ouvrir le port UDP {args.port} : {erreur}")
    finally:
        recepteur.arreter()
        print("[INFO] Simulateur arrêté proprement.")


if __name__ == "__main__":
    main()
