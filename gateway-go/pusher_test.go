package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func TestPushSendsEveryPointInOrderWithNullForMissing(t *testing.T) {
	var gotAuth, gotType string
	var got pushPayload
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotAuth, gotType = r.Header.Get("Authorization"), r.Header.Get("Content-Type")
		json.NewDecoder(r.Body).Decode(&got)
		w.WriteHeader(http.StatusOK)
	}))
	defer srv.Close()

	store := NewStore()
	store.Set(1, 292)
	store.SetError(2, "no reply")
	store.Set(61, 20.5)
	p := &Pusher{
		cfg:       PushConfig{URL: srv.URL, APIKey: "secret", TimeoutS: 2},
		store:     store,
		allSlaves: []int{1, 2, 3, 61},
		client:    srv.Client(),
	}
	p.push()

	if gotAuth != "Bearer secret" || gotType != "application/json" {
		t.Errorf("headers wrong: %q %q", gotAuth, gotType)
	}
	if _, err := time.Parse(time.RFC3339, got.ScanTime); err != nil {
		t.Errorf("scan_time is not RFC 3339: %q", got.ScanTime)
	}
	if len(got.Readings) != 4 {
		t.Fatalf("want 4 readings, got %d", len(got.Readings))
	}
	wantPoints := []int{1, 2, 3, 61}
	for i, r := range got.Readings {
		if r.Point != wantPoints[i] {
			t.Errorf("reading %d is point %d, want %d", i, r.Point, wantPoints[i])
		}
	}
	if got.Readings[0].TempC == nil || *got.Readings[0].TempC != 292 || got.Readings[1].TempC != nil || got.Readings[2].TempC != nil {
		t.Errorf("values wrong: %+v", got.Readings)
	}
}

func TestPushWithoutKeySendsNoAuthorizationAndSurvivesServerErrors(t *testing.T) {
	var gotAuth string
	status := http.StatusOK
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotAuth = r.Header.Get("Authorization")
		w.WriteHeader(status)
	}))
	defer srv.Close()
	p := &Pusher{cfg: PushConfig{URL: srv.URL, TimeoutS: 2}, store: NewStore(), allSlaves: []int{1}, client: srv.Client()}
	p.push()
	if gotAuth != "" {
		t.Errorf("no key configured but Authorization = %q", gotAuth)
	}
	status = http.StatusInternalServerError
	p.push() // must not panic or hang
}

func TestPushToUnreachableServerDoesNotPanic(t *testing.T) {
	p := &Pusher{cfg: PushConfig{URL: "http://127.0.0.1:1/x", TimeoutS: 1}, store: NewStore(), allSlaves: []int{1},
		client: &http.Client{Timeout: time.Second}}
	p.push()
}

func TestRunReturnsAtOnceWhenURLIsEmpty(t *testing.T) {
	p := &Pusher{cfg: PushConfig{}, store: NewStore()}
	finished := make(chan struct{})
	go func() { p.Run(make(chan struct{})); close(finished) }()
	select {
	case <-finished:
	case <-time.After(time.Second):
		t.Error("Run must return when push is switched off")
	}
}
