package httpapi

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakePinger struct{ err error }

func (f fakePinger) Ping(context.Context) error { return f.err }

func newTestHandler(db Pinger) http.Handler {
	return NewHandler(slog.New(slog.NewTextHandler(io.Discard, nil)), db)
}

func TestHealthEndpoints(t *testing.T) {
	tests := []struct {
		name       string
		path       string
		dbErr      error
		wantStatus int
		wantBody   string
	}{
		{"liveness ignores database", "/healthz", errors.New("down"), http.StatusOK, "ok"},
		{"ready when database reachable", "/readyz", nil, http.StatusOK, "ready"},
		{"not ready when database down", "/readyz", errors.New("dial tcp: refused"), http.StatusServiceUnavailable, "unavailable"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			rec := httptest.NewRecorder()
			newTestHandler(fakePinger{err: tt.dbErr}).ServeHTTP(rec, httptest.NewRequest(http.MethodGet, tt.path, nil))

			if rec.Code != tt.wantStatus {
				t.Fatalf("status = %d, want %d", rec.Code, tt.wantStatus)
			}
			var body healthResponse
			if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
				t.Fatalf("decode body: %v", err)
			}
			if body.Status != tt.wantBody {
				t.Errorf("status field = %q, want %q", body.Status, tt.wantBody)
			}
		})
	}
}

func TestReadinessDoesNotLeakErrorDetails(t *testing.T) {
	rec := httptest.NewRecorder()
	newTestHandler(fakePinger{err: errors.New("password=secret host=db")}).
		ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/readyz", nil))

	if got := rec.Body.String(); strings.Contains(got, "secret") {
		t.Fatalf("response leaked error details: %s", got)
	}
}

func TestRequestID(t *testing.T) {
	t.Run("echoes a valid caller ID", func(t *testing.T) {
		req := httptest.NewRequest(http.MethodGet, "/healthz", nil)
		req.Header.Set(requestIDHeader, "trace-abc-12345")
		rec := httptest.NewRecorder()
		newTestHandler(fakePinger{}).ServeHTTP(rec, req)

		if got := rec.Header().Get(requestIDHeader); got != "trace-abc-12345" {
			t.Errorf("X-Request-Id = %q, want caller value", got)
		}
	})
	t.Run("replaces an unsafe caller ID", func(t *testing.T) {
		req := httptest.NewRequest(http.MethodGet, "/healthz", nil)
		req.Header.Set(requestIDHeader, "bad\r\nInjected: 1")
		rec := httptest.NewRecorder()
		newTestHandler(fakePinger{}).ServeHTTP(rec, req)

		got := rec.Header().Get(requestIDHeader)
		if !validRequestID.MatchString(got) {
			t.Errorf("X-Request-Id = %q, want a generated safe ID", got)
		}
	})
}

func TestUnknownRouteIs404(t *testing.T) {
	rec := httptest.NewRecorder()
	newTestHandler(fakePinger{}).ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/nope", nil))
	if rec.Code != http.StatusNotFound {
		t.Fatalf("status = %d, want 404", rec.Code)
	}
}
