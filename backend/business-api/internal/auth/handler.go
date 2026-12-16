package auth

import (
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"
	"strings"

	"github.com/google/uuid"

	"ai-support/business-api/internal/api"
	"ai-support/business-api/internal/platform/respond"
)

const maxLoginBody = 4 << 10

type Handler struct {
	log      *slog.Logger
	svc      *Service
	signer   *Signer
	verifier *Verifier
	store    Store
}

func NewHandler(log *slog.Logger, svc *Service, signer *Signer, store Store) *Handler {
	return &Handler{log: log, svc: svc, signer: signer, verifier: signer.Verifier(), store: store}
}

func (h *Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("POST /api/v1/auth/login", h.login)
	mux.HandleFunc("GET /.well-known/jwks.json", h.jwks)
	mux.Handle("GET /api/v1/me", RequireAuth(h.verifier, http.HandlerFunc(h.me)))
}

func (h *Handler) login(w http.ResponseWriter, r *http.Request) {
	var body api.LoginJSONRequestBody
	dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, maxLoginBody))
	if err := dec.Decode(&body); err != nil || !strings.Contains(string(body.Email), "@") || len(body.Password) < 8 {
		respond.Problem(w, http.StatusUnprocessableEntity, "VALIDATION_FAILED", "Email and password are required")
		return
	}
	token, err := h.svc.Login(r.Context(), string(body.Email), body.Password)
	switch {
	case errors.Is(err, ErrInvalidCredentials):
		respond.Problem(w, http.StatusUnauthorized, "UNAUTHENTICATED", "Invalid email or password")
		return
	case err != nil:
		h.log.ErrorContext(r.Context(), "login failed", "err", err)
		respond.Problem(w, http.StatusInternalServerError, "INTERNAL", "Login failed")
		return
	}
	respond.JSON(w, http.StatusOK, api.TokenResponse{
		AccessToken: token,
		TokenType:   api.Bearer,
		ExpiresIn:   int(h.signer.TTL().Seconds()),
	})
}

func (h *Handler) jwks(w http.ResponseWriter, _ *http.Request) {
	w.Header().Set("Cache-Control", "public, max-age=300")
	respond.JSON(w, http.StatusOK, h.signer.JWKS())
}

func (h *Handler) me(w http.ResponseWriter, r *http.Request) {
	p := PrincipalFrom(r.Context())
	id, err := uuid.Parse(p.Subject)
	if err != nil {
		respond.Problem(w, http.StatusUnauthorized, "UNAUTHENTICATED", "Invalid token")
		return
	}
	out := api.Principal{Id: id, Type: api.PrincipalTypeCUSTOMER}
	for _, role := range p.Roles {
		out.Roles = append(out.Roles, api.PrincipalRoles(role))
	}
	name, err := h.store.CustomerName(r.Context(), p.Subject)
	switch {
	case errors.Is(err, ErrNotFound):
		respond.Problem(w, http.StatusUnauthorized, "UNAUTHENTICATED", "Account not found")
		return
	case err != nil:
		h.log.ErrorContext(r.Context(), "load principal failed", "err", err)
		respond.Problem(w, http.StatusInternalServerError, "INTERNAL", "Could not load account")
		return
	}
	out.DisplayName = &name
	respond.JSON(w, http.StatusOK, out)
}

type ctxKey struct{}

// RequireAuth rejects requests without a valid bearer token and puts the Principal in the context.
func RequireAuth(v *Verifier, next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		raw, ok := strings.CutPrefix(r.Header.Get("Authorization"), "Bearer ")
		p, err := v.Verify(raw)
		if !ok || err != nil {
			w.Header().Set("WWW-Authenticate", `Bearer realm="ai-support"`)
			respond.Problem(w, http.StatusUnauthorized, "UNAUTHENTICATED", "A valid access token is required")
			return
		}
		next.ServeHTTP(w, r.WithContext(context.WithValue(r.Context(), ctxKey{}, p)))
	})
}

func PrincipalFrom(ctx context.Context) Principal {
	p, _ := ctx.Value(ctxKey{}).(Principal)
	return p
}
