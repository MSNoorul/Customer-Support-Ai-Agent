// Package auth issues and verifies access tokens and serves login (FR-01, NFR-05).
package auth

import (
	"crypto/rsa"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"errors"
	"math/big"
	"time"

	"github.com/golang-jwt/jwt/v5"
	"github.com/google/uuid"
)

const RoleCustomer = "CUSTOMER"

var ErrInvalidToken = errors.New("invalid token")

// Principal is the authenticated caller. Identity always comes from the token's sub,
// never from a request body or message text.
type Principal struct {
	Subject string
	Roles   []string
}

type claims struct {
	Roles []string `json:"roles"`
	jwt.RegisteredClaims
}

// Signer issues RS256 access tokens. The kid is the RFC 7638 thumbprint of the public key.
type Signer struct {
	key      *rsa.PrivateKey
	kid      string
	issuer   string
	audience string
	ttl      time.Duration
	now      func() time.Time
}

func NewSigner(key *rsa.PrivateKey, issuer, audience string, ttl time.Duration) *Signer {
	return &Signer{
		key:      key,
		kid:      thumbprint(&key.PublicKey),
		issuer:   issuer,
		audience: audience,
		ttl:      ttl,
		now:      time.Now,
	}
}

func (s *Signer) TTL() time.Duration { return s.ttl }

func (s *Signer) Issue(p Principal) (string, error) {
	now := s.now()
	tok := jwt.NewWithClaims(jwt.SigningMethodRS256, claims{
		Roles: p.Roles,
		RegisteredClaims: jwt.RegisteredClaims{
			Subject:   p.Subject,
			Issuer:    s.issuer,
			Audience:  jwt.ClaimStrings{s.audience},
			IssuedAt:  jwt.NewNumericDate(now),
			ExpiresAt: jwt.NewNumericDate(now.Add(s.ttl)),
		},
	})
	tok.Header["kid"] = s.kid
	return tok.SignedString(s.key)
}

// Verifier returns a verifier for tokens this signer issues.
func (s *Signer) Verifier() *Verifier {
	return &Verifier{pub: &s.key.PublicKey, kid: s.kid, issuer: s.issuer, audience: s.audience, now: s.now}
}

type Verifier struct {
	pub      *rsa.PublicKey
	kid      string
	issuer   string
	audience string
	now      func() time.Time
}

// Verify accepts only RS256 tokens signed with our key that carry exp, iat, iss, aud and a
// UUID sub. golang-jwt checks exp only when present, so it is required explicitly.
func (v *Verifier) Verify(token string) (Principal, error) {
	var c claims
	_, err := jwt.ParseWithClaims(token, &c,
		func(t *jwt.Token) (any, error) {
			if kid, _ := t.Header["kid"].(string); kid != v.kid {
				return nil, errors.New("unknown kid")
			}
			return v.pub, nil
		},
		jwt.WithValidMethods([]string{jwt.SigningMethodRS256.Alg()}),
		jwt.WithExpirationRequired(),
		jwt.WithIssuedAt(),
		jwt.WithIssuer(v.issuer),
		jwt.WithAudience(v.audience),
		jwt.WithLeeway(30*time.Second),
		jwt.WithTimeFunc(v.now),
	)
	if err != nil || c.IssuedAt == nil {
		return Principal{}, ErrInvalidToken
	}
	if _, err := uuid.Parse(c.Subject); err != nil {
		return Principal{}, ErrInvalidToken
	}
	return Principal{Subject: c.Subject, Roles: c.Roles}, nil
}

// JWK is one public key in the JSON Web Key Set.
type JWK struct {
	Kty string `json:"kty"`
	Kid string `json:"kid"`
	Use string `json:"use"`
	Alg string `json:"alg"`
	N   string `json:"n"`
	E   string `json:"e"`
}

func (s *Signer) JWKS() map[string][]JWK {
	n, e := rsaParams(&s.key.PublicKey)
	return map[string][]JWK{"keys": {{Kty: "RSA", Kid: s.kid, Use: "sig", Alg: "RS256", N: n, E: e}}}
}

func rsaParams(pub *rsa.PublicKey) (n, e string) {
	enc := base64.RawURLEncoding
	return enc.EncodeToString(pub.N.Bytes()), enc.EncodeToString(big.NewInt(int64(pub.E)).Bytes())
}

// thumbprint is the RFC 7638 JWK thumbprint: SHA-256 over the required members in
// lexicographic order, so every service derives the same kid from the same key.
func thumbprint(pub *rsa.PublicKey) string {
	n, e := rsaParams(pub)
	canonical, _ := json.Marshal(struct {
		E   string `json:"e"`
		Kty string `json:"kty"`
		N   string `json:"n"`
	}{e, "RSA", n})
	sum := sha256.Sum256(canonical)
	return base64.RawURLEncoding.EncodeToString(sum[:])
}
