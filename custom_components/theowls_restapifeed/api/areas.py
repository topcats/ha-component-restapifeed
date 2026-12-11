"""Area lookup API views."""

from __future__ import annotations

import logging

from aiohttp import web

from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry,
    device_registry,
    entity_registry,
    floor_registry,
    label_registry,
)
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView

from .devices import _entity_data
from .floors import SENSOR_LABEL_DOMAINS

_LOGGER = logging.getLogger(__name__)



def _area_entities(hass: HomeAssistant, area_id: str):
    """Index enabled entities and sensor IDs for an area."""
    devices = device_registry.async_get(hass)
    entities = entity_registry.async_get(hass)
    sensorlist = {label: None for label in SENSOR_LABEL_DOMAINS}
    direct_entries = sorted(
        entity_registry.async_entries_for_area(entities, area_id),
        key=lambda entry: entry.entity_id,
    )

    # Grab Devices for the area
    devicelist = sorted(
        device_registry.async_entries_for_area(devices, area_id),
        key=lambda item: item.id,
    )

    # Setup Return
    entitylist = []
    seen_entity_ids = set()
    # Select Sensors from Devices
    for device in devicelist:
        # Grab entities from Device, and add to the entity list if enabled
        device_entries = sorted(
            entity_registry.async_entries_for_device(entities, device.id),
            key=lambda entry: entry.entity_id,
        )
        for entry in device_entries:
            if entry.disabled_by is None:
                entitylist.append(entry.entity_id)
                seen_entity_ids.add(entry.entity_id)

        # Loop round the Sensor Labels
        for label, domain in SENSOR_LABEL_DOMAINS.items():
            matching_entities = sorted(
                (
                    entry
                    for entry in device_entries
                    if entry.domain == domain and entry.disabled_by is None and label in entry.labels
                ),
                key=lambda entry: entry.entity_id,
            )
            if matching_entities:
                sensorlist[label] = matching_entities[0].entity_id

    # Add entities assigned directly to the area, such as automations, scenes,
    # and scripts, which do not belong to a device.
    for entry in direct_entries:
        if entry.disabled_by is None and entry.entity_id not in seen_entity_ids:
            entitylist.append(entry.entity_id)
            seen_entity_ids.add(entry.entity_id)

        for label, domain in SENSOR_LABEL_DOMAINS.items():
            if (
                entry.domain == domain
                and entry.disabled_by is None
                and label in entry.labels
            ):
                sensorlist[label] = entry.entity_id

    # Return the device list and sensor list (simple sort) for the area
    entitylist = sorted(
        entitylist,
        key=lambda item: item.casefold(),
    )
    return entitylist, sensorlist



def _area_data(area, floors) -> dict[str, object]:
    """Return area registry details, including its floor when assigned."""
    floor = floors.floors.get(area.floor_id) if area.floor_id else None
    return {
        "id": area.id,
        "name": area.name,
        "icon": area.icon,
        "picture": area.picture,
        "floor": (
            {
                "id": floor.floor_id,
                "name": floor.name,
                "level": floor.level,
            }
            if floor
            else None
        ),
    }



class RestApiFeedAreaList(HomeAssistantView):
    """Return all areas with their entity IDs."""

    url = "/api/restapifeed/areas"
    name = "api:restapifeed:areas"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        """Return area registry data and entity IDs as JSON."""
        _LOGGER.info("TheOwls RESTAPI feed: Areas API called")

        # Read the registries
        hass = request.app[KEY_HASS]
        areas = area_registry.async_get(hass)
        floors = floor_registry.async_get(hass)

        result = []
        for area in sorted(
            areas.areas.values(), key=lambda item: item.name.casefold()
        ):
            areaentitiyids, areasensorids = _area_entities(hass, area.id)
            area_data = _area_data(area, floors)
            area_data["sensors"] = areasensorids
            area_data["entity_ids"] = areaentitiyids
            result.append(area_data)

        return self.json({"areas": result})



class RestApiFeedAreaItem(HomeAssistantView):
    """Return one area with full data for its entities."""

    url = "/api/restapifeed/areas/{area_id}"
    name = "api:restapifeed:areas:item"
    requires_auth = True

    async def get(self, request: web.Request, area_id: str) -> web.Response:
        """Return one area and its entities as JSON."""
        _LOGGER.info(
            "TheOwls RESTAPI feed: Area API called. Area ID: %s", area_id
        )

        # Read the registries and look up the area, fail if not found
        hass = request.app[KEY_HASS]
        areas = area_registry.async_get(hass)
        area = areas.areas.get(area_id)
        if area is None:
            raise web.HTTPNotFound()

        devices = device_registry.async_get(hass)
        entities = entity_registry.async_get(hass)
        floors = floor_registry.async_get(hass)
        labels = label_registry.async_get(hass)

        # Get Main Data for the Area, plus its Sensors and Entities
        areaentitiyids, areasensorids = _area_entities(hass, area.id)
        area_data = _area_data(area, floors)
        area_data["sensors"] = areasensorids
        area_data["entities"] = [
            _entity_data(hass, entities.entities.get(entryid), devices, areas, labels)
            for entryid in areaentitiyids
        ]

        # Sort the entities by friendly name, and return
        area_data["entities"] = sorted(
            area_data["entities"],
            key=lambda item: item["friendly_name"],
        )
        return self.json(area_data)
