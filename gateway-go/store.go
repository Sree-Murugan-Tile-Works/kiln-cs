package main

import (
	"sync"
	"time"
)

// Reading holds a single temperature reading from one meter.
type Reading struct {
	TempC    *float64  // nil = read failure
	ReadTime time.Time // when this reading was taken
	Error    string    // last error message (empty = OK)
}

// Store is a thread-safe in-memory map of point → latest reading.
// Written by the poller goroutines, read by the TCP server and HTTP pusher.
type Store struct {
	mu       sync.RWMutex
	readings map[int]Reading // keyed by MODBUS slave address (point number)
}

func NewStore() *Store {
	return &Store{
		readings: make(map[int]Reading),
	}
}

// Set records a successful temperature reading for a point.
func (s *Store) Set(point int, tempC float64) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.readings[point] = Reading{
		TempC:    &tempC,
		ReadTime: time.Now(),
	}
}

// SetError records a read failure for a point.
func (s *Store) SetError(point int, errMsg string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.readings[point] = Reading{
		TempC:    nil,
		ReadTime: time.Now(),
		Error:    errMsg,
	}
}

// Get returns the latest reading for a point.
func (s *Store) Get(point int) (Reading, bool) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	r, ok := s.readings[point]
	return r, ok
}

// Snapshot returns a copy of all current readings.
func (s *Store) Snapshot() map[int]Reading {
	s.mu.RLock()
	defer s.mu.RUnlock()
	snap := make(map[int]Reading, len(s.readings))
	for k, v := range s.readings {
		snap[k] = v
	}
	return snap
}

// GetTempU16 returns the raw U16 value for the TCP server register map.
// Returns 0 if the point has no reading or had an error.
func (s *Store) GetTempU16(point int, scale float64) uint16 {
	s.mu.RLock()
	defer s.mu.RUnlock()
	r, ok := s.readings[point]
	if !ok || r.TempC == nil {
		return 0
	}
	if scale == 0 {
		scale = 1.0
	}
	return uint16(*r.TempC / scale)
}
