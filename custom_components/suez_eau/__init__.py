"""The Suez Eau integration setup."""

import logging
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import SuezEauClient
from .coordinator import SuezEauCoordinator
from .const import (
    DOMAIN,
    PLATFORMS,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_REF_CLIENT,
    CONF_PDS_ID,
    CONF_PRICE_M3,
    DEFAULT_PRICE_M3,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Suez Eau from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    session = async_get_clientsession(hass)
    client = SuezEauClient(
        session,
        entry.data[CONF_EMAIL],
        entry.data[CONF_PASSWORD],
        price_m3=float(entry.data.get(CONF_PRICE_M3, DEFAULT_PRICE_M3)),
        ref_client=entry.data.get(CONF_REF_CLIENT),
        pds_id=entry.data.get(CONF_PDS_ID),
        customer_name=entry.data.get("customer_name"),
    )

    coordinator = SuezEauCoordinator(hass, client, entry)
    await coordinator.async_config_entry_first_refresh()

    # Persiste les identifiants découverts et enrichit le titre de l'entrée
    new_title = client.get_entry_title()
    new_data = {
        **entry.data,
        CONF_REF_CLIENT: client.ref_client,
        CONF_PDS_ID: client.pds_id,
        "customer_name": client.customer_name,
    }
    if new_data != entry.data or entry.title != new_title:
        hass.config_entries.async_update_entry(entry, title=new_title, data=new_data)

    hass.data[DOMAIN][entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok


async def async_remove_config_entry_device(
    hass: HomeAssistant, config_entry: ConfigEntry, device_entry: "dr.DeviceEntry"
) -> bool:
    """Allow removing obsolete or deleted devices."""
    return True
