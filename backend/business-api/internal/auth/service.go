package auth

import (
	"context"
	"crypto/rand"
	"errors"
	"strings"
)

var ErrInvalidCredentials = errors.New("invalid credentials")

// At 19 MiB per argon2id hash, two at a time keeps logins well inside a 128 MB container.
const maxConcurrentHashes = 2

type Service struct {
	store     Store
	signer    *Signer
	hashes    chan struct{}
	dummyHash string
}

func NewService(store Store, signer *Signer) (*Service, error) {
	// Unknown emails are verified against this hash so they take as long as wrong passwords.
	dummy, err := HashPassword(rand.Text())
	if err != nil {
		return nil, err
	}
	return &Service{
		store:     store,
		signer:    signer,
		hashes:    make(chan struct{}, maxConcurrentHashes),
		dummyHash: dummy,
	}, nil
}

// Login returns an access token, or ErrInvalidCredentials for an unknown email or a wrong
// password alike, so the response never reveals which accounts exist.
func (s *Service) Login(ctx context.Context, email, password string) (string, error) {
	email = strings.ToLower(strings.TrimSpace(email))
	creds, lookupErr := s.store.CustomerCredentials(ctx, email)
	hash := creds.PasswordHash
	switch {
	case errors.Is(lookupErr, ErrNotFound):
		hash = s.dummyHash
	case lookupErr != nil:
		return "", lookupErr
	}

	select {
	case s.hashes <- struct{}{}:
	case <-ctx.Done():
		return "", ctx.Err()
	}
	ok, err := VerifyPassword(hash, password)
	<-s.hashes
	if err != nil {
		return "", err
	}
	if !ok || lookupErr != nil {
		return "", ErrInvalidCredentials
	}
	return s.signer.Issue(Principal{Subject: creds.CustomerID, Roles: []string{RoleCustomer}})
}
