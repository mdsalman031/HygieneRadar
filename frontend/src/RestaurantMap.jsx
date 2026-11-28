import { useCallback, useEffect, useRef, useState } from "react";
import L from "leaflet";
import { MapContainer, Marker, TileLayer, ZoomControl, useMap } from "react-leaflet";
import MarkerClusterModule from "@changey/react-leaflet-markercluster";
import "leaflet/dist/leaflet.css";
import "@changey/react-leaflet-markercluster/dist/styles.min.css";

const HYDERABAD_CENTER = [17.385, 78.4867];
const MarkerClusterGroup = MarkerClusterModule.default || MarkerClusterModule;

function markerIcon(restaurant) {
  const safeColour = {
    green: "#4f8c62",
    yellow: "#b68b28",
    orange: "#c76a39",
    red: "#b95749",
    slate: "#64748b",
  }[restaurant.risk_colour] || "#64748b";
  const score = restaurant.risk_score == null
    ? "Not scored"
    : `${formatScore(restaurant.risk_score)} / 100`;
  const locationLabels = {
    approximate: "Approximate neighborhood",
    exact: "Verified location",
    unknown: "Location unverified",
  };
  const locationLabel = restaurant.risk_score_basis === "provisional"
    ? "Provisional signal"
    : locationLabels[restaurant.location_precision] || "Location unverified";
  return L.divIcon({
    className: "risk-marker",
    html: `
      <span class="restaurant-map-marker" style="--marker-colour:${safeColour}">
        <b class="restaurant-map-score">${score}</b>
        <small class="restaurant-map-location">${locationLabel}</small>
        <svg class="restaurant-map-building" viewBox="0 0 48 42" aria-hidden="true">
          <path d="M5 18h38v20H5z" fill="#fff" stroke="#315742" stroke-width="2"/>
          <path d="M3 17 8 6h32l5 11H3Z" fill="#dcebdc" stroke="#315742" stroke-width="2" stroke-linejoin="round"/>
          <path d="M8 8h32l2.4 5H5.7L8 8Z" fill="#7fae83"/>
          <path d="M7 14h34l2 4H5l2-4Z" fill="#f3f8f1"/>
          <path d="M19 25h10v13H19z" fill="#a9c7aa" stroke="#315742" stroke-width="1.5"/>
          <path d="M10 24h6v6h-6zM32 24h6v6h-6z" fill="#e1eee0" stroke="#315742" stroke-width="1.5"/>
          <path d="M23 2h2v5h-2z" fill="#315742"/>
        </svg>
      </span>
    `,
    iconSize: [110, 88],
    iconAnchor: [55, 81],
  });
}

function MapView({ focusedRestaurant, resetToken, restaurants }) {
  const map = useMap();
  const fitted = useRef(false);

  const fitRestaurants = useCallback(() => {
    const mappedRestaurants = restaurants.filter(hasCoordinates);
    if (mappedRestaurants.length > 0) {
      const bounds = L.latLngBounds(mappedRestaurants.map(mapPosition));
      map.fitBounds(bounds, { padding: [55, 55], maxZoom: 12, animate: true });
    } else {
      map.flyTo(HYDERABAD_CENTER, 12, { duration: 0.65 });
    }
  }, [map, restaurants]);

  useEffect(() => {
    if (restaurants.length > 0 && !fitted.current) {
      fitRestaurants();
      fitted.current = true;
    }
  }, [fitRestaurants, restaurants]);

  useEffect(() => {
    if (focusedRestaurant && hasCoordinates(focusedRestaurant)) {
      map.flyTo(
        mapPosition(focusedRestaurant),
        focusedRestaurant.location_precision === "approximate" ? 14 : 16,
        {
        duration: 0.65,
        },
      );
    }
  }, [focusedRestaurant, map]);

  useEffect(() => {
    if (resetToken > 0) fitRestaurants();
  }, [fitRestaurants, resetToken]);

  return null;
}

function hasCoordinates(restaurant) {
  const latitude = restaurant?.lat;
  const longitude = restaurant?.lng;
  return (
    latitude !== null &&
    latitude !== undefined &&
    longitude !== null &&
    longitude !== undefined &&
    Number.isFinite(Number(latitude)) &&
    Number.isFinite(Number(longitude)) &&
    Number(latitude) >= -90 &&
    Number(latitude) <= 90 &&
    Number(longitude) >= -180 &&
    Number(longitude) <= 180
  );
}

function mapPosition(restaurant) {
  return [Number(restaurant.lat), Number(restaurant.lng)];
}

function formatDate(value) {
  if (!value) return "No inspection date available";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "No inspection date available"
    : date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function formatScore(value) {
  const score = Number(value);
  return Number.isInteger(score) ? String(score) : score.toFixed(1);
}

export default function RestaurantMap({ apiBaseUrl, onOpenRestaurant }) {
  const [restaurants, setRestaurants] = useState([]);
  const [unlocatedRestaurants, setUnlocatedRestaurants] = useState([]);
  const [selected, setSelected] = useState(null);
  const [search, setSearch] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [resetToken, setResetToken] = useState(0);
  const [showLegend, setShowLegend] = useState(true);

  const loadMap = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [mapResponse, restaurantResponse] = await Promise.all([
        fetch(`${apiBaseUrl}/restaurants/map`),
        fetch(`${apiBaseUrl}/restaurants/?limit=100`),
      ]);
      const [mapPayload, restaurantPayload] = await Promise.all([
        mapResponse.json().catch(() => null),
        restaurantResponse.json().catch(() => null),
      ]);
      if (!mapResponse.ok) {
        throw new Error(typeof mapPayload?.detail === "string" ? mapPayload.detail : "Unable to load map locations.");
      }
      if (!restaurantResponse.ok) {
        throw new Error(typeof restaurantPayload?.detail === "string" ? restaurantPayload.detail : "Unable to load restaurant records.");
      }
      setRestaurants(Array.isArray(mapPayload) ? mapPayload.filter(hasCoordinates) : []);
      setUnlocatedRestaurants(
        Array.isArray(restaurantPayload)
          ? restaurantPayload.filter((restaurant) => !hasCoordinates({
              lat: restaurant.latitude,
              lng: restaurant.longitude,
            }))
          : [],
      );
    } catch (requestError) {
      setError(requestError.message || "Unable to load map data.");
    } finally {
      setLoading(false);
    }
  }, [apiBaseUrl]);

  useEffect(() => {
    loadMap();
  }, [loadMap]);

  useEffect(() => {
    const term = search.trim();
    if (!term) {
      setSearchResults([]);
      setSearchError("");
      setSearchLoading(false);
      return undefined;
    }

    const controller = new AbortController();
    const timeout = window.setTimeout(async () => {
      setSearchLoading(true);
      setSearchError("");
      try {
        const response = await fetch(
          `${apiBaseUrl}/restaurants/search?q=${encodeURIComponent(term)}&limit=6`,
          { signal: controller.signal },
        );
        const payload = await response.json().catch(() => null);
        if (!response.ok) {
          throw new Error(typeof payload?.detail === "string" ? payload.detail : "Unable to search restaurants.");
        }
        setSearchResults(Array.isArray(payload) ? payload : []);
      } catch (requestError) {
        if (requestError.name !== "AbortError") {
          setSearchError(requestError.message || "Unable to search restaurants.");
        }
      } finally {
        if (!controller.signal.aborted) setSearchLoading(false);
      }
    }, 300);

    return () => {
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [apiBaseUrl, search]);

  const selectRestaurant = (restaurant) => {
    setSelected(restaurant);
    setSearch("");
    setSearchResults([]);
    onOpenRestaurant(restaurant);
  };

  return (
    <div className="restaurant-map" aria-label="Interactive restaurant risk map">
      <div className="map-toolbar">
        <div className="map-search-wrap">
          <label className="map-search">
            <span className="sr-only">Search restaurants on the map</span>
            <input
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setSearchResults([]);
                setSearchError("");
              }}
              placeholder="Search saved restaurant records"
              aria-expanded={searchResults.length > 0}
              aria-controls="map-search-results"
            />
          </label>
          {(searchLoading || searchError || searchResults.length > 0 || (search.trim() && !searchLoading)) && (
            <ul className="map-search-results" id="map-search-results" role="listbox">
              {searchLoading && <li className="map-search-message">Searching…</li>}
              {searchError && <li className="map-search-message" role="alert">{searchError}</li>}
              {!searchLoading && !searchError && searchResults.length === 0 && (
                <li className="map-search-message">No restaurants found.</li>
              )}
              {searchResults.map((restaurant) => (
                <li key={restaurant.id}>
                  <button type="button" onClick={() => selectRestaurant(restaurant)}>
                    <b>{restaurant.name}</b>
                    <span>{[restaurant.address, restaurant.city].filter(Boolean).join(", ")}</span>
                    <small>
                      {restaurant.risk_score == null
                        ? "Risk score: Data not available"
                        : `${restaurant.risk_score_basis === "provisional" ? "Provisional signal" : "Risk score"}: ${formatScore(restaurant.risk_score)} / 100`}
                    </small>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <button className="map-reset" type="button" onClick={() => {
          setSelected(null);
          setResetToken((token) => token + 1);
        }}>
          Reset view
        </button>
        <button className="map-refresh" type="button" onClick={loadMap} disabled={loading}>
          {loading ? "Loading…" : "Refresh data"}
        </button>
        <button className="map-legend-toggle" type="button" onClick={() => setShowLegend((visible) => !visible)}>
          {showLegend ? "Hide legend" : "Show legend"}
        </button>
      </div>

      <MapContainer
        center={HYDERABAD_CENTER}
        zoom={12}
        minZoom={8}
        maxZoom={19}
        scrollWheelZoom
        zoomControl={false}
        className="map-canvas"
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <ZoomControl position="bottomright" />
        <MapView focusedRestaurant={selected} resetToken={resetToken} restaurants={restaurants} />
        <MarkerClusterGroup chunkedLoading disableClusteringAtZoom={14} maxClusterRadius={40}>
          {restaurants.map((restaurant) => (
            <Marker
              key={restaurant.id}
              position={mapPosition(restaurant)}
              icon={markerIcon(restaurant)}
              title={restaurant.name}
              eventHandlers={{ click: () => selectRestaurant(restaurant) }}
            />
          ))}
        </MarkerClusterGroup>
      </MapContainer>

      {loading && (
        <div className="map-status" role="status"><span className="loader" /> Loading restaurant locations…</div>
      )}
      {error && (
        <div className="map-status map-status-error" role="alert">
          <span>Couldn’t load restaurant data. {error}</span>
          <button type="button" onClick={loadMap}>Try again</button>
        </div>
      )}
      {!loading && !error && restaurants.length === 0 && (
        <div className="map-status" role="status">
          No verified restaurant coordinates are available yet. The map stays centered on Hyderabad; restaurants remain searchable below.
        </div>
      )}

      {selected && (
        <aside className="map-detail-panel" aria-live="polite">
          <button className="map-panel-close" type="button" onClick={() => setSelected(null)} aria-label="Close map details">×</button>
          <span className={`map-risk-badge map-risk-${selected.risk_colour || "slate"}`}>
            {selected.risk_score == null ? "—" : formatScore(selected.risk_score)}
          </span>
          <p className="map-risk-label">
            {selected.risk_score == null
              ? "Risk score: Data not available"
              : selected.risk_score_basis === "provisional"
                ? "Provisional reported signals · not an official score"
                : `${selected.risk_classification} risk`}
          </p>
          <h3>{selected.name}</h3>
          <p className="map-address">{[selected.address, selected.city, selected.state].filter(Boolean).join(", ")}</p>
          {selected.location_precision === "approximate" && <p className="map-location-note">Approximate neighborhood pin; this is not the restaurant’s exact address.</p>}
          {!hasCoordinates(selected) && <p className="map-location-note">Coordinates are not available, so this restaurant is not pinned to the map.</p>}
          <p className="map-inspection">Last inspection: {formatDate(selected.last_inspection_date)}</p>
          <button className="button button-dark map-profile-button" type="button" onClick={() => onOpenRestaurant(selected)}>
            View report
          </button>
        </aside>
      )}

      {showLegend && (
        <div className="map-legend" aria-label="Risk score legend">
          <span><i className="legend-dot legend-green" /> Low</span>
          <span><i className="legend-dot legend-yellow" /> Moderate</span>
          <span><i className="legend-dot legend-orange" /> Elevated</span>
          <span><i className="legend-dot legend-red" /> High</span>
          <span><i className="legend-dot legend-slate" /> Provisional signal</span>
          <span><i className="legend-dot legend-slate" /> Not scored</span>
        </div>
      )}

      {unlocatedRestaurants.length > 0 && (
        <section className="unlocated-restaurants" aria-label="Restaurants without verified map coordinates">
          <h3>Restaurant locations</h3>
          <p>These records do not yet have coordinates, so they are not pinned to the map.</p>
          <div className="unlocated-list">
            {unlocatedRestaurants.map((restaurant) => (
              <button type="button" key={restaurant.id} onClick={() => selectRestaurant({
                ...restaurant,
                risk_colour: restaurant.risk_score == null ? "slate" : restaurant.risk_colour,
              })}>
                <span className="unlocated-avatar" aria-hidden="true">
                  {restaurant.name?.trim()?.charAt(0)?.toUpperCase() || "R"}
                </span>
                <span className="unlocated-copy">
                  <b>{restaurant.name}</b>
                  <small>{[restaurant.address, restaurant.city].filter(Boolean).join(", ")}</small>
                </span>
                <strong>
                  {restaurant.risk_score == null
                    ? "Data not available"
                    : `${restaurant.risk_score_basis === "provisional" ? "Provisional " : ""}${formatScore(restaurant.risk_score)} / 100`}
                </strong>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
