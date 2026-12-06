#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Script de mise à jour incrémentale avec sauvegarde automatique et rollback
pour ajouter le filtre de dégradé vers le noir opaque (orientation, opacité, étendue).
"""

import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import sys

# Chemins principaux du projet
DOSSIER_PROJET = Path(__file__).resolve().parent
DOSSIER_SAUVEGARDES = DOSSIER_PROJET / ".backups"
FICHIER_CIBLE = "hyperhdr_led_simulator.py"

# Blocs de modification incrémentale (ancien bloc exact -> nouveau bloc)
PATCHS_INCREMENTAUX = [
    {
        "description": "Ajout de la génération du masque dégradé noir mise en cache",
        "ancien": '''def creer_surface_degrade(couleurs: list, lisse: bool) -> pygame.Surface:
    """
    Génère une surface contenant les X couleurs.
    En mode lissé, l'étirement matériel de Pygame produit un dégradé linéaire continu.
    """
    nb = max(1, len(couleurs))
    surface_base = pygame.Surface((nb, 1))
    for index, couleur in enumerate(couleurs):
        r, g, b = int(round(couleur[0])), int(round(couleur[1])), int(round(couleur[2]))
        surface_base.set_at((index, 0), (r, g, b))
    return surface_base''',
        "nouveau": '''def creer_surface_degrade(couleurs: list, lisse: bool) -> pygame.Surface:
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

    return masque''',
    },
    {
        "description": "Ajout des paramètres du masque noir et des raccourcis clavier dans le HUD",
        "ancien": '''    pourcentage_lissage = int(round(infos["lissage"] * 100))
    lignes = [
        f"Statut : {statut} ({infos['protocole'].upper()} sur {infos['hote']}:{infos['port']})",
        f"LED détectées : {infos['nb_leds']} | Réception : {infos['fps']:.1f} FPS | Lissage : {pourcentage_lissage}% | Rendu : {mode_rendu}",
        "Raccourcis : [F11/F] Plein écran | [+/-] Lissage | [G] Dégradé/Segments | [H] Masquer | [Échap] Quitter",
    ]''',
        "nouveau": '''    pourcentage_lissage = int(round(infos["lissage"] * 100))
    orientation_txt = infos["masque_dir"].capitalize()
    opacite_txt = int(round(infos["masque_opacite"] * 100))
    etendue_txt = int(round(infos["masque_etendue"] * 100))
    lignes = [
        f"Statut : {statut} ({infos['protocole'].upper()} sur {infos['hote']}:{infos['port']})",
        f"LED : {infos['nb_leds']} | Réception : {infos['fps']:.1f} FPS | Lissage : {pourcentage_lissage}% | Rendu : {mode_rendu}",
        f"Filtre noir : {orientation_txt} | Opacité : {opacite_txt}% | Étendue : {etendue_txt}%",
        "Raccourcis : [O] Orientation | [Haut/Bas] Opacité | [Gauche/Droite] Étendue | [+/-] Lissage",
        "Affichage : [F11/F] Plein écran | [G] Dégradé/Segments | [H] Masquer infos | [Échap] Quitter",
    ]''',
    },
    {
        "description": "Intégration de l'état, du cache et des contrôles du masque noir dans lancer_interface",
        "ancien": '''def lancer_interface(
    recepteur: RecepteurUDP,
    plein_ecran_initial: bool,
    facteur_lissage_initial: float,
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
                },
            )''',
        "nouveau": '''def lancer_interface(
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
            )''',
    },
    {
        "description": "Ajout des arguments CLI --mask-dir, --mask-opacity et --mask-extent",
        "ancien": '''    analyseur.add_argument(
        "--smoothing",
        type=float,
        default=0.75,
        help="Facteur de lissage temporel entre 0.0 (brut) et 0.95 (très doux) (défaut : 0.75)",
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
        )''',
        "nouveau": '''    analyseur.add_argument(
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
        )''',
    },
]


def appliquer_patch_incremental():
    """Vérifie les ancres, sauvegarde l'original et applique les patchs."""
    chemin_cible = DOSSIER_PROJET / FICHIER_CIBLE

    if not chemin_cible.exists():
        print(f"[ERREUR] Fichier cible introuvable : {chemin_cible}")
        sys.exit(1)

    contenu_original = chemin_cible.read_text(encoding="utf-8")
    contenu_modifie = contenu_original

    # Vérification stricte de chaque bloc avant toute écriture
    for index, patch in enumerate(PATCHS_INCREMENTAUX, start=1):
        if patch["ancien"] not in contenu_modifie:
            print(
                f"[ERREUR] Ancre introuvable pour l'étape {index} ({patch['description']}). "
                "Opération annulée sans modification."
            )
            sys.exit(1)
        contenu_modifie = contenu_modifie.replace(patch["ancien"], patch["nouveau"], 1)
        print(f"[PRÊT] Étape {index}/{len(PATCHS_INCREMENTAUX)} validée : {patch['description']}")

    # Création du dossier de sauvegarde horodaté
    horodatage = datetime.now().strftime("%Y%m%d_%H%M%S")
    dossier_backup = DOSSIER_SAUVEGARDES / horodatage
    dossier_backup.mkdir(parents=True, exist_ok=True)

    chemin_backup = dossier_backup / FICHIER_CIBLE
    shutil.copy2(chemin_cible, chemin_backup)

    manifeste = {
        "horodatage": horodatage,
        "fichiers_crees": [],
        "fichiers_modifies": [FICHIER_CIBLE],
    }
    chemin_manifeste = dossier_backup / "manifest.json"
    chemin_manifeste.write_text(
        json.dumps(manifeste, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"[BACKUP] Sauvegarde enregistrée dans {dossier_backup}")

    # Application effective sur le fichier cible
    chemin_cible.write_text(contenu_modifie, encoding="utf-8")
    print(f"[SUCCÈS] Patch appliqué à {FICHIER_CIBLE}.")


def executer_rollback(horodatage_cible: str = None):
    """Restaure le fichier cible depuis la dernière sauvegarde ou un horodatage donné."""
    if not DOSSIER_SAUVEGARDES.exists():
        print("[ERREUR] Aucun dossier .backups trouvé.")
        sys.exit(1)

    if horodatage_cible:
        dossier_backup = DOSSIER_SAUVEGARDES / horodatage_cible
    else:
        sauvegardes = sorted([d for d in DOSSIER_SAUVEGARDES.iterdir() if d.is_dir()])
        if not sauvegardes:
            print("[ERREUR] Aucune sauvegarde disponible.")
            sys.exit(1)
        dossier_backup = sauvegardes[-1]

    chemin_manifeste = dossier_backup / "manifest.json"
    if not chemin_manifeste.exists():
        print(f"[ERREUR] Manifeste introuvable dans {dossier_backup}.")
        sys.exit(1)

    manifeste = json.loads(chemin_manifeste.read_text(encoding="utf-8"))
    print(f"[ROLLBACK] Restauration depuis {dossier_backup.name}")

    for nom_relatif in manifeste.get("fichiers_crees", []):
        chemin_cible = DOSSIER_PROJET / nom_relatif
        if chemin_cible.exists():
            chemin_cible.unlink()
            print(f"[SUPPRIMÉ] {nom_relatif}")

    for nom_relatif in manifeste.get("fichiers_modifies", []):
        chemin_backup = dossier_backup / nom_relatif
        chemin_cible = DOSSIER_PROJET / nom_relatif
        if chemin_backup.exists():
            shutil.copy2(chemin_backup, chemin_cible)
            print(f"[RESTAURÉ] {nom_relatif}")

    print("[SUCCÈS] Rollback terminé.")


if __name__ == "__main__":
    analyseur = argparse.ArgumentParser(
        description="Patch incrémental avec sauvegarde et rollback."
    )
    analyseur.add_argument(
        "--rollback",
        nargs="?",
        const="DERNIER",
        default=None,
        help="Restaure la version précédente (optionnel : YYYYMMDD_HHMMSS)",
    )

    args = analyseur.parse_args()

    if args.rollback is not None:
        cible = None if args.rollback == "DERNIER" else args.rollback
        executer_rollback(cible)
    else:
        appliquer_patch_incremental()
