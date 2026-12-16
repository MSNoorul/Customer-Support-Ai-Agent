//go:build integration

package auth

import (
	"context"
	"io"
	"log/slog"
	"net/http"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/testcontainers/testcontainers-go"
	tcpostgres "github.com/testcontainers/testcontainers-go/modules/postgres"
	"github.com/testcontainers/testcontainers-go/wait"
)

// startPostgres runs the real schema migration in a throwaway Postgres (AGENTS.md: don't mock SQL).
func startPostgres(t *testing.T) *pgxpool.Pool {
	t.Helper()
	ctx := context.Background()
	ctr, err := tcpostgres.Run(ctx, "pgvector/pgvector:pg17",
		tcpostgres.WithDatabase("fooddelivery"),
		testcontainers.WithWaitStrategy(wait.ForLog("database system is ready to accept connections").
			WithOccurrence(2).WithStartupTimeout(60*time.Second)),
	)
	if err != nil {
		t.Fatalf("start postgres: %v", err)
	}
	t.Cleanup(func() { _ = testcontainers.TerminateContainer(ctr) })

	dsn, err := ctr.ConnectionString(ctx, "sslmode=disable")
	if err != nil {
		t.Fatal(err)
	}
	pool, err := pgxpool.New(ctx, dsn)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(pool.Close)

	schema, err := os.ReadFile(filepath.Join("..", "..", "migrations", "000001_business_schema.up.sql"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := pool.Exec(ctx, string(schema)); err != nil {
		t.Fatalf("apply migration: %v", err)
	}
	return pool
}

func TestLogin_AgainstPostgres_ReturnsToken(t *testing.T) {
	pool := startPostgres(t)
	ctx := context.Background()

	hash, err := HashPassword(alicePass)
	if err != nil {
		t.Fatal(err)
	}
	var id string
	err = pool.QueryRow(ctx, `
		INSERT INTO customers (full_name, email, phone, password_hash)
		VALUES ('Alice', $1, '+910000000000', $2) RETURNING id::text`, aliceEmail, hash).Scan(&id)
	if err != nil {
		t.Fatal(err)
	}

	store := NewPostgresStore(pool)
	signer := newSigner(t)
	svc, err := NewService(store, signer)
	if err != nil {
		t.Fatal(err)
	}

	tok, err := svc.Login(ctx, "ALICE@example.test", alicePass)
	if err != nil {
		t.Fatalf("Login: %v", err)
	}
	p, err := signer.Verifier().Verify(tok)
	if err != nil || p.Subject != id {
		t.Fatalf("token subject = %q (err %v), want %q", p.Subject, err, id)
	}

	if _, err := svc.Login(ctx, aliceEmail, "wrong-password"); err != ErrInvalidCredentials {
		t.Fatalf("wrong password: err = %v", err)
	}
	if _, err := svc.Login(ctx, "nobody@example.test", alicePass); err != ErrInvalidCredentials {
		t.Fatalf("unknown email: err = %v", err)
	}

	// /me reads the display name from the real table.
	mux := http.NewServeMux()
	NewHandler(slog.New(slog.NewTextHandler(io.Discard, nil)), svc, signer, store).Register(mux)
	if rec := do(mux, http.MethodGet, "/api/v1/me", "", tok); rec.Code != http.StatusOK {
		t.Fatalf("/me status = %d body = %s", rec.Code, rec.Body.String())
	}
}
