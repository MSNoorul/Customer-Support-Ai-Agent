package main

import (
	"context"
	"errors"
	"fmt"
	"os"

	"ai-support/business-api/internal/auth"
	"ai-support/business-api/internal/config"
	"ai-support/business-api/internal/devseed"
	"ai-support/business-api/internal/platform/postgres"
)

// Dev-only subcommands. Both refuse to run unless APP_ENV=local (Week 2 design R4).

// genDevKey writes the local signing key once: business-api gen-dev-key /keys/jwt-dev.pem
func genDevKey(args []string) error {
	if err := config.RequireLocal(); err != nil {
		return err
	}
	if len(args) != 1 {
		return errors.New("usage: business-api gen-dev-key <path>")
	}
	created, err := auth.GenerateDevKey(args[0])
	if err != nil {
		return err
	}
	if created {
		fmt.Println("created dev signing key", args[0])
	} else {
		fmt.Println("dev signing key already exists", args[0])
	}
	return nil
}

// seedDev creates the eval customers: business-api seed-dev /seed/identities.yaml
func seedDev(args []string) error {
	if err := config.RequireLocal(); err != nil {
		return err
	}
	if len(args) != 1 {
		return errors.New("usage: business-api seed-dev <identities.yaml>")
	}
	ids, err := devseed.Load(args[0])
	if err != nil {
		return err
	}
	ctx := context.Background()
	pool, err := postgres.NewPool(ctx, os.Getenv("DATABASE_URL"))
	if err != nil {
		return err
	}
	defer pool.Close()
	customers := devseed.Customers(ids)
	if err := devseed.Apply(ctx, pool, customers); err != nil {
		return err
	}
	fmt.Printf("seeded %d eval customers\n", len(customers))
	return nil
}
