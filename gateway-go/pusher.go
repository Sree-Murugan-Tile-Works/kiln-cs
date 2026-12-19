package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"log/slog"
	"net/http"
	"time"
)

// Pusher periodically POSTs temperature readings to VelKilnMaster.
type Pusher struct {
	cfg       PushConfig
	store     *Store
	allSlaves []int // ordered slave list (same as TCP register order)
	client    *http.Client
}

// pushPayload is the JSON body sent to VelKilnMaster.
type pushPayload struct {
	ScanTime string        `json:"scan_time"`
	Readings []pushReading `json:"readings"`
}

type pushReading struct {
	Point int      `json:"point"`
	TempC *float64 `json:"temp_c"` // null if read failed
}

// Run starts the push loop. Blocks until the done channel is closed.
func (p *Pusher) Run(done <-chan struct{}) {
	if p.cfg.URL == "" {
		slog.Info("pusher: disabled (no URL configured)")
		return
	}

	p.client = &http.Client{
		Timeout: time.Duration(p.cfg.TimeoutS) * time.Second,
	}

	interval := time.Duration(p.cfg.IntervalS) * time.Second
	slog.Info("pusher: starting", "url", p.cfg.URL, "interval", interval)

	ticker := time.NewTicker(interval)
	defer ticker.Stop()

	for {
		select {
		case <-done:
			slog.Info("pusher: stopped")
			return
		case <-ticker.C:
			p.push()
		}
	}
}

func (p *Pusher) push() {
	snap := p.store.Snapshot()
	now := time.Now().Format(time.RFC3339)

	payload := pushPayload{
		ScanTime: now,
		Readings: make([]pushReading, 0, len(p.allSlaves)),
	}

	for _, point := range p.allSlaves {
		r, ok := snap[point]
		pr := pushReading{Point: point}
		if ok && r.TempC != nil {
			pr.TempC = r.TempC
		}
		payload.Readings = append(payload.Readings, pr)
	}

	body, err := json.Marshal(payload)
	if err != nil {
		slog.Error("pusher: marshal failed", "err", err)
		return
	}

	req, err := http.NewRequest("POST", p.cfg.URL, bytes.NewReader(body))
	if err != nil {
		slog.Error("pusher: create request failed", "err", err)
		return
	}
	req.Header.Set("Content-Type", "application/json")
	if p.cfg.APIKey != "" {
		req.Header.Set("Authorization", fmt.Sprintf("Bearer %s", p.cfg.APIKey))
	}

	resp, err := p.client.Do(req)
	if err != nil {
		slog.Warn("pusher: POST failed", "err", err)
		return
	}
	defer resp.Body.Close()

	if resp.StatusCode == http.StatusOK {
		slog.Debug("pusher: push OK", "readings", len(payload.Readings))
	} else {
		slog.Warn("pusher: unexpected status", "status", resp.StatusCode)
	}
}
