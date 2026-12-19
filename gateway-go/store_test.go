package main

import (
	"math"
	"sync"
	"testing"
)

func TestSetErrorClearsTheValue(t *testing.T) {
	s := NewStore()
	s.Set(7, 42.5)
	if r, _ := s.Get(7); r.TempC == nil || *r.TempC != 42.5 {
		t.Fatalf("value not stored: %+v", r)
	}
	s.SetError(7, "timeout")
	r, ok := s.Get(7)
	if !ok || r.TempC != nil || r.Error != "timeout" {
		t.Errorf("error must clear the value: %+v", r)
	}
}

func TestSnapshotIsACopy(t *testing.T) {
	s := NewStore()
	s.Set(1, 10)
	snap := s.Snapshot()
	s.Set(2, 20)
	if len(snap) != 1 || len(s.Snapshot()) != 2 {
		t.Errorf("snapshot changed after the fact: %d %d", len(snap), len(s.Snapshot()))
	}
}

func TestGetTempU16(t *testing.T) {
	cases := []struct {
		name  string
		temp  float64
		scale float64
		want  uint16
	}{
		{"whole", 292, 1, 292},
		{"truncates", 292.9, 1, 292},
		{"scale divides", 100, 0.1, 1000},
		{"zero scale means 1", 50, 0, 50},
		{"negative shows as 0, not a wrapped number", -5, 1, 0},
		{"overflow clamps", 70000, 1, math.MaxUint16},
		{"NaN is 0", math.NaN(), 1, 0},
	}
	for _, c := range cases {
		s := NewStore()
		s.Set(1, c.temp)
		if got := s.GetTempU16(1, c.scale); got != c.want {
			t.Errorf("%s: got %d want %d", c.name, got, c.want)
		}
	}
	s := NewStore()
	s.SetError(5, "x")
	if s.GetTempU16(5, 1) != 0 || s.GetTempU16(99, 1) != 0 {
		t.Error("failed or unknown points must read 0")
	}
}

func TestStoreIsSafeForConcurrentUse(t *testing.T) {
	s := NewStore()
	var wg sync.WaitGroup
	for w := 0; w < 6; w++ {
		wg.Add(1)
		go func(base int) {
			defer wg.Done()
			for i := 0; i < 500; i++ {
				s.Set(base+i%10, float64(i))
				s.SetError(base+100+i%10, "e")
				_ = s.Snapshot()
			}
		}(w * 1000)
	}
	wg.Wait()
	if got := len(s.Snapshot()); got != 6*20 {
		t.Errorf("got %d points, want %d", got, 6*20)
	}
}
