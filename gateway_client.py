from __future__ import annotations
import requests
from datetime import datetime, timezone
from typing import Optional
from kivy_garden.mapview import MapSource
from kivy.utils import platform

TILE_HOST = "192.168.0.101"
OSM_TILES_URL = f"http://{TILE_HOST}/osm_tiles/{{z}}/{{x}}/{{y}}.png"


class GatewayClient:
    def __init__(self, base_url: str = "http://localhost:8080", timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.timeout  = timeout
        self._session = requests.Session()

    def health_check(self) -> Optional[dict]:
        try:
            r = self._session.get(f"{self.base_url}/health", timeout=5)
            return r.json() if r.ok else None
        except Exception:
            return None

    def save_location(self, lat: float, lon: float, accuracy: float = 10.0) -> Optional[dict]:
        try:
            r = self._session.post(f"{self.base_url}/location", json={
                "latitude":  lat,
                "longitude": lon,
                "accuracy":  accuracy,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }, timeout=self.timeout)
            return r.json() if r.ok else None
        except Exception:
            return None

    def get_latest_location(self) -> Optional[dict]:
        try:
            r = self._session.get(f"{self.base_url}/location/latest", timeout=self.timeout)
            return r.json() if r.ok else None
        except Exception:
            return None

    def get_location_history(self, limit: int = 100, offset: int = 0) -> Optional[dict]:
        try:
            r = self._session.get(
                f"{self.base_url}/location/history",
                params={"limit": limit, "offset": offset},
                timeout=self.timeout
            )
            return r.json() if r.ok else None
        except Exception:
            return None

    def clear_location_history(self) -> Optional[dict]:
        try:
            r = self._session.delete(f"{self.base_url}/location/history", timeout=self.timeout)
            return r.json() if r.ok else None
        except Exception:
            return None

    def get_location_stats(self) -> Optional[dict]:
        try:
            r = self._session.get(f"{self.base_url}/location/stats", timeout=self.timeout)
            return r.json() if r.ok else None
        except Exception:
            return None

    def get_route(self,
                  start_lat: float, start_lon: float,
                  end_lat:   float, end_lon:   float,
                  routing_type: str = "fastest",
                  style_id: int = 1) -> Optional[dict]:
        try:
            r = self._session.post(f"{self.base_url}/route-map", json={
                "start_lat": start_lat, "start_lon": start_lon,
                "end_lat":   end_lat,   "end_lon":   end_lon,
                "routing_type": routing_type,
                "style_id": style_id
            }, timeout=self.timeout)
            return r.json() if r.ok else None
        except Exception:
            return None

    def get_route_from_current(self,
                               end_lat: float, end_lon: float,
                               routing_type: str = "fastest",
                               style_id: int = 1) -> Optional[dict]:
        try:
            r = self._session.post(
                f"{self.base_url}/route-from-current",
                params={"routing_type": routing_type},
                json={"lat": end_lat, "lon": end_lon},
                timeout=self.timeout
            )
            if r.status_code == 404:
                return None
            return r.json() if r.ok else None
        except Exception:
            return None

    def get_places_in_area(self,
                           lat: float, lon: float,
                           size: str = "medium",
                           shape: str = "circle",
                           category: Optional[str] = None) -> Optional[dict]:
        try:
            r = self._session.post(f"{self.base_url}/places-in-area", json={
                "center_lat": lat, "center_lon": lon,
                "size":       size,
                "shape":      shape,
                "category":   category
            }, timeout=self.timeout)
            return r.json() if r.ok else None
        except Exception:
            return None

    def get_place_with_route(self,
                             place_id:  int,
                             start_lat: float, start_lon: float,
                             routing_type: str = "fastest",
                             style_id: int = 1) -> Optional[dict]:
        try:
            r = self._session.post(f"{self.base_url}/places-with-route", json={
                "place_id":     place_id,
                "start_lat":    start_lat,
                "start_lon":    start_lon,
                "routing_type": routing_type,
                "style_id":     style_id
            }, timeout=self.timeout)
            return r.json() if r.ok else None
        except Exception:
            return None

    def navigate_in_area(self,
                         lat: float, lon: float,
                         size:     str = "medium",
                         shape:    str = "circle",
                         category: Optional[str] = None,
                         routing_type: str = "fastest") -> Optional[dict]:
        try:
            r = self._session.post(f"{self.base_url}/navigate-in-area", json={
                "center_lat":   lat,
                "center_lon":   lon,
                "size":         size,
                "shape":        shape,
                "category":     category,
                "routing_type": routing_type
            }, timeout=self.timeout)
            return r.json() if r.ok else None
        except Exception:
            return None

    def get_map_style(self, style_id: int = 1) -> Optional[dict]:
        try:
            r = self._session.get(
                f"{self.base_url}/maps/styles/{style_id}", timeout=self.timeout
            )
            return r.json() if r.ok else None
        except Exception:
            return None

    def tiles_url_template(self) -> str:
        return f"{self.base_url}/maps/tiles/{{z}}/{{x}}/{{y}}.mvt"

    def get_map_source(self) -> MapSource:
        return MapSource(
            url=OSM_TILES_URL,
            min_zoom=1,
            max_zoom=20,
            tile_size=256,
            attribution="© OpenStreetMap contributors"
        )

    def close(self):
        self._session.close()