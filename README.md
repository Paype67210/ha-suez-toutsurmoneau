<p align="center">
  <img src="icon.png" width="128" height="128" alt="Logo Suez Eau x Home Assistant" />
</p>

<h1 align="center">Tout sur mon Eau (Suez) - Intégration Home Assistant</h1>

<p align="center">
  <a href="https://github.com/hacs/default"><img src="https://img.shields.io/badge/HACS-Custom-orange.svg" alt="HACS" /></a>
  <a href="https://opensource.org/licenses/MIT"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
</p>

Intégration Home Assistant permettant de récupérer automatiquement les index, consommations et coûts estimés de votre **compteur d'eau communicant** depuis le portail **« Tout sur mon eau »** de **Suez** : `https://www.toutsurmoneau.fr`.

## Prérequis

- Un compteur d'eau communicant raccordé au réseau Suez.
- Un compte sur [www.toutsurmoneau.fr](https://www.toutsurmoneau.fr) (email + mot de passe).

## Données remontées

Les identifiants d'entités sont générés automatiquement au format `sensor.<pasc>_<nom_capteur>`.

| Nom de l'entité | Unité | Description |
| :--- | :---: | :--- |
| **Index de consommation** | `m³` | Index du compteur d'eau (compatible tableau de bord Énergie, device class `water`) |
| **Consommation dernier relevé** | `m³` | Consommation de la dernière période relevée |
| **Coût dernier relevé** | `€` | Coût estimé de la dernière période (TTC) |
| **Consommation du mois** | `m³` | Cumul consommé depuis le début du mois (historique mensuel en attributs) |
| **Coût du mois** | `€` | Dépense cumulée du mois en cours (TTC) |
| **Estimation fin de mois** | `m³` | Projection de la consommation totale à la fin du mois |
| **Facture estimée fin de mois** | `€` | Montant estimé de la prochaine facture |
| **Dernier relevé** | — | Horodatage du dernier relevé du compteur |
| **Titulaire du compte** | — | Nom du titulaire + métadonnées du compte en attributs |
| **Point de livraison** | — | Numéro de point de livraison |
| **Adresse de raccordement** | — | Adresse postale du point de livraison |
| **Dernière synchronisation** | — | Date et heure du dernier rafraîchissement réussi |

> Cette intégration ne gère que les **compteurs d'eau communicants** de Suez.

## Installation

### Via HACS (recommandé)

1. Ouvrez **HACS** > **Intégrations**.
2. Menu « ⋮ » > **Dépôts personnalisés**, ajoutez l'URL de ce dépôt, catégorie **Intégration**.
3. Téléchargez la dernière version et **redémarrez Home Assistant**.

### Manuelle

1. Copiez le dossier `custom_components/suez_eau` dans `/config/custom_components/`.
2. Redémarrez Home Assistant.

## Configuration

1. **Paramètres** > **Appareils et services** > **Ajouter une intégration** > recherchez **Suez Eau**.
2. Saisissez l'**email** et le **mot de passe** de votre compte toutsurmoneau.fr, ainsi que votre **tarif (€/m³ TTC)** utilisé pour l'estimation des coûts.
3. Validez : le point de livraison et le point de service sont découverts automatiquement, l'appareil et ses capteurs sont créés.

> Les identifiants restent stockés localement dans Home Assistant. L'authentification utilise le flux OAuth2 PKCE du portail (aucun 2FA) ; le jeton (~1 h) est renouvelé automatiquement par re-authentification.

## Configuration du tableau de bord Énergie

1. **Paramètres** > **Tableaux de bord** > **Énergie** > section **Eau** > **Ajouter une consommation d'eau**.
2. Choisissez le capteur **Index de consommation** (`sensor.<pasc>_index_de_consommation`, unité `m³`).

## Mentions légales & Avertissements

- **Projet non officiel** : développement communautaire indépendant de Suez.
- **Marques** : « Suez », « Tout sur mon eau » sont des marques de leurs propriétaires respectifs, utilisées à des fins d'identification technique.
- **Vie privée** : les échanges s'effectuent directement entre votre instance Home Assistant et les serveurs de Suez. Aucun serveur intermédiaire.

## Licence

Distribué sous licence **MIT**. Voir [LICENSE](LICENSE).
