"""Config flow for the Suez Eau integration (portail www.toutsurmoneau.fr)."""

import logging
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import SuezEauClient, AuthenticationFailedException
from .const import (
    DOMAIN,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_REF_CLIENT,
    CONF_PDS_ID,
    CONF_PRICE_M3,
    DEFAULT_PRICE_M3,
)

_LOGGER = logging.getLogger(__name__)


class SuezEauConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Suez Eau."""

    VERSION = 1

    def __init__(self):
        self._email = None
        self._password = None
        self._price_m3 = DEFAULT_PRICE_M3
        self._client: SuezEauClient = None

    async def async_step_user(self, user_input=None):
        """Step 1: email + mot de passe du portail Suez + tarif manuel (€/m³)."""
        errors = {}

        if user_input is not None:
            self._email = user_input[CONF_EMAIL]
            self._password = user_input[CONF_PASSWORD]
            self._price_m3 = float(user_input.get(CONF_PRICE_M3, DEFAULT_PRICE_M3))

            await self.async_set_unique_id(self._email.lower())
            self._abort_if_unique_id_configured()

            session = async_get_clientsession(self.hass)
            self._client = SuezEauClient(
                session, self._email, self._password, price_m3=self._price_m3
            )

            try:
                await self._client.authenticate()
                info = self._client.get_account_summary()
                fluide = str(info.get("meter_fluide") or "")
                if fluide and fluide.upper() not in ("EAUF", "EAU", "WATER"):
                    # cette intégration ne gère que les compteurs d'eau
                    return self.async_abort(reason="not_water_meter")
                return await self.async_step_account_info()
            except AuthenticationFailedException as err:
                _LOGGER.warning("Authentication failed: %s", err)
                if "captcha" in str(err).lower():
                    errors["base"] = "captcha_required"
                else:
                    errors["base"] = "invalid_auth"
            except Exception as err:
                _LOGGER.exception("Unexpected exception during login: %s", err)
                errors["base"] = "cannot_connect"

        schema = vol.Schema(
            {
                vol.Required(CONF_EMAIL): str,
                vol.Required(CONF_PASSWORD): str,
                vol.Optional(CONF_PRICE_M3, default=DEFAULT_PRICE_M3): vol.Coerce(float),
            }
        )

        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_account_info(self, user_input=None):
        """Dernière étape: récapitulatif avant création de l'entrée."""
        if user_input is not None:
            data = {
                CONF_EMAIL: self._email,
                CONF_PASSWORD: self._password,
                CONF_PRICE_M3: self._price_m3,
                CONF_REF_CLIENT: self._client.ref_client,
                CONF_PDS_ID: self._client.pds_id,
                "customer_name": self._client.customer_name,
            }
            return self.async_create_entry(title=self._client.get_entry_title(), data=data)

        info = self._client.get_account_summary()
        placeholders = {
            "customer_name": str(info["customer_name"]),
            "email": str(info["email"]),
            "pdl": str(info["pdl"]),
            "address": str(info["address"]),
            "meter_matricule": str(info.get("meter_matricule") or ""),
            "tariff": str(info["tariff"]),
            "price_m3": str(info.get("price_m3") or self._price_m3),
        }
        return self.async_show_form(
            step_id="account_info",
            data_schema=vol.Schema({}),
            description_placeholders=placeholders,
        )
