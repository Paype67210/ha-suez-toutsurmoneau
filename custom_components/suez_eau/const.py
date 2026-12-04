"""Constants for the Suez Eau integration."""

DOMAIN = "suez_eau"
PLATFORMS = ["sensor"]

CONF_EMAIL = "email"
CONF_PASSWORD = "password"
CONF_REF_CLIENT = "ref_client"
CONF_PDS_ID = "pds_id"
CONF_PRICE_M3 = "price_m3"

DEFAULT_NAME = "Suez Eau"
SCAN_INTERVAL_MINUTES = 60

# Tarif TTC indicatif (€/m³) utilisé pour estimer les coûts si le portail ne
# fournit pas le tarif réel ; modifiable dans le config flow.
DEFAULT_PRICE_M3 = 4.0
