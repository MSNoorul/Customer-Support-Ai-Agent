// Package config loads business-api settings from environment variables.
package config

import (
	"errors"
	"fmt"
	"log/slog"
	"os"
	"time"
)

// Environments the service knows. There is deliberately no default: a deploy that forgets
// APP_ENV must fail to start rather than run with local-only behaviour (Week 2 design R4).
const (
	EnvLocal = "local"
	EnvDemo  = "demo"
)

var ErrNotLocal = errors.New("refusing to run: APP_ENV must be local")

type Config struct {
	Port              string
	DatabaseURL       string
	LogLevel          slog.Level
	ShutdownTimeout   time.Duration
	AppEnv            string
	JWTPrivateKeyFile string
	JWTIssuer         string
	JWTAudience       string
	AccessTokenTTL    time.Duration
}

func Load() (Config, error) {
	cfg := Config{
		Port:              getenv("PORT", "8080"),
		DatabaseURL:       os.Getenv("DATABASE_URL"),
		ShutdownTimeout:   15 * time.Second,
		JWTPrivateKeyFile: os.Getenv("JWT_PRIVATE_KEY_FILE"),
		JWTIssuer:         getenv("JWT_ISSUER", "business-api"),
		JWTAudience:       getenv("JWT_AUDIENCE", "ai-support"),
	}
	if cfg.DatabaseURL == "" {
		return Config{}, errors.New("DATABASE_URL is required")
	}
	env, err := AppEnv()
	if err != nil {
		return Config{}, err
	}
	cfg.AppEnv = env
	if cfg.JWTPrivateKeyFile == "" {
		return Config{}, errors.New("JWT_PRIVATE_KEY_FILE is required")
	}
	if cfg.AccessTokenTTL, err = time.ParseDuration(getenv("ACCESS_TOKEN_TTL", "15m")); err != nil {
		return Config{}, fmt.Errorf("ACCESS_TOKEN_TTL: %w", err)
	}
	if err := cfg.LogLevel.UnmarshalText([]byte(getenv("LOG_LEVEL", "INFO"))); err != nil {
		return Config{}, fmt.Errorf("LOG_LEVEL: %w", err)
	}
	return cfg, nil
}

// AppEnv returns APP_ENV, which must be set to a known environment.
func AppEnv() (string, error) {
	switch env := os.Getenv("APP_ENV"); env {
	case EnvLocal, EnvDemo:
		return env, nil
	case "":
		return "", errors.New("APP_ENV is required (local or demo)")
	default:
		return "", fmt.Errorf("APP_ENV %q is not one of local, demo", env)
	}
}

// RequireLocal guards dev-only commands (dev signing key, dev seed) against other environments.
func RequireLocal() error {
	env, err := AppEnv()
	if err != nil {
		return err
	}
	if env != EnvLocal {
		return ErrNotLocal
	}
	return nil
}

func getenv(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}
