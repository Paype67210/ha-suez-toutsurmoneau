"""Sensor platform for the Suez Eau integration."""

import datetime
import logging
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .client import _parse_iso_date
from .const import DOMAIN
from .coordinator import SuezEauCoordinator

_LOGGER = logging.getLogger(__name__)

PORTAL_URL = "https://www.toutsurmoneau.fr/"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Suez Eau sensors from a config entry."""
    coordinator: SuezEauCoordinator = hass.data[DOMAIN][entry.entry_id]

    site_id = coordinator.client.pds_id or coordinator.client.ref_client or entry.entry_id
    summary = coordinator.data.get("account_summary") or coordinator.client.get_account_summary()
    pdl = summary.get("pdl", site_id)

    device_info = DeviceInfo(
        identifiers={(DOMAIN, site_id)},
        name=f"Compteur eau communicant ({pdl})",
        manufacturer="Suez",
        model="Compteur d'eau communicant",
        configuration_url=PORTAL_URL,
    )

    entities = [
        SuezAccountHolderSensor(coordinator, entry, device_info),
        SuezPDLSensor(coordinator, entry, device_info),
        SuezAddressSensor(coordinator, entry, device_info),
        SuezLastUpdateSensor(coordinator, entry, device_info),
        SuezWaterIndexSensor(coordinator, entry, device_info),
        SuezDailySensor(coordinator, entry, device_info),
        SuezDailyCostSensor(coordinator, entry, device_info),
        SuezMonthlySensor(coordinator, entry, device_info),
        SuezMonthlyCostSensor(coordinator, entry, device_info),
        SuezForecastSensor(coordinator, entry, device_info),
        SuezForecastCostSensor(coordinator, entry, device_info),
        SuezLastReleveSensor(coordinator, entry, device_info),
        SuezPriceSensor(coordinator, entry, device_info, hass.config.currency),
    ]

    async_add_entities(entities)


class SuezBaseSensor(CoordinatorEntity, SensorEntity):
    """Base class for Suez Eau sensors."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SuezEauCoordinator, entry: ConfigEntry, device_info: DeviceInfo):
        super().__init__(coordinator)
        self._entry = entry
        self._site_id = coordinator.client.pds_id or coordinator.client.ref_client or entry.entry_id
        self._attr_device_info = device_info

    def _summary(self) -> dict:
        return self.coordinator.data.get("account_summary") or self.coordinator.client.get_account_summary()

    def _get_latest_valid_daily(self) -> dict:
        """Return the most recent daily consumption item with a value."""
        consumptions = self.coordinator.data.get("daily", {}).get("consumptions", [])
        if not consumptions:
            return {}
        for item in reversed(consumptions):
            total = item.get("waterMeter", {}).get("total")
            if total is not None:
                return item
        return consumptions[-1]


# =========================================================================
# Diagnostic sensors
# =========================================================================

class SuezAccountHolderSensor(SuezBaseSensor):
    """Account holder name and contract metadata."""

    _attr_name = "Titulaire du compte"
    _attr_icon = "mdi:account-badge-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_titulaire"

    @property
    def native_value(self):
        return self._summary().get("customer_name")

    @property
    def extra_state_attributes(self):
        s = self._summary()
        return {
            "titulaire": s.get("customer_name"),
            "email": s.get("email"),
            "reference_client": s.get("ref_client"),
            "point_de_livraison": s.get("pdl"),
            "adresse": s.get("address"),
            "type_compteur": s.get("meter_type"),
            "matricule_compteur": s.get("meter_matricule"),
            "fluide": s.get("meter_fluide"),
            "contrat": s.get("tariff"),
            "tarif_eur_m3": s.get("price_m3"),
        }


class SuezPDLSensor(SuezBaseSensor):
    """Point de livraison eau."""

    _attr_name = "Point de livraison"
    _attr_icon = "mdi:identifier"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_pdl_id"

    @property
    def native_value(self):
        return self._summary().get("pdl")


class SuezAddressSensor(SuezBaseSensor):
    """Physical address of the meter."""

    _attr_name = "Adresse de raccordement"
    _attr_icon = "mdi:map-marker-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_meter_address"

    @property
    def native_value(self):
        return self._summary().get("address")


class SuezLastUpdateSensor(SuezBaseSensor):
    """Last successful synchronization with the Suez portal."""

    _attr_name = "Dernière synchronisation"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:clock-check-outline"

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_last_sync"

    @property
    def native_value(self):
        return self.coordinator.data.get("last_updated")


class SuezLastReleveSensor(SuezBaseSensor):
    """Timestamp of the latest meter reading."""

    _attr_name = "Dernier relevé"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:gauge"

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_last_releve"

    @property
    def native_value(self):
        val = _parse_iso_date(self.coordinator.data.get("last_releve"))
        if val is not None and val.tzinfo is None:
            val = val.replace(tzinfo=datetime.timezone.utc)
        return val


# =========================================================================
# Water sensors (compteur d'eau communicant)
# =========================================================================

class SuezWaterIndexSensor(SuezBaseSensor):
    """Cumulative water meter index (m³) — compatible tableau de bord Énergie (eau)."""

    _attr_name = "Index de consommation"
    _attr_device_class = SensorDeviceClass.WATER
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_water_index"

    def _latest(self) -> dict:
        idx = self.coordinator.data.get("water_indexes", {}).get("indexes", [])
        return idx[-1] if idx else {}

    @property
    def native_value(self):
        latest = self._latest()
        val = latest.get("volumeIndex", latest.get("index"))
        return round(float(val), 3) if val is not None else None

    @property
    def extra_state_attributes(self):
        latest = self._latest()
        if not latest:
            return {}
        return {
            "date_releve": latest.get("date"),
            "type_releve": latest.get("type"),
        }


# =========================================================================
# Consumption & cost sensors (m³ / €)
# =========================================================================

class SuezDailySensor(SuezBaseSensor):
    """Consumption of the latest meter reading period (m³)."""

    _attr_name = "Consommation dernier relevé"
    _attr_device_class = SensorDeviceClass.WATER
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_conso_dernier_releve"

    @property
    def native_value(self):
        item = self._get_latest_valid_daily()
        if not item:
            return None
        total = item.get("waterMeter", {}).get("total")
        return round(total, 3) if total is not None else None

    @property
    def extra_state_attributes(self):
        item = self._get_latest_valid_daily()
        if not item:
            return {}
        return {
            "date": item.get("period", {}).get("startTime"),
            "nature": item.get("nature"),
        }


class SuezDailyCostSensor(SuezBaseSensor):
    """Cost of the latest meter reading period."""

    _attr_name = "Coût dernier relevé"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "EUR"

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_cost_dernier_releve"

    @property
    def native_value(self):
        item = self._get_latest_valid_daily()
        if not item:
            return None
        cost = item.get("cost", {}).get("total")
        return round(cost, 2) if cost is not None else None


class SuezMonthlySensor(SuezBaseSensor):
    """Consumption of the current month (m³)."""

    _attr_name = "Consommation du mois"
    _attr_device_class = SensorDeviceClass.WATER
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_conso_mois"

    @property
    def native_value(self):
        consumptions = self.coordinator.data.get("monthly", {}).get("consumptions", [])
        if not consumptions:
            return None
        return round(consumptions[-1].get("waterMeter", {}).get("total", 0.0), 3)

    @property
    def extra_state_attributes(self):
        history = self.coordinator.data.get("water_history") or []
        if not history:
            return {}
        return {
            "historique_m3": [
                {"mois": f"{m['annee']}-{m['mois']:02d}", "m3": m["volume"], "origine": m.get("origine")}
                for m in history[-24:]
            ]
        }


class SuezMonthlyCostSensor(SuezBaseSensor):
    """Cost of the current month."""

    _attr_name = "Coût du mois"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "EUR"

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_cost_mois"

    @property
    def native_value(self):
        consumptions = self.coordinator.data.get("monthly", {}).get("consumptions", [])
        if not consumptions:
            return None
        return round(consumptions[-1].get("cost", {}).get("total", 0.0), 2)


class SuezForecastSensor(SuezBaseSensor):
    """Estimated consumption at month end (m³)."""

    _attr_name = "Estimation fin de mois"
    _attr_device_class = SensorDeviceClass.WATER
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_forecast_volume"

    @property
    def native_value(self):
        fc = self.coordinator.data.get("forecast", {})
        return round(fc.get("volume", 0.0), 3)


class SuezForecastCostSensor(SuezBaseSensor):
    """Estimated bill at month end."""

    _attr_name = "Facture estimée fin de mois"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "EUR"

    def __init__(self, coordinator, entry, device_info):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_forecast_bill"

    @property
    def native_value(self):
        fc = self.coordinator.data.get("forecast", {})
        return round(fc.get("cost", 0.0), 2)


class SuezPriceSensor(SuezBaseSensor):
    """Tarif de l'eau (€/m³) remonté par le portail Suez.

    Utilisable comme « prix basé sur une entité » dans la source Eau du
    tableau de bord Énergie (entity_energy_price).
    """

    _attr_name = "Tarif de l'eau"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_icon = "mdi:currency-eur"

    def __init__(self, coordinator, entry, device_info, currency: str = "EUR"):
        super().__init__(coordinator, entry, device_info)
        self._attr_unique_id = f"{self._site_id}_tarif_m3"
        self._attr_native_unit_of_measurement = f"{currency}/{UnitOfVolume.CUBIC_METERS}"

    @property
    def native_value(self):
        price = self._summary().get("price_m3")
        return round(float(price), 4) if price is not None else None
