package httpapi

import (
	"context"
	"log/slog"
	"net/http"
	"time"
)

type healthResponse struct {
	Status string            `json:"status"`
	Checks map[string]string `json:"checks,omitempty"`
}

// handleLiveness answers whether the process is up. It never touches dependencies,
// so a database outage does not get the container restarted.
func handleLiveness(w http.ResponseWriter, _ *http.Request) {
	writeJSON(w, http.StatusOK, healthResponse{Status: "ok"})
}

// handleReadiness answers whether the service can do useful work right now.
func handleReadiness(log *slog.Logger, db Pinger) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
		defer cancel()

		if err := db.Ping(ctx); err != nil {
			// The error can contain connection details; log it, never return it.
			log.WarnContext(r.Context(), "readiness check failed", "check", "postgres", "err", err)
			writeJSON(w, http.StatusServiceUnavailable, healthResponse{
				Status: "unavailable",
				Checks: map[string]string{"postgres": "unavailable"},
			})
			return
		}
		writeJSON(w, http.StatusOK, healthResponse{
			Status: "ready",
			Checks: map[string]string{"postgres": "ok"},
		})
	}
}
