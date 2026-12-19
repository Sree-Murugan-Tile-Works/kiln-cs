package main

import (
	"encoding/binary"
	"fmt"
	"log/slog"
	"math"
	"time"

	"github.com/goburrow/modbus"
)

// LabJackPoller reads temperature values from a LabJack device via Modbus TCP.
// Each LabJack gets its own goroutine.
type LabJackPoller struct {
	cfg   LabJackConfig
	store *Store
}

// Run starts the polling loop. Blocks until the done channel is closed.
func (p *LabJackPoller) Run(done <-chan struct{}) {
	if p.cfg.Host == "" || len(p.cfg.Channels) == 0 {
		slog.Info("labjack: skipping (not configured)", "name", p.cfg.Name)
		return
	}

	slog.Info("labjack: starting",
		"name", p.cfg.Name,
		"host", p.cfg.Host,
		"channels", len(p.cfg.Channels),
		"interval_s", p.cfg.PollIntervalS,
	)

	interval := time.Duration(p.cfg.PollIntervalS) * time.Second

	// Initial scan, then loop
	p.scan(done)

	ticker := time.NewTicker(interval)
	defer ticker.Stop()

	for {
		select {
		case <-done:
			slog.Info("labjack: stopping", "name", p.cfg.Name)
			return
		case <-ticker.C:
			p.scan(done)
		}
	}
}

// scan connects, reads all channels, then disconnects.
// LabJack Modbus TCP connections are short-lived to avoid stale sockets.
func (p *LabJackPoller) scan(done <-chan struct{}) {
	handler := modbus.NewTCPClientHandler(p.cfg.Host)
	handler.Timeout = time.Duration(p.cfg.TimeoutMs) * time.Millisecond
	handler.SlaveId = 0 // LabJack uses unit ID 0

	if err := handler.Connect(); err != nil {
		slog.Warn("labjack: connect failed", "name", p.cfg.Name, "host", p.cfg.Host, "err", err)
		// Mark all channels as error
		for _, ch := range p.cfg.Channels {
			p.store.SetError(ch.Point, fmt.Sprintf("connect: %v", err))
		}
		return
	}
	defer handler.Close()

	client := modbus.NewClient(handler)

	okCount := 0
	errCount := 0
	start := time.Now()

	for _, ch := range p.cfg.Channels {
		// Check for shutdown between reads
		select {
		case <-done:
			return
		default:
		}

		temp, err := readFloat32(client, ch.Register)
		if err != nil {
			p.store.SetError(ch.Point, err.Error())
			errCount++
			slog.Debug("labjack: read failed", "name", p.cfg.Name, "point", ch.Point, "register", ch.Register, "err", err)
			continue
		}

		// Round to 1 decimal place
		temp = math.Round(temp*10) / 10

		p.store.Set(ch.Point, temp)
		okCount++
	}

	elapsed := time.Since(start)
	slog.Info("labjack: scan complete",
		"name", p.cfg.Name,
		"ok", okCount,
		"errors", errCount,
		"elapsed", elapsed.Round(time.Millisecond),
	)
}

// readFloat32 reads 2 holding registers and decodes as IEEE 754 big-endian float32.
func readFloat32(client modbus.Client, register uint16) (float64, error) {
	results, err := client.ReadHoldingRegisters(register, 2)
	if err != nil {
		return 0, fmt.Errorf("register %d: %w", register, err)
	}
	if len(results) < 4 {
		return 0, fmt.Errorf("register %d: short response (%d bytes)", register, len(results))
	}

	// IEEE 754 big-endian: [HI_word][LO_word] each big-endian
	bits := binary.BigEndian.Uint32(results[:4])
	val := float64(math.Float32frombits(bits))

	// Reject NaN / Inf (broken thermocouple)
	if math.IsNaN(val) || math.IsInf(val, 0) {
		return 0, fmt.Errorf("register %d: NaN/Inf (sensor fault)", register)
	}

	return val, nil
}
