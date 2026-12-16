// Package devseed creates the eval customers from evaluation/identities.yaml on a LOCAL stack.
// The passwords in that file are public, so callers must check config.RequireLocal first.
package devseed

import (
	"context"
	"fmt"
	"os"
	"strings"

	"github.com/jackc/pgx/v5/pgxpool"
	"gopkg.in/yaml.v3"

	"ai-support/business-api/internal/auth"
)

type Identity struct {
	Name     string `yaml:"name"`
	Email    string `yaml:"email"`
	Password string `yaml:"password"`
	FullName string `yaml:"full_name"`
	Phone    string `yaml:"phone"`
}

func Load(path string) ([]Identity, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var file struct {
		Identities []Identity `yaml:"identities"`
	}
	if err := yaml.Unmarshal(data, &file); err != nil {
		return nil, fmt.Errorf("%s: %w", path, err)
	}
	return file.Identities, nil
}

// Customers returns the identities whose name starts with "customer:".
func Customers(ids []Identity) []Identity {
	var out []Identity
	for _, id := range ids {
		if strings.HasPrefix(id.Name, "customer:") {
			out = append(out, id)
		}
	}
	return out
}

// Apply upserts each customer, resetting its password hash, so re-running is safe.
func Apply(ctx context.Context, pool *pgxpool.Pool, customers []Identity) error {
	for _, c := range customers {
		hash, err := auth.HashPassword(c.Password)
		if err != nil {
			return err
		}
		_, err = pool.Exec(ctx, `
			INSERT INTO customers (full_name, email, phone, password_hash)
			VALUES ($1, lower($2), $3, $4)
			ON CONFLICT (email) DO UPDATE
			SET full_name = EXCLUDED.full_name, phone = EXCLUDED.phone, password_hash = EXCLUDED.password_hash`,
			c.FullName, c.Email, c.Phone, hash)
		if err != nil {
			return fmt.Errorf("seed %s: %w", c.Name, err)
		}
	}
	return nil
}
