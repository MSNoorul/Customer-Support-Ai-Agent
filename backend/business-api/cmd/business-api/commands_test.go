package main

import (
	"errors"
	"os"
	"path/filepath"
	"testing"

	"ai-support/business-api/internal/config"
)

func TestDevCommands_RefuseOutsideLocal(t *testing.T) {
	commands := map[string]func([]string) error{"gen-dev-key": genDevKey, "seed-dev": seedDev}
	for name, cmd := range commands {
		for _, env := range []string{"demo", ""} {
			t.Run(name+"/"+env, func(t *testing.T) {
				t.Setenv("APP_ENV", env)
				path := filepath.Join(t.TempDir(), "out")
				if err := cmd([]string{path}); err == nil {
					t.Fatal("command ran outside APP_ENV=local")
				} else if env == "demo" && !errors.Is(err, config.ErrNotLocal) {
					t.Errorf("err = %v, want ErrNotLocal", err)
				}
				if _, err := os.Stat(path); err == nil {
					t.Error("command wrote a file anyway")
				}
			})
		}
	}
}

func TestGenDevKey_LocalCreatesKey(t *testing.T) {
	t.Setenv("APP_ENV", "local")
	path := filepath.Join(t.TempDir(), "jwt-dev.pem")
	if err := genDevKey([]string{path}); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(path); err != nil {
		t.Fatalf("key not written: %v", err)
	}
}
