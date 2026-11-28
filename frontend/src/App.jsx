import React, { useEffect, useMemo, useRef, useState } from "react";
import RestaurantMap from "./RestaurantMap";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";

const restaurantImages = [
  "https://images.unsplash.com/photo-1517248135467-4c7edcad34c4?auto=format&fit=crop&w=800&q=80",
  "https://images.unsplash.com/photo-1559339352-11d035aa65de?auto=format&fit=crop&w=800&q=80",
  "https://images.unsplash.com/photo-1555396273-367ea4eb4db5?auto=format&fit=crop&w=800&q=80",
  "https://images.unsplash.com/photo-1552566626-52f8b828add9?auto=format&fit=crop&w=800&q=80",
  "https://images.unsplash.com/photo-1555939594-58d7cb561ad1?auto=format&fit=crop&w=800&q=80",
  "https://images.unsplash.com/photo-1504674900247-0877df9cc836?auto=format&fit=crop&w=800&q=80",
  "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=800&q=80",
  "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?auto=format&fit=crop&w=800&q=80",
  "https://images.unsplash.com/photo-1565299624946-b28f40a0ae38?auto=format&fit=crop&w=800&q=80",
  "https://images.unsplash.com/photo-1559847844-5315695dadae?auto=format&fit=crop&w=800&q=80",
];

const factors = [
  {
    key: "severity",
    short: "V",
    label: "Signal strength",
    weight: 0.4,
    description: "Official finding severity, or provisional source confidence.",
  },
  {
    key: "time",
    short: "T",
    label: "Time factor",
    weight: 0.25,
    description: "How recent the findings are.",
  },
  {
    key: "frequency",
    short: "F",
    label: "Frequency",
    weight: 0.2,
    description: "Whether issues recur over time.",
  },
  {
    key: "corroboration",
    short: "C",
    label: "Corroboration",
    weight: 0.15,
    description: "Whether independent evidence supports similar concerns.",
  },
];

function restaurantImageFor(restaurant) {
  const id = Number(restaurant.id);
  const imageIndex = Number.isInteger(id) && id > 0
    ? (id - 1) % restaurantImages.length
    : 0;
  return restaurantImages[imageIndex];
}

function distanceInKilometers(origin, restaurant) {
  if (
    restaurant.latitude == null ||
    restaurant.longitude == null ||
    !Number.isFinite(Number(restaurant.latitude)) ||
    !Number.isFinite(Number(restaurant.longitude))
  ) {
    return null;
  }

  const radians = (degrees) => (degrees * Math.PI) / 180;
  const latitudeDifference = radians(Number(restaurant.latitude) - origin.latitude);
  const longitudeDifference = radians(Number(restaurant.longitude) - origin.longitude);
  const originLatitude = radians(origin.latitude);
  const restaurantLatitude = radians(Number(restaurant.latitude));
  const haversine =
    Math.sin(latitudeDifference / 2) ** 2 +
    Math.cos(originLatitude) *
      Math.cos(restaurantLatitude) *
      Math.sin(longitudeDifference / 2) ** 2;
  const boundedHaversine = Math.min(1, Math.max(0, haversine));

  return 6371 * 2 * Math.atan2(
    Math.sqrt(boundedHaversine),
    Math.sqrt(1 - boundedHaversine),
  );
}

async function apiRequest(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...options.headers,
    },
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = payload?.detail;
    throw new Error(
      typeof detail === "string" ? detail : `Request failed (${response.status})`,
    );
  }
  return payload;
}

function App() {
  const [restaurants, setRestaurants] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [search, setSearch] = useState("");
  const [searchSuggestions, setSearchSuggestions] = useState([]);
  const [searchSuggestionsLoading, setSearchSuggestionsLoading] = useState(false);
  const [searchSuggestionsError, setSearchSuggestionsError] = useState("");
  const [cuisine, setCuisine] = useState("all");
  const [selectedRestaurant, setSelectedRestaurant] = useState(null);
  const [evidence, setEvidence] = useState([]);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [evidenceError, setEvidenceError] = useState("");
  const [refreshLoading, setRefreshLoading] = useState(false);
  const [showAddForm, setShowAddForm] = useState(false);
  const [initialRestaurantName, setInitialRestaurantName] = useState("");
  const [userLocation, setUserLocation] = useState(null);
  const [locationStatus, setLocationStatus] = useState("idle");
  const [locationError, setLocationError] = useState("");
  const [riskFactors, setRiskFactors] = useState({
    severity: 80,
    time: 70,
    frequency: 60,
    corroboration: 40,
  });
  const reportRequest = useRef(0);

  async function loadRestaurants() {
    setLoading(true);
    setLoadError("");
    try {
      const results = await apiRequest("/restaurants/?limit=100");
      setRestaurants(results);
    } catch (error) {
      setLoadError(error.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadRestaurants();
  }, []);

  useEffect(() => {
    const term = search.trim();
    if (term.length < 2) {
      setSearchSuggestions([]);
      setSearchSuggestionsError("");
      setSearchSuggestionsLoading(false);
      return undefined;
    }

    const controller = new AbortController();
    const timeout = window.setTimeout(async () => {
      setSearchSuggestionsLoading(true);
      setSearchSuggestionsError("");
      try {
        const response = await fetch(
          `${API_BASE_URL}/restaurants/search?q=${encodeURIComponent(term)}&limit=6`,
          { signal: controller.signal },
        );
        const payload = await response.json().catch(() => null);
        if (!response.ok) {
          throw new Error(
            typeof payload?.detail === "string"
              ? payload.detail
              : "Unable to search restaurants.",
          );
        }
        setSearchSuggestions(Array.isArray(payload) ? payload : []);
      } catch (error) {
        if (error.name !== "AbortError") {
          setSearchSuggestionsError(error.message || "Unable to search restaurants.");
        }
      } finally {
        if (!controller.signal.aborted) setSearchSuggestionsLoading(false);
      }
    }, 250);

    return () => {
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [search]);

  const cuisineOptions = useMemo(
    () => [...new Set(restaurants.map((item) => item.cuisine).filter(Boolean))].sort(),
    [restaurants],
  );

  const visibleRestaurants = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return restaurants.filter((restaurant) => {
      const matchesCuisine = cuisine === "all" || restaurant.cuisine === cuisine;
      const searchable = [
        restaurant.name,
        restaurant.branch_name,
        restaurant.city,
        restaurant.address,
        restaurant.cuisine,
        ...(restaurant.aliases || []),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return matchesCuisine && (!needle || searchable.includes(needle));
    });
  }, [restaurants, search, cuisine]);

  const topRiskRestaurants = useMemo(
    () =>
      restaurants
        .filter(
          (restaurant) =>
            restaurant.risk_score != null &&
            Number.isFinite(Number(restaurant.risk_score)),
        )
        .sort(
          (a, b) =>
            Number(a.risk_score) - Number(b.risk_score) ||
            a.name.localeCompare(b.name),
        )
        .slice(0, 3),
    [restaurants],
  );

  const overviewRestaurants = useMemo(
    () => (topRiskRestaurants.length > 0 ? topRiskRestaurants : restaurants.slice(0, 3)),
    [restaurants, topRiskRestaurants],
  );

  const nearestOverviewRestaurants = useMemo(() => {
    if (!userLocation) return overviewRestaurants;

    return [...overviewRestaurants].sort((a, b) => {
      const distanceA = distanceInKilometers(userLocation, a);
      const distanceB = distanceInKilometers(userLocation, b);
      if (distanceA == null) return distanceB == null ? 0 : 1;
      if (distanceB == null) return -1;
      return distanceA - distanceB;
    });
  }, [overviewRestaurants, userLocation]);

  const score =
    Math.round(
      factors.reduce(
        (total, factor) => total + riskFactors[factor.key] * factor.weight,
        0,
      ) * 10,
    ) / 10;
  const featuredRestaurant = topRiskRestaurants[0] || restaurants[0];
  const featuredScore = featuredRestaurant?.risk_score;

  function requestUserLocation() {
    if (!navigator.geolocation) {
      setLocationStatus("error");
      setLocationError("Location is unavailable in this browser.");
      return;
    }

    setLocationStatus("loading");
    setLocationError("");
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setUserLocation({
          latitude: coords.latitude,
          longitude: coords.longitude,
        });
        setLocationStatus("ready");
      },
      (error) => {
        const messages = {
          1: "Location permission was denied. Allow access in your browser settings to sort by distance.",
          2: "Your location could not be determined. Try again when location services are available.",
          3: "The location request timed out. Please try again.",
        };
        setLocationError(
          messages[error.code] || "Your location could not be retrieved. Please try again.",
        );
        setLocationStatus("error");
      },
      { enableHighAccuracy: false, maximumAge: 60000, timeout: 10000 },
    );
  }

  async function openRestaurant(restaurant) {
    const requestId = reportRequest.current + 1;
    reportRequest.current = requestId;
    setSelectedRestaurant(restaurant);
    setEvidence([]);
    setEvidenceError("");
    setEvidenceLoading(true);
    try {
      const report = await apiRequest(`/restaurants/${restaurant.id}/report`);
      if (reportRequest.current !== requestId) return;
      setEvidence(report.evidence || []);
      setSelectedRestaurant({
        ...report.restaurant,
        risk_summary: report.risk_summary,
        source_statuses: report.sources,
        last_updated_at: report.last_updated_at,
        evidence_completeness: report.evidence_completeness,
      });
      setRestaurants((current) =>
        current.map((item) =>
          item.id === report.restaurant.id ? report.restaurant : item,
        ),
      );
      if (report.sources?.some((source) => source.freshness_status === "processing")) {
        watchReportRefresh(restaurant.id, requestId);
      }
    } catch (error) {
      if (reportRequest.current === requestId) setEvidenceError(error.message);
    } finally {
      if (reportRequest.current === requestId) setEvidenceLoading(false);
    }
  }

  async function watchReportRefresh(restaurantId, requestId) {
    for (let attempt = 0; attempt < 20; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 1200));
      if (reportRequest.current !== requestId) return;
      try {
        const status = await apiRequest(
          `/restaurants/${restaurantId}/refresh-status`,
        );
        setSelectedRestaurant((current) =>
          current?.id === restaurantId
            ? { ...current, source_statuses: status.sources }
            : current,
        );
        if (status.overall_status !== "processing") {
          const report = await apiRequest(`/restaurants/${restaurantId}/report`);
          if (reportRequest.current !== requestId) return;
          setEvidence(report.evidence || []);
          setSelectedRestaurant({
            ...report.restaurant,
            risk_summary: report.risk_summary,
            source_statuses: report.sources,
            last_updated_at: report.last_updated_at,
            evidence_completeness: report.evidence_completeness,
          });
          await loadRestaurants();
          return;
        }
      } catch (error) {
        setEvidenceError(error.message || "Unable to retrieve refresh status.");
        return;
      }
    }
  }

  async function refreshRestaurant(restaurantId, force = false) {
    setRefreshLoading(true);
    setEvidenceError("");
    try {
      const result = await apiRequest(`/restaurants/${restaurantId}/refresh`, {
        method: "POST",
        body: JSON.stringify({ force }),
      });
      setSelectedRestaurant((current) =>
        current?.id === restaurantId
          ? { ...current, source_statuses: result.sources }
          : current,
      );
      if (result.queued_sources?.length) {
        const requestId = reportRequest.current;
        watchReportRefresh(restaurantId, requestId);
      }
    } catch (error) {
      setEvidenceError(error.message || "Unable to refresh restaurant sources.");
    } finally {
      setRefreshLoading(false);
    }
  }

  async function addRestaurant(formData) {
    const payload = Object.fromEntries(formData.entries());
    try {
      const report = await apiRequest("/restaurants/resolve", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setShowAddForm(false);
      setInitialRestaurantName("");
      await loadRestaurants();
      openRestaurant(report.restaurant);
    } catch (error) {
      throw error;
    }
  }

  function showRestaurantForm(name = "") {
    setInitialRestaurantName(name);
    setSearchSuggestions([]);
    setShowAddForm(true);
  }

  function closeRestaurantDialog() {
    reportRequest.current += 1;
    setSelectedRestaurant(null);
  }

  return (
    <div className="app-shell">
      <header className="site-header">
        <a className="brand" href="#" aria-label="HygieneRadar home">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 32 32" fill="none">
              <path
                d="M16 3.5 26 7v7.4c0 6.7-4.3 11.6-10 14.1C10.3 26 6 21.1 6 14.4V7l10-3.5Z"
                stroke="currentColor"
                strokeWidth="2"
              />
              <path
                d="m11 16 3.2 3.2 6.8-7"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </span>
          <span>Hygiene<span className="brand-light">Radar</span></span>
        </a>
        <nav className="main-nav" aria-label="Main navigation">
          <a className="nav-active" href="#discover">Discover</a>
          <a href="#risk-map">Risk map</a>
          <a href="#methodology">Our methodology</a>
        </nav>
        <a className="docs-link" href="http://localhost:8000/docs" target="_blank" rel="noreferrer">
          API docs <span aria-hidden="true">↗</span>
        </a>
      </header>

      <main>
        <div className="data-notice">
          <span>Only location-matched evidence is shown. Missing records or scores do not mean a restaurant is safe.</span>
        </div>
        <section className="hero" id="discover">
          <div className="hero-copy">
            <div className="eyebrow"><span className="live-dot" /> FOOD SAFETY, IN CLEAR VIEW</div>
            <h1>Know what’s behind<br />the <em>score.</em></h1>
            <p className="hero-description">
              Explore restaurant inspection histories, public reports, and a
              transparent framework for understanding hygiene risk.
            </p>
            <a className="text-link" href="#methodology">
              How we calculate risk <span aria-hidden="true">↓</span>
            </a>
          </div>
          <div className="hero-art" aria-label="Evidence-based scoring summary">
            <div className="orbit orbit-one" />
            <div className="orbit orbit-two" />
            <div className="hero-score-card">
              <div className="score-card-top"><span>{featuredRestaurant?.risk_score_basis === "provisional" ? "PROVISIONAL SIGNAL SCORE" : "RESTAURANT RISK SCORE"}</span><span className="score-spark">✳</span></div>
              <div className={`hero-score ${featuredScore == null ? "hero-score-unavailable" : ""}`}>
                {featuredScore == null ? "Data not available" : featuredScore}
                {featuredScore != null && <span>/100</span>}
              </div>
              <div className="score-meter"><span style={{ width: `${featuredScore ?? 0}%` }} /></div>
              <div className="score-card-foot"><span title={featuredRestaurant?.name}>{featuredRestaurant?.name || "Evidence-led"}</span><span>Explainable</span></div>
            </div>
            <div className="floating-note note-top">            <span className="note-icon note-green">✓</span><span><b>Source evidence</b><small>Structured records</small></span></div>
            <div className="floating-note note-bottom"><span className="note-icon note-amber">↗</span><span><b>Clear by design</b><small>Every factor shown</small></span></div>
            <span className="art-dot art-dot-one" />
            <span className="art-dot art-dot-two" />
          </div>
        </section>

        <section className="top-risk-section section-wrap" aria-labelledby="top-risk-title">
          <div className="top-risk-heading">
            <div>
              <div className="eyebrow eyebrow-muted">RISK SCORE RANKING</div>
              <h2 id="top-risk-title">
                {topRiskRestaurants.length
                  ? userLocation ? "Nearest among the three lowest scores" : "Three lowest risk scores"
                  : "Restaurant overview"}
              </h2>
            </div>
            <p>
              {topRiskRestaurants.length && userLocation
                ? "Ordered by straight-line distance from your location. These are the three lowest-scoring entries; a lower score does not guarantee hygiene or safety."
                : topRiskRestaurants.length
                  ? "Use your location to order these three by straight-line distance. Lower scores do not guarantee hygiene or safety."
                  : "Risk data is not available yet. Restaurant profiles and locations remain available while evidence is collected."}
            </p>
          </div>
          <div className="location-controls">
            <button
              className="button button-outline location-button"
              onClick={requestUserLocation}
              disabled={locationStatus === "loading"}
            >
              {locationStatus === "loading"
                ? "Finding location…"
                : userLocation
                  ? "Update my location"
                  : "Use my location"}
            </button>
            {locationError && <p className="location-error" role="status">{locationError}</p>}
          </div>
          {loading ? (
            <div className="top-risk-empty">Loading restaurant scores…</div>
          ) : overviewRestaurants.length === 0 ? (
            <div className="top-risk-empty">
              No restaurant records are available yet. Add a restaurant to begin building the directory.
            </div>
          ) : (
            <div className="top-risk-grid">
              {nearestOverviewRestaurants.map((restaurant, index) => {
                const distance = userLocation
                  ? distanceInKilometers(userLocation, restaurant)
                  : null;
                return (
                  <button
                    className="top-risk-card"
                    key={restaurant.id}
                    onClick={() => openRestaurant(restaurant)}
                    aria-label={`Open ${restaurant.name}, ${restaurant.risk_score == null ? "score data unavailable" : `${restaurant.risk_score_basis === "provisional" ? "provisional signal score" : "risk score"} ${restaurant.risk_score} out of 100`}`}
                  >
                    <div className="top-risk-photo">
                      <img
                        src={restaurantImageFor(restaurant)}
                        alt=""
                        loading="lazy"
                        decoding="async"
                        onError={(event) => {
                          event.currentTarget.hidden = true;
                        }}
                      />
                      <span className="top-risk-rank">0{index + 1}</span>
                    </div>
                    <div className="top-risk-info">
                      <div className="top-risk-name">
                        <h3>{restaurant.name}</h3>
                        <span>{[restaurant.address, restaurant.city, restaurant.state].filter(Boolean).join(", ")}</span>
                        {restaurant.risk_score_basis === "provisional" && (
                          <span className="top-risk-distance">Provisional source signals</span>
                        )}
                        {userLocation && (
                          <span className="top-risk-distance">
                            {distance == null ? "Distance unavailable" : `${distance.toFixed(1)} km away`}
                          </span>
                        )}
                      </div>
                      <strong className={[
                        restaurant.risk_score == null ? "score-data-unavailable" : "",
                        restaurant.risk_score_basis === "provisional" ? "score-provisional" : "",
                      ].filter(Boolean).join(" ")}>
                        {restaurant.risk_score == null ? "Data not available" : <>{restaurant.risk_score}<small>/100</small></>}
                      </strong>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </section>

        <section className="map-section section-wrap" id="risk-map" aria-labelledby="risk-map-title">
          <div className="section-heading map-heading">
            <div>
              <div className="eyebrow eyebrow-muted">LOCATION VIEW</div>
              <h2 id="risk-map-title">Explore hygiene risk on the map</h2>
              <p className="section-subtitle">Search saved restaurant records, compare available evidence-based scores, and open a full evidence profile.</p>
            </div>
          </div>
          <RestaurantMap apiBaseUrl={API_BASE_URL} onOpenRestaurant={openRestaurant} />
        </section>

        <section className="directory-section section-wrap">
          <div className="section-heading">
            <div>
              <div className="eyebrow eyebrow-muted">THE DIRECTORY</div>
              <h2>Explore local restaurants</h2>
              <p className="section-subtitle">Browse available records and open a profile to inspect its evidence.</p>
            </div>
            <button className="button button-dark" onClick={() => showRestaurantForm()}>
              <span className="button-plus">＋</span> Add restaurant
            </button>
          </div>

          <div className="directory-toolbar">
            <div className="search-autocomplete">
              <label className="search-field">
                <svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><circle cx="8.8" cy="8.8" r="5.8" stroke="currentColor" strokeWidth="1.6"/><path d="m13.2 13.2 4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"/></svg>
                <input
                  aria-label="Search restaurants"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Search saved restaurants by name or city..."
                  aria-controls="directory-search-results"
                  aria-expanded={searchSuggestions.length > 0}
                />
              </label>
              {search.trim().length >= 2 && (
                <ul className="directory-search-results" id="directory-search-results" role="listbox">
                  {searchSuggestionsLoading && <li className="directory-search-message">Searching saved restaurant records…</li>}
                  {searchSuggestionsError && <li className="directory-search-message" role="alert">{searchSuggestionsError}</li>}
                  {!searchSuggestionsLoading && !searchSuggestionsError && searchSuggestions.map((restaurant) => (
                    <li key={restaurant.id}>
                      <button
                        type="button"
                        role="option"
                        onClick={() => {
                          setSearchSuggestions([]);
                          openRestaurant(restaurant);
                        }}
                      >
                        <b>{restaurant.name}</b>
                        <span>{[restaurant.branch_name, restaurant.address, restaurant.city].filter(Boolean).join(", ")}</span>
                      </button>
                    </li>
                  ))}
                  {!searchSuggestionsLoading && !searchSuggestionsError && searchSuggestions.length === 0 && (
                    <li className="directory-search-message">
                      No saved match.{" "}
                      <button type="button" onClick={() => showRestaurantForm(search.trim())}>
                        Add details and search sources
                      </button>
                    </li>
                  )}
                </ul>
              )}
            </div>
            <label className="filter-field">
              <span>CUISINE</span>
              <select value={cuisine} onChange={(event) => setCuisine(event.target.value)}>
                <option value="all">All cuisines</option>
                {cuisineOptions.map((option) => <option key={option} value={option}>{option}</option>)}
              </select>
            </label>
            <div className="result-count">
              <span className="count-number">{loading ? "—" : visibleRestaurants.length}</span>
              <span>RESTAURANTS</span>
            </div>
          </div>

          {loadError && (
            <div className="notice notice-error" role="alert">
              <span><b>Couldn’t load the directory.</b> {loadError} Check that the backend is running.</span>
              <button onClick={loadRestaurants}>Try again</button>
            </div>
          )}

          {loading ? (
            <div className="empty-state"><span className="loader" /> Loading restaurant records…</div>
          ) : !loadError && visibleRestaurants.length === 0 ? (
            <div className="empty-state">
              <span className="empty-icon">⌕</span>
              <h3>{restaurants.length ? "No matches found" : "Your directory is ready"}</h3>
              <p>
                {restaurants.length
                  ? "Try another name, city, or cuisine."
                  : "No restaurant records yet. Add one to start exploring the dashboard."}
              </p>
              {!restaurants.length && <button className="button button-outline" onClick={() => showRestaurantForm()}>Add the first restaurant</button>}
            </div>
          ) : (
            <div className="restaurant-grid">
              {visibleRestaurants.map((restaurant) => (
                <button className="restaurant-card" key={restaurant.id} onClick={() => openRestaurant(restaurant)}>
                  <div className="restaurant-card-image">
                    <img
                      src={restaurantImageFor(restaurant)}
                      alt={`${restaurant.name} restaurant`}
                      loading="lazy"
                      decoding="async"
                      onError={(event) => {
                        event.currentTarget.hidden = true;
                      }}
                    />
                    <div className="restaurant-card-top">
                      <span className="restaurant-avatar">{restaurant.name?.trim()?.charAt(0)?.toUpperCase() || "R"}</span>
                      <span className="card-arrow" aria-hidden="true">↗</span>
                    </div>
                  </div>
                  <div className="restaurant-card-body">
                    <h3>{restaurant.name}</h3>
                    <p className="restaurant-location">
                      <svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M13 6.7c0 3.6-5 7.3-5 7.3S3 10.3 3 6.7a5 5 0 1 1 10 0Z" stroke="currentColor" strokeWidth="1.3"/><circle cx="8" cy="6.5" r="1.6" stroke="currentColor" strokeWidth="1.3"/></svg>
                      {[restaurant.address, restaurant.city, restaurant.state].filter(Boolean).join(", ")}
                    </p>
                    <div className="restaurant-card-foot">
                      <span className="cuisine-pill">{restaurant.cuisine || "Cuisine not listed"}</span>
                      <span className={`restaurant-risk${restaurant.risk_score_basis === "provisional" ? " score-provisional" : ""}`}>
                        {restaurant.risk_score == null
                          ? "Data not available"
                          : `${restaurant.risk_score_basis === "provisional" ? "Provisional " : ""}${restaurant.risk_score} / 100`}
                      </span>
                    </div>
                    <span className="evidence-link">View evidence <span aria-hidden="true">→</span></span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="method-section" id="methodology">
          <div className="section-wrap">
            <div className="method-intro">
              <div>
                <div className="eyebrow eyebrow-light">TRANSPARENT BY DESIGN</div>
                <h2>A score you can<br /><em>understand.</em></h2>
                <p>
                  Risk scores and evidence extraction use explicit,
                  deterministic rules; no LLM generates or decides the result.
                </p>
              </div>
              <div className="formula-card">
                <span className="formula-label">THE RISK FORMULA</span>
                <div className="formula">R = <b>0.40V</b> + <b>0.25T</b> + <b>0.20F</b> + <b>0.15C</b></div>
                <p>Each factor is normalized from 0 to 100. Official scores use graded findings; when those are unavailable, provisional scores use source confidence, recency, incident frequency and independent reporting. A provisional score is not an official finding or a safety rating.</p>
              </div>
            </div>

            <div className="factor-grid">
              {factors.map((factor, index) => (
                <article className="factor-card" key={factor.key}>
                  <div className="factor-card-top">
                    <span className={`factor-letter factor-${factor.short.toLowerCase()}`}>{factor.short}</span>
                    <span className="factor-weight">{Math.round(factor.weight * 100)}%</span>
                  </div>
                  <h3>{factor.label}</h3>
                  <p>{factor.description}</p>
                  <span className="factor-index">0{index + 1} / 04</span>
                </article>
              ))}
            </div>

            <div className="calculator">
              <div className="calculator-copy">
                <span className="eyebrow eyebrow-muted">RISK CALCULATOR</span>
                <h3>Try the weighted formula</h3>
                <p>Adjust the factors to see how they change the weighted score.</p>
                <div className="calculator-note">
                  <span className="info-icon">i</span>
                  <span>This calculator does not use or change restaurant records.</span>
                </div>
              </div>
              <div className="calculator-controls">
                {factors.map((factor) => (
                  <label className="factor-input" key={factor.key}>
                    <span className={`factor-letter factor-${factor.short.toLowerCase()}`}>{factor.short}</span>
                    <span className="factor-input-name">{factor.label}<small>{Math.round(factor.weight * 100)}% weight</small></span>
                    <input
                      type="range"
                      min="0"
                      max="100"
                      value={riskFactors[factor.key]}
                      aria-label={`${factor.label} score`}
                      onChange={(event) => setRiskFactors((current) => ({ ...current, [factor.key]: Number(event.target.value) }))}
                    />
                    <output>{riskFactors[factor.key]}</output>
                  </label>
                ))}
              </div>
              <div className="calculator-result">
                <span>CALCULATED RESULT</span>
                <strong>{score}<small> / 100</small></strong>
                <div className="result-breakdown">
                  {factors.map((factor) => (
                    <span key={factor.key}>{factor.short} {((riskFactors[factor.key] * factor.weight) * 10 / 10).toFixed(1)}</span>
                  ))}
                </div>
              </div>
            </div>
            <p className="disclaimer">
              Severity mappings and scoring thresholds shown here are project-defined, not official FSSAI classifications.
              They should be validated against applicable standards and reviewed by food-safety professionals.
            </p>
          </div>
        </section>
      </main>

      <footer className="site-footer">
        <a className="brand brand-footer" href="#"><span className="brand-mark"><span>H</span></span><span>Hygiene<span className="brand-light">Radar</span></span></a>
        <span>Evidence first. Explanations always.</span>
        <a href="http://localhost:8000/docs" target="_blank" rel="noreferrer">Developer API <span aria-hidden="true">↗</span></a>
      </footer>

      {selectedRestaurant && (
        <RestaurantDialog
          restaurant={selectedRestaurant}
          evidence={evidence}
          loading={evidenceLoading}
          error={evidenceError}
          refreshLoading={refreshLoading}
          onRefresh={() => refreshRestaurant(selectedRestaurant.id)}
          onRefreshAll={() => refreshRestaurant(selectedRestaurant.id, true)}
          onClose={closeRestaurantDialog}
        />
      )}
      {showAddForm && (
        <AddRestaurantDialog
          initialName={initialRestaurantName}
          onClose={() => {
            setShowAddForm(false);
            setInitialRestaurantName("");
          }}
          onSubmit={addRestaurant}
        />
      )}
    </div>
  );
}

function RestaurantDialog({
  restaurant,
  evidence,
  loading,
  error,
  refreshLoading,
  onRefresh,
  onRefreshAll,
  onClose,
}) {
  useEffect(() => {
    function onKeyDown(event) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <section className="dialog evidence-dialog" role="dialog" aria-modal="true" aria-labelledby="restaurant-dialog-title">
        <button className="dialog-close" onClick={onClose} aria-label="Close restaurant details">×</button>
        <div className="eyebrow eyebrow-muted">RESTAURANT PROFILE</div>
        <div className="dialog-title-row">
          <span className="restaurant-avatar avatar-large">{restaurant.name?.trim()?.charAt(0)?.toUpperCase() || "R"}</span>
          <div>
            <h2 id="restaurant-dialog-title">{restaurant.name}</h2>
            <p>{[restaurant.address, restaurant.city, restaurant.state, restaurant.country].filter(Boolean).join(", ")}</p>
          </div>
        </div>
        <div className="profile-meta">
          <span>{restaurant.cuisine || "Cuisine not listed"}</span>
          {restaurant.branch_name && <span>{restaurant.branch_name}</span>}
          <span>
            Last updated: {restaurant.last_updated_at
              ? formatDate(restaurant.last_updated_at)
              : "Not retrieved yet"}
          </span>
          <span>
            Source coverage: {Math.round((restaurant.evidence_completeness || 0) * 100)}%
          </span>
        </div>
        <SourceStatusList sources={restaurant.source_statuses || []} />
        <div className="profile-refresh-row">
          <span>Automatic retrieval refreshes only stale sources.</span>
          <button
            type="button"
            className="button button-outline"
            onClick={onRefresh}
            disabled={refreshLoading || (restaurant.source_statuses || []).some(
              (source) => source.freshness_status === "processing",
            )}
          >
            {refreshLoading ? "Starting refresh…" : "Refresh stale"}
          </button>
          <button
            type="button"
            className="button button-outline"
            onClick={onRefreshAll}
            disabled={refreshLoading || (restaurant.source_statuses || []).some(
              (source) => source.freshness_status === "processing",
            )}
          >
            Refresh all
          </button>
        </div>
        <div className="profile-score-panel">
          <div>
            <span className="profile-score-label">
              {restaurant.risk_summary?.score_basis === "provisional"
                ? "PROVISIONAL SIGNAL SCORE"
                : "HYGIENE RISK SCORE"}
            </span>
            <p>
              {restaurant.risk_summary?.score == null
                ? "No qualifying official or location-matched reported signals are available."
                : restaurant.risk_summary.score_basis === "provisional"
                  ? "Based on news and public reports; not an official finding or safety rating."
                  : "Based on verified official findings; not a guarantee of safety or illness."}
            </p>
          </div>
          <strong className={[
            restaurant.risk_summary?.score == null ? "profile-score-unavailable" : "",
            restaurant.risk_summary?.score_basis === "provisional" ? "profile-score-provisional" : "",
          ].filter(Boolean).join(" ")}>
            {restaurant.risk_summary?.score == null
              ? "Data not available"
              : restaurant.risk_summary.score}
            <small> / 100</small>
          </strong>
        </div>
        <div className="evidence-heading">
          <h3>Violation timeline</h3>
          <span>{evidence.filter((item) => item.source_type === "official" && item.verified && item.severity).length} severity-graded official findings</span>
        </div>
        {loading ? <div className="evidence-loading"><span className="loader" /> Loading evidence…</div> : null}
        {error && <div className="notice notice-error" role="alert">{error}</div>}
        {!loading && !error && (
          <ViolationTimeline
            items={evidence.filter((item) => item.source_type === "official" && item.verified && item.severity)}
          />
        )}
        {!loading && !error && (
          <ReportsSection
            items={evidence.filter(
              (item) => item.source_type !== "official" || !item.verified || !item.severity,
            )}
          />
        )}
      </section>
    </div>
  );
}

function SourceStatusList({ sources }) {
  const labels = {
    official: "Official food safety records",
    news: "News and media",
    public_report: "Public reviews and reports",
    business_response: "Restaurant responses",
  };

  return (
    <section className="source-status-list" aria-label="Evidence source freshness">
      {sources.map((source) => {
        const status = source.freshness_status === "processing"
          ? "Processing"
          : source.retrieval_status === "failed"
            ? "Refresh failed"
            : source.freshness_status === "fresh"
              ? "Fresh"
              : source.freshness_status === "stale"
                ? "Stale"
                : "Not retrieved";
        return (
          <div className="source-status-item" key={source.source_type}>
            <div>
              <b>{labels[source.source_type] || source.source_type}</b>
              <small>
                {source.last_succeeded_at
                  ? `Last successful retrieval: ${formatDate(source.last_succeeded_at)}`
                  : `Refresh interval: ${Math.round(source.freshness_hours / 24)} days`}
              </small>
              {source.error && <small className="source-status-error">{source.error}</small>}
            </div>
            <span className={`source-status-badge source-status-${source.freshness_status}`}>
              {status}
            </span>
          </div>
        );
      })}
      {sources.length === 0 && (
        <p className="no-evidence">Source retrieval status is not available yet.</p>
      )}
    </section>
  );
}

function ViolationTimeline({ items }) {
  if (items.length === 0) {
    return <p className="no-evidence">Data not available yet. No location-matched verified official inspection records are currently available.</p>;
  }

  return (
    <ol className="violation-timeline">
      {items.map((item) => (
        <li key={item.id}>
          <span className={`timeline-marker severity-${item.severity}`} />
          <div className="timeline-entry">
            <div className="timeline-entry-top">
              <span className={`severity-pill severity-${item.severity}`}>{capitalize(item.severity)}</span>
              <time>{formatDate(item.occurred_at)}</time>
            </div>
            <h4>{formatCategory(item.category || item.title)}</h4>
            <p>{item.summary}</p>
            <span className="timeline-source">
              {item.source_name} · {item.evidence_status || item.classification}
            </span>
          </div>
        </li>
      ))}
    </ol>
  );
}

function ReportsSection({ items }) {
  return (
    <section className="reports-section">
      <div className="evidence-heading">
        <h3>Reports & responses</h3>
        <span>{items.length} records</span>
      </div>
      {items.length === 0 ? (
        <p className="no-evidence">Data not available yet. No location-matched news reports, public reports, or business responses are currently available.</p>
      ) : (
        <details className="reports-details">
          <summary>View public reports and restaurant responses</summary>
          <ul className="reports-list">
            {items.map((item) => (
              <li key={item.id}>
                <div className="report-type-date">
                  <span>{reportTypeLabel(item.source_type)}</span>
                  <time>{formatDate(item.incident_at || item.published_at)}</time>
                </div>
                <h4>{item.title}</h4>
                <p>{item.summary}</p>
                <small>{item.source_name} · {item.evidence_status || item.classification}</small>
                {item.corrective_action && <p>Reported action: {item.corrective_action}</p>}
                {item.source_url && <a href={item.source_url} target="_blank" rel="noreferrer">View source ↗</a>}
                {parseJsonArray(item.corroborating_urls).map((url) => (
                  <a key={url} href={url} target="_blank" rel="noreferrer">Related source ↗</a>
                ))}
                {parseJsonArray(item.corroborating_evidence_ids).length > 0 && (
                  <small>
                    Related evidence records: {parseJsonArray(item.corroborating_evidence_ids).join(", ")}
                  </small>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

function AddRestaurantDialog({ initialName, onClose, onSubmit }) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      await onSubmit(new FormData(event.currentTarget));
    } catch (submitError) {
      setError(submitError.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <section className="dialog add-dialog" role="dialog" aria-modal="true" aria-labelledby="add-dialog-title">
        <button className="dialog-close" onClick={onClose} aria-label="Close form">×</button>
        <div className="eyebrow eyebrow-muted">DIRECTORY</div>
        <h2 id="add-dialog-title">Add a restaurant</h2>
        <p className="dialog-intro">Create a restaurant record to start attaching inspection and review evidence.</p>
        <form className="restaurant-form" onSubmit={handleSubmit}>
          <label>Restaurant name<input name="name" required maxLength="160" defaultValue={initialName} placeholder="Green Leaf Kitchen" /></label>
          <label>Branch or locality <span className="optional-label">OPTIONAL</span><input name="branch_name" placeholder="Banjara Hills" /></label>
          <label>Street address<input name="address" required placeholder="Street address" /></label>
          <div className="form-row">
            <label>City<input name="city" required placeholder="City" /></label>
            <label>State<input name="state" required placeholder="State" /></label>
          </div>
          <div className="form-row">
            <label>Country<input name="country" required placeholder="Country" /></label>
            <label>Cuisine <span className="optional-label">OPTIONAL</span><input name="cuisine" placeholder="South Indian" /></label>
          </div>
          {error && <div className="notice notice-error" role="alert">{error}</div>}
          <div className="form-actions">
            <button className="button button-outline" type="button" onClick={onClose}>Cancel</button>
            <button className="button button-dark" type="submit" disabled={submitting}>{submitting ? "Saving…" : "Create restaurant"}</button>
          </div>
        </form>
      </section>
    </div>
  );
}

function formatDate(value) {
  if (!value) return "Date not provided";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date not provided"
    : date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function capitalize(value = "") {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function formatCategory(value = "") {
  return value.split("_").map(capitalize).join(" ");
}

function reportTypeLabel(sourceType) {
  if (sourceType === "official") return "Unverified official-source candidate";
  if (sourceType === "news") return "News report";
  if (sourceType === "public_report") return "Public report";
  return "Restaurant response";
}

function parseJsonArray(value) {
  if (!value) return [];
  try {
    const parsed = JSON.parse(value);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export default App;
