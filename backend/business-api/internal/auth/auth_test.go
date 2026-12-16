package auth

import (
	"context"
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/golang-jwt/jwt/v5"
)

const (
	aliceID    = "6f1c2b9e-4d4a-4a3e-9c1e-1f2a3b4c5d6e"
	alicePass  = "correct-horse-1"
	aliceEmail = "alice@example.test"
)

var (
	keyOnce sync.Once
	testKey *rsa.PrivateKey
)

func signingKey(t *testing.T) *rsa.PrivateKey {
	t.Helper()
	keyOnce.Do(func() {
		var err error
		if testKey, err = rsa.GenerateKey(rand.Reader, 2048); err != nil {
			t.Fatal(err)
		}
	})
	return testKey
}

func newSigner(t *testing.T) *Signer {
	return NewSigner(signingKey(t), "business-api", "ai-support", 15*time.Minute)
}

type fakeStore struct {
	creds map[string]Credentials
	names map[string]string
}

func (f fakeStore) CustomerCredentials(_ context.Context, email string) (Credentials, error) {
	c, ok := f.creds[email]
	if !ok {
		return Credentials{}, ErrNotFound
	}
	return c, nil
}

func (f fakeStore) CustomerName(_ context.Context, id string) (string, error) {
	n, ok := f.names[id]
	if !ok {
		return "", ErrNotFound
	}
	return n, nil
}

func newTestMux(t *testing.T) (*http.ServeMux, *Signer) {
	t.Helper()
	hash, err := HashPassword(alicePass)
	if err != nil {
		t.Fatal(err)
	}
	store := fakeStore{
		creds: map[string]Credentials{aliceEmail: {CustomerID: aliceID, PasswordHash: hash}},
		names: map[string]string{aliceID: "Alice"},
	}
	signer := newSigner(t)
	svc, err := NewService(store, signer)
	if err != nil {
		t.Fatal(err)
	}
	mux := http.NewServeMux()
	NewHandler(slog.New(slog.NewTextHandler(io.Discard, nil)), svc, signer, store).Register(mux)
	return mux, signer
}

func do(mux http.Handler, method, path, body, token string) *httptest.ResponseRecorder {
	req := httptest.NewRequest(method, path, strings.NewReader(body))
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, req)
	return rec
}

func problemCode(t *testing.T, rec *httptest.ResponseRecorder) string {
	t.Helper()
	var p struct{ Code string }
	if err := json.Unmarshal(rec.Body.Bytes(), &p); err != nil {
		t.Fatalf("decode problem: %v (%s)", err, rec.Body.String())
	}
	return p.Code
}

// --- passwords ---

func TestPassword_Argon2idVerifiesKnownHash(t *testing.T) {
	hash, err := HashPassword("s3cret-pass")
	if err != nil {
		t.Fatal(err)
	}
	if !strings.HasPrefix(hash, "$argon2id$v=19$m=19456,t=2,p=1$") {
		t.Fatalf("unexpected hash format %q", hash)
	}
	if ok, err := VerifyPassword(hash, "s3cret-pass"); err != nil || !ok {
		t.Fatalf("correct password: ok=%v err=%v", ok, err)
	}
	if ok, _ := VerifyPassword(hash, "wrong-pass"); ok {
		t.Fatal("wrong password verified")
	}
}

func TestPassword_MalformedOrOversizedHashRejected(t *testing.T) {
	for _, hash := range []string{
		"",
		"plaintext",
		"$argon2i$v=19$m=19456,t=2,p=1$c2FsdA$aGFzaA",
		"$argon2id$v=19$m=1048576,t=2,p=1$c2FsdHNhbHQ$aGFzaGhhc2g", // 1 GiB: would OOM the container
	} {
		if _, err := VerifyPassword(hash, "x"); err == nil {
			t.Errorf("VerifyPassword(%q) accepted a malformed hash", hash)
		}
	}
}

// --- tokens ---

func TestToken_IssueThenVerify_ReturnsPrincipal(t *testing.T) {
	s := newSigner(t)
	tok, err := s.Issue(Principal{Subject: aliceID, Roles: []string{RoleCustomer}})
	if err != nil {
		t.Fatal(err)
	}
	p, err := s.Verifier().Verify(tok)
	if err != nil {
		t.Fatalf("Verify: %v", err)
	}
	if p.Subject != aliceID || len(p.Roles) != 1 || p.Roles[0] != RoleCustomer {
		t.Fatalf("principal = %+v", p)
	}
}

func TestToken_Rejected(t *testing.T) {
	s := newSigner(t)
	other, _ := rsa.GenerateKey(rand.Reader, 2048)
	now := time.Now()

	sign := func(method jwt.SigningMethod, key any, c jwt.MapClaims, kid string) string {
		tok := jwt.NewWithClaims(method, c)
		tok.Header["kid"] = kid
		out, err := tok.SignedString(key)
		if err != nil {
			t.Fatal(err)
		}
		return out
	}
	valid := func() jwt.MapClaims {
		return jwt.MapClaims{
			"sub": aliceID, "roles": []string{RoleCustomer}, "iss": "business-api",
			"aud": "ai-support", "iat": now.Unix(), "exp": now.Add(time.Minute).Unix(),
		}
	}
	with := func(key string, value any) jwt.MapClaims {
		c := valid()
		if value == nil {
			delete(c, key)
		} else {
			c[key] = value
		}
		return c
	}
	pubDER, _ := x509.MarshalPKIXPublicKey(&signingKey(t).PublicKey)

	tests := map[string]string{
		"expired":           sign(jwt.SigningMethodRS256, signingKey(t), with("exp", now.Add(-time.Hour).Unix()), s.kid),
		"no exp":            sign(jwt.SigningMethodRS256, signingKey(t), with("exp", nil), s.kid),
		"no iat":            sign(jwt.SigningMethodRS256, signingKey(t), with("iat", nil), s.kid),
		"wrong audience":    sign(jwt.SigningMethodRS256, signingKey(t), with("aud", "other-app"), s.kid),
		"wrong issuer":      sign(jwt.SigningMethodRS256, signingKey(t), with("iss", "evil"), s.kid),
		"sub not a uuid":    sign(jwt.SigningMethodRS256, signingKey(t), with("sub", "alice"), s.kid),
		"other key":         sign(jwt.SigningMethodRS256, other, valid(), s.kid),
		"unknown kid":       sign(jwt.SigningMethodRS256, signingKey(t), valid(), "not-our-kid"),
		"HS256 with pubkey": sign(jwt.SigningMethodHS256, pubDER, valid(), s.kid),
		"garbage":           "not.a.token",
	}
	for name, tok := range tests {
		t.Run(name, func(t *testing.T) {
			if _, err := s.Verifier().Verify(tok); err == nil {
				t.Fatal("token accepted")
			}
		})
	}
}

func TestJWKS_ContainsSigningKidAndNoPrivateParts(t *testing.T) {
	mux, s := newTestMux(t)
	rec := do(mux, http.MethodGet, "/.well-known/jwks.json", "", "")
	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d", rec.Code)
	}
	var set map[string][]map[string]string
	if err := json.Unmarshal(rec.Body.Bytes(), &set); err != nil {
		t.Fatal(err)
	}
	keys := set["keys"]
	if len(keys) != 1 || keys[0]["kid"] != s.kid || keys[0]["alg"] != "RS256" || keys[0]["n"] == "" {
		t.Fatalf("jwks = %s", rec.Body.String())
	}
	for _, private := range []string{"d", "p", "q", "dp", "dq", "qi"} {
		if _, ok := keys[0][private]; ok {
			t.Errorf("JWKS exposes private member %q", private)
		}
	}
}

// --- login ---

func TestLogin_ValidCustomer_ReturnsRS256TokenWithAudience(t *testing.T) {
	mux, s := newTestMux(t)
	rec := do(mux, http.MethodPost, "/api/v1/auth/login",
		`{"email":"  Alice@Example.test ","password":"`+alicePass+`"}`, "")
	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d body = %s", rec.Code, rec.Body.String())
	}
	var body struct {
		AccessToken string `json:"accessToken"`
		TokenType   string `json:"tokenType"`
		ExpiresIn   int    `json:"expiresIn"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
		t.Fatal(err)
	}
	if body.TokenType != "Bearer" || body.ExpiresIn != 900 {
		t.Errorf("tokenType=%q expiresIn=%d", body.TokenType, body.ExpiresIn)
	}
	p, err := s.Verifier().Verify(body.AccessToken)
	if err != nil || p.Subject != aliceID {
		t.Fatalf("token does not verify: %v %+v", err, p)
	}
}

func TestLogin_WrongPasswordAndUnknownEmail_SameResponse(t *testing.T) {
	mux, _ := newTestMux(t)
	wrong := do(mux, http.MethodPost, "/api/v1/auth/login", `{"email":"`+aliceEmail+`","password":"wrong-password"}`, "")
	unknown := do(mux, http.MethodPost, "/api/v1/auth/login", `{"email":"nobody@example.test","password":"wrong-password"}`, "")

	if wrong.Code != http.StatusUnauthorized || unknown.Code != http.StatusUnauthorized {
		t.Fatalf("status wrong=%d unknown=%d, want 401", wrong.Code, unknown.Code)
	}
	if wrong.Body.String() != unknown.Body.String() {
		t.Fatalf("responses differ:\n%s\n%s", wrong.Body.String(), unknown.Body.String())
	}
	if code := problemCode(t, wrong); code != "UNAUTHENTICATED" {
		t.Errorf("code = %q", code)
	}
}

func TestLogin_InvalidBody_Returns422(t *testing.T) {
	mux, _ := newTestMux(t)
	for _, body := range []string{``, `{`, `{"email":"no-at-sign","password":"long-enough"}`, `{"email":"a@b.c","password":"short"}`} {
		rec := do(mux, http.MethodPost, "/api/v1/auth/login", body, "")
		if rec.Code != http.StatusUnprocessableEntity || problemCode(t, rec) != "VALIDATION_FAILED" {
			t.Errorf("body %q: status = %d", body, rec.Code)
		}
	}
}

// --- /me ---

func TestMe(t *testing.T) {
	mux, s := newTestMux(t)
	good, _ := s.Issue(Principal{Subject: aliceID, Roles: []string{RoleCustomer}})
	ghost, _ := s.Issue(Principal{Subject: "00000000-0000-4000-8000-000000000000", Roles: []string{RoleCustomer}})

	t.Run("no token returns 401", func(t *testing.T) {
		rec := do(mux, http.MethodGet, "/api/v1/me", "", "")
		if rec.Code != http.StatusUnauthorized || rec.Header().Get("WWW-Authenticate") == "" {
			t.Fatalf("status = %d", rec.Code)
		}
	})
	t.Run("valid token returns principal", func(t *testing.T) {
		rec := do(mux, http.MethodGet, "/api/v1/me", "", good)
		if rec.Code != http.StatusOK {
			t.Fatalf("status = %d body = %s", rec.Code, rec.Body.String())
		}
		var p struct {
			ID          string   `json:"id"`
			Type        string   `json:"type"`
			Roles       []string `json:"roles"`
			DisplayName string   `json:"displayName"`
		}
		_ = json.Unmarshal(rec.Body.Bytes(), &p)
		if p.ID != aliceID || p.Type != "CUSTOMER" || p.DisplayName != "Alice" || len(p.Roles) != 1 {
			t.Fatalf("principal = %+v", p)
		}
	})
	t.Run("deleted account returns 401", func(t *testing.T) {
		if rec := do(mux, http.MethodGet, "/api/v1/me", "", ghost); rec.Code != http.StatusUnauthorized {
			t.Fatalf("status = %d", rec.Code)
		}
	})
}

// --- dev key ---

func TestGenerateDevKey_CreatesOnceThenKeepsExistingKey(t *testing.T) {
	path := filepath.Join(t.TempDir(), "jwt-dev.pem")
	created, err := GenerateDevKey(path)
	if err != nil || !created {
		t.Fatalf("first call: created=%v err=%v", created, err)
	}
	first, err := LoadPrivateKey(path)
	if err != nil {
		t.Fatal(err)
	}
	created, err = GenerateDevKey(path)
	if err != nil || created {
		t.Fatalf("second call: created=%v err=%v", created, err)
	}
	second, _ := LoadPrivateKey(path)
	if !first.Equal(second) {
		t.Fatal("existing key was replaced")
	}
}
