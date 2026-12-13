package main

import (
	"go/token"
	"testing"
)

func TestGuard(t *testing.T) {
	for _, tc := range []struct {
		source string
		want   int
	}{
		{`import "time"; func f() time.Time {return time.Now()}`, 1},
		{`import clock "time"; var f = clock.Since`, 1},
		{`import . "time"; var f = Until`, 1},
		{`type T struct{ f float32 }; func f(x float64) float64 { return float64(x) }`, 4},
		{`const fraction = 1.5; var tiny = 1e-9`, 2},
		{`import "time"; var delay = 5*time.Second; var s = "float32" // time.Now()`, 0},
	} {
		got := 0
		err := check("example.go", "package example\n"+tc.source, func(token.Position, string) { got++ })
		if err != nil || got != tc.want {
			t.Errorf("%s: got %d findings, want %d, error %v", tc.source, got, tc.want, err)
		}
	}
	if check("bad.go", "package", nil) == nil {
		t.Error("accepted invalid syntax")
	}
}
