package devseed

import (
	"path/filepath"
	"testing"
)

func TestLoad_RepoIdentitiesFile_HasCustomers(t *testing.T) {
	ids, err := Load(filepath.Join("..", "..", "..", "..", "evaluation", "identities.yaml"))
	if err != nil {
		t.Fatal(err)
	}
	customers := Customers(ids)
	if len(customers) == 0 {
		t.Fatal("no customer identities")
	}
	for _, c := range customers {
		if c.Email == "" || len(c.Password) < 8 || c.FullName == "" || c.Phone == "" {
			t.Errorf("incomplete identity %+v", c.Name)
		}
	}
}

func TestCustomers_SkipsNonCustomerIdentities(t *testing.T) {
	got := Customers([]Identity{{Name: "customer:a"}, {Name: "staff:ops"}})
	if len(got) != 1 || got[0].Name != "customer:a" {
		t.Fatalf("got %+v", got)
	}
}
