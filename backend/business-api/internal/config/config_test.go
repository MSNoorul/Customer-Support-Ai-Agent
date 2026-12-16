package config

import (
	"errors"
	"testing"
)

func setValidEnv(t *testing.T) {
	t.Setenv("DATABASE_URL", "postgres://x")
	t.Setenv("APP_ENV", "local")
	t.Setenv("JWT_PRIVATE_KEY_FILE", "/keys/jwt.pem")
}

func TestLoad_ValidEnv_UsesDefaults(t *testing.T) {
	setValidEnv(t)
	cfg, err := Load()
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if cfg.JWTAudience != "ai-support" || cfg.JWTIssuer != "business-api" {
		t.Errorf("issuer/audience = %q/%q", cfg.JWTIssuer, cfg.JWTAudience)
	}
	if cfg.AccessTokenTTL.Minutes() != 15 {
		t.Errorf("AccessTokenTTL = %v, want 15m", cfg.AccessTokenTTL)
	}
}

func TestLoad_RequiredSettingMissing_Fails(t *testing.T) {
	for _, key := range []string{"DATABASE_URL", "APP_ENV", "JWT_PRIVATE_KEY_FILE"} {
		t.Run(key, func(t *testing.T) {
			setValidEnv(t)
			t.Setenv(key, "")
			if _, err := Load(); err == nil {
				t.Fatalf("Load succeeded without %s", key)
			}
		})
	}
}

func TestLoad_UnknownAppEnv_Fails(t *testing.T) {
	setValidEnv(t)
	t.Setenv("APP_ENV", "prod")
	if _, err := Load(); err == nil {
		t.Fatal("Load accepted APP_ENV=prod")
	}
}

func TestRequireLocal(t *testing.T) {
	tests := []struct {
		env     string
		wantErr bool
	}{
		{"local", false},
		{"demo", true},
		{"", true},
	}
	for _, tt := range tests {
		t.Run(tt.env, func(t *testing.T) {
			t.Setenv("APP_ENV", tt.env)
			err := RequireLocal()
			if (err != nil) != tt.wantErr {
				t.Fatalf("RequireLocal() err = %v, wantErr %v", err, tt.wantErr)
			}
			if tt.env == "demo" && !errors.Is(err, ErrNotLocal) {
				t.Errorf("err = %v, want ErrNotLocal", err)
			}
		})
	}
}
