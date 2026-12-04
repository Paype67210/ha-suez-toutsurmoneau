"""Coordinator for the Suez Eau integration in Home Assistant."""

import datetime
import logging
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import SuezEauClient
from .const import (
    DOMAIN,
    SCAN_INTERVAL_MINUTES,
    CONF_REF_CLIENT,
    CONF_PDS_ID,
    CONF_PRICE_M3,
)

_LOGGER = logging.getLogger(__name__)


class SuezEauCoordinator(DataUpdateCoordinator):
    """Coordinator to poll the Suez portal periodically."""

    def __init__(self, hass: HomeAssistant, client: SuezEauClient, entry: ConfigEntry = None):
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=datetime.timedelta(minutes=SCAN_INTERVAL_MINUTES),
        )
        self.client = client
        self.entry = entry

    async def _async_update_data(self) -> dict:
        """Fetch data from the Suez portal and persist refreshed ids."""
        try:
            data = await self.client.async_get_data()
            data["last_updated"] = datetime.datetime.now(datetime.timezone.utc)

            if self.entry is not None:
                new_data = {
                    **self.entry.data,
                    CONF_REF_CLIENT: self.client.ref_client,
                    CONF_PDS_ID: self.client.pds_id,
                    "customer_name": self.client.customer_name,
                    CONF_PRICE_M3: self.client.price_m3,
                }
                if new_data != self.entry.data:
                    self.hass.config_entries.async_update_entry(self.entry, data=new_data)
            return data
        except Exception as err:
            _LOGGER.exception("Error communicating with Suez portal: %s", err)
            raise UpdateFailed(f"Error communicating with Suez portal: {err}") from err
