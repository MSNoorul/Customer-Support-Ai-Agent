// Package httpapi wires HTTP routes and cross-cutting middleware.
// Domain modules (order, refund, support, ...) register their routes here as they are added.
package httpapi

import (
	"context"
	"encoding/json"
	"log/slog"
	"net/http"
)

// Pinger is the slice of the database pool the health checks need.
type Pinger interface {
	Ping(ctx context.Context) error
}

// Module is a domain module that registers its own routes (auth, later orders, refunds, ...).
type Module interface {
	Register(mux *http.ServeMux)
}

func NewHandler(log *slog.Logger, db Pinger, modules ...Module) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", handleLiveness)
	mux.Handle("GET /readyz", handleReadiness(log, db))
	for _, m := range modules {
		m.Register(mux)
	}

	return withRequestID(withAccessLog(log, mux))
}

func writeJSON(w http.ResponseWriter, status int, body any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
}
